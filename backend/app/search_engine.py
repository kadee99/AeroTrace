"""Exact AND retrieval and explainable ranking over a consistent index snapshot.

No FastAPI dependency, corpus-wide narrative loading, or global mutable index.
The snapshot owner supplies the same final normalization policy used at indexing.
"""
from __future__ import annotations

import heapq
import math
import re
from bisect import bisect_left
from operator import itemgetter
from functools import lru_cache
from collections import OrderedDict
from threading import Lock
from time import perf_counter
from typing import Callable, Iterable, Iterator, Protocol

Posting = tuple[int, int, list[int]]
MAX_QUERY_CHARS = 512
MAX_TERMS = 32
MAX_PAGE_SIZE = 100
MAX_PAGE = 10000
RANK_CACHE_QUERIES = 64
RANK_CACHE_ROWS = 100
_TEXT_FIELDS = ("synopsis", "narrative_1", "callback_1", "narrative_2", "callback_2")


class QueryError(ValueError):
    """Invalid or unsupported user input."""


class SearchDataError(RuntimeError):
    """The selected index snapshot is incomplete or inconsistent."""


class Vocabulary(Protocol):
    def get_id(self, term: str) -> int | None: ...


class Postings(Protocol):
    def doc_freq(self, term_id: int) -> int: ...
    def get_many(self, term_ids: Iterable[int]) -> dict[int, list[Posting]]: ...


class Documents(Protocol):
    def metadata(self, doc_id: int) -> dict | None: ...
    def get(self, doc_id: int) -> dict | None: ...


def intersect_sorted(lists: list[list[Posting]]) -> Iterator[tuple[int, list[Posting]]]:
    """Drive intersection with the shortest list; seek forward in the others.

    Lists contain strictly ascending, unique document IDs (barrel contract).
    No per-term document hash tables are created. Yield one candidate at a time.
    """
    if not lists or any(not rows for rows in lists):
        return
    if len(lists) == 1:
        for row in lists[0]:
            yield row[0], [row]
        return
    ordered = sorted(lists, key=len)
    others = ordered[1:]
    doc_key = itemgetter(0)
    cursors = [0] * len(others)
    for anchor in ordered[0]:
        doc_id = anchor[0]
        hits = [anchor]
        for i, rows in enumerate(others):
            pos = bisect_left(rows, doc_id, lo=cursors[i], key=doc_key)
            cursors[i] = pos
            if pos == len(rows):
                return
            if rows[pos][0] != doc_id:
                break
            hits.append(rows[pos])
        else:
            yield doc_id, hits


def _meta(record: dict) -> dict:
    nested = record.get("metadata")
    return {**record, **nested} if isinstance(nested, dict) else record


def _date(meta: dict) -> tuple[int, int] | None:
    year, month = meta.get("year"), meta.get("month")
    if type(year) is not int or type(month) is not int:
        raw = meta.get("date")
        if not isinstance(raw, str) or not re.fullmatch(r"[0-9]{6}", raw):
            return None
        year, month = int(raw[:4]), int(raw[4:])
    return (year, month) if 1976 <= year <= 2100 and 1 <= month <= 12 else None


def _categories(meta: dict) -> list[str]:
    primary = meta.get("primary_problem")
    anomalies = meta.get("anomalies")
    values = [primary] if isinstance(primary, str) and primary.strip() else []
    if isinstance(anomalies, list):
        values.extend(v for v in anomalies if isinstance(v, str) and v.strip())
    return values


@lru_cache(maxsize=4096)
def _category_tokens(categories: tuple[str, ...]) -> frozenset[str]:
    """Cache only small category labels, never documents or posting lists."""
    return frozenset(re.findall(r"[a-z0-9]+", " ".join(categories).lower()))


def ranking_signals(hits: list[Posting], metadata: dict,
                    query_terms: set[str]) -> dict[str, float]:
    """Bounded signals in [0,1], using actual indexed token positions.

    Frequency saturates and is length-adjusted; first occurrence gives an
    early-position signal. Proximity uses the span of first occurrences,
    not a phrase-match requirement or a minimum-window algorithm.
    Category is normalized ASCII word overlap, not a favored category.
    Date is a small, deterministic recency prior over the ASRS year range.
    Missing date/category contributes zero (no bonus).
    """
    meta = _meta(metadata)
    length = metadata.get("token_count", meta.get("token_count"))
    if type(length) is not int or length <= 0:
        raise SearchDataError("missing or invalid document token_count")
    if len(hits) == 1:
        _, tf, positions = hits[0]
        freq = tf / (tf + 1 + length / 200)
        positional = 1 / (1 + positions[0] / 20)
    else:
        freq = sum(tf / (tf + 1 + length / 200) for _, tf, _ in hits) / len(hits)
        first = [positions[0] for _, _, positions in hits]
        early = sum(1 / (1 + position / 20) for position in first) / len(first)
        span = max(first) - min(first)
        proximity = 1 / (1 + max(0, span - len(first) + 1) / 10)
        positional = (early + proximity) / 2
    category_tokens = _category_tokens(tuple(_categories(meta)))
    category = len(query_terms & category_tokens) / len(query_terms)
    date = _date(meta)
    recency = 0.0 if date is None else ((date[0] - 1976) * 12 + date[1]) / (125 * 12)
    return {"frequency": freq, "position": positional, "category": category, "date": recency}


def rank_score(signals: dict[str, float]) -> float:
    return (0.70 * signals["frequency"] + 0.15 * signals["position"]
            + 0.10 * signals["category"] + 0.05 * signals["date"])


def _snippet(doc: dict, terms: list[str], size: int = 240) -> str:
    # Plain text only; the UI must render it as text, never injected HTML.
    texts = [" ".join(doc[k].split()) for k in _TEXT_FIELDS
             if isinstance(doc.get(k), str) and doc[k].strip()]
    if not texts:
        return ""
    pattern = re.compile(r"\b(?:" + "|".join(re.escape(t) for t in terms) + r")\b",
                         re.IGNORECASE)
    for value in texts:
        match = pattern.search(value)
        if match:
            start = max(0, match.start() - 70)
            end = min(len(value), start + size)
            return ("…" if start else "") + value[start:end] + ("…" if end < len(value) else "")
    return texts[0][:size] + ("…" if len(texts[0]) > size else "")


class SearchEngine:
    """A query engine for one immutable generation supplied by its caller."""

    def __init__(self, lexicon: Vocabulary, postings: Postings, documents: Documents,
                 *, normalize_query: Callable[[str], list[str]]):
        self.lexicon = lexicon
        self.postings = postings
        self.documents = documents
        self.normalize_query = normalize_query
        # Only ranked IDs/scores for this immutable generation, never report text.
        self._rank_cache: OrderedDict[tuple[str, ...], tuple[int, tuple[tuple[float, int], ...]]] = OrderedDict()
        self._rank_lock = Lock()

    def search(self, query: str, *, page: int = 1, page_size: int = 20) -> dict:
        started = perf_counter()
        if not isinstance(query, str) or not query.strip() or len(query) > MAX_QUERY_CHARS:
            raise QueryError("query must contain 1–512 characters")
        if (type(page) is not int or not 1 <= page <= MAX_PAGE
                or type(page_size) is not int or not 1 <= page_size <= MAX_PAGE_SIZE):
            raise QueryError("invalid page or page_size")
        try:
            tokens = self.normalize_query(query)
        except ValueError as exc:
            raise QueryError(str(exc)) from exc
        if (not isinstance(tokens, list) or not tokens or len(tokens) > MAX_TERMS
                or any(not isinstance(t, str) or not t or any(c.isspace() for c in t)
                       for t in tokens)):
            raise QueryError("query must normalize to 1–32 valid terms")
        terms = list(dict.fromkeys(tokens))
        offset = (page - 1) * page_size

        def response(total: int, results: list[dict]) -> dict:
            return {"query": query, "mode": "exact", "total": total, "page": page,
                    "page_size": page_size, "elapsed_ms": (perf_counter() - started) * 1000,
                    "results": results}

        key = tuple(sorted(terms))
        capacity = offset + page_size
        cached = None
        if capacity <= RANK_CACHE_ROWS:
            with self._rank_lock:
                cached = self._rank_cache.get(key)
                if cached is not None:
                    self._rank_cache.move_to_end(key)
        if cached is None:
            total, ordered = self._rank(terms, max(capacity, RANK_CACHE_ROWS)
                                        if capacity <= RANK_CACHE_ROWS else capacity)
            if capacity <= RANK_CACHE_ROWS:
                with self._rank_lock:
                    self._rank_cache[key] = (total, ordered)
                    self._rank_cache.move_to_end(key)
                    if len(self._rank_cache) > RANK_CACHE_QUERIES:
                        self._rank_cache.popitem(last=False)
        else:
            total, ordered = cached

        results = []
        for score, negative_id in ordered[offset:offset + page_size]:
            doc_id = -negative_id
            doc = self.documents.get(doc_id)
            if doc is None or doc.get("doc_id") != doc_id:
                raise SearchDataError(f"missing or mismatched record for document {doc_id}")
            meta = _meta(doc)
            date = _date(meta)
            categories = _categories(meta)
            title = doc.get("synopsis")
            results.append({
                "doc_id": doc_id,
                "acn": str(doc.get("acn", "")),
                "title": title.strip()[:180] if isinstance(title, str) and title.strip()
                         else f"Incident report {doc_id}",
                "snippet": _snippet(doc, terms),
                "date": f"{date[0]:04d}-{date[1]:02d}" if date else None,
                "category": categories[0] if categories else None,
                "score": score,
                "matched_terms": terms.copy(),
            })
        return response(total, results)

    def _rank(self, terms: list[str], capacity: int) -> tuple[int, tuple[tuple[float, int], ...]]:
        # An unknown required term cannot match; never drop it or fall back to OR.
        ids = [self.lexicon.get_id(term) for term in terms]
        if any(term_id is None for term_id in ids):
            return 0, ()
        unique_ids = list(dict.fromkeys(ids))
        dfs = {term_id: self.postings.doc_freq(term_id) for term_id in unique_ids}
        if any(df == 0 for df in dfs.values()):
            return response(0, [])
        unique_ids.sort(key=dfs.__getitem__)
        by_term = self.postings.get_many(unique_ids)
        if any(term_id not in by_term or len(by_term[term_id]) != dfs[term_id]
               for term_id in unique_ids):
            raise SearchDataError("posting count differs from snapshot metadata")

        # Keep only the best offset+page_size candidates, not all result text.
        best: list[tuple[float, int]] = []
        total = 0
        query_terms = set(terms)
        for doc_id, hits in intersect_sorted([by_term[t] for t in unique_ids]):
            metadata = self.documents.metadata(doc_id)
            if metadata is None:
                raise SearchDataError(f"missing metadata for document {doc_id}")
            score = rank_score(ranking_signals(hits, metadata, query_terms))
            if not math.isfinite(score):
                raise SearchDataError("non-finite rank score")
            item = (score, -doc_id)
            total += 1
            if len(best) < capacity:
                heapq.heappush(best, item)
            elif item > best[0]:
                heapq.heapreplace(best, item)

        return total, tuple(sorted(best, reverse=True))
