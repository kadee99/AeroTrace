"""Tests proving the synthetic fixtures and existing index loader agree."""
from __future__ import annotations

import json

import pytest

from app.inverted_index import InvertedIndex
from barrel_fixtures import (
    DOCS, EXPECTED, MISSING_TERMS, OVERSIZED_TERM, TARGETS,
    derive_from_docs, record_bytes, record_sizes, write_empty_index,
    write_inverted_index,
)

def test_expected_postings_are_derived_from_documents():
    assert EXPECTED == derive_from_docs()
    assert OVERSIZED_TERM in EXPECTED
    assert max(len(p[2]) for p in EXPECTED[OVERSIZED_TERM]) == 30
    assert 0 in EXPECTED
    assert any(
        30 in positions
        for postings in EXPECTED.values()
        for _, _, positions in postings
    )

def test_fixture_has_boundary_and_missing_term_coverage():
    sizes = record_sizes()
    assert all(size > 0 for size in sizes.values())
    assert TARGETS["tiny"] < sizes[OVERSIZED_TERM]
    assert TARGETS["large"] > sum(sizes.values())
    assert MISSING_TERMS
    assert len(DOCS) >= 5

def test_serialization_is_deterministic():
    for term, postings in EXPECTED.items():
        assert record_bytes(term, postings) == record_bytes(term, postings)

def test_existing_inverted_index_loader_matches_fixture(tmp_path):
    source = write_inverted_index(tmp_path / "inverted_index.jsonl")
    index = InvertedIndex.load(source)
    assert index.terms() == sorted(EXPECTED)
    for term, postings in EXPECTED.items():
        assert index.get(term) == postings
        assert index.doc_freq(term) == len(postings)
    for term in MISSING_TERMS:
        assert index.get(term) == []
        assert index.doc_freq(term) == 0

def test_hand_checked_postings():
    # Term 0 occurs at position 0 in documents 1, 2 and 5.
    assert EXPECTED[0] == [(1, 1, [0]), (2, 1, [0]), (5, 1, [0])]
    # Term 20 is deliberately repeated in document 1.
    assert EXPECTED[20] == [(1, 30, list(range(3, 33)))]

def test_empty_index_loads(tmp_path):
    source = write_empty_index(tmp_path / "empty.jsonl")
    index = InvertedIndex.load(source)
    assert index.terms() == []

@pytest.mark.parametrize("raw", [
    b'{"term_id":1,"postings":[[1,1,[0]]]}\n{"term_id":0,"postings":[[1,1,[0]]]}\n',
    b'{"term_id":0,"postings":[[1,1,[0]]]}\n{"term_id":0,"postings":[[2,1,[0]]]}\n',
    b'{"term_id":0,"postings":[[1,2,[0]]]}\n',
    b'{"term_id":0,"postings":[[1,0,[]]]}\n',
    b'{"term_id":0,"postings":[[1,2,[2,1]]]}\n',
    b'{"term_id":0,"postings":[[2,1,[0]],[1,1,[0]]]}\n',
    b'{"term_id":-1,"postings":[[1,1,[0]]]}\n',
    b'{"term_id":true,"postings":[[1,1,[0]]]}\n',
    b'not json\n',
])

def test_existing_loader_rejects_malformed_input(tmp_path, raw):
    source = tmp_path / "bad.jsonl"
    source.write_bytes(raw)
    with pytest.raises(Exception):
        InvertedIndex.load(source)