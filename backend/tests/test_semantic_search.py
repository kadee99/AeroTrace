from pathlib import Path
import re

import numpy as np
import pytest

from app.search_engine import QueryError, SearchEngine
from app.semantic_search import (
    MODEL_LIMIT,
    SemanticExpander,
    SemanticSearch,
    VectorModelError,
    VectorTable,
    build_filtered_vectors,
)


def write_vectors(path: Path, rows: list[tuple[str, list[float]]], dimension: int) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(f"{len(rows)} {dimension}\n")
        for word, values in rows:
            stream.write(word + " " + " ".join(map(str, values)) + "\n")


def make_model(tmp_path, rows):
    source, output = tmp_path / "source.vec", tmp_path / "filtered.npz"
    write_vectors(source, rows, len(rows[0][1]))
    build_filtered_vectors(source, [word for word, _ in rows], output,
                           expected_dimension=len(rows[0][1]))
    return VectorTable.load(output, expected_dimension=len(rows[0][1]))


def test_filters_source_to_lexicon_and_normalizes(tmp_path):
    source, output = tmp_path / "source.vec", tmp_path / "filtered.npz"
    write_vectors(source, [("engine", [3, 4, 0]), ("other", [1, 0, 0])], 3)
    stats = build_filtered_vectors(source, ["engine", "absent"], output, expected_dimension=3)
    model = VectorTable.load(output, expected_dimension=3)
    assert stats == {"source_vectors": 2, "lexicon_terms": 2, "retained_terms": 1,
                     "missing_terms": 1, "dimension": 3}
    assert model.index("engine") == 0
    assert model.index("absent") is None
    assert np.linalg.norm(model.vectors[0]) == pytest.approx(1.0)


def test_rejects_bad_source_and_keeps_old_model_on_failed_build(tmp_path):
    source, output = tmp_path / "bad.vec", tmp_path / "filtered.npz"
    output.write_bytes(b"old")
    write_vectors(source, [("engine", [0.0, 0.0])], 2)
    with pytest.raises(VectorModelError, match="zero vector"):
        build_filtered_vectors(source, ["engine"], output, expected_dimension=2)
    assert output.read_bytes() == b"old"
    source.write_text("2 2\nengine 1 0\n", encoding="utf-8")
    with pytest.raises(VectorModelError, match="declares 2"):
        build_filtered_vectors(source, ["engine"], output, expected_dimension=2)
    with pytest.raises(VectorModelError, match="max_terms"):
        VectorTable.load(output, expected_dimension=2, max_terms=MODEL_LIMIT + 1)


def test_expansion_known_cosine_threshold_order_and_oov(tmp_path):
    model = make_model(tmp_path, [
        ("engine", [1, 0, 0]), ("motor", [0.8, 0.6, 0]),
        ("turbofan", [0.6, 0.8, 0]), ("remote", [-1, 0, 0]),
    ])
    expander = SemanticExpander(model, max_alternatives=2, min_similarity=0.55)
    assert expander.expand(["engine", "unknown"]) == {
        "engine": [("engine", 1.0), ("motor", pytest.approx(0.8)),
                   ("turbofan", pytest.approx(0.6))],
        "unknown": [("unknown", 1.0)],
    }
    assert SemanticExpander(model, min_similarity=0.79).expand(["engine"]) == {
        "engine": [("engine", 1.0), ("motor", pytest.approx(0.8))]
    }


class Lexicon:
    terms = ["engine", "issue", "motor", "problem"]

    def __init__(self):
        self.ids = {term: index for index, term in enumerate(self.terms)}

    def get_id(self, term):
        return self.ids.get(term)


class Postings:
    def __init__(self):
        self.rows = {
            0: [(1, 1, [0]), (2, 1, [0])],
            1: [(1, 1, [1]), (3, 1, [1])],
            2: [(3, 1, [0])],
            3: [(4, 1, [0])],
        }

    def doc_freq(self, term_id):
        return len(self.rows.get(term_id, []))

    def get_many(self, term_ids):
        return {term_id: self.rows.get(term_id, []) for term_id in term_ids}


class Documents:
    records = {
        1: {"doc_id": 1, "acn": "ASRS-1", "synopsis": "Engine issue",
            "narrative_1": "Engine issue.", "token_count": 2, "metadata": {}},
        2: {"doc_id": 2, "acn": "ASRS-2", "synopsis": "Engine only",
            "narrative_1": "Engine only.", "token_count": 1, "metadata": {}},
        3: {"doc_id": 3, "acn": "ASRS-3", "synopsis": "Motor issue",
            "narrative_1": "Motor issue.", "token_count": 2, "metadata": {}},
        4: {"doc_id": 4, "acn": "ASRS-4", "synopsis": "Problem",
            "narrative_1": "Problem.", "token_count": 1, "metadata": {}},
    }

    def metadata(self, doc_id):
        record = self.records.get(doc_id)
        return None if record is None else {"token_count": record["token_count"]}

    def get(self, doc_id):
        return self.records.get(doc_id)


def normalize(query):
    return re.findall(r"[a-z0-9]+", query.lower())


def test_semantic_or_alternatives_and_and_concepts_preserves_exact_search():
    lexicon, postings, documents = Lexicon(), Postings(), Documents()
    vectors = np.asarray([
        [1.0, 0.0, 0.0], [0.0, 0.0, 1.0],
        [0.8, 0.6, 0.0], [0.0, 0.0, -1.0],
    ], dtype=np.float32)
    table = VectorTable(np.asarray(lexicon.terms), vectors)
    expander = SemanticExpander(table, min_similarity=0.55)
    semantic = SemanticSearch(lexicon, postings, documents, normalize_query=normalize, expander=expander)
    exact = SearchEngine(lexicon, postings, documents, normalize_query=normalize)

    result = semantic.search("motor issue")
    exact_result = exact.search("motor issue")
    assert result["mode"] == "semantic"
    assert {row["doc_id"] for row in result["results"]} == {1, 3}
    assert {row["doc_id"] for row in exact_result["results"]} == {3}
    assert next(row for row in result["results"] if row["doc_id"] == 1)["expanded_terms"] == ["engine"]


def test_semantic_rejects_overlong_concept_query():
    lexicon, postings, documents = Lexicon(), Postings(), Documents()
    vectors = VectorTable(np.asarray(lexicon.terms), np.eye(4, dtype=np.float32))
    semantic = SemanticSearch(
        lexicon, postings, documents, normalize_query=normalize,
        expander=SemanticExpander(vectors),
    )
    with pytest.raises(QueryError, match="at most five"):
        semantic.search("a b c d e f")
