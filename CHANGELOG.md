# Changelog

## 0.1.0 (2026-12-14)

First release.

- `audit`: checks a folder of Markdown and text documents, or a JSONL export of chunks, with 16 rules.
- Lifecycle: expired, superseded and withdrawn documents, older versions of the same document family, drafts and documents not yet in force, overdue reviews, long-untouched documents.
- Duplicates: exact duplicate chunks across documents, near-duplicates (MinHash with exact Jaccard confirmation), and near-duplicates whose figures differ.
- Metadata: missing source, missing owner, owners not in the configured list, no dates.
- Personal data: payment cards (Luhn), IBANs (mod-97), UK National Insurance and US Social Security numbers, personal email addresses, phone numbers and dates of birth, masked in all output.
- Usage: with a retrieval log, lists documents not retrieved in the window and raises stale documents that are still retrieved to critical.
- Index score, `--fail-on` and `--min-score` gates; terminal, Markdown, single-file HTML, JSON and SARIF 2.1.0 reports.
- `chunks` shows how documents are split; `rules` lists the rules.
- A synthetic insurer's policy library, retrieval log and index export in `examples/corvane`.
