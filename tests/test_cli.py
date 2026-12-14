"""The command line, run on the bundled example."""

import json

from typer.testing import CliRunner

from rag_index_audit.cli import app
from tests.conftest import EXPORT, LIBRARY, LOG, write_doc

runner = CliRunner()


def run(*args):
    return runner.invoke(app, [str(a) for a in args], env={"COLUMNS": "120"})


def test_example_fails_the_gate_and_reports_the_planted_problems(tmp_path):
    result = run("audit", LIBRARY, "--retrieval-log", LOG, "--json", tmp_path / "r.json")
    assert result.exit_code == 1, result.output
    assert "17 documents, 58 chunks; 20 findings (3 critical, 2 high, 10 medium, 5 low)" in result.output
    assert "Index score 47/100: 27 of 58 chunks" in result.output
    assert "178 queries in the last 90 days used 14 of 17 documents" in result.output
    data = json.loads((tmp_path / "r.json").read_text())
    found = {(f["rule"], f["doc_id"]) for f in data["findings"] if f["severity"] in ("critical", "high")}
    assert found == {
        ("RIA101", "products/critical-illness-cover-summary"),
        ("RIA103", "underwriting/medical-underwriting-guidelines-v2"),
        ("RIA401", "claims/bereavement-claims-guide"),
        ("RIA102", "underwriting/non-medical-limits-2025"),
        ("RIA203", "claims/claims-faq"),
    }
    pii = next(f for f in data["findings"] if f["rule"] == "RIA401")
    assert pii["line"] == 24 and "4539" not in json.dumps(pii)


def test_index_export_gives_the_same_findings_as_the_folder():
    folder = run("audit", LIBRARY, "--fail-on", "never")
    export = run("audit", EXPORT, "--config", LIBRARY / "rag-audit.yaml", "--fail-on", "never")
    assert folder.exit_code == export.exit_code == 0
    line = "17 documents, 58 chunks; 18 findings (1 critical, 4 high, 10 medium, 3 low)"
    assert line in folder.output and line in export.output


def test_gate_options_and_exit_codes(lib):
    write_doc(lib, "a.md", {"owner": "T", "source": "s", "updated": "2026-11-01"}, "Fine.")
    write_doc(lib, "b.md", {"source": "s", "updated": "2026-11-01"}, "No owner.")
    assert run("audit", lib, "--as-of", "2026-12-01").exit_code == 0
    assert run("audit", lib, "--as-of", "2026-12-01", "--fail-on", "medium").exit_code == 1
    low_score = run("audit", lib, "--as-of", "2026-12-01", "--min-score", "80")
    assert low_score.exit_code == 1 and "score 50 is below 80" in low_score.output
    assert run("audit", lib, "--fail-on", "sometimes").exit_code == 2
    assert run("audit", lib, "--as-of", "soon").exit_code == 2
    assert run("audit", lib / "missing").exit_code == 2
    (lib / "rag-audit.yaml").write_text("max_age_days: -3\n")
    bad = run("audit", lib)
    assert bad.exit_code == 2 and "max_age_days" in bad.output


def test_reports_are_written(tmp_path):
    out = {k: tmp_path / f"r.{k}" for k in ("md", "html", "sarif")}
    result = run(
        "audit", LIBRARY, "--fail-on", "never", "--md", out["md"], "--html", out["html"], "--sarif", out["sarif"]
    )
    assert result.exit_code == 0
    html = out["html"].read_text()
    assert html.startswith("<!doctype html>") and "<script" not in html and "RIA203" in html
    assert "| critical | RIA401 | `claims/bereavement-claims-guide.md:24` |" in out["md"].read_text()
    sarif = json.loads(out["sarif"].read_text())
    results = sarif["runs"][0]["results"]
    assert sarif["version"] == "2.1.0" and len(results) == 18
    uri = results[0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
    assert uri.startswith(str(LIBRARY)) and uri.endswith(".md")


def test_chunks_and_rules_commands():
    shown = run("chunks", LIBRARY, "--doc", "claims/claims-faq")
    assert shown.exit_code == 0 and "claims/claims-faq#3" in shown.output and "1 documents, 4 chunks" in shown.output
    assert run("chunks", LIBRARY, "--doc", "nope").exit_code == 2
    listed = run("rules")
    assert listed.exit_code == 0 and "RIA203" in listed.output and "critical if retrieved" in listed.output
