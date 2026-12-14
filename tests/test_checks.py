import datetime as dt

from rag_index_audit.config import Config
from rag_index_audit.dupes import check_duplicates, figures, shingles
from rag_index_audit.engine import audit
from rag_index_audit.freshness import check_freshness
from rag_index_audit.loader import load_folder
from rag_index_audit.model import Severity
from tests.conftest import write_doc

AS_OF = dt.date(2026, 12, 1)
GOOD = {"owner": "Team", "source": "https://kb.example/x", "effective": "2026-01-01", "review_by": "2027-01-01"}


def rules(findings):
    return sorted((f.rule, f.doc_id) for f in findings)


def fresh(lib):
    return check_freshness(load_folder(lib, 180, []), AS_OF, 730)


def test_expired_superseded_and_withdrawn_documents(lib):
    write_doc(lib, "old.md", {**GOOD, "valid_until": "2026-06-30"}, "Old text.")
    write_doc(lib, "v1.md", GOOD, "First.")
    write_doc(lib, "v2.md", {**GOOD, "supersedes": "v1"}, "Second.")
    write_doc(lib, "gone.md", {**GOOD, "status": "Withdrawn"}, "Gone.")
    write_doc(lib, "ptr.md", {**GOOD, "superseded_by": "POL-9"}, "Pointer.")
    found = fresh(lib)
    assert rules(found) == [("RIA101", "old"), ("RIA102", "gone"), ("RIA102", "ptr"), ("RIA102", "v1")]
    v1 = next(f for f in found if f.doc_id == "v1")
    assert v1.related == ["v2"] and v1.severity == Severity.HIGH


def test_older_version_in_the_same_family_is_flagged_once(lib):
    write_doc(lib, "g2.md", {**GOOD, "policy_id": "UW", "version": "2.1"}, "Text.")
    write_doc(lib, "g10.md", {**GOOD, "policy_id": "UW", "version": "10"}, "Text.")
    write_doc(lib, "g3.md", {**GOOD, "policy_id": "UW", "version": 3}, "Text.")
    found = [f for f in fresh(lib) if f.rule == "RIA103"]
    assert sorted(f.doc_id for f in found) == ["g2", "g3"]
    assert all(f.related == ["g10"] for f in found)


def test_same_version_twice_is_left_to_a_person(lib):
    write_doc(lib, "a.md", {**GOOD, "family": "F", "version": 1}, "A.")
    write_doc(lib, "b.md", {**GOOD, "family": "F", "version": 1}, "B.")
    assert not [f for f in fresh(lib) if f.rule == "RIA103"]


def test_drafts_future_documents_overdue_reviews_and_stale_documents(lib):
    write_doc(lib, "draft.md", {**GOOD, "status": "draft"}, "D.")
    write_doc(lib, "future.md", {**GOOD, "effective": "2027-02-01"}, "F.")
    write_doc(lib, "late.md", {**GOOD, "review_by": "2026-11-01"}, "L.")
    write_doc(lib, "stale.md", {"owner": "T", "source": "s", "updated": "2023-01-01"}, "S.")
    write_doc(lib, "recent.md", {"owner": "T", "source": "s", "updated": "2026-01-01"}, "R.")
    found = fresh(lib)
    assert rules(found) == [("RIA104", "draft"), ("RIA104", "future"), ("RIA105", "late"), ("RIA106", "stale")]
    assert "30 days ago" in next(f for f in found if f.rule == "RIA105").message


PARA = (
    "Once we have the claim form and proof of identity we aim to make a decision within {n} working days "
    "and we pay accepted claims by bank transfer within two working days of the decision being made."
)


FOOTER = (
    "This document is for internal use by staff and approved partners only. Do not share it outside the "
    "company, and check the policy library for the latest version before you rely on anything it says."
)


def test_numbers_are_masked_for_similarity_but_compared_as_figures():
    assert shingles(PARA.format(n=5)) == shingles(PARA.format(n=10))
    assert figures("Pay £250,000 or 30% within 5 days.") == ["£250,000", "30%", "5"]


def test_duplicates_near_duplicates_and_conflicting_figures(lib):
    write_doc(lib, "proc.md", GOOD, "## Decisions\n\n" + PARA.format(n=5))
    write_doc(lib, "faq.md", GOOD, "## Decisions\n\n" + PARA.format(n=10))
    write_doc(lib, "copy1.md", GOOD, "## Footer\n\n" + FOOTER)
    write_doc(lib, "copy2.md", GOOD, "## Footer\n\n" + FOOTER)
    write_doc(lib, "near.md", GOOD, "## Footer\n\n" + FOOTER.replace("staff", "employees"))
    chunks = [c for d in load_folder(lib, 180, []) for c in d.chunks]
    found = check_duplicates(chunks, 0.8, 12, set())
    exact = [f for f in found if f.rule == "RIA201"]
    assert len(exact) == 1 and sorted(exact[0].chunk_ids) == ["copy1#1", "copy2#1"]
    conflict = [f for f in found if f.rule == "RIA203"]
    assert len(conflict) == 1 and conflict[0].severity == Severity.HIGH
    assert sorted([conflict[0].detail["here"], conflict[0].detail["there"]]) == [["10"], ["5"]]
    near = [f for f in found if f.rule == "RIA202"]
    assert len(near) == 1 and sorted(near[0].chunk_ids) == ["copy1#1", "near#1"]
    # A document already flagged as out of date is left out of duplicate checks.
    assert not [f for f in check_duplicates(chunks, 0.8, 12, {"faq"}) if f.rule == "RIA203"]


def test_metadata_checks_and_owner_list(lib):
    write_doc(lib, "bare.txt", None, "No metadata at all in this one.")
    write_doc(lib, "team.md", {**GOOD, "owner": "Old Team"}, "Text.")
    write_doc(lib, "ok.md", GOOD, "Text.")
    result = audit(lib, Config(owners=["Team"], as_of=AS_OF))
    assert rules(result.findings) == [
        ("RIA301", "bare"),
        ("RIA302", "bare"),
        ("RIA303", "team"),
        ("RIA304", "bare"),
    ]


def test_score_counts_chunks_without_medium_or_worse_findings(lib):
    write_doc(lib, "ok.md", GOOD, "## A\n\nOne.\n\n## B\n\nTwo.\n\n## C\n\nThree.")
    write_doc(lib, "noowner.md", {k: v for k, v in GOOD.items() if k != "owner"}, "Text.")
    result = audit(lib, Config(as_of=AS_OF))
    assert (result.clean_chunks, result.total_chunks, result.score) == (3, 4, 75)


def test_disable_and_severity_overrides(lib):
    write_doc(lib, "noowner.md", {k: v for k, v in GOOD.items() if k != "owner"}, "Text.")
    write_doc(lib, "late.md", {**GOOD, "review_by": "2026-11-01"}, "Text.")
    cfg = Config(as_of=AS_OF, disable=["RIA302"], severity={"RIA105": Severity.HIGH})
    result = audit(lib, cfg)
    assert [(f.rule, f.severity) for f in result.findings] == [("RIA105", Severity.HIGH)]
