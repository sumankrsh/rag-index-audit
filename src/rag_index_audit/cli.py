"""Command line: rag-index-audit audit | chunks | rules."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from . import __version__, report
from .config import ConfigError, find_config, load_config
from .engine import audit as run_audit
from .engine import load_index
from .loader import LoadError
from .meta import parse_date
from .model import ESCALATE_WHEN_RETRIEVED, RULES, Severity

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="A quality gate for the documents behind a RAG system. Run it before you re-index.",
)
console = Console()
err = Console(stderr=True)


def _fail(message: str) -> None:
    err.print(f"[red]error:[/red] {message}")
    raise typer.Exit(2)


def _config(target: Path, config: Path | None):
    path = config or find_config(target)
    if config is not None and not config.is_file():
        _fail(f"config file {config} not found")
    try:
        return load_config(path)
    except ConfigError as exc:
        _fail(str(exc))


@app.command()
def audit(
    target: Path = typer.Argument(..., help="A folder of .md/.txt documents, or a .jsonl export of chunks."),
    config: Path | None = typer.Option(
        None, "--config", "-c", help="Settings file. Default: rag-audit.yaml in TARGET."
    ),
    retrieval_log: Path | None = typer.Option(None, "--retrieval-log", "-r", help="JSONL log of what was retrieved."),
    as_of: str | None = typer.Option(None, "--as-of", help="Audit date (YYYY-MM-DD). Default: config, else today."),
    fail_on: str = typer.Option("critical", "--fail-on", help="critical, high, medium, low or never."),
    min_score: int = typer.Option(0, "--min-score", help="Also fail when the index score is below this."),
    html: Path | None = typer.Option(None, "--html", help="Write a single-file HTML report."),
    md: Path | None = typer.Option(None, "--md", help="Write a Markdown report."),
    json_out: Path | None = typer.Option(None, "--json", help="Write a JSON report."),
    sarif: Path | None = typer.Option(None, "--sarif", help="Write SARIF 2.1.0 for code scanning."),
    brief: bool = typer.Option(False, "--brief", help="List only high and critical findings."),
) -> None:
    """Audit documents or chunks before they are indexed. Exits 1 when the gate fails."""
    if not target.exists():
        _fail(f"{target} does not exist")
    gate = None
    if fail_on.lower() != "never":
        try:
            gate = Severity.parse(fail_on)
        except ValueError:
            _fail(f"--fail-on must be critical, high, medium, low or never, not {fail_on!r}")
    day = None
    if as_of:
        day = parse_date(as_of)
        if day is None:
            _fail(f"--as-of must be a date like 2026-12-01, not {as_of!r}")
    if retrieval_log is not None and not retrieval_log.is_file():
        _fail(f"retrieval log {retrieval_log} not found")
    cfg = _config(target, config)
    try:
        result = run_audit(target, cfg, retrieval_log, day)
    except (LoadError, FileNotFoundError) as exc:
        _fail(str(exc))

    report.print_terminal(result, console, brief=brief)
    base = str(target) if target.is_dir() else str(target.parent)
    writers = [
        (html, lambda: report.to_html(result)),
        (md, lambda: report.to_markdown(result)),
        (json_out, lambda: report.to_json(result)),
        (sarif, lambda: report.to_sarif(result, "" if base == "." else base)),
    ]
    for path, render in writers:
        if path is not None:
            path.write_text(render(), encoding="utf-8")
            console.print(f"Wrote {path}")

    reasons = []
    worst = result.worst()
    if gate is not None and worst is not None and worst >= gate:
        n = sum(1 for f in result.findings if f.severity >= gate)
        reasons.append(f"{n} finding{'s' if n != 1 else ''} at {gate.label} or above")
    if result.score < min_score:
        reasons.append(f"score {result.score} is below {min_score}")
    if reasons:
        console.print(f"[bold red]Gate failed:[/bold red] {'; '.join(reasons)}.")
        raise typer.Exit(1)
    console.print("[green]Gate passed.[/green]")


@app.command()
def chunks(
    target: Path = typer.Argument(..., help="A folder of documents or a .jsonl chunk export."),
    config: Path | None = typer.Option(
        None, "--config", "-c", help="Settings file. Default: rag-audit.yaml in TARGET."
    ),
    doc: str | None = typer.Option(None, "--doc", help="Show only this document id."),
) -> None:
    """Show how documents are split into chunks, with ids and line numbers."""
    if not target.exists():
        _fail(f"{target} does not exist")
    cfg = _config(target, config)
    try:
        docs = load_index(target, cfg)
    except (LoadError, FileNotFoundError) as exc:
        _fail(str(exc))
    if doc:
        docs = [d for d in docs if d.doc_id == doc]
        if not docs:
            _fail(f"no document with id {doc!r}")
    table = Table(box=None, header_style="bold", pad_edge=False)
    for name in ("Chunk", "Line", "Words", "Section"):
        table.add_column(name, overflow="fold")
    total = 0
    for d in docs:
        for c in d.chunks:
            table.add_row(c.chunk_id, str(c.line), str(len(c.text.split())), c.section)
            total += 1
    console.print(table)
    console.print(f"{len(docs)} documents, {total} chunks (up to {cfg.chunk_words} words each)")


@app.command()
def rules() -> None:
    """List the rules and their default severities."""
    table = Table(box=None, header_style="bold", pad_edge=False)
    for name in ("Rule", "Severity", "Title", "Why it matters"):
        table.add_column(name, overflow="fold")
    for r in RULES.values():
        sev = r.severity.label + (" (critical if retrieved)" if r.id in ESCALATE_WHEN_RETRIEVED else "")
        table.add_row(r.id, sev, r.title, r.why)
    console.print(table)


@app.callback(invoke_without_command=True)
def _main(version: bool = typer.Option(False, "--version", help="Show the version and exit.")) -> None:
    if version:
        console.print(f"rag-index-audit {__version__}")
        raise typer.Exit()


def main() -> None:
    app()
