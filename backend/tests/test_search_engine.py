"""Independent exact-search tests using a real lexicon and disk barrels.

The normalizer and document catalog are deliberately small fixture adapters,
not replacements for the production modules assigned in #33.
"""
from __future__ import annotations

import json
import re

import pytest

from app.barrels import BarrelIndex, build_barrels
from app.lexicon import Lexicon
from app.search_engine import (
    QueryError, SearchDataError, SearchEngine, intersect_sorted, ranking_signals,
    rank_score,
)


def normalize(query):
    if "zzz" in query.lower():
        raise ValueError("unsupported placeholder")
    return re.findall(r"[a-z0-9]+", query.lower())


class Catalog:
    def __init__(self, records):
        self.records = records
        self.metadata_reads = []
        self.record_reads = []

    def metadata(self, doc_id):
        self.metadata_reads.append(doc_id)
        doc = self.records.get(doc_id)
        return None if doc is None else {
            "token_count": doc["token_count"], **doc["metadata"]
        }

    def get(self, doc_id):
        self.record_reads.append(doc_id)
        return self.records.get(doc_id)


class TrackedReader:
    def __init__(self, reader):
        self.reader = reader
        self.batches = []

    def doc_freq(self, term_id):
        return self.reader.doc_freq(term_id)

    def get_many(self, term_ids):
        ids = list(term_ids)
        self.batches.append(ids)
        return self.reader.get_many(ids)


def make_engine(tmp_path, docs):
    tmp_path.mkdir(parents=True, exist_ok=True)
    lexicon = Lexicon()
    records, inverted = {}, {}
    for doc_id, (text, date, category) in sorted(docs.items()):
        tokens = normalize(text)
        records[doc_id] = {
            "doc_id": doc_id, "acn": str(1000 + doc_id), "synopsis": text,
            "narrative_1": text, "token_count": len(tokens),
            "metadata": {"date": date, "primary_problem": category, "anomalies": []},
        }
        positions = {}
        for i, term in enumerate(tokens):
            term_id = lexicon.add_term(term)
            positions.setdefault(term_id, []).append(i)
        for term_id, offsets in positions.items():
            inverted.setdefault(term_id, []).append([doc_id, len(offsets), offsets])
    source = tmp_path / "inverted.jsonl"
    source.write_text("".join(json.dumps({"term_id": term, "postings": rows}) + "\n"
                              for term, rows in sorted(inverted.items())), encoding="utf-8")
    out = tmp_path / "barrels"
    build_barrels(source, out, target_bytes=80)
    reader = TrackedReader(BarrelIndex.open(out))
    catalog = Catalog(records)
    return SearchEngine(lexicon, reader, catalog, normalize_query=normalize)


@pytest.fixture
def engine(tmp_path):
    return make_engine(tmp_path, {
        1: ("runway and engine failure during approach", "202001", "Engine"),
        2: ("engine failure runway during approach", "202101", "Engine"),
        3: ("runway and weather", "202201", "Weather"),
        4: ("a runway and engine failure during approach", "202301", "Engine"),
        5: ("cabin pressure", "202401", "Equipment"),
    })


def ids(result):
    return {r["doc_id"] for r in result["results"]}


def test_single_word(engine):
    result = engine.search("RUNWAY!")
    assert result["total"] == 4
    assert ids(result) == {1, 2, 3, 4}
    assert result["mode"] == "exact"


def test_all_words_including_stopwords_and_one_letter(engine):
    assert ids(engine.search("runway AND engine")) == {1, 4}
    assert ids(engine.search("a runway")) == {4}
    assert ids(engine.search("runway and engine failure approach")) == {1, 4}
    assert ids(engine.search("engine runway")) == {1, 2, 4}


def test_unknown_required_term_short_circuits(engine):
    assert engine.search("runway nonexistent")["total"] == 0
    assert engine.postings.batches == []
    assert engine.documents.metadata_reads == []


def test_duplicate_query_terms_and_selective_postings(engine):
    result = engine.search("engine engine runway")
    assert ids(result) == {1, 2, 4}
    assert len(engine.postings.batches) == 1
    actual = engine.postings.batches[0]
    assert actual == [engine.lexicon.get_id("engine"), engine.lexicon.get_id("runway")]
    assert all(r["matched_terms"] == ["engine", "runway"] for r in result["results"])


def test_only_page_records_loaded(engine):
    result = engine.search("runway", page=2, page_size=1)
    assert result["total"] == 4
    assert len(result["results"]) == 1
    assert len(engine.documents.metadata_reads) == 4
    assert engine.documents.record_reads == [result["results"][0]["doc_id"]]


def test_pagination_and_out_of_range(engine):
    all_rows = engine.search("runway")["results"]
    paged = [engine.search("runway", page=i, page_size=1)["results"][0]
             for i in range(1, 5)]
    assert paged == all_rows
    empty = engine.search("runway", page=5, page_size=1)
    assert empty["results"] == [] and empty["total"] == 4


def test_response_uses_source_fields(engine):
    row = engine.search("cabin")["results"][0]
    assert row["acn"] == "1005"
    assert row["title"] == "cabin pressure"
    assert row["snippet"] == "cabin pressure"
    assert row["date"] == "2024-01"
    assert row["category"] == "Equipment"
    assert 0 <= row["score"] <= 1


@pytest.mark.parametrize("query", ["", "  ", "!!!", "x" * 513, "zzz engine", "a " * 33, None])
def test_invalid_query(engine, query):
    with pytest.raises(QueryError):
        engine.search(query)


@pytest.mark.parametrize("page,size", [(0, 20), (1, 0), (True, 20), (1, 101), (10001, 1)])
def test_invalid_pagination(engine, page, size):
    with pytest.raises(QueryError):
        engine.search("runway", page=page, page_size=size)


def test_intersection_handles_empty_and_disjoint_lists():
    assert list(intersect_sorted([])) == []
    assert list(intersect_sorted([[(1, 1, [0])], []])) == []
    assert list(intersect_sorted([[(1, 1, [0])], [(2, 1, [0])]])) == []
    rows = [[(1, 1, [0]), (3, 1, [0]), (8, 1, [0])],
            [(3, 2, [1, 2]), (8, 1, [1])], [(8, 1, [2])]]
    assert [doc_id for doc_id, _ in intersect_sorted(rows)] == [8]


def test_rank_signals_independently_affect_score():
    base = {"token_count": 100, "date": "200001", "primary_problem": "Weather"}
    query = {"engine", "failure"}

    def score(hits, metadata):
        return rank_score(ranking_signals(hits, metadata, query))

    baseline = [(1, 1, [30]), (1, 1, [60])]
    assert score([(1, 3, [30, 40, 50]), baseline[1]], base) > score(baseline, base)
    assert score([(1, 1, [1]), (1, 1, [2])], base) > score(baseline, base)
    assert score(baseline, {**base, "date": "202601"}) > score(baseline, base)
    assert score(baseline, {**base, "primary_problem": "Engine Failure"}) > score(baseline, base)
    assert score(baseline, {**base, "token_count": 200}) < score(baseline, base)


def test_equal_scores_tie_break_by_doc_id(tmp_path):
    engine = make_engine(tmp_path, {
        9: ("engine failure", "202001", "Engine"),
        2: ("engine failure", "202001", "Engine"),
    })
    assert [r["doc_id"] for r in engine.search("engine")["results"]] == [2, 9]


def test_missing_catalog_metadata_fails_not_silent(engine):
    del engine.documents.records[5]
    with pytest.raises(SearchDataError, match="missing metadata"):
        engine.search("cabin")


def test_snapshot_readers_are_independent(tmp_path):
    old = make_engine(tmp_path / "old", {1: ("engine failure", "202001", "Engine")})
    new = make_engine(tmp_path / "new", {
        1: ("engine failure", "202001", "Engine"),
        2: ("engine failure", "202601", "Engine"),
    })
    assert ids(old.search("engine failure")) == {1}
    assert ids(new.search("engine failure")) == {1, 2}
    assert ids(old.search("engine failure")) == {1}
