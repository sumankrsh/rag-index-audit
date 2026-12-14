"""Terminal, Markdown, single-file HTML, JSON and SARIF output."""

from __future__ import annotations

import html
import json
from collections import Counter

from rich.console import Console
from rich.padding import Padding

from . import __version__
from .engine import AuditResult
from .model import RULES, Severity

STYLE = {Severity.CRITICAL: "bold red", Severity.HIGH: "red", Severity.MEDIUM: "yellow", Severity.LOW: "cyan"}
ORDER = [Severity.CRITICAL, Severity.HIGH, Severity.MEDIUM, Severity.LOW]


def summary_line(result: AuditResult) -> str:
    counts = result.counts()
    parts = ", ".join(f"{counts[s]} {s.label}" for s in ORDER if counts[s])
    total = len(result.findings)
    return (
        f"{len(result.documents)} documents, {result.total_chunks} chunks; "
        f"{total} finding{'s' if total != 1 else ''}" + (f" ({parts})" if parts else "")
    )


def score_line(result: AuditResult) -> str:
    return (
        f"Index score {result.score}/100: {result.clean_chunks} of {result.total_chunks} chunks "
        "have no medium, high or critical finding"
    )


def usage_line(result: AuditResult) -> str:
    u = result.usage
    if not u:
        return ""
    line = (
        f"Retrieval log: {u['queries']} queries in the last {u['window_days']} days used "
        f"{u['documents_used']} of {len(result.documents)} documents"
    )
    if u["unknown_ids"]:
        line += f" ({u['unknown_ids']} results named ids not in the index)"
    return line


def print_terminal(result: AuditResult, console: Console, brief: bool = False) -> None:
    console.print(f"[bold]rag-index-audit[/bold] {result.target}  (as of {result.as_of})")
    if not result.findings:
        console.print("[green]No findings.[/green]")
    shown = [f for f in result.findings if not brief or f.severity >= Severity.HIGH]
    for f in shown:
        console.print(f"[{STYLE[f.severity]}]{f.severity.label.upper():<8}[/] [bold]{f.rule}[/bold] {f.location}")
        console.print(Padding(f.message, (0, 0, 0, 2), expand=False))
    if brief:
        rest = Counter(f.rule for f in result.findings if f.severity < Severity.HIGH)
        if rest:
            listed = ", ".join(f"{n} {rule}" for rule, n in sorted(rest.items()))
            console.print(f"Plus medium and low: {listed}. Run without --brief to see them.")
    console.print()
    if result.usage:
        console.print(usage_line(result))
    console.print(f"[bold]{score_line(result)}[/bold]")
    console.print(summary_line(result))


def to_json(result: AuditResult) -> str:
    counts = result.counts()
    data = {
        "tool": "rag-index-audit",
        "version": __version__,
        "target": result.target,
        "as_of": str(result.as_of),
        "score": result.score,
        "chunks": {"total": result.total_chunks, "clean": result.clean_chunks},
        "documents": len(result.documents),
        "summary": {s.label: counts[s] for s in ORDER},
        "usage": result.usage,
        "findings": [f.to_dict() for f in result.findings],
    }
    return json.dumps(data, indent=2) + "\n"


def to_markdown(result: AuditResult) -> str:
    lines = [
        "# RAG index audit",
        "",
        f"Target: `{result.target}`, as of {result.as_of}.",
        "",
        f"**{score_line(result)}.** {summary_line(result)}.",
        "",
    ]
    if result.usage:
        lines += [usage_line(result) + ".", ""]
    lines += ["| Severity | Rule | Where | Finding |", "|---|---|---|---|"]
    for f in result.findings:
        message = f.message.replace("|", "\\|")
        lines.append(f"| {f.severity.label} | {f.rule} | `{f.location}` | {message} |")
    if not result.findings:
        lines.append("| - | - | - | No findings |")
    lines += ["", "## Documents", "", "| Document | Path | Chunks | Findings |", "|---|---|---|---|"]
    per_doc = Counter(f.doc_id for f in result.findings)
    for doc in result.documents:
        lines.append(f"| {doc.doc_id} | `{doc.path}` | {len(doc.chunks)} | {per_doc[doc.doc_id]} |")
    lines += ["", "## Rules", ""]
    used = sorted({f.rule for f in result.findings})
    for rule_id in used:
        rule = RULES[rule_id]
        lines.append(f"- **{rule.id} {rule.title}.** {rule.why}")
    lines += ["", f"Written by rag-index-audit {__version__}."]
    return "\n".join(lines) + "\n"


_CSS = """
:root{--bg:#faf8f4;--fg:#222;--muted:#666;--line:#ddd6ca;--card:#fff;--crit:#9b1c1c;--high:#c2410c;--med:#a16207;--low:#1d6f8a}
@media (prefers-color-scheme:dark){:root{--bg:#1b1a18;--fg:#eee;--muted:#aaa;--line:#3a3732;--card:#24221f;--crit:#f87171;--high:#fb923c;--med:#facc15;--low:#67c6e3}}
body{background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;margin:0;padding:24px 16px}
main{max-width:1080px;margin:0 auto}h1{font-size:26px;margin:0 0 4px}h2{font-size:19px;margin:32px 0 8px}
.muted{color:var(--muted)}.cards{display:flex;flex-wrap:wrap;gap:12px;margin:20px 0}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 16px;min-width:120px}
.card b{display:block;font-size:26px}.wrap{overflow-x:auto}
table{border-collapse:collapse;width:100%;background:var(--card)}th,td{border-bottom:1px solid var(--line);padding:8px;text-align:left;vertical-align:top}
th{font-size:13px;color:var(--muted)}code{font-size:13px;word-break:break-all}
.sev{font-weight:600;text-transform:uppercase;font-size:12px}.critical{color:var(--crit)}.high{color:var(--high)}.medium{color:var(--med)}.low{color:var(--low)}
"""


def to_html(result: AuditResult) -> str:
    e = html.escape
    counts = result.counts()
    cards = [
        ("Index score", f"{result.score}/100"),
        ("Documents", str(len(result.documents))),
        ("Chunks", str(result.total_chunks)),
    ]
    cards += [(s.label.capitalize(), str(counts[s])) for s in ORDER]
    card_html = "".join(f'<div class="card"><b>{e(v)}</b><span class="muted">{e(k)}</span></div>' for k, v in cards)
    rows = (
        "".join(
            f'<tr><td class="sev {f.severity.label}">{f.severity.label}</td><td>{f.rule}<br>'
            f'<span class="muted">{e(RULES[f.rule].title)}</span></td><td><code>{e(f.location)}</code></td>'
            f"<td>{e(f.message)}</td></tr>"
            for f in result.findings
        )
        or '<tr><td colspan="4">No findings.</td></tr>'
    )
    per_doc = Counter(f.doc_id for f in result.findings)
    worst: dict[str, Severity] = {}
    for f in result.findings:
        worst[f.doc_id] = max(worst.get(f.doc_id, f.severity), f.severity)
    doc_rows = "".join(
        f"<tr><td>{e(d.doc_id)}</td><td><code>{e(d.path)}</code></td><td>{len(d.chunks)}</td>"
        f"<td>{per_doc[d.doc_id]}</td>"
        f'<td class="sev {worst[d.doc_id].label if d.doc_id in worst else ""}">'
        f"{worst[d.doc_id].label if d.doc_id in worst else 'clean'}</td></tr>"
        for d in result.documents
    )
    rules = "".join(
        f"<li><b>{r} {e(RULES[r].title)}.</b> {e(RULES[r].why)}</li>" for r in sorted({f.rule for f in result.findings})
    )
    usage = f"<p>{e(usage_line(result))}.</p>" if result.usage else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>RAG index audit</title><style>{_CSS}</style></head>
<body><main>
<h1>RAG index audit</h1>
<p class="muted"><code>{e(result.target)}</code>, as of {result.as_of}. Written by rag-index-audit {__version__}.</p>
<div class="cards">{card_html}</div>
<p><b>{e(score_line(result))}.</b> {e(summary_line(result))}.</p>{usage}
<h2>Findings</h2>
<div class="wrap"><table><thead><tr><th>Severity</th><th>Rule</th><th>Where</th><th>Finding</th></tr></thead>
<tbody>{rows}</tbody></table></div>
<h2>Documents</h2>
<div class="wrap"><table><thead><tr><th>Document</th><th>Path</th><th>Chunks</th><th>Findings</th><th>Worst</th></tr></thead>
<tbody>{doc_rows}</tbody></table></div>
<h2>Rules in this report</h2><ul>{rules}</ul>
</main></body></html>
"""


_SARIF_LEVEL = {Severity.CRITICAL: "error", Severity.HIGH: "error", Severity.MEDIUM: "warning", Severity.LOW: "note"}


def to_sarif(result: AuditResult, base: str = "") -> str:
    prefix = base.rstrip("/") + "/" if base else ""
    results = []
    for f in result.findings:
        location = {"physicalLocation": {"artifactLocation": {"uri": prefix + f.path}}}
        if f.line:
            location["physicalLocation"]["region"] = {"startLine": f.line}
        results.append(
            {
                "ruleId": f.rule,
                "level": _SARIF_LEVEL[f.severity],
                "message": {"text": f.message},
                "locations": [location],
                "properties": {"severity": f.severity.label, "docId": f.doc_id},
            }
        )
    rules = [
        {
            "id": r.id,
            "name": r.title,
            "shortDescription": {"text": r.title},
            "fullDescription": {"text": r.why},
            "defaultConfiguration": {"level": _SARIF_LEVEL[r.severity]},
        }
        for r in RULES.values()
    ]
    doc = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {"driver": {"name": "rag-index-audit", "version": __version__, "rules": rules}},
                "results": results,
            }
        ],
    }
    return json.dumps(doc, indent=2) + "\n"
