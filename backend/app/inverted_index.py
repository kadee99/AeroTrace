"""Positional inverted index built from the forward index.

Reads data/indexes/forward_index.jsonl and writes
data/indexes/inverted_index.jsonl, one line per term, ascending term_id:

    {"term_id": 3, "postings": [[doc_id, frequency, [pos, ...]], ...]}

- postings are sorted by doc_id (forward index is in doc_id order)
- frequency == len(positions)
- positions are 0-based indexes into the document's token list
- term ids come from the forward index, which got them from the lexicon
- rebuild is deterministic: same inputs give a byte-identical file
- the loader validates types, ordering and ranges and raises
  InvertedIndexError on any corrupt data
"""
from __future__ import annotations

import argparse
import bisect
import json
import os
from pathlib import Path
from typing import Iterable

from app.forward_index import read_forward_index
from app.lexicon import Lexicon

DEFAULT_DATA = Path(__file__).resolve().parents[2] / "data"

Posting = tuple[int, int, list[int]]  # (doc_id, frequency, positions)

class InvertedIndexError(Exception):
    pass

def _is_int(x) -> bool:
    """Strict int check: rejects bool and numeric strings."""
    return type(x) is int

def build_postings(records: Iterable[dict]) -> dict[int, list[Posting]]:
    """term_id -> postings, from forward-index records (ascending doc_id)."""
    inverted: dict[int, list[Posting]] = {}
    last_doc = -1
    for rec in records:
        doc_id = rec["doc_id"]
        if doc_id <= last_doc:
            raise InvertedIndexError(
                f"forward index not in ascending doc_id order at doc {doc_id}")
        last_doc = doc_id
        for term_id, positions in rec["terms"].items():
            inverted.setdefault(term_id, []).append(
                (doc_id, len(positions), positions))
    return inverted

def save(inverted: dict[int, list[Posting]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".jsonl.tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        for term_id in sorted(inverted):
            line = {"term_id": term_id,
                    "postings": [[d, fr, p] for d, fr, p in inverted[term_id]]}
            f.write(json.dumps(line, separators=(",", ":")) + "\n")
    os.replace(tmp, path)

class InvertedIndex:
    """Loaded inverted index with term lookup."""

    def __init__(self, postings: dict[int, list[Posting]]):
        self._postings = postings

    @classmethod
    def load(cls, path: Path) -> "InvertedIndex":
        postings: dict[int, list[Posting]] = {}
        last_term = -1
        with Path(path).open(encoding="utf-8") as f:
            for line_no, line in enumerate(f, 1):
                if not line.strip():
                    continue
                where = f"{path}:{line_no}"
                try:
                    obj = json.loads(line)
                    term_id = obj["term_id"]
                    raw = obj["postings"]
                    if not isinstance(raw, list):
                        raise TypeError("postings must be a list")
                    plist = []
                    for entry in raw:
                        doc_id, freq, positions = entry
                        plist.append((doc_id, freq, positions))
                except (json.JSONDecodeError, KeyError, ValueError, TypeError) as e:
                    raise InvertedIndexError(f"{where}: {e}") from e
                if not _is_int(term_id) or term_id < 0:
                    raise InvertedIndexError(
                        f"{where}: term_id must be a non-negative integer")
                if term_id <= last_term:
                    raise InvertedIndexError(f"{where}: term ids not ascending")
                last_term = term_id
                cls._check(term_id, plist, where)
                postings[term_id] = plist
        return cls(postings)

    @staticmethod
    def _check(term_id: int, plist: list[Posting], where: str) -> None:
        last = -1
        for doc_id, freq, positions in plist:
            if not _is_int(doc_id) or doc_id < 0:
                raise InvertedIndexError(
                    f"{where}: doc_id must be a non-negative integer (term {term_id})")
            if doc_id <= last:
                raise InvertedIndexError(
                    f"{where}: doc ids not ascending for term {term_id}")
            last = doc_id
            if not _is_int(freq) or freq <= 0:
                raise InvertedIndexError(
                    f"{where}: frequency must be a positive integer "
                    f"(term {term_id}, doc {doc_id})")
            if not isinstance(positions, list) or not all(_is_int(p) for p in positions):
                raise InvertedIndexError(
                    f"{where}: positions must be a list of integers "
                    f"(term {term_id}, doc {doc_id})")
            if any(p < 0 for p in positions):
                raise InvertedIndexError(
                    f"{where}: negative position for term {term_id}, doc {doc_id}")
            if freq != len(positions):
                raise InvertedIndexError(
                    f"{where}: bad frequency for term {term_id}, doc {doc_id}")
            if positions != sorted(set(positions)):
                raise InvertedIndexError(
                    f"{where}: bad positions for term {term_id}, doc {doc_id}")

    def __len__(self) -> int:
        return len(self._postings)

    def terms(self) -> list[int]:
        return sorted(self._postings)

    def get(self, term_id: int) -> list[Posting]:
        """Postings for a term id; empty list if the term has none."""
        return self._postings.get(term_id, [])

    def doc_freq(self, term_id: int) -> int:
        return len(self.get(term_id))

    def lookup(self, word: str, lexicon: Lexicon) -> list[Posting]:
        """Postings for a word; empty if the word is not in the lexicon."""
        term_id = lexicon.get_id(word)
        return [] if term_id is None else self.get(term_id)

    def posting_for(self, term_id: int, doc_id: int) -> Posting | None:
        plist = self.get(term_id)
        i = bisect.bisect_left(plist, doc_id, key=lambda p: p[0])
        if i < len(plist) and plist[i][0] == doc_id:
            return plist[i]
        return None

def cross_check(forward_path: Path, index: InvertedIndex) -> tuple[int, int]:
    """Every forward-index (doc, term, positions) must appear in the inverted
    index, no position may exceed its document length, and the token totals
    must match. Returns (documents, tokens)."""
    docs = tokens = 0
    for rec in read_forward_index(forward_path):
        docs += 1
        tokens += rec["length"]
        for term_id, positions in rec["terms"].items():
            if any(p >= rec["length"] for p in positions):
                raise InvertedIndexError(
                    f"doc {rec['doc_id']}: position exceeds document length")
            posting = index.posting_for(term_id, rec["doc_id"])
            if posting is None or posting[2] != positions:
                raise InvertedIndexError(
                    f"mismatch for doc {rec['doc_id']}, term {term_id}")
    inverted_tokens = sum(fr for t in index.terms() for _, fr, _ in index.get(t))
    if inverted_tokens != tokens:
        raise InvertedIndexError(
            f"token total mismatch: forward {tokens}, inverted {inverted_tokens}")
    return docs, tokens

def run(index_dir: Path) -> Path:
    forward_path = index_dir / "forward_index.jsonl"
    if not forward_path.exists():
        raise InvertedIndexError(f"missing forward index: {forward_path}")
    out = index_dir / "inverted_index.jsonl"
    save(build_postings(read_forward_index(forward_path)), out)
    index = InvertedIndex.load(out)
    docs, tokens = cross_check(forward_path, index)
    print(f"inverted index: {len(index)} terms, {docs} documents, "
          f"{tokens} tokens -> {out}")
    return out

def main() -> None:
    p = argparse.ArgumentParser(description="Build the inverted index.")
    p.add_argument("--index-dir", type=Path, default=DEFAULT_DATA / "indexes")
    run(p.parse_args().index_dir)


if __name__ == "__main__":
    main()