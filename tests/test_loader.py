import json

import pytest

from rag_index_audit.loader import LoadError, chunk_markdown, load_chunks_jsonl, load_folder, split_front_matter
from rag_index_audit.meta import get_list, parse_date, parse_version
from tests.conftest import write_doc


def test_front_matter_is_split_and_body_line_is_tracked():
    meta, body, first = split_front_matter("---\nowner: A\nversion: 2\n---\n\n# Title\n")
    assert meta == {"owner": "A", "version": 2}
    assert first == 5 and body.strip() == "# Title"
    assert split_front_matter("# No front matter")[0] == {}
    assert split_front_matter("---\n: [bad yaml\n---\nx")[0] == {}


def test_chunks_follow_headings_and_keep_source_lines():
    body = "# Guide\n\nIntro text here.\n\n## Part one\n\nFirst paragraph.\n\nSecond paragraph.\n\n---\n\nFooter text."
    chunks = chunk_markdown("doc", "doc.md", body, 10, 180)
    assert [c.chunk_id for c in chunks] == ["doc#1", "doc#2", "doc#3"]
    assert [c.line for c in chunks] == [10, 14, 22]
    assert chunks[1].section == "Part one" and "Second paragraph." in chunks[1].text
    assert chunks[2].section == "" and chunks[2].text == "Footer text."
    offset = chunks[1].text.index("Second")
    assert chunks[1].line_of(offset) == 18


def test_long_sections_are_packed_by_word_count_without_splitting_paragraphs():
    para = " ".join(["word"] * 40)
    body = "## Long\n\n" + "\n\n".join([para] * 5)
    chunks = chunk_markdown("d", "d.md", body, 1, 100)
    assert len(chunks) == 3
    assert all(len(c.text.split()) <= 100 for c in chunks)


def test_folder_loader_uses_doc_id_and_rejects_clashes(lib):
    write_doc(lib, "a/one.md", {"doc_id": "policy-1"}, "# One\n\nText.")
    write_doc(lib, "b/two.md", None, "# Two\n\nText.")
    (lib / "skip").mkdir()
    write_doc(lib, "skip/three.md", None, "Ignored.")
    docs = load_folder(lib, 180, ["skip/"])
    assert [d.doc_id for d in docs] == ["policy-1", "b/two"]
    write_doc(lib, "c/three.md", {"doc_id": "policy-1"}, "Again.")
    with pytest.raises(LoadError, match="policy-1"):
        load_folder(lib, 180, ["skip/"])


def test_jsonl_export_groups_chunks_into_documents(tmp_path):
    rows = [
        {"id": "c1", "text": "Alpha.", "metadata": {"source": "kb/a.pdf", "owner": "Team"}},
        {"id": "c2", "page_content": "Beta.", "metadata": {"source": "kb/a.pdf"}},
        {"chunk_id": "c3", "content": "Gamma.", "doc_id": "b"},
    ]
    file = tmp_path / "export.jsonl"
    file.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    docs = load_chunks_jsonl(file)
    assert [(d.doc_id, [c.chunk_id for c in d.chunks]) for d in docs] == [("kb/a.pdf", ["c1", "c2"]), ("b", ["c3"])]
    assert docs[0].meta["owner"] == "Team" and docs[0].chunks[1].line == 2
    file.write_text('{"id": "x"}\n')
    with pytest.raises(LoadError, match="no text"):
        load_chunks_jsonl(file)


def test_metadata_helpers():
    assert str(parse_date("2026-03-01T09:00:00Z")) == "2026-03-01"
    assert parse_date("next spring") is None and parse_date("2026-02-30") is None
    assert parse_version("v2.10") == (2, 10) and parse_version(3) == (3,) and parse_version("final") is None
    assert get_list({"owners": "A, B"}, "owner") == ["A", "B"]


def test_config_is_validated(tmp_path):
    from rag_index_audit.config import ConfigError, load_config
    from rag_index_audit.model import Severity

    good = tmp_path / "good.yaml"
    good.write_text("as_of: 2026-12-01\nowners: [A]\nseverity: {RIA501: medium}\ndisable: [RIA106]\n")
    cfg = load_config(good)
    assert str(cfg.as_of) == "2026-12-01" and cfg.severity == {"RIA501": Severity.MEDIUM}
    for text, message in [
        ("colour: blue\n", "unknown setting"),
        ("disable: [RIA999]\n", "RIA999"),
        ("near_duplicate_threshold: 2\n", "between"),
        ("pii_allow: ['(']\n", "bad pii_allow"),
        ("as_of: someday\n", "as_of"),
    ]:
        bad = tmp_path / "bad.yaml"
        bad.write_text(text)
        with pytest.raises(ConfigError, match=message):
            load_config(bad)
