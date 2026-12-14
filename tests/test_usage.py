import datetime as dt
import json

import pytest

from rag_index_audit.config import Config
from rag_index_audit.engine import audit
from rag_index_audit.loader import LoadError, load_folder, load_retrieval_log
from rag_index_audit.model import Severity
from tests.conftest import write_doc

AS_OF = dt.date(2026, 12, 1)
META = {"owner": "T", "source": "s", "effective": "2025-01-01", "review_by": "2027-01-01"}


def log(tmp_path, rows):
    file = tmp_path / "log.jsonl"
    file.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return file


def test_log_accepts_doc_ids_chunk_ids_paths_and_objects(lib, tmp_path):
    write_doc(lib, "docs/a.md", META, "## One\n\nText.\n\n## Two\n\nMore.")
    write_doc(lib, "docs/b.md", META, "Text.")
    docs = load_folder(lib, 180, [])
    file = log(
        tmp_path,
        [
            {"ts": "2026-11-01T10:00:00Z", "results": ["docs/a", "docs/a#2"]},
            {"timestamp": "2026-11-02", "retrieved": [{"chunk_id": "docs/b#1"}, {"source": "docs/b.md"}, "gone#4"]},
        ],
    )
    usage = load_retrieval_log(file, docs)
    assert usage.counts_since(dt.date(2026, 10, 1), AS_OF) == {"docs/a": 1, "docs/b": 1}
    assert dict(usage.unknown_ids) == {"gone#4": 1}
    with pytest.raises(LoadError, match="no ts"):
        load_retrieval_log(log(tmp_path, [{"results": ["docs/a"]}]), docs)


def test_retrieved_stale_documents_become_critical_and_unused_ones_are_listed(lib, tmp_path):
    write_doc(lib, "expired.md", {**META, "expires": "2026-06-30"}, "Old.")
    write_doc(lib, "used.md", META, "Used.")
    write_doc(lib, "unused.md", META, "Never asked about.")
    write_doc(lib, "new.md", {**META, "effective": "2026-11-20"}, "Too new to judge.")
    file = log(
        tmp_path,
        [
            {"ts": "2026-10-01", "results": ["expired", "used"]},
            {"ts": "2026-10-05", "results": ["expired"]},
            {"ts": "2026-05-01", "results": ["unused"]},  # before the 90-day window
        ],
    )
    result = audit(lib, Config(as_of=AS_OF), retrieval_log=file)
    expired = next(f for f in result.findings if f.rule == "RIA101")
    assert expired.severity == Severity.CRITICAL and "retrieved 2 times" in expired.message
    assert [f.doc_id for f in result.findings if f.rule == "RIA501"] == ["unused"]
    assert result.usage == {"window_days": 90, "queries": 2, "documents_used": 2, "unknown_ids": 0}


def test_without_a_log_nothing_is_escalated(lib):
    write_doc(lib, "expired.md", {**META, "expires": "2026-06-30"}, "Old.")
    result = audit(lib, Config(as_of=AS_OF))
    assert [(f.rule, f.severity) for f in result.findings] == [("RIA101", Severity.HIGH)]
    assert result.usage == {}
