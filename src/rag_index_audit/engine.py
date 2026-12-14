"""Run every check over an index and score it."""

from __future__ import annotations

import datetime as dt
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from . import meta as m
from .config import Config
from .dupes import check_duplicates
from .freshness import check_freshness, retired_ids
from .loader import UsageLog, load_chunks_jsonl, load_folder, load_retrieval_log
from .model import ESCALATE_WHEN_RETRIEVED, Document, Finding, Severity
from .pii import check_pii


@dataclass
class AuditResult:
    target: str
    as_of: dt.date
    documents: list[Document]
    findings: list[Finding]
    score: int
    clean_chunks: int
    total_chunks: int
    usage: dict = field(default_factory=dict)

    def counts(self) -> Counter:
        return Counter(f.severity for f in self.findings)

    def worst(self) -> Severity | None:
        return max((f.severity for f in self.findings), default=None)


def check_metadata(docs: list[Document], cfg: Config) -> list[Finding]:
    findings: list[Finding] = []
    owners = {o.strip().lower() for o in cfg.owners}
    for doc in docs:
        ids = [c.chunk_id for c in doc.chunks]

        def add(rule: str, message: str, sev: Severity = Severity.MEDIUM, doc: Document = doc, ids=ids) -> None:
            findings.append(Finding(rule, sev, message, doc.doc_id, doc.path, doc.meta_line, ids))

        if "source" in cfg.required_metadata and not m.get(doc.meta, "source"):
            add("RIA301", "No source, source_url or url in the metadata")
        owner = m.get_list(doc.meta, "owner")
        if "owner" in cfg.required_metadata and not owner:
            add("RIA302", "No owner in the metadata")
        elif owners and owner and not any(o.lower() in owners for o in owner):
            add("RIA303", f"Owner '{', '.join(owner)}' is not in the owner list")
        for key in cfg.required_metadata:
            if key not in ("source", "owner") and not m.get(doc.meta, key):
                add("RIA301", f"Required field '{key}' is missing")
        if not any(m.get_date(doc.meta, k) for k in ("updated", "effective", "review_by", "expires", "indexed")):
            add("RIA304", "No updated, effective, review or expiry date", Severity.LOW)
    return findings


def check_usage(docs: list[Document], log: UsageLog, as_of: dt.date, days: int, findings: list[Finding]) -> dict:
    start = as_of - dt.timedelta(days=days)
    counts = log.counts_since(start, as_of)
    for f in findings:
        if f.rule in ESCALATE_WHEN_RETRIEVED and counts.get(f.doc_id):
            n = counts[f.doc_id]
            f.severity = Severity.CRITICAL
            f.message += f"; still retrieved {n} time{'s' if n != 1 else ''} in the last {days} days"
            f.detail["retrievals"] = n
    retired = retired_ids(findings)
    for doc in docs:
        if counts.get(doc.doc_id) or doc.doc_id in retired:
            continue
        since = m.get_date(doc.meta, "indexed") or m.get_date(doc.meta, "effective") or m.get_date(doc.meta, "updated")
        if since and since > start:
            continue  # too new to judge
        findings.append(
            Finding(
                "RIA501",
                Severity.LOW,
                f"Not retrieved once between {start} and {as_of}",
                doc.doc_id,
                doc.path,
                doc.meta_line,
                [c.chunk_id for c in doc.chunks],
            )
        )
    in_window = [r for r in log.retrievals if start < r.when <= as_of]
    return {
        "window_days": days,
        "queries": len(in_window),
        "documents_used": sum(1 for d in docs if counts.get(d.doc_id)),
        "unknown_ids": sum(log.unknown_ids.values()),
    }


def load_index(target: Path, cfg: Config) -> list[Document]:
    if target.is_file() and target.suffix.lower() in (".jsonl", ".ndjson"):
        return load_chunks_jsonl(target)
    if target.is_dir():
        return load_folder(target, cfg.chunk_words, cfg.ignore)
    raise FileNotFoundError(f"{target} is not a folder or a .jsonl chunk export")


def audit(target: Path, cfg: Config, retrieval_log: Path | None = None, as_of: dt.date | None = None) -> AuditResult:
    as_of = as_of or cfg.as_of or dt.date.today()
    docs = load_index(target, cfg)
    chunks = [c for d in docs for c in d.chunks]

    findings = check_freshness(docs, as_of, cfg.max_age_days)
    findings += check_duplicates(chunks, cfg.near_duplicate_threshold, cfg.min_duplicate_words, retired_ids(findings))
    findings += check_metadata(docs, cfg)
    findings += check_pii(chunks, cfg)
    usage: dict = {}
    if retrieval_log is not None:
        usage = check_usage(docs, load_retrieval_log(retrieval_log, docs), as_of, cfg.unused_days, findings)

    findings = [f for f in findings if f.rule not in cfg.disable]
    for f in findings:
        # A configured severity applies, except that being retrieved still raises it to critical.
        if f.rule in cfg.severity and "retrievals" not in f.detail:
            f.severity = cfg.severity[f.rule]
    findings.sort(key=lambda f: (-f.severity, f.rule, f.path, f.line or 0))

    flagged = {cid for f in findings if f.severity >= Severity.MEDIUM for cid in f.chunk_ids}
    total = len(chunks)
    clean = sum(1 for c in chunks if c.chunk_id not in flagged)
    score = round(100 * clean / total) if total else 100
    return AuditResult(str(target), as_of, docs, findings, score, clean, total, usage)
