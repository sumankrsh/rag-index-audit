# rag-index-audit

A quality gate to run before you re-index a knowledge base: it finds expired and superseded documents, older versions, copies that disagree on the figures, chunks with no owner or source, personal data, and documents nobody retrieves, then scores the index and fails CI on critical findings.

![rag-index-audit runs on a synthetic insurer's policy library of 17 documents and 58 chunks. It finds an expired product summary and an old version of the underwriting guidelines that are both still being retrieved, a claims guide with a customer's card number, IBAN and National Insurance number pasted in, a superseded limits table, and an FAQ that says 10 working days where the claims procedure says 5. Index score 47/100; the gate fails.](docs/demo.svg)

▶ [Watch the 50-second demo video](https://github.com/sumankrsh/rag-index-audit/releases/latest/download/demo.mp4)

## The problem

A RAG assistant is only as good as the documents behind it, and the document set rots quietly:

- **Old versions stay indexed.** Version 3 of a guideline is published, but version 2 was never removed, so the assistant answers from either.
- **Copies drift.** Someone pasted a paragraph from the procedure into the FAQ a year ago. The procedure changed from 10 working days to 5; the FAQ didn't.
- **Expired content keeps answering.** A product was withdrawn in June, and its summary still comes back in the top results.
- **Nobody owns half of it.** Chunks with no source can't be cited, and chunks with no owner never get fixed.
- **Personal data gets in.** A handler's worked example with a real customer's card number becomes searchable by every user of the assistant.

Evaluation tools score the answers a RAG system gives. This tool checks the documents before they go into the index, which is where most of these problems start and where they are cheapest to fix. It runs offline, needs no API key and no embedding model, and gives the file and line of every finding.

## Quickstart

```bash
git clone https://github.com/sumankrsh/rag-index-audit && cd rag-index-audit
pip install .
rag-index-audit audit examples/corvane/library --retrieval-log examples/corvane/retrievals.jsonl --html report.html
```

The example is the policy library of Corvane Life, a synthetic life insurer: 17 claims, underwriting, product, customer, HR and compliance documents, plus a log of 180 retrievals by a help-centre assistant. Some problems were planted on purpose. The audit date is fixed at 2026-12-01 in the example's `rag-audit.yaml`, so you get the same result on any day.

The audit exits 1, because there are critical findings, and ends with:

```
Retrieval log: 178 queries in the last 90 days used 14 of 17 documents (3 results named ids not in the index)
Index score 47/100: 27 of 58 chunks have no medium, high or critical finding
17 documents, 58 chunks; 20 findings (3 critical, 2 high, 10 medium, 5 low)
Wrote report.html
Gate failed: 3 findings at critical or above.
```

| Severity | Rule | Where in the example | What it found |
|---|---|---|---|
| critical | RIA101 | `products/critical-illness-cover-summary.md` | Expired on 2026-06-30, and still retrieved 6 times in the last 90 days |
| critical | RIA103 | `underwriting/medical-underwriting-guidelines-v2.md` | Version 2 indexed next to version 3, and still retrieved 9 times |
| critical | RIA401 | `claims/bereavement-claims-guide.md:24` | A payment card number, an IBAN and a National Insurance number in a worked example |
| high | RIA102 | `underwriting/non-medical-limits-2025.md` | The 2026 table supersedes it, and both are indexed |
| high | RIA203 | `claims/claims-faq.md:18` | Same wording as `claims/claims-handling-procedure.md:19`, but 10 working days instead of 5 |
| medium | RIA201 | five documents | The same 36-word confidentiality footer is indexed 5 times |
| medium | RIA201 | `customer/vulnerable-customers-policy.md:18` | A section copied word for word into `notes/claims-team-wiki-export.txt` |
| medium | RIA402 | `claims/bereavement-claims-guide.md:24` | A personal email address, mobile number and date of birth |
| medium | RIA301, RIA302 | `customer/cooling-off-and-cancellation.md`, the wiki export | No source and no owner |
| medium | RIA303 | `claims/fraud-referral-guidelines.md` | Owned by "Special Investigations Unit", which is not in the owner list |
| medium | RIA104 | `products/income-protection-guide-2027.md` | A draft, indexed before it is in force |
| medium | RIA105 | `customer/complaints-procedure.md` | Review was due on 2026-09-30 |
| low | RIA106, RIA202, RIA304, RIA501 | four documents | An HR policy untouched since 2022, a near-copy in the FAQ, a file with no dates, and two documents not retrieved in 90 days |

Personal data is masked in every report (`45** **** **** **67`). Open `report.html` for the same result as a single page with no scripts. Then try:

```bash
rag-index-audit audit examples/corvane/index-export.jsonl --config examples/corvane/library/rag-audit.yaml --fail-on never
rag-index-audit chunks examples/corvane/library --doc claims/claims-faq
rag-index-audit rules
```

The first audits the same library as a vector store export (one JSON chunk per line) and finds the same 18 problems as the folder audit without the retrieval log. `chunks` shows how documents are split, with chunk ids and line numbers. `rules` lists every rule.

**Install:** the package is not on PyPI. Clone the repo and `pip install .`, or `pip install git+https://github.com/sumankrsh/rag-index-audit`.

## Use it on your knowledge base

Point it at the folder you index, or at a JSONL export of your chunks:

```bash
rag-index-audit audit path/to/knowledge-base
rag-index-audit audit chunks.jsonl --retrieval-log retrievals.jsonl --fail-on high --min-score 80
```

In CI, before the re-index job, with findings in GitHub code scanning when the documents live in the repository:

```yaml
- run: pip install git+https://github.com/sumankrsh/rag-index-audit
- run: rag-index-audit audit knowledge-base --sarif rag-audit.sarif --fail-on critical
- uses: github/codeql-action/upload-sarif@v3
  if: always()
  with:
    sarif_file: rag-audit.sarif
```

Run it from the repository root so the paths in the SARIF match the repository.

## Features

- **Lifecycle checks.** Expired documents (`expires`, `valid_until`), superseded ones (another indexed document lists them under `supersedes`, or they carry `superseded_by` or a status such as `withdrawn` or `archived`), older versions of the same `policy_id` or `family` indexed side by side, drafts and documents not yet in force, overdue reviews, and documents not updated for `max_age_days`.
- **Duplicates that matter.** Exact duplicate chunks across documents are grouped into one finding. Near-duplicates are found with MinHash and confirmed with the exact similarity of the word shingles. Numbers are masked before comparing, so two passages with the same wording and different figures are caught and reported with the figures that differ (RIA203).
- **Ownership and provenance.** Chunks with no source, no owner, an owner who is not in your owner list, or no dates at all.
- **Personal data, checked properly.** Payment cards (Luhn check), IBANs (mod-97 check), UK National Insurance and US Social Security numbers are critical. Personal email addresses, phone numbers and dates of birth are medium. Shared mailboxes such as `claims@` and UK freephone and 03 numbers are skipped, and you can allow your own patterns. Every match is masked in output.
- **Usage from your retrieval log.** Documents not retrieved in the last `unused_days` are listed. An expired, superseded or old-version document that is still being retrieved becomes critical, because it is answering questions today.
- **Folder or index export.** Reads Markdown and text files with YAML front matter, chunked on headings, or a JSONL export of chunks with their metadata.
- **A score and a gate.** The index score is the share of chunks with no medium, high or critical finding. `--fail-on` and `--min-score` set the gate. Reports in the terminal, Markdown, single-file HTML, JSON and SARIF 2.1.0.

## How it works

```mermaid
flowchart LR
    F[Folder of documents] --> L[Documents and chunks<br/>with metadata]
    J[JSONL chunk export] --> L
    L --> A[Lifecycle:<br/>expired, superseded, versions]
    L --> D[Duplicates:<br/>exact, near, figures]
    L --> M[Metadata:<br/>source, owner, dates]
    L --> P[Personal data:<br/>checksums, masking]
    R[Retrieval log] --> U[Usage: unused,<br/>stale but still served]
    A --> U
    A --> S[Findings, score, gate]
    D --> S
    M --> S
    P --> S
    U --> S
    S --> O[Terminal, Markdown,<br/>HTML, JSON, SARIF]
```

Folder documents are split on headings and horizontal rules, and paragraphs are packed into chunks of up to `chunk_words` words without cutting a paragraph. Each chunk gets an id (`doc_id#n`) and its source line. A JSONL export is taken as it is: one chunk per line, grouped into documents by `doc_id` or metadata `source`.

Lifecycle checks run first. Documents they flag as expired, superseded or an older version are left out of the duplicate checks, because their overlap with the current version is expected and already reported. For near-duplicates, each chunk's word shingles (three words, numbers replaced by a placeholder) get a 64-value MinHash signature; chunks that share a band of the signature are compared with the exact Jaccard similarity, and pairs at or above `near_duplicate_threshold` (default 0.8) are reported. Pairs whose numbers differ become RIA203; the others are RIA202.

The index score is `100 × clean chunks ÷ all chunks`, where a chunk is clean when no medium, high or critical finding covers it. A document-level finding, such as a missing owner, covers all of that document's chunks. The 47/100 in the example comes from running the command above.

## Configuration

Everything is optional. Put a `rag-audit.yaml` in the folder you audit, or pass `--config`:

```yaml
as_of: 2026-12-01            # fixed audit date; default is today (or --as-of)
required_metadata: [owner, source]   # add any other field you require
owners: [Claims Operations, Compliance]   # owners not in this list get RIA303
max_age_days: 730            # RIA106 for documents not updated for longer
chunk_words: 180             # folder chunking
near_duplicate_threshold: 0.8
min_duplicate_words: 12      # shorter chunks are not compared
unused_days: 90              # retrieval window
pii_allow: ["@corvane-life\\.example$"]   # regular expressions for matches to ignore
ignore: ["drafts/"]          # folder paths or glob patterns to skip
disable: [RIA106]            # rules to switch off
severity: {RIA501: medium}   # change a rule's severity
```

**Document metadata** is read from YAML front matter (folder) or each chunk's `metadata` (JSONL). Common names are accepted: `owner` (or `owned_by`, `maintainer`), `source` (or `source_url`, `url`), `expires` (or `valid_until`), `review_by` (or `next_review`), `updated` (or `last_updated`), `effective` (or `effective_from`), `status`, `supersedes`, `superseded_by`, `version`, `policy_id` (or `family`), `doc_id`.

**Retrieval log**: JSONL, one retrieval per line, with a timestamp (`ts`, `timestamp` or `time`) and the results under `results`, `retrieved`, `doc_ids` or `chunk_ids`. A result can be a document id, a chunk id, a file path, or an object with one of those under `doc_id`, `chunk_id`, `id` or `source`:

```json
{"ts": "2026-10-03T09:14:00Z", "query": "how long does a claim take", "results": [{"chunk_id": "claims/claims-faq#3", "score": 0.82}]}
```

| Command | Does | Main options |
|---|---|---|
| `rag-index-audit audit TARGET` | Audits a folder or a `.jsonl` export | `--retrieval-log`, `--config`, `--as-of`, `--fail-on` (default `critical`; `high`, `medium`, `low`, `never`), `--min-score`, `--html`, `--md`, `--json`, `--sarif`, `--brief` |
| `rag-index-audit chunks TARGET` | Shows chunk ids, lines and sizes | `--doc`, `--config` |
| `rag-index-audit rules` | Lists the rules and default severities | |

Exit status: 0 when the gate passes, 1 when a finding is at or above `--fail-on` or the score is below `--min-score`, 2 for unusable input (missing path, bad config, invalid JSONL).

## Limitations

- **It reads text and metadata, not meaning.** Two documents that contradict each other in different words are not caught; RIA203 only catches copies whose figures differ. Lifecycle checks depend on your metadata: a document with no dates can't be judged expired (it gets RIA304 instead).
- **Formats.** Markdown and plain text in folder mode, JSONL for exports. PDFs, Word files and HTML need converting to text first, or exporting from your vector store as JSONL.
- **Personal data detection is pattern-based.** It finds the identifiers listed above. Names, addresses and free-text health details are not detected. A clean result is not proof that the index holds no personal data.
- **Near-duplicate search is approximate.** MinHash with 16 bands of 4 rows finds pairs at 0.8 similarity almost always, but can miss a pair just above the threshold. Every pair it reports is confirmed with the exact similarity.
- **Usage is only as good as the log.** Documents retrieved through a path that isn't logged will look unused.
- **Scale.** Everything is held in memory. It is meant for knowledge bases of thousands of documents, not millions of chunks.
- Severities and the score are defaults for a gate, not a measure of answer quality. All example documents, names and identifiers are synthetic, made for this repository.

## More tools

Part of a small family of open-source tools for running AI with governance built in:

- **[ai-register](https://github.com/sumankrsh/ai-register)**: scans a codebase and keeps an AI inventory for EU AI Act and ISO/IEC 42001 reviews.
- **[mcp-gatekeeper](https://github.com/sumankrsh/mcp-gatekeeper)**: permissions, approvals and a tamper-evident audit log for MCP tool calls.
- **[enterprise-data-skills](https://github.com/sumankrsh/enterprise-data-skills)**: everyday data checks (SQL review, profiling, PII scans, model cards) for people and agents.
- **[agentbreak](https://github.com/sumankrsh/agentbreak)**: tests whether an attack makes an AI agent take an unauthorised action.
- **[prompt-ci](https://github.com/sumankrsh/prompt-ci)**: keeps prompts as owned, versioned and tested code, with a CI gate on changes.
- **[ai-policy-lint](https://github.com/sumankrsh/ai-policy-lint)**: checks agent configs, MCP configs and prompts against your company's AI policy.
- **[agent-crashlab](https://github.com/sumankrsh/agent-crashlab)**: injects tool failures into an agent and counts what it does twice.
- **[model-cost-pilot](https://github.com/sumankrsh/model-cost-pilot)**: routes each kind of request to the cheapest model that still passes your checks.
- **[contextlens](https://github.com/sumankrsh/contextlens)**: shows what each LLM call's context window held and where tokens were wasted.
- **[meeting-to-actions](https://github.com/sumankrsh/meeting-to-actions)**: turns meeting transcripts into owned, dated actions with the quote behind each one.
- **[model-card-generator](https://github.com/sumankrsh/model-card-generator)**: model cards and model-risk summaries computed from your predictions, with a CI check for missing sections.
- **[underwriting-intake-agent](https://github.com/sumankrsh/underwriting-intake-agent)**: submission intake with source lines, authority checks and a named human decision.
- **[ai-incident-desk](https://github.com/sumankrsh/ai-incident-desk)**: an AI incident register with EU AI Act reporting clocks and a tamper-evident log.
- **[mcp-lockfile](https://github.com/sumankrsh/mcp-lockfile)**: pins MCP tool definitions and fails when they change or hide instructions.
- **[agent-blast-radius](https://github.com/sumankrsh/agent-blast-radius)**: maps what each AI agent can reach and flags toxic combinations of access.
- **[decision-ledger](https://github.com/sumankrsh/decision-ledger)**: tamper-evident records of AI-assisted decisions, human reviews and outcomes.
- **[ai-disclosure-check](https://github.com/sumankrsh/ai-disclosure-check)**: checks that chatbots say they are AI, generated media carries a mark, and AI-written articles are labelled.
- **rag-index-audit**: this tool, a quality gate for the documents behind a RAG system.

See [github.com/sumankrsh](https://github.com/sumankrsh) for newer tools.

## Credits

No code was adapted from other projects. Near-duplicate detection uses the MinHash and locality-sensitive hashing technique described by Andrei Broder (1997) and in *Mining of Massive Datasets* (Leskovec, Rajaraman and Ullman), written from scratch here. RAG evaluation frameworks such as Ragas and DeepEval score a system's answers; this tool is meant to sit earlier, on the documents.

## Licence

MIT. See [LICENSE](LICENSE).
