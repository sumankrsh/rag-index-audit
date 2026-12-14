"""Document lifecycle checks: expired, superseded, older versions, drafts, overdue reviews, stale."""

from __future__ import annotations

import datetime as dt
from collections import defaultdict

from . import meta as m
from .model import Document, Finding, Severity


def _finding(rule: str, sev: Severity, doc: Document, message: str, **extra) -> Finding:
    return Finding(rule, sev, message, doc.doc_id, doc.path, doc.meta_line, [c.chunk_id for c in doc.chunks], **extra)


def check_freshness(docs: list[Document], as_of: dt.date, max_age_days: int) -> list[Finding]:
    findings: list[Finding] = []
    by_id = {d.doc_id: d for d in docs}
    retired: set[str] = set()

    # Superseded: by status, by a superseded_by pointer, or named in another document's supersedes list.
    replaced_by: dict[str, list[str]] = defaultdict(list)
    for doc in docs:
        for target in m.get_list(doc.meta, "supersedes"):
            if target in by_id and target != doc.doc_id:
                replaced_by[target].append(doc.doc_id)
    for doc in docs:
        state = m.status(doc.meta)
        newer = sorted(set(replaced_by.get(doc.doc_id, [])))
        pointer = m.get_text(doc.meta, "superseded_by")
        if newer:
            message = f"Superseded by {', '.join(newer)}, which is also indexed"
        elif pointer:
            message = f"Marked as superseded by {pointer}"
        elif state in m.INACTIVE_STATUSES:
            message = f"Status is '{state}'"
        else:
            continue
        retired.add(doc.doc_id)
        findings.append(
            _finding("RIA102", Severity.HIGH, doc, message, related=newer or ([pointer] if pointer else []))
        )

    # Expired.
    for doc in docs:
        expires = m.get_date(doc.meta, "expires")
        if expires and expires < as_of and doc.doc_id not in retired:
            retired.add(doc.doc_id)
            days = (as_of - expires).days
            findings.append(
                _finding("RIA101", Severity.HIGH, doc, f"Expired on {expires} ({days} days before {as_of})")
            )

    # Older versions of the same family, where nothing marks them as replaced.
    families: dict[str, list[Document]] = defaultdict(list)
    for doc in docs:
        family = m.get_text(doc.meta, "family")
        if family:
            families[family].append(doc)
    for family, members in families.items():
        live = [d for d in members if d.doc_id not in retired]
        if len(live) < 2:
            continue
        ranked = sorted(live, key=lambda d: _version_key(d), reverse=True)
        newest = ranked[0]
        if _version_key(newest) == _version_key(ranked[1]):
            continue  # can't tell which is newer; leave it to a person
        for doc in ranked[1:]:
            retired.add(doc.doc_id)
            findings.append(
                _finding(
                    "RIA103",
                    Severity.HIGH,
                    doc,
                    f"Version {_version_label(doc)} of {family} is indexed next to version "
                    f"{_version_label(newest)} ({newest.doc_id})",
                    related=[newest.doc_id],
                )
            )

    # Drafts, not yet in force, overdue reviews, long-untouched documents.
    for doc in docs:
        if doc.doc_id in retired:
            continue
        state = m.status(doc.meta)
        effective = m.get_date(doc.meta, "effective")
        if state in m.DRAFT_STATUSES:
            findings.append(_finding("RIA104", Severity.MEDIUM, doc, f"Status is '{state}'"))
        elif effective and effective > as_of:
            findings.append(_finding("RIA104", Severity.MEDIUM, doc, f"Not in force until {effective}"))
        review = m.get_date(doc.meta, "review_by")
        if review and review < as_of:
            findings.append(
                _finding(
                    "RIA105", Severity.MEDIUM, doc, f"Review was due on {review} ({(as_of - review).days} days ago)"
                )
            )
            continue
        updated = m.get_date(doc.meta, "updated")
        if updated and not review and (as_of - updated).days > max_age_days:
            years = (as_of - updated).days / 365.25
            findings.append(
                _finding(
                    "RIA106", Severity.LOW, doc, f"Last updated {updated} ({years:.1f} years ago) and no review date"
                )
            )
    return findings


def _version_key(doc: Document) -> tuple:
    version = m.parse_version(m.get(doc.meta, "version")) or ()
    effective = m.get_date(doc.meta, "effective") or m.get_date(doc.meta, "updated") or dt.date.min
    return (version, effective)


def _version_label(doc: Document) -> str:
    return m.get_text(doc.meta, "version") or str(m.get_date(doc.meta, "effective") or "?")


def retired_ids(findings: list[Finding]) -> set[str]:
    return {f.doc_id for f in findings if f.rule in {"RIA101", "RIA102", "RIA103"}}
