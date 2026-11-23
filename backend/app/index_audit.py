"""Independent audit of the three *generated* file-based AeroTrace indexes.

This intentionally does not import Ali's index builders: it independently
reconstructs expected postings from processed token strings and checks the
saved lexicon, forward index, and inverted index against that source.

Run from backend/ after generating index files:
    python -m app.index_audit
    python -m app.index_audit --full

Use --full for the actual assignment dataset (must retain >45,000 documents).
For tiny synthetic fixtures, omit --full.

Memory: keeps term-level 128-bit posting fingerprints and document lengths,
not the entire forward or inverted index. Cryptographic fingerprints give a
negligible collision risk but aren't an absolute proof of exact equality.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from itertools import chain, zip_longest
from pathlib import Path
from typing import Iterator

DATA_ROOT = Path(__file__).resolve().parents[2] / "data"
SPLITS = ("train", "validation", "test")
MISSING = object()


class IndexAuditError(ValueError):
    """An index or its source dataset failed independent validation."""


def read_jsonl(path: Path) -> Iterator[dict]:
    if not path.is_file():
        raise IndexAuditError(f"missing required file: {path}")
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise IndexAuditError(f"{path}:{line_number}: invalid JSON: {exc}") from exc
            if not isinstance(record, dict):
                raise IndexAuditError(f"{path}:{line_number}: expected a JSON object")
            yield record


def load_lexicon(path: Path) -> tuple[dict[str, int], list[str]]:
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise IndexAuditError(f"cannot read lexicon {path}: {exc}") from exc
    if not isinstance(obj, dict) or not isinstance(obj.get("terms"), dict):
        raise IndexAuditError("lexicon must contain a 'terms' mapping")
    term_ids = obj["terms"]
    if not term_ids:
        raise IndexAuditError("lexicon is empty")
    id_to_term: list[str | None] = [None] * len(term_ids)
    for term, term_id in term_ids.items():
        if not isinstance(term, str) or not term or type(term_id) is not int:
            raise IndexAuditError("lexicon has an invalid term or ID")
        if term_id < 0 or term_id >= len(id_to_term):
            raise IndexAuditError(f"lexicon ID out of range: {term_id}")
        if id_to_term[term_id] is not None:
            raise IndexAuditError(f"duplicate lexicon ID: {term_id}")
        id_to_term[term_id] = term
    if any(term is None for term in id_to_term):
        raise IndexAuditError("lexicon IDs must be contiguous")
    if obj.get("term_count") != len(term_ids):
        raise IndexAuditError("lexicon term_count does not match saved vocabulary")
    return term_ids, [term for term in id_to_term if term is not None]


def _posting_hash(doc_id: int, positions: list[int]) -> int:
    """Fingerprint one posting without requiring the index builder's code."""
    payload = json.dumps([doc_id, positions], separators=(",", ":")).encode("ascii")
    return int.from_bytes(hashlib.blake2b(payload, digest_size=16).digest(), "big")


def _summarize(summary: dict[int, list[int]], term_id: int, doc_id: int,
               positions: list[int]) -> None:
    entry = summary.setdefault(term_id, [0, 0, 0])
    entry[0] += 1
    entry[1] += len(positions)
    entry[2] ^= _posting_hash(doc_id, positions)


def audit_indexes(processed_dir: Path, index_dir: Path, *,
                  full: bool = False) -> dict:
    """Check all saved structures and return measured document/term counts."""
    processed_dir = Path(processed_dir)
    index_dir = Path(index_dir)
    term_ids, id_to_term = load_lexicon(index_dir / "lexicon.json")

    processed = chain.from_iterable(
        read_jsonl(processed_dir / f"{split}_processed.jsonl") for split in SPLITS
    )
    forward = read_jsonl(index_dir / "forward_index.jsonl")
    doc_lengths: dict[int, int] = {}
    acns: set[str] = set()
    split_counts = {split: 0 for split in SPLITS}
    expected: dict[int, list[int]] = {}
    total_tokens = 0

    for processed_record, forward_record in zip_longest(
        processed, forward, fillvalue=MISSING
    ):
        if processed_record is MISSING or forward_record is MISSING:
            raise IndexAuditError("forward index and processed dataset have different document counts")
        doc_id = processed_record.get("doc_id")
        acn = processed_record.get("acn")
        split = processed_record.get("split")
        tokens_text = processed_record.get("tokens")
        if type(doc_id) is not int or doc_id < 0 or doc_id in doc_lengths:
            raise IndexAuditError(f"duplicate or invalid processed doc_id: {doc_id!r}")
        if not isinstance(acn, str) or not acn or acn in acns:
            raise IndexAuditError(f"duplicate or invalid source ACN: {acn!r}")
        if split not in split_counts or not isinstance(tokens_text, str):
            raise IndexAuditError(f"bad split or tokens for doc {doc_id}")
        if any(forward_record.get(key) != processed_record.get(key)
               for key in ("doc_id", "acn", "split")):
            raise IndexAuditError(f"forward index identity does not match doc {doc_id}")
        tokens = tokens_text.split()
        if type(forward_record.get("length")) is not int or forward_record["length"] != len(tokens):
            raise IndexAuditError(f"forward index length mismatch in doc {doc_id}")

        expected_terms: dict[int, list[int]] = {}
        for position, word in enumerate(tokens):
            if word not in term_ids:
                raise IndexAuditError(f"processed token absent from lexicon: {word!r}")
            expected_terms.setdefault(term_ids[word], []).append(position)

        saved_terms = forward_record.get("terms")
        if not isinstance(saved_terms, dict):
            raise IndexAuditError(f"forward terms are not a mapping for doc {doc_id}")
        parsed_terms: dict[int, list[int]] = {}
        for raw_id, positions in saved_terms.items():
            if not isinstance(raw_id, str) or not raw_id.isdecimal():
                raise IndexAuditError(f"invalid forward term ID in doc {doc_id}")
            term_id = int(raw_id)
            if not 0 <= term_id < len(id_to_term) or str(term_id) != raw_id:
                raise IndexAuditError(f"unknown forward term ID {raw_id} in doc {doc_id}")
            if not isinstance(positions, list) or not all(type(p) is int for p in positions):
                raise IndexAuditError(f"invalid positions for term {raw_id} in doc {doc_id}")
            parsed_terms[term_id] = positions
        if parsed_terms != expected_terms:
            raise IndexAuditError(f"forward postings differ from token positions in doc {doc_id}")

        doc_lengths[doc_id] = len(tokens)
        acns.add(acn)
        split_counts[split] += 1
        total_tokens += len(tokens)
        for term_id, positions in expected_terms.items():
            _summarize(expected, term_id, doc_id, positions)

    if not doc_lengths:
        raise IndexAuditError("no documents were indexed")
    if full and len(doc_lengths) <= 45_000:
        raise IndexAuditError(
            f"full dataset has only {len(doc_lengths):,} records; must retain >45,000"
        )
    if len(expected) != len(term_ids):
        raise IndexAuditError("lexicon contains terms not found in processed documents")

    actual: dict[int, list[int]] = {}
    last_term_id = -1
    for record in read_jsonl(index_dir / "inverted_index.jsonl"):
        term_id = record.get("term_id")
        postings = record.get("postings")
        if type(term_id) is not int or not last_term_id < term_id < len(id_to_term):
            raise IndexAuditError("inverted term IDs must be ascending and in lexicon")
        last_term_id = term_id
        if not isinstance(postings, list) or not postings:
            raise IndexAuditError(f"missing/invalid postings for term {term_id}")
        last_doc_id = -1
        for posting in postings:
            if not isinstance(posting, list) or len(posting) != 3:
                raise IndexAuditError(f"invalid posting for term {term_id}")
            doc_id, frequency, positions = posting
            if type(doc_id) is not int or doc_id <= last_doc_id or doc_id not in doc_lengths:
                raise IndexAuditError(f"missing, duplicate or unordered doc in term {term_id}")
            last_doc_id = doc_id
            if (type(frequency) is not int or frequency < 1
                    or not isinstance(positions, list)
                    or len(positions) != frequency
                    or any(type(p) is not int or p < 0 or p >= doc_lengths[doc_id] for p in positions)
                    or positions != sorted(set(positions))):
                raise IndexAuditError(f"invalid inverted positions/frequency for term {term_id}")
            _summarize(actual, term_id, doc_id, positions)

    if expected != actual:
        differing = sorted(t for t in set(expected) | set(actual)
                           if expected.get(t) != actual.get(t))
        preview = ", ".join(id_to_term[t] for t in differing[:8])
        raise IndexAuditError(f"inverted index disagrees with processed tokens: {preview}")

    return {
        "status": "PASS",
        "documents": len(doc_lengths),
        "splits": split_counts,
        "lexicon_terms": len(term_ids),
        "postings": sum(value[0] for value in expected.values()),
        "tokens": total_tokens,
        "full_dataset_checked": full,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Independent saved-index audit")
    parser.add_argument("--processed-dir", type=Path, default=DATA_ROOT / "processed")
    parser.add_argument("--index-dir", type=Path, default=DATA_ROOT / "indexes")
    parser.add_argument("--full", action="store_true",
                        help="fail unless all three splits total >45,000 unique ACNs")
    args = parser.parse_args(argv)
    try:
        result = audit_indexes(args.processed_dir, args.index_dir, full=args.full)
    except IndexAuditError as exc:
        print(f"INDEX AUDIT FAIL: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
