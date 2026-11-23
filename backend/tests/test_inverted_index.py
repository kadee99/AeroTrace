import json
from pathlib import Path

import pytest

from app.build_indexes import build_all
from app.forward_index import read_forward_index
from app.inverted_index import (
    InvertedIndex,
    InvertedIndexError,
    cross_check,
)
from app.lexicon import Lexicon

TINY = {
    "train": [
        {"doc_id": 0, "acn": "1", "split": "train",
         "tokens": "fuel leak fuel engine fuel"},
        {"doc_id": 1, "acn": "2", "split": "train",
         "tokens": "engine fire engine"},
    ],
    "validation": [
        {"doc_id": 2, "acn": "3", "split": "validation", "tokens": ""},
    ],
    "test": [
        {"doc_id": 3, "acn": "4", "split": "test", "tokens": "fire fuel"},
    ],
}

@pytest.fixture
def processed(tmp_path):
    d = tmp_path / "processed"
    d.mkdir()
    for split, docs in TINY.items():
        (d / f"{split}_processed.jsonl").write_text(
            "".join(json.dumps(x) + "\n" for x in docs), encoding="utf-8")
    return d

@pytest.fixture
def built(processed, tmp_path):
    idx = tmp_path / "idx"
    build_all(processed, idx)
    return idx

def naive_positions():
    """word -> {doc_id: [positions]} by scanning the tokens directly."""
    out = {}
    for docs in TINY.values():
        for doc in docs:
            for pos, word in enumerate(doc["tokens"].split()):
                out.setdefault(word, {}).setdefault(doc["doc_id"], []).append(pos)
    return out

def test_matches_naive_baseline(built):
    lex = Lexicon.load(built / "lexicon.json")
    inv = InvertedIndex.load(built / "inverted_index.jsonl")
    expected = naive_positions()
    assert len(inv) == len(expected)
    for word, docs in expected.items():
        got = {d: (fr, p) for d, fr, p in inv.lookup(word, lex)}
        assert got == {d: (len(p), p) for d, p in docs.items()}

def test_repeated_term_frequency_and_positions(built):
    lex = Lexicon.load(built / "lexicon.json")
    inv = InvertedIndex.load(built / "inverted_index.jsonl")
    assert inv.lookup("fuel", lex) == [(0, 3, [0, 2, 4]), (3, 1, [1])]
    assert inv.lookup("engine", lex) == [(0, 1, [3]), (1, 2, [0, 2])]

def test_unknown_word_and_empty_document(built):
    lex = Lexicon.load(built / "lexicon.json")
    inv = InvertedIndex.load(built / "inverted_index.jsonl")
    assert inv.lookup("nonexistent", lex) == []
    assert all(d != 2 for t in inv.terms() for d, _, _ in inv.get(t))

def test_ids_stable_across_files_and_rebuild(processed, tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    build_all(processed, a)
    build_all(processed, b)
    for name in ("lexicon.json", "forward_index.jsonl", "inverted_index.jsonl"):
        assert (a / name).read_bytes() == (b / name).read_bytes()
    lex = Lexicon.load(a / "lexicon.json")
    inv = InvertedIndex.load(a / "inverted_index.jsonl")
    fwd_terms = {t for r in read_forward_index(a / "forward_index.jsonl")
                 for t in r["terms"]}
    assert set(inv.terms()) == fwd_terms
    assert all(lex.get_term(t) for t in fwd_terms)

def test_cross_check_counts(built):
    inv = InvertedIndex.load(built / "inverted_index.jsonl")
    docs, tokens = cross_check(built / "forward_index.jsonl", inv)
    assert docs == 4
    assert tokens == 10

def test_cross_check_rejects_position_beyond_length(built, tmp_path):
    inv = InvertedIndex.load(built / "inverted_index.jsonl")
    lines = (built / "forward_index.jsonl").read_text().splitlines()
    rec = json.loads(lines[0])
    rec["length"] = 2            # doc 0 really has 5 tokens
    lines[0] = json.dumps(rec)
    bad = tmp_path / "bad_forward.jsonl"
    bad.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(InvertedIndexError):
        cross_check(bad, inv)

BAD_LINES = [
    '{"term_id":1,"postings":[[0,5,[0,2]]]}',  # wrong frequency
    '{"term_id":1,"postings":[[3,1,[0]],[1,1,[2]]]}',  # doc ids not ascending
    '{"term_id":1,"postings":[[0,2,[-1,0]]]}',  # negative position
    '{"term_id":1,"postings":[[0,"3",[0,2,4]]]}',  # frequency wrong type
    '{"term_id":true,"postings":[[0,1,[0]]]}',  # bool term id
    '{"term_id":1,"postings":[[0,2,[2,0]]]}',  # positions unsorted
    '{"term_id":1,"postings":[[0,2,[0,0]]]}',  # duplicate positions
    '{"term_id":1,"postings":[[0,0,[]]]}',   # empty posting
    '{"term_id":1,"postings":[[0,1,[0]]]}\n{"term_id":1,"postings":[[1,1,[0]]]}',  # duplicate term
    '{"term_id":2,"postings":[[0,1,[0]]]}\n{"term_id":1,"postings":[[1,1,[0]]]}',  # term ids descending
    "not json",
]

@pytest.mark.parametrize("content", BAD_LINES)
def test_loader_rejects_corrupt_file(tmp_path, content):
    p = tmp_path / "bad.jsonl"
    p.write_text(content + "\n", encoding="utf-8")
    with pytest.raises(InvertedIndexError):
        InvertedIndex.load(p)