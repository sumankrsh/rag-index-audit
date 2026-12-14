"""Core data types: documents, chunks, findings and the rule catalogue."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any


class Severity(IntEnum):
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4

    @property
    def label(self) -> str:
        return self.name.lower()

    @classmethod
    def parse(cls, value: str) -> Severity:
        try:
            return cls[value.strip().upper()]
        except KeyError as exc:
            raise ValueError(f"unknown severity {value!r}") from exc


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    text: str
    path: str
    line: int
    section: str = ""
    part_lines: list[int] = field(default_factory=list)

    def line_of(self, offset: int) -> int:
        """Source line of a character offset in ``text`` (paragraphs are joined by blank lines)."""
        if not self.part_lines:
            return self.line
        before = self.text[:offset]
        part = before.count("\n\n")
        if part >= len(self.part_lines):
            return self.line
        return self.part_lines[part] + before.rsplit("\n\n", 1)[-1].count("\n")


@dataclass
class Document:
    doc_id: str
    path: str
    meta: dict[str, Any]
    chunks: list[Chunk] = field(default_factory=list)
    meta_line: int = 1


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    severity: Severity
    why: str


@dataclass
class Finding:
    rule: str
    severity: Severity
    message: str
    doc_id: str
    path: str
    line: int | None = None
    chunk_ids: list[str] = field(default_factory=list)
    related: list[str] = field(default_factory=list)
    detail: dict[str, Any] = field(default_factory=dict)

    @property
    def location(self) -> str:
        return f"{self.path}:{self.line}" if self.line else self.path

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule": self.rule,
            "severity": self.severity.label,
            "message": self.message,
            "doc_id": self.doc_id,
            "path": self.path,
            "line": self.line,
            "chunk_ids": self.chunk_ids,
            "related": self.related,
            "detail": self.detail,
        }


_RULES = [
    Rule(
        "RIA101",
        "Expired document still indexed",
        Severity.HIGH,
        "Its expiry or valid-until date has passed, so answers built on it may be wrong.",
    ),
    Rule(
        "RIA102",
        "Superseded or withdrawn document still indexed",
        Severity.HIGH,
        "A newer document replaces it, or its status says it is no longer in force.",
    ),
    Rule(
        "RIA103",
        "Older version indexed next to a newer one",
        Severity.HIGH,
        "Two versions of the same document are both searchable; retrieval can return either.",
    ),
    Rule(
        "RIA104",
        "Draft or not yet in force",
        Severity.MEDIUM,
        "Its status is draft, or its effective date is after the audit date.",
    ),
    Rule(
        "RIA105",
        "Review overdue",
        Severity.MEDIUM,
        "Its review-by date has passed, so nobody has confirmed it is still right.",
    ),
    Rule(
        "RIA106",
        "Not updated for a long time",
        Severity.LOW,
        "Its last-updated date is older than max_age_days and it has no review date.",
    ),
    Rule(
        "RIA201",
        "Exact duplicate chunks",
        Severity.MEDIUM,
        "The same text is indexed in several places; it crowds other results out of the top k.",
    ),
    Rule(
        "RIA202",
        "Near-duplicate chunks",
        Severity.LOW,
        "Almost the same text is indexed in two documents; one copy will drift.",
    ),
    Rule(
        "RIA203",
        "Near-duplicate chunks with different figures",
        Severity.HIGH,
        "Two documents say almost the same thing with different numbers; retrieval may pick the wrong one.",
    ),
    Rule(
        "RIA301",
        "No source",
        Severity.MEDIUM,
        "Nothing says where the text came from, so an answer can't be cited or checked.",
    ),
    Rule("RIA302", "No owner", Severity.MEDIUM, "Nobody is named as responsible for keeping it correct."),
    Rule(
        "RIA303",
        "Owner not in the owner list",
        Severity.MEDIUM,
        "The named owner is not one of the configured owners, for example a team that no longer exists.",
    ),
    Rule(
        "RIA304",
        "No dates",
        Severity.LOW,
        "It has no updated, effective, review or expiry date, so freshness can't be judged.",
    ),
    Rule(
        "RIA401",
        "Personal identifier in a chunk",
        Severity.CRITICAL,
        "A payment card, IBAN or national ID number is indexed and can be returned to any user.",
    ),
    Rule(
        "RIA402",
        "Personal contact details in a chunk",
        Severity.MEDIUM,
        "A personal email address, phone number or date of birth is indexed.",
    ),
    Rule(
        "RIA501",
        "Not retrieved in the usage window",
        Severity.LOW,
        "The retrieval log shows no use in the window; it may be dead weight or a gap in coverage.",
    ),
]

RULES: dict[str, Rule] = {r.id: r for r in _RULES}

# Rules whose severity rises to critical when the retrieval log shows the document is still being served.
ESCALATE_WHEN_RETRIEVED = {"RIA101", "RIA102", "RIA103"}
