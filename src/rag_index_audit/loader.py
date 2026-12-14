"""Loading what would be indexed: a folder of documents, or a JSONL export of chunks."""

from __future__ import annotations

import fnmatch
import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .config import CONFIG_NAME
from .meta import parse_date
from .model import Chunk, Document

DOC_SUFFIXES = {".md", ".markdown", ".txt"}
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
RULE_LINE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")


class LoadError(ValueError):
    pass


def split_front_matter(text: str) -> tuple[dict[str, Any], str, int]:
    """Return (metadata, body, line number where the body starts)."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text, 1
    for end in range(1, len(lines)):
        if lines[end].strip() in ("---", "..."):
            try:
                meta = yaml.safe_load("\n".join(lines[1:end])) or {}
            except yaml.YAMLError:
                return {}, text, 1
            if not isinstance(meta, dict):
                return {}, text, 1
            return meta, "\n".join(lines[end + 1 :]), end + 2
    return {}, text, 1


def chunk_markdown(doc_id: str, path: str, body: str, first_line: int, max_words: int) -> list[Chunk]:
    """Split on headings and horizontal rules, then pack paragraphs into chunks of up to ``max_words``.

    A heading always starts a new chunk and is kept with the text under it. A paragraph longer
    than ``max_words`` becomes a chunk on its own rather than being cut mid-sentence.
    """
    sections: list[tuple[str, list[tuple[int, str]]]] = []
    heading = ""
    paragraph: list[str] = []
    para_line = 0
    current: list[tuple[int, str]] = []

    def end_paragraph() -> None:
        nonlocal paragraph
        if paragraph:
            current.append((para_line, "\n".join(paragraph)))
            paragraph = []

    def end_section(new_heading: str) -> None:
        nonlocal current, heading
        end_paragraph()
        if current:
            sections.append((heading, current))
        current = []
        heading = new_heading

    for offset, line in enumerate(body.splitlines()):
        number = first_line + offset
        match = HEADING.match(line)
        if match:
            end_section(match[2])
            current.append((number, line.strip()))
            continue
        if RULE_LINE.match(line):
            end_section("")
            continue
        if not line.strip():
            end_paragraph()
            continue
        if not paragraph:
            para_line = number
        paragraph.append(line.rstrip())
    end_section("")

    chunks: list[Chunk] = []
    for section, parts in sections:
        buffer: list[tuple[int, str]] = []
        words = 0
        for line, text in parts:
            n = len(text.split())
            if buffer and words + n > max_words and not _only_heading(buffer):
                chunks.append(_make(doc_id, path, section, buffer, len(chunks) + 1))
                buffer, words = [], 0
            buffer.append((line, text))
            words += n
        if buffer and not _only_heading(buffer):
            chunks.append(_make(doc_id, path, section, buffer, len(chunks) + 1))
    return chunks


def _only_heading(buffer: list[tuple[int, str]]) -> bool:
    return len(buffer) == 1 and bool(HEADING.match(buffer[0][1]))


def _make(doc_id: str, path: str, section: str, parts: list[tuple[int, str]], n: int) -> Chunk:
    text = "\n\n".join(t for _, t in parts)
    return Chunk(f"{doc_id}#{n}", doc_id, text, path, parts[0][0], section, [line for line, _ in parts])


def _ignored(rel: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatch(rel, p) or fnmatch.fnmatch(rel, p.rstrip("/") + "/*") for p in patterns)


def load_folder(root: Path, max_words: int, ignore: list[str]) -> list[Document]:
    docs: list[Document] = []
    seen: dict[str, str] = {}
    for file in sorted(root.rglob("*")):
        if not file.is_file() or file.suffix.lower() not in DOC_SUFFIXES or file.name == CONFIG_NAME:
            continue
        rel = file.relative_to(root).as_posix()
        if any(part.startswith(".") for part in Path(rel).parts) or _ignored(rel, ignore):
            continue
        text = file.read_text(encoding="utf-8", errors="replace")
        meta, body, first = split_front_matter(text) if file.suffix.lower() != ".txt" else ({}, text, 1)
        doc_id = str(meta.get("doc_id") or meta.get("id") or rel.rsplit(".", 1)[0])
        if doc_id in seen:
            raise LoadError(f"doc_id {doc_id!r} is used by both {seen[doc_id]} and {rel}")
        seen[doc_id] = rel
        doc = Document(doc_id, rel, meta, meta_line=1)
        doc.chunks = chunk_markdown(doc_id, rel, body, first, max_words)
        docs.append(doc)
    return docs


def load_chunks_jsonl(file: Path) -> list[Document]:
    """Read an index export: one JSON object per line with the chunk text and its metadata.

    Accepted keys: ``id`` or ``chunk_id``; ``text``, ``content`` or ``page_content``; ``metadata``
    (an object). The document id comes from ``doc_id`` at the top level or in metadata, else from
    the metadata ``source``. Document metadata is taken from its first chunk.
    """
    docs: dict[str, Document] = {}
    for number, raw in enumerate(file.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            row = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise LoadError(f"{file.name}:{number}: not valid JSON ({exc.msg})") from exc
        if not isinstance(row, dict):
            raise LoadError(f"{file.name}:{number}: expected a JSON object")
        meta = row.get("metadata") or {}
        if not isinstance(meta, dict):
            raise LoadError(f"{file.name}:{number}: metadata must be an object")
        text = row.get("text") or row.get("content") or row.get("page_content")
        if not isinstance(text, str):
            raise LoadError(f"{file.name}:{number}: no text, content or page_content")
        doc_id = str(row.get("doc_id") or meta.get("doc_id") or meta.get("source") or f"line-{number}")
        doc = docs.get(doc_id)
        if doc is None:
            doc = docs[doc_id] = Document(doc_id, file.name, dict(meta), meta_line=number)
        chunk_id = str(row.get("id") or row.get("chunk_id") or f"{doc_id}#{len(doc.chunks) + 1}")
        section = str(meta.get("section") or meta.get("heading") or "")
        doc.chunks.append(Chunk(chunk_id, doc_id, text, file.name, number, section))
    return list(docs.values())


@dataclass
class Retrieval:
    when: Any
    doc_ids: list[str]


@dataclass
class UsageLog:
    retrievals: list[Retrieval]
    unknown_ids: Counter

    def counts_since(self, start: Any, end: Any) -> Counter:
        counts: Counter = Counter()
        for r in self.retrievals:
            if start < r.when <= end:
                counts.update(set(r.doc_ids))
        return counts


def load_retrieval_log(file: Path, docs: list[Document]) -> UsageLog:
    """Read a JSONL retrieval log.

    Each line needs a timestamp (``ts``, ``timestamp`` or ``time``) and the results, as a list under
    ``results``, ``retrieved``, ``doc_ids`` or ``chunk_ids``. Each result is a document id, a chunk id,
    or an object with ``doc_id``, ``chunk_id``, ``id`` or ``source``.
    """
    by_chunk = {c.chunk_id: d.doc_id for d in docs for c in d.chunks}
    by_path = {d.path: d.doc_id for d in docs}
    doc_ids = {d.doc_id for d in docs}
    retrievals: list[Retrieval] = []
    unknown: Counter = Counter()

    def resolve(ref: Any) -> str | None:
        if isinstance(ref, dict):
            for key in ("doc_id", "chunk_id", "id", "source"):
                if ref.get(key):
                    return resolve(str(ref[key]))
            return None
        ref = str(ref)
        if ref in doc_ids:
            return ref
        if ref in by_chunk:
            return by_chunk[ref]
        if ref in by_path:
            return by_path[ref]
        if "#" in ref and ref.split("#", 1)[0] in doc_ids:
            return ref.split("#", 1)[0]
        unknown[ref] += 1
        return None

    for number, raw in enumerate(file.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            row = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise LoadError(f"{file.name}:{number}: not valid JSON ({exc.msg})") from exc
        when = parse_date(row.get("ts") or row.get("timestamp") or row.get("time"))
        if when is None:
            raise LoadError(f"{file.name}:{number}: no ts, timestamp or time")
        refs = row.get("results") or row.get("retrieved") or row.get("doc_ids") or row.get("chunk_ids") or []
        if not isinstance(refs, list):
            raise LoadError(f"{file.name}:{number}: results must be a list")
        resolved = [d for d in (resolve(r) for r in refs) if d]
        retrievals.append(Retrieval(when, resolved))
    return UsageLog(retrievals, unknown)
