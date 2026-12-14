"""Exact and near-duplicate chunks across documents, and near-duplicates whose figures disagree.

Near-duplicates are found with MinHash over word shingles and locality-sensitive hashing, then
confirmed with the exact Jaccard similarity of the shingle sets. Numbers are replaced with a
placeholder before shingling, so two chunks with the same wording and different figures score as
near-identical; the figures are then compared separately.
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from itertools import combinations

from .model import Chunk, Finding, Severity

WORD = re.compile(r"[a-z0-9£$€%]+(?:[.,'][a-z0-9]+)*")
NUMBER = re.compile(r"[£$€]?\d+(?:[.,]\d+)*%?")
SHINGLE = 3
PERMUTATIONS = 64
BANDS = 16  # 16 bands of 4 rows: pairs at Jaccard 0.6 become candidates about 90% of the time
_MASK = (1 << 64) - 1
_SEEDS = [
    int.from_bytes(hashlib.blake2b(f"seed{i}".encode(), digest_size=8).digest(), "big") for i in range(PERMUTATIONS)
]


def normalise(text: str) -> str:
    return " ".join(WORD.findall(text.lower()))


def figures(text: str) -> list[str]:
    """Numbers as written, without trailing punctuation: '£250', '30%', '10'."""
    return [n.rstrip(".,") for n in NUMBER.findall(text)]


def shingles(text: str) -> set[str]:
    words = NUMBER.sub("<n>", " ".join(WORD.findall(text.lower()))).split()
    if len(words) < SHINGLE:
        return {" ".join(words)} if words else set()
    return {" ".join(words[i : i + SHINGLE]) for i in range(len(words) - SHINGLE + 1)}


def _hash(value: str) -> int:
    return int.from_bytes(hashlib.blake2b(value.encode(), digest_size=8).digest(), "big")


def minhash(items: set[str]) -> list[int]:
    hashes = [_hash(s) for s in items]
    return [min(((h ^ seed) * 0x9E3779B97F4A7C15) & _MASK for h in hashes) for seed in _SEEDS]


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def check_duplicates(chunks: list[Chunk], threshold: float, min_words: int, skip_docs: set[str]) -> list[Finding]:
    findings: list[Finding] = []
    # Documents already flagged as out of date are left out: their duplicates are expected.
    eligible = [c for c in chunks if len(c.text.split()) >= min_words and c.doc_id not in skip_docs]

    # Exact duplicates: identical normalised text in more than one place.
    groups: dict[str, list[Chunk]] = defaultdict(list)
    for chunk in eligible:
        groups[hashlib.sha256(normalise(chunk.text).encode()).hexdigest()].append(chunk)
    exact_members: set[str] = set()
    for members in groups.values():
        if len(members) < 2 or len({c.doc_id for c in members}) < 2:
            continue
        exact_members.update(c.chunk_id for c in members[1:])  # the first copy stays in the near check
        first = members[0]
        docs = sorted({c.doc_id for c in members})
        findings.append(
            Finding(
                "RIA201",
                Severity.MEDIUM,
                f"The same {len(first.text.split())}-word passage is indexed {len(members)} times "
                f'in {len(docs)} documents: "{_preview(first.text)}"; also at {_others(members[1:])}',
                first.doc_id,
                first.path,
                first.line,
                [c.chunk_id for c in members],
                related=[c.chunk_id for c in members[1:]],
                detail={"locations": [f"{c.path}:{c.line}" for c in members]},
            )
        )

    # Near-duplicates across documents. One copy of each exact group takes part.
    pool = [c for c in eligible if c.chunk_id not in exact_members]
    sets = {c.chunk_id: shingles(c.text) for c in pool}
    rows = PERMUTATIONS // BANDS
    buckets: dict[tuple, list[Chunk]] = defaultdict(list)
    for chunk in pool:
        signature = minhash(sets[chunk.chunk_id])
        for band in range(BANDS):
            buckets[(band, *signature[band * rows : (band + 1) * rows])].append(chunk)
    candidates: set[tuple[str, str]] = set()
    by_id = {c.chunk_id: c for c in pool}
    for members in buckets.values():
        for a, b in combinations(members, 2):
            if a.doc_id != b.doc_id:
                candidates.add(tuple(sorted((a.chunk_id, b.chunk_id))))

    for a_id, b_id in sorted(candidates):
        a, b = by_id[a_id], by_id[b_id]
        score = jaccard(sets[a_id], sets[b_id])
        if score < threshold:
            continue
        fa, fb = figures(a.text), figures(b.text)
        only_a = [n for n in dict.fromkeys(fa) if n not in fb]
        only_b = [n for n in dict.fromkeys(fb) if n not in fa]
        where = f"{b.path}:{b.line}"
        if only_a or only_b:
            findings.append(
                Finding(
                    "RIA203",
                    Severity.HIGH,
                    f"{score:.0%} the same wording as {where} but the figures differ: "
                    f"{', '.join(only_a) or '-'} here, {', '.join(only_b) or '-'} there",
                    a.doc_id,
                    a.path,
                    a.line,
                    [a_id, b_id],
                    related=[b_id],
                    detail={"similarity": round(score, 3), "here": only_a, "there": only_b, "other": where},
                )
            )
        else:
            findings.append(
                Finding(
                    "RIA202",
                    Severity.LOW,
                    f"{score:.0%} the same as {where}",
                    a.doc_id,
                    a.path,
                    a.line,
                    [a_id, b_id],
                    related=[b_id],
                    detail={"similarity": round(score, 3), "other": where},
                )
            )
    return findings


def _others(chunks: list[Chunk], limit: int = 3) -> str:
    places = [f"{c.path}:{c.line}" for c in chunks]
    more = f" and {len(places) - limit} more" if len(places) > limit else ""
    return ", ".join(places[:limit]) + more


def _preview(text: str, words: int = 9) -> str:
    parts = [p for p in text.split() if not set(p) <= {"#"}]
    return " ".join(parts[:words]) + (" ..." if len(parts) > words else "")
