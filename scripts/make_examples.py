"""Build the synthetic retrieval log and JSONL index export in examples/corvane/.

The policy documents in examples/corvane/library/ are written by hand. This script makes:

- retrievals.jsonl: what a help-centre assistant retrieved between 1 August and 30 November 2026,
  with a fixed random seed so the file is the same on every run.
- index-export.jsonl: the same library as a vector store would export it, one chunk per line.

Run from the project root:  python scripts/make_examples.py
"""

from __future__ import annotations

import datetime as dt
import json
import random
from pathlib import Path

from rag_index_audit.loader import load_folder

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "corvane"

# (query, documents it retrieves, how many times it was asked). Times are spread over the period.
QUERIES = [
    ("how long does a death claim take to pay", ["claims/claims-faq", "claims/claims-handling-procedure"], 34),
    ("who can make a claim on my dad's policy", ["claims/claims-faq", "claims/bereavement-claims-guide"], 18),
    ("what documents do I need for a bereavement claim", ["claims/bereavement-claims-guide"], 15),
    ("change bank details for claim payment", ["claims/claims-handling-procedure"], 9),
    ("when to refer a claim to investigations", ["claims/fraud-referral-guidelines"], 4),
    (
        "when do we need a GP report",
        ["underwriting/medical-underwriting-guidelines-v3", "underwriting/medical-underwriting-guidelines-v2"],
        9,
    ),
    ("BMI limit for standard rates", ["underwriting/medical-underwriting-guidelines-v3"], 7),
    ("non medical limit for a 45 year old", ["underwriting/non-medical-limits-2026"], 11),
    ("terminal illness benefit rules", ["products/term-life-product-guide"], 14),
    ("minimum premium term life", ["products/term-life-product-guide"], 8),
    ("critical illness children's cover", ["products/critical-illness-cover-summary"], 6),
    ("income protection deferred periods", ["products/income-protection-guide-2027"], 2),
    ("how long to answer a complaint", ["customer/complaints-procedure"], 12),
    (
        "customer is upset after a death what do I do",
        ["customer/vulnerable-customers-policy", "notes/claims-team-wiki-export"],
        10,
    ),
    ("can I cancel my policy and get money back", ["customer/cooling-off-and-cancellation"], 16),
    ("whole of life surrender value", ["products/whole-of-life-legacy"], 3),
]
# Asked only before the 90-day window, so the documents count as unused in it.
OLD_QUERIES = [
    ("how long do we keep call recordings", ["compliance/data-retention-schedule"], 2),
]


def make_log(docs) -> list[dict]:
    rng = random.Random(2026)
    chunks = {d.doc_id: [c.chunk_id for c in d.chunks] for d in docs}
    start = dt.datetime(2026, 9, 3, 8, 0)
    old_start = dt.datetime(2026, 8, 1, 8, 0)
    events = []
    for queries, first, days in ((QUERIES, start, 88), (OLD_QUERIES, old_start, 30)):
        for query, doc_ids, times in queries:
            for _ in range(times):
                when = first + dt.timedelta(minutes=rng.randrange(days * 24 * 60))
                results = []
                for doc_id in doc_ids:
                    ids = chunks.get(doc_id)
                    ref = rng.choice(ids) if ids else f"{doc_id}#1"
                    results.append({"chunk_id": ref, "score": round(rng.uniform(0.62, 0.91), 2)})
                events.append((when, query, results))
    events.sort(key=lambda e: e[0])
    return [{"ts": w.strftime("%Y-%m-%dT%H:%M:%SZ"), "query": q, "results": r} for w, q, r in events]


def make_export(docs) -> list[dict]:
    rows = []
    for doc in docs:
        meta = {k: (str(v) if isinstance(v, dt.date) else v) for k, v in doc.meta.items() if k not in ("title",)}
        meta["doc_id"] = doc.doc_id
        for chunk in doc.chunks:
            rows.append({"id": chunk.chunk_id, "text": chunk.text, "metadata": {**meta, "section": chunk.section}})
    return rows


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(f"wrote {path.relative_to(ROOT)} ({len(rows)} lines)")


def main() -> None:
    docs = load_folder(EXAMPLE / "library", 180, [])
    write_jsonl(EXAMPLE / "retrievals.jsonl", make_log(docs))
    write_jsonl(EXAMPLE / "index-export.jsonl", make_export(docs))


if __name__ == "__main__":
    main()
