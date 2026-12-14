"""Record real CLI output into docs/demo.svg.

Run from the project root:  python scripts/make_demo.py
"""

from __future__ import annotations

import io
import os
import shlex
from pathlib import Path

from rich.console import Console
from typer.testing import CliRunner

from rag_index_audit import cli

ROOT = Path(__file__).resolve().parents[1]
COMMANDS = ["rag-index-audit audit examples/corvane/library --retrieval-log examples/corvane/retrievals.jsonl --brief"]


def main() -> None:
    console = Console(record=True, width=100, file=io.StringIO(), force_terminal=True, highlight=False)
    cli.console = console
    cli.err = console
    os.chdir(ROOT)
    for command in COMMANDS:
        console.print(f"[bold green]$[/bold green] [bold]{command}[/bold]")
        result = CliRunner().invoke(cli.app, shlex.split(command)[1:])
        if result.exception and not isinstance(result.exception, SystemExit):
            raise result.exception
        console.print()
    (ROOT / "docs").mkdir(exist_ok=True)
    console.save_svg(str(ROOT / "docs" / "demo.svg"), title="rag-index-audit")
    print("wrote docs/demo.svg")


if __name__ == "__main__":
    main()
