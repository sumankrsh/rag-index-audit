"""Reading document metadata: field aliases, dates and versions."""

from __future__ import annotations

import datetime as dt
import re
from typing import Any

ALIASES: dict[str, tuple[str, ...]] = {
    "owner": ("owner", "owners", "owned_by", "content_owner", "maintainer"),
    "source": ("source", "source_url", "url", "uri", "system_of_record"),
    "expires": ("expires", "expiry", "expiry_date", "expires_on", "valid_until", "valid_to"),
    "review_by": ("review_by", "next_review", "review_date", "review_due"),
    "updated": ("updated", "last_updated", "last_reviewed", "modified", "date"),
    "effective": ("effective", "effective_from", "effective_date", "valid_from"),
    "indexed": ("indexed", "indexed_at", "created", "created_at", "published"),
    "status": ("status", "state", "lifecycle"),
    "supersedes": ("supersedes", "replaces"),
    "superseded_by": ("superseded_by", "replaced_by"),
    "version": ("version", "doc_version"),
    "family": ("policy_id", "document_family", "family", "series"),
    "title": ("title", "name"),
}

INACTIVE_STATUSES = {"superseded", "withdrawn", "archived", "retired", "obsolete", "deprecated", "replaced"}
DRAFT_STATUSES = {"draft", "in_review", "in review", "proposed", "pending"}


def get(meta: dict[str, Any], key: str) -> Any:
    """Return the first non-empty value among the aliases of ``key``."""
    for name in ALIASES.get(key, (key,)):
        value = meta.get(name)
        if value not in (None, "", [], {}):
            return value
    return None


def get_text(meta: dict[str, Any], key: str) -> str:
    value = get(meta, key)
    if value is None:
        return ""
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    return str(value).strip()


def get_list(meta: dict[str, Any], key: str) -> list[str]:
    value = get(meta, key)
    if value is None:
        return []
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    return [p.strip() for p in str(value).split(",") if p.strip()]


def parse_date(value: Any) -> dt.date | None:
    """Accept YAML dates, datetimes and ISO strings (``2026-03-01``, ``2026-03-01T09:00:00Z``)."""
    if value is None or value == "":
        return None
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    text = str(value).strip()
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", text)
    if not match:
        return None
    try:
        return dt.date(int(match[1]), int(match[2]), int(match[3]))
    except ValueError:
        return None


def get_date(meta: dict[str, Any], key: str) -> dt.date | None:
    return parse_date(get(meta, key))


def parse_version(value: Any) -> tuple[int, ...] | None:
    """``3``, ``"v2.1"``, ``"2026.1"`` -> comparable tuples. Returns None when there are no digits."""
    if value is None:
        return None
    parts = re.findall(r"\d+", str(value))
    return tuple(int(p) for p in parts) if parts else None


def status(meta: dict[str, Any]) -> str:
    return get_text(meta, "status").lower().replace("-", "_")
