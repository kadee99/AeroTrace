"""Memory-bounded FastText vector preparation and semantic retrieval."""
from __future__ import annotations

import math
import os
import tempfile
from bisect import bisect_left
from functools import lru_cache
from operator import itemgetter
from pathlib import Path
from typing import Callable, Iterable, Protocol

import numpy as np

from app.barrels import BarrelError, Posting
from app.search_engine import (
    MAX_PAGE,
    MAX_PAGE_SIZE,
    MAX_QUERY_CHARS,
    MAX_TERMS,
    QueryError,
    SearchDataError,
    SearchEngine,
)

MODEL_FORMAT = "aerotrace-fasttext-vectors"
MODEL_VERSION = 1
MODEL_DIMENSION = 300
MODEL_LIMIT = 100_000
MODEL_SOURCE = "https://fasttext.cc/docs/en/english-vectors.html"
MODEL_LICENSE = "CC-BY-SA-3.0"


class VectorModelError(ValueError):
    """A local vector source or filtered vector model is invalid."""


def _check_term_limit(max_terms: int) -> None:
    if type(max_terms) is not int or not 1 <= max_terms <= MODEL_LIMIT:
        raise VectorModelError(f"max_terms must be between 1 and {MODEL_LIMIT:,}")


class VectorTable:
    """Normalized vectors for a bounded subset of the corpus vocabulary."""

    def __init__(self, terms: np.ndarray, vectors: np.ndarray):
        self.terms = terms
        self.vectors = vectors
        self._indices = {term: index for index, term in enumerate(terms.tolist())}

    def index(self, term: str) -> int | None:
        return self._indices.get(term)

    @classmethod
    def load(
        cls,
        path: Path,
        *,
        expected_dimension: int = MODEL_DIMENSION,
        max_terms: int = MODEL_LIMIT,
    ) -> "VectorTable":
        _check_term_limit(max_terms)
        if type(expected_dimension) is not int or expected_dimension <= 0:
            raise VectorModelError("expected_dimension must be a positive integer")
        try:
            with np.load(path, allow_pickle=False) as saved:
                model_format = str(saved["format"].item())
                version = int(saved["version"].item())
                dimension = int(saved["dimension"].item())
                source = str(saved["source"].item())
                license_name = str(saved["license"].item())
                terms = saved["terms"].copy()
                vectors = saved["vectors"].copy()
        except (OSError, ValueError, KeyError) as exc:
            raise VectorModelError(f"cannot load filtered vector model: {exc}") from exc
        if model_format != MODEL_FORMAT or version != MODEL_VERSION:
            raise VectorModelError("unsupported filtered vector model format or version")
        if source != MODEL_SOURCE or license_name != MODEL_LICENSE:
            raise VectorModelError("vector source or license does not match the documented model")
        if dimension != expected_dimension:
            raise VectorModelError(f"expected {expected_dimension}-dimensional vectors")
        if (terms.ndim != 1 or terms.dtype.kind != "U"
                or vectors.shape != (len(terms), dimension)
                or len(terms) == 0 or len(terms) > max_terms):
            raise VectorModelError("filtered vector model has an invalid shape or vocabulary size")
        if terms.tolist() != sorted(set(terms.tolist())) or any(not term for term in terms):
            raise VectorModelError("filtered vector terms must be unique and sorted")
        if not np.isfinite(vectors).all():
            raise VectorModelError("filtered vector model contains non-finite values")
        norms = np.linalg.norm(vectors, axis=1)
        if np.any(norms == 0) or not np.allclose(norms, 1.0, rtol=0.01, atol=0.01):
            raise VectorModelError("filtered vector rows must be normalized and non-zero")
        return cls(terms, vectors)


def build_filtered_vectors(
    source_path: Path,
    lexicon_terms: Iterable[str],
    output_path: Path,
    *,
    expected_dimension: int = MODEL_DIMENSION,
    max_terms: int = MODEL_LIMIT,
) -> dict[str, int]:
    """Stream FastText text vectors and persist only lexicon terms."""
    source_path, output_path = Path(source_path), Path(output_path)
    terms = sorted(set(lexicon_terms))
    _check_term_limit(max_terms)
    if not source_path.is_file():
        raise VectorModelError(f"vector source does not exist: {source_path}")
    if type(expected_dimension) is not int or expected_dimension <= 0:
        raise VectorModelError("expected_dimension must be a positive integer")
    if len(terms) > max_terms:
        raise VectorModelError(f"lexicon exceeds the {max_terms:,}-term vector limit")
    if not terms or any(not isinstance(term, str) or not term for term in terms):
        raise VectorModelError("lexicon terms must be non-empty strings")

    indexes = {term: index for index, term in enumerate(terms)}
    vectors = np.zeros((len(terms), expected_dimension), dtype=np.float32)
    found = np.zeros(len(terms), dtype=np.bool_)
    try:
        with source_path.open(encoding="utf-8", newline="") as source:
            header = source.readline().split()
            if len(header) != 2 or not all(value.isdecimal() for value in header):
                raise VectorModelError("FastText source must start with '<count> <dimension>'")
            source_count, source_dimension = map(int, header)
            if source_dimension != expected_dimension:
                raise VectorModelError(
                    f"source has {source_dimension} dimensions, expected {expected_dimension}"
                )
            lines_read = 0
            for line_number, line in enumerate(source, 2):
                lines_read += 1
                word, separator, values = line.rstrip("\r\n").partition(" ")
                index = indexes.get(word)
                if index is None:
                    continue
                if not separator or found[index]:
                    raise VectorModelError(f"duplicate or malformed vector for {word!r}")
                vector = np.fromstring(values, dtype=np.float32, sep=" ")
                if vector.shape != (expected_dimension,) or not np.isfinite(vector).all():
                    raise VectorModelError(f"invalid vector at line {line_number}")
                norm = float(np.linalg.norm(vector))
                if norm == 0:
                    raise VectorModelError(f"zero vector at line {line_number}")
                vectors[index] = vector / norm
                found[index] = True
            if lines_read != source_count:
                raise VectorModelError(
                    f"source declares {source_count} vectors but contains {lines_read}"
                )
    except UnicodeDecodeError as exc:
        raise VectorModelError(f"vector source is not valid UTF-8: {exc}") from exc

    kept_terms = np.asarray([term for term, present in zip(terms, found) if present], dtype=np.str_)
    kept_vectors = vectors[found]
    if not len(kept_terms):
        raise VectorModelError("no lexicon terms were found in the vector source")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", prefix=f".{output_path.name}.", suffix=".tmp",
            dir=output_path.parent, delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            np.savez(
                temporary,
                format=np.asarray(MODEL_FORMAT),
                version=np.asarray(MODEL_VERSION, dtype=np.int64),
                dimension=np.asarray(expected_dimension, dtype=np.int64),
                source=np.asarray(MODEL_SOURCE),
                license=np.asarray(MODEL_LICENSE),
                terms=kept_terms,
                vectors=kept_vectors,
            )
        os.replace(temporary_path, output_path)
        temporary_path = None
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    return {
        "source_vectors": source_count,
        "lexicon_terms": len(terms),
        "retained_terms": len(kept_terms),
        "missing_terms": len(terms) - len(kept_terms),
        "dimension": expected_dimension,
    }


class SemanticExpander:
    """Keep the original term and return bounded deterministic cosine neighbors."""

    def __init__(
        self,
        vectors: VectorTable,
        *,
        max_alternatives: int = 2,
        min_similarity: float = 0.55,
    ):
        if type(max_alternatives) is not int or not 0 <= max_alternatives <= 10:
            raise ValueError("max_alternatives must be an integer from 0 to 10")
        if (not isinstance(min_similarity, (int, float))
                or isinstance(min_similarity, bool)
                or not math.isfinite(min_similarity)
                or not -1.0 <= min_similarity <= 1.0):
            raise ValueError("min_similarity must be finite and between -1 and 1")
        self.vectors = vectors
        self.max_alternatives = max_alternatives
        self.min_similarity = float(min_similarity)

    def expand(self, tokens: list[str]) -> dict[str, list[tuple[str, float]]]:
        if (not isinstance(tokens, list) or not tokens or len(tokens) > 32
                or any(not isinstance(token, str) or not token
                       or any(char.isspace() for char in token) for token in tokens)):
            raise ValueError("tokens must contain 1–32 non-empty normalized terms")
        return {token: list(self._neighbors(token)) for token in dict.fromkeys(tokens)}

    @lru_cache(maxsize=4096)
    def _neighbors(self, token: str) -> tuple[tuple[str, float], ...]:
        index = self.vectors.index(token)
        if index is None or self.max_alternatives == 0:
            return ((token, 1.0),)
        scores = np.clip(self.vectors.vectors @ self.vectors.vectors[index], -1.0, 1.0)
        eligible = np.flatnonzero(scores >= self.min_similarity)
        eligible = eligible[eligible != index]
        if not len(eligible):
            return ((token, 1.0),)
        ordered = sorted(
            eligible.tolist(),
            key=lambda candidate: (-float(scores[candidate]), self.vectors.terms[candidate]),
        )[:self.max_alternatives]
        return ((token, 1.0),) + tuple(
            (str(self.vectors.terms[candidate]), float(scores[candidate]))
            for candidate in ordered
        )


class _Vocabulary(Protocol):
    def get_id(self, term: str) -> int | None: ...


class _GroupVocabulary:
    def __init__(self, groups: list[str]):
        self._ids = {term: index for index, term in enumerate(groups)}

    def get_id(self, term: str) -> int | None:
        return self._ids.get(term)


class _GroupPostings:
    def __init__(self, lexicon, postings, groups: dict[str, list[tuple[str, float]]]):
        self._postings = postings
        self._groups = {
            group_id: tuple((term, term_id) for term, _ in groups[word]
                            if (term_id := lexicon.get_id(term)) is not None)
            for group_id, word in enumerate(groups)
        }
        self._group_words = {group_id: word for group_id, word in enumerate(groups)}
        self._loaded = False
        self._by_term: dict[int, list[Posting]] = {}
        self._by_group: dict[int, list[Posting]] = {}

    def _load(self) -> None:
        if self._loaded:
            return
        term_ids = sorted({term_id for terms in self._groups.values() for _, term_id in terms})
        try:
            self._by_term = self._postings.get_many(term_ids)
        except BarrelError as exc:
            raise SearchDataError("posting reader failed during semantic search") from exc
        if any(term_id not in self._by_term for term_id in term_ids):
            raise SearchDataError("posting reader omitted a requested semantic term")
        for group_id, alternatives in self._groups.items():
            by_doc: dict[int, list[int]] = {}
            for _, term_id in alternatives:
                for doc_id, _, positions in self._by_term[term_id]:
                    by_doc.setdefault(doc_id, []).extend(positions)
            rows = []
            for doc_id, positions in sorted(by_doc.items()):
                unique_positions = sorted(set(positions))
                rows.append((doc_id, len(unique_positions), unique_positions))
            self._by_group[group_id] = rows
        self._loaded = True

    def doc_freq(self, term_id: int) -> int:
        self._load()
        if term_id not in self._by_group:
            raise SearchDataError("unknown semantic query group")
        return len(self._by_group[term_id])

    def get_many(self, term_ids: Iterable[int]) -> dict[int, list[Posting]]:
        self._load()
        requested = list(dict.fromkeys(term_ids))
        if any(term_id not in self._by_group for term_id in requested):
            raise SearchDataError("unknown semantic query group")
        return {term_id: self._by_group[term_id] for term_id in requested}

    def expanded_terms_for_doc(self, doc_id: int) -> list[str]:
        self._load()
        expanded = []
        for group_id, alternatives in self._groups.items():
            original = self._group_words[group_id]
            for term, term_id in alternatives:
                if term == original:
                    continue
                rows = self._by_term[term_id]
                position = bisect_left(rows, doc_id, key=itemgetter(0))
                if position < len(rows) and rows[position][0] == doc_id:
                    expanded.append(term)
        return list(dict.fromkeys(expanded))


class SemanticSearch:
    """OR across each concept's alternatives, AND between original concepts."""

    def __init__(self, lexicon, postings, documents, *, normalize_query: Callable[[str], list[str]],
                 expander: SemanticExpander):
        self.lexicon = lexicon
        self.postings = postings
        self.documents = documents
        self.normalize_query = normalize_query
        self.expander = expander

    def search(self, query: str, *, page: int = 1, page_size: int = 20) -> dict:
        if not isinstance(query, str) or not query.strip() or len(query) > MAX_QUERY_CHARS:
            raise QueryError(f"query must contain 1–{MAX_QUERY_CHARS} characters")
        if (type(page) is not int or not 1 <= page <= MAX_PAGE
                or type(page_size) is not int or not 1 <= page_size <= MAX_PAGE_SIZE):
            raise QueryError("invalid page or page_size")
        try:
            tokens = self.normalize_query(query)
        except ValueError as exc:
            raise QueryError(str(exc)) from exc
        if (not isinstance(tokens, list) or not tokens or len(tokens) > MAX_TERMS
                or any(not isinstance(token, str) or not token
                       or any(char.isspace() for char in token) for token in tokens)):
            raise QueryError("query must normalize to 1–32 valid terms")
        tokens = list(dict.fromkeys(tokens))
        if len(tokens) > 5:
            raise QueryError("semantic mode accepts at most five normalized terms")

        groups = self.expander.expand(tokens)
        grouped_postings = _GroupPostings(self.lexicon, self.postings, groups)
        engine = SearchEngine(
            _GroupVocabulary(list(groups)),
            grouped_postings,
            self.documents,
            normalize_query=lambda _: tokens,
        )
        result = engine.search(query, page=page, page_size=page_size)
        result["mode"] = "semantic"
        for row in result["results"]:
            row["expanded_terms"] = grouped_postings.expanded_terms_for_doc(row["doc_id"])
        return result
