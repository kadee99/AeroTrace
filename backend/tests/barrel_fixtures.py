"""Small deterministic inverted-index fixtures"""
from __future__ import annotations

import json
from pathlib import Path

# Each document maps to the ordered sequence of term IDs at token positions.
DOCS = {
    1: [0, 2, 5] + [20] * 30,
    2: [0, 1, 5, 7],
    3: [1, 2, 7],
    4: [2, 5, 9],
    5: [0, 7, 9],
}

def derive_from_docs():
    """Return term_id -> [(doc_id, frequency, positions), ...]."""
    result = {}
    for doc_id, terms in sorted(DOCS.items()):
        positions_by_term = {}
        for position, term_id in enumerate(terms):
            positions_by_term.setdefault(term_id, []).append(position)
        for term_id, positions in positions_by_term.items():
            result.setdefault(term_id, []).append(
                (doc_id, len(positions), positions)
            )
    return {term: result[term] for term in sorted(result)}

EXPECTED = derive_from_docs()
MISSING_TERMS = [3, 4, 6, 8, 10, 999]
OVERSIZED_TERM = 20
TINY_TARGET = 64
SMALL_TARGET = 120
LARGE_TARGET = 1_000_000

def record_bytes(term_id, postings):
    obj = {
        "term_id": term_id,
        "postings": [
            [doc_id, frequency, positions]
            for doc_id, frequency, positions in postings
        ],
    }
    return (json.dumps(obj, separators=(",", ":")) + "\n").encode("utf-8")

def record_sizes(postings=EXPECTED):
    return {term: len(record_bytes(term, rows)) for term, rows in postings.items()}

TARGETS = {
    "tiny": TINY_TARGET,
    "small": SMALL_TARGET,
    "large": LARGE_TARGET,
}

def write_inverted_index(path, postings=EXPECTED):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as stream:
        for term_id in sorted(postings):
            stream.write(record_bytes(term_id, postings[term_id]))
    return path

def write_empty_index(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    return path