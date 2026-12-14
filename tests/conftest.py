from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "corvane"
LIBRARY = EXAMPLE / "library"
LOG = EXAMPLE / "retrievals.jsonl"
EXPORT = EXAMPLE / "index-export.jsonl"


def write_doc(folder: Path, rel: str, meta: dict | None = None, body: str = "") -> Path:
    """Write a Markdown document with YAML front matter."""
    path = folder / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    if meta is not None:
        lines.append("---")
        lines += [f"{k}: {v}" for k, v in meta.items()]
        lines.append("---")
    lines.append(textwrap.dedent(body).strip())
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


@pytest.fixture
def lib(tmp_path: Path) -> Path:
    return tmp_path
