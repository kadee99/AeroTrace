"""Forward index: for every document, term_id -> positions.

Reads data/processed/{train,validation,test}_processed.jsonl and data/indexes/lexicon.json. Writes data/indexes/forward_index.jsonl, one JSON object per line, in doc_id order:
    {"doc_id": 0, "acn": "123", "split": "train",
     "length": 5, "terms": {"3": [0, 4], "7": [1], ...}}

- positions are 0-based indexes into the document's token list (the "tokens" field after preprocessing's stop-word removal)
- frequency of a term == len(positions); it is not stored
- term keys are strings in JSON; the reader converts them back to int
- build is deterministic: same inputs give a byte-identical file
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Iterator

from app.lexicon import Lexicon

SPLITS = ("train", "validation", "test")
DEFAULT_DATA = Path(__file__).resolve().parents[2] / "data"

class ForwardIndexError(Exception):
    pass

def build_term_positions(tokens: str, lexicon: Lexicon) -> dict[int, list[int]]:
    """term_id -> ascending positions for one document's token string."""
    if not isinstance(tokens, str):
        raise ForwardIndexError("tokens field must be a string")

    terms: dict[int, list[int]] = {}

    for position, word in enumerate(tokens.split()):
        term_id = lexicon.get_id(word)

        if term_id is None:
            raise ForwardIndexError(f"term not in lexicon: {word!r}")

        terms.setdefault(term_id, []).append(position)

    return terms

def build_record(doc: dict, lexicon: Lexicon) -> dict:
    tokens = doc.get("tokens")
    terms = build_term_positions(tokens, lexicon)

    return {
        "doc_id": doc["doc_id"],
        "acn": doc.get("acn"),
        "split": doc.get("split"),
        "length": len(tokens.split()),
        "terms": {str(t): p for t, p in sorted(terms.items())},
    }

def iter_processed(processed_dir: Path) -> Iterator[dict]:
    for split in SPLITS:
        path = processed_dir / f"{split}_processed.jsonl"

        if not path.exists():
            raise ForwardIndexError(f"missing processed file: {path}")

        with path.open(encoding="utf-8") as f:
            for line_no, line in enumerate(f, 1):
                if not line.strip():
                    continue

                try:
                    yield json.loads(line)
                except json.JSONDecodeError as e:
                    raise ForwardIndexError(
                        f"{path}:{line_no}: {e}"
                    ) from e

def build(processed_dir: Path, index_dir: Path, lexicon: Lexicon) -> Path:
    """Stream-build the forward index. Returns the output path."""

    index_dir.mkdir(parents=True, exist_ok=True)

    out = index_dir / "forward_index.jsonl"
    tmp = out.with_suffix(".jsonl.tmp")

    # Track document IDs to detect duplicates across all splits.
    seen_doc_ids = set()

    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        for doc in iter_processed(processed_dir):

            doc_id = doc["doc_id"]

            # Check whether this document ID has already appeared.
            if doc_id in seen_doc_ids:
                raise ForwardIndexError(
                    f"duplicate doc_id found: {doc_id}"
                )

            # Register this document ID.
            seen_doc_ids.add(doc_id)

            record = build_record(doc, lexicon)

            f.write(
                json.dumps(record, separators=(",", ":")) + "\n"
            )

    os.replace(tmp, out)

    return out

def read_forward_index(path: Path) -> Iterator[dict]:
    """Yield records with term keys converted back to int."""

    with path.open(encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            if not line.strip():
                continue

            try:
                rec = json.loads(line)
                rec["terms"] = {
                    int(t): p for t, p in rec["terms"].items()
                }

            except (json.JSONDecodeError, KeyError, ValueError) as e:
                raise ForwardIndexError(
                    f"{path}:{line_no}: {e}"
                ) from e

            yield rec

def verify_record(rec: dict) -> None:
    """Positions must be strictly ascending and cover 0..length-1 exactly once."""

    seen: list[int] = []

    for term_id, positions in rec["terms"].items():

        if positions != sorted(set(positions)):
            raise ForwardIndexError(
                f"doc {rec['doc_id']}: bad positions for {term_id}"
            )

        seen.extend(positions)

    if sorted(seen) != list(range(rec["length"])):
        raise ForwardIndexError(
            f"doc {rec['doc_id']}: positions do not cover tokens"
        )

def run(processed_dir: Path, index_dir: Path) -> None:
    lexicon = Lexicon.load(index_dir / "lexicon.json")

    out = build(processed_dir, index_dir, lexicon)

    docs = tokens = 0

    for rec in read_forward_index(out):
        verify_record(rec)
        docs += 1
        tokens += rec["length"]

    print(
        f"forward index: {docs} documents, {tokens} tokens -> {out}"
    )

def main() -> None:
    p = argparse.ArgumentParser(
        description="Build the forward index."
    )

    p.add_argument(
        "--processed-dir",
        type=Path,
        default=DEFAULT_DATA / "processed"
    )

    p.add_argument(
        "--index-dir",
        type=Path,
        default=DEFAULT_DATA / "indexes"
    )

    args = p.parse_args()

    run(args.processed_dir, args.index_dir)

if __name__ == "__main__":
    main()