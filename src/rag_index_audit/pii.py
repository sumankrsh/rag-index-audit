"""Personal data in chunk text, with checksums where the format has one and masked previews."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from .config import Config
from .model import Chunk, Finding, Severity

ROLE_MAILBOXES = {
    "accounts",
    "admin",
    "billing",
    "careers",
    "claims",
    "complaints",
    "contact",
    "customerservice",
    "dpo",
    "enquiries",
    "help",
    "hello",
    "hr",
    "info",
    "media",
    "no-reply",
    "noreply",
    "press",
    "privacy",
    "sales",
    "security",
    "service",
    "support",
    "team",
    "underwriting",
}

CARD = re.compile(r"(?<![\d-])(?:\d[ -]?){12,18}\d(?![\d-])")
IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]){11,30}\b")
NINO = re.compile(r"\b(?!BG|GB|NK|KN|TN|NT|ZZ)[A-CEGHJ-PR-TW-Z][A-CEGHJ-NPR-TW-Z] ?\d{2} ?\d{2} ?\d{2} ?[A-D]\b")
SSN = re.compile(r"\b(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4}\b")
EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE = re.compile(r"(?<![\w+])(?:\+\d{1,3}[ -]?(?:\(0\))?[ -]?\d{2,4}|\(?0\d{2,4}\)?)[ -]?\d{3,4}[ -]?\d{3,4}(?!\d)")
# UK freephone and non-geographic organisation numbers are not personal.
ORG_PHONE = re.compile(r"^(?:\+44 ?|0)(?:800|808|3\d\d)")
DOB = re.compile(
    r"\b(?:date of birth|d\.?o\.?b\.?|born(?: on)?)\s*[:\-]?\s*"
    r"(\d{1,2}[/.\- ]\d{1,2}[/.\- ]\d{2,4}|\d{4}-\d{2}-\d{2}|\d{1,2} [A-Z][a-z]+ \d{4})",
    re.IGNORECASE,
)


def luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2 == 1:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


def iban_ok(value: str) -> bool:
    raw = value.replace(" ", "")
    if not 15 <= len(raw) <= 34:
        return False
    moved = raw[4:] + raw[:4]
    number = "".join(str(int(ch, 36)) for ch in moved)
    return int(number) % 97 == 1


def mask(value: str, keep: int = 2) -> str:
    """Keep the first and last ``keep`` letters or digits; mask the rest, keeping separators.

    Email addresses keep the first two letters and the domain: ``el***@mailbox.example``.
    """
    if "@" in value:
        local, domain = value.split("@", 1)
        return f"{local[:2]}***@{domain}"
    positions = [i for i, ch in enumerate(value) if ch.isalnum()]
    shown = set(positions[:keep] + positions[-keep:]) if len(positions) > 2 * keep else set(positions[:1])
    return "".join(ch if (i in shown or not ch.isalnum()) else "*" for i, ch in enumerate(value))


@dataclass(frozen=True)
class Detector:
    kind: str
    rule: str
    pattern: re.Pattern
    valid: Callable[[str], bool]


def _card(v: str) -> bool:
    digits = re.sub(r"\D", "", v)
    return 13 <= len(digits) <= 19 and len(set(digits)) > 1 and luhn(digits)


def _email(v: str) -> bool:
    return v.split("@", 1)[0].lower() not in ROLE_MAILBOXES


def _phone(v: str) -> bool:
    compact = re.sub(r"[ ()-]", "", v)
    return not ORG_PHONE.match(compact) and 10 <= len(re.sub(r"\D", "", compact)) <= 15


DETECTORS = [
    Detector("payment card", "RIA401", CARD, _card),
    Detector("IBAN", "RIA401", IBAN, iban_ok),
    Detector("UK National Insurance number", "RIA401", NINO, lambda v: True),
    Detector("US Social Security number", "RIA401", SSN, lambda v: True),
    Detector("email address", "RIA402", EMAIL, _email),
    Detector("phone number", "RIA402", PHONE, _phone),
    Detector("date of birth", "RIA402", DOB, lambda v: True),
]


def scan_text(text: str, cfg: Config) -> list[tuple[Detector, int, str]]:
    """Return (detector, offset, matched text), with later detectors skipping spans already claimed."""
    hits: list[tuple[Detector, int, str]] = []
    claimed: list[tuple[int, int]] = []
    for det in DETECTORS:
        for match in det.pattern.finditer(text):
            start, end = match.span()
            value = (match.group(1) if match.re.groups else match.group(0)).strip()
            if any(start < e and s < end for s, e in claimed):
                continue
            if not det.valid(value) or cfg.allowed(value):
                continue
            claimed.append((start, end))
            hits.append((det, start, value))
    return sorted(hits, key=lambda h: h[1])


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:]


def check_pii(chunks: list[Chunk], cfg: Config) -> list[Finding]:
    findings: list[Finding] = []
    for chunk in chunks:
        grouped: dict[str, list[tuple[Detector, int, str]]] = {}
        for hit in scan_text(chunk.text, cfg):
            grouped.setdefault(hit[0].rule, []).append(hit)
        for rule, hits in sorted(grouped.items()):
            kinds = list(dict.fromkeys(d.kind for d, _, _ in hits))
            previews = [mask(v) for _, _, v in hits]
            severity = Severity.CRITICAL if rule == "RIA401" else Severity.MEDIUM
            findings.append(
                Finding(
                    rule,
                    severity,
                    f"{_sentence(', '.join(kinds))}: {', '.join(previews[:4])}"
                    + (f" and {len(previews) - 4} more" if len(previews) > 4 else ""),
                    chunk.doc_id,
                    chunk.path,
                    chunk.line_of(hits[0][1]),
                    [chunk.chunk_id],
                    detail={"kinds": kinds, "count": len(hits), "masked": previews},
                )
            )
    return findings
