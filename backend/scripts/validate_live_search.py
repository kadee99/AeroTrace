#!/usr/bin/env python3
"""Read-only acceptance test of a running AeroTrace against its processed corpus.

Run before adding documents, against the exact same immutable snapshot as the
supplied processed splits. This validates index retrieval against indexed
tokens, not the correctness of the normalization policy itself.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import re
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

SPLITS = ("train", "validation", "test")
DEFAULT_QUERIES = (
    "runway", "engine", "runway and", "engine failure",
    "runway and engine", "runway and engine failure",
    "runway and engine failure approach", "a runway",
    "aerotracezzmissingword",
)
PAGE_SIZE = 20
MAX_RESPONSE_BYTES = 4 * 1024 * 1024


def scan_corpus(root: Path, queries: list[str]) -> dict:
    words = [set(q.split()) for q in queries]
    matches: list[dict[int, str]] = [{} for _ in queries]
    seen_ids, seen_acns = set(), set()
    split_counts, hashes, lengths = {}, {}, []
    for split in SPLITS:
        path = root / f"{split}_processed.jsonl"
        count = 0
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for line_number, raw in enumerate(stream, 1):
                digest.update(raw)
                doc = json.loads(raw)
                doc_id, acn = doc.get("doc_id"), str(doc.get("acn", ""))
                tokens = doc.get("tokens")
                narrative = doc.get("narrative_1")
                if (type(doc_id) is not int or doc_id < 0 or doc_id in seen_ids
                        or not acn or acn == "None" or acn in seen_acns
                        or not isinstance(tokens, str) or not tokens.strip()
                        or not isinstance(narrative, str) or not narrative.strip()):
                    raise ValueError(f"Invalid/duplicate processed record: {path.name}:{line_number}")
                seen_ids.add(doc_id)
                seen_acns.add(acn)
                lengths.append(len(narrative.split()))
                count += 1
                terms = set(tokens.split())
                for required, hits in zip(words, matches):
                    if required <= terms:
                        hits[doc_id] = acn
        split_counts[split] = count
        hashes[split] = digest.hexdigest()
    if not lengths:
        raise ValueError("No documents in processed corpus")
    return {"documents": len(seen_ids), "split_counts": split_counts,
            "source_sha256": hashes, "median_narrative_words": statistics.median(lengths),
            "matches": dict(zip(queries, matches))}


def http_json(base: str, path: str, timeout: float) -> dict:
    request = Request(base.rstrip("/") + path, headers={"Accept": "application/json"})
    with urlopen(request, timeout=timeout) as response:
        raw = response.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError("API response exceeds acceptance-tool size limit")
        if response.headers.get_content_type() != "application/json":
            raise ValueError("Expected JSON from live API")
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("Expected JSON object")
    return value


def check_page(value: dict, query: str, page: int, expected: dict[int, str]) -> list[tuple[float, int]]:
    if (value.get("query") != query or value.get("mode") != "exact"
            or value.get("page") != page or value.get("page_size") != PAGE_SIZE
            or type(value.get("total")) is not int or value["total"] != len(expected)):
        raise ValueError(f"Incorrect search envelope/count for {query!r}, page {page}")
    rows = value.get("results")
    if not isinstance(rows, list) or len(rows) != max(0, min(PAGE_SIZE, len(expected)-(page-1)*PAGE_SIZE)):
        raise ValueError(f"Incorrect result page size for {query!r}")
    order = []
    seen = set()
    for row in rows:
        doc_id, score = row.get("doc_id"), row.get("score")
        if (type(doc_id) is not int or doc_id not in expected or doc_id in seen
                or row.get("acn") != expected[doc_id]
                or type(score) not in (int, float) or not math.isfinite(score) or score < 0
                or not isinstance(row.get("title"), str)
                or not isinstance(row.get("snippet"), str)
                or not isinstance(row.get("matched_terms"), list)
                or set(row["matched_terms"]) != set(query.split())):
            raise ValueError(f"Invalid or duplicate result for {query!r}: {doc_id}")
        seen.add(doc_id)
        order.append((score, -doc_id))
    if order != sorted(order, reverse=True):
        raise ValueError(f"Non-deterministic ranking order for {query!r}")
    return order


def validate(base: str, corpus: dict, passes: int, timeout: float, fetch=http_json) -> dict:
    health = fetch(base, "/api/health", timeout)
    if health.get("status") != "ok" or health.get("index_ready") is not True:
        raise ValueError("API or searchable index is not ready")
    stats = fetch(base, "/api/stats", timeout)
    if (type(stats.get("document_count")) is not int
            or stats["document_count"] != corpus["documents"]):
        raise ValueError("Runtime document count does not match the audited corpus")
    groups = {}
    for query, expected in corpus["matches"].items():
        samples, baseline = [], None
        for _ in range(passes):
            started = perf_counter()
            value = fetch(base, "/api/search?" + urlencode({
                "q": query, "mode": "exact", "page": 1, "page_size": PAGE_SIZE}), timeout)
            samples.append((perf_counter() - started) * 1000)
            order = check_page(value, query, 1, expected)
            if baseline is not None and order != baseline:
                raise ValueError(f"Ranking changed between repetitions: {query!r}")
            baseline = order
        if len(expected) > PAGE_SIZE:
            second = fetch(base, "/api/search?" + urlencode({
                "q": query, "mode": "exact", "page": 2, "page_size": PAGE_SIZE}), timeout)
            following = check_page(second, query, 2, expected)
            if {doc for _, doc in baseline} & {doc for _, doc in following} or baseline[-1] < following[0]:
                raise ValueError(f"Pagination overlaps or rank order changes: {query!r}")
        if baseline:
            doc_id = -baseline[0][1]
            detail = fetch(base, f"/api/documents/{doc_id}", timeout)
            if detail.get("doc_id") != doc_id or str(detail.get("acn")) != expected[doc_id]:
                raise ValueError(f"Document detail mismatch: {doc_id}")
        word_count = len(query.split())
        limit = 500 if word_count == 1 else 1500 if word_count == 5 else None
        groups[query] = {"words": word_count, "matches": len(expected),
                         "http_samples_ms": samples, "median_ms": statistics.median(samples),
                         "p95_ms": sorted(samples)[math.ceil(0.95 * len(samples)) - 1],
                         "first_ms": samples[0], "max_ms": max(samples), "target_ms": limit,
                         "all_samples_below_target": max(samples) < limit if limit else None}
    after = fetch(base, "/api/stats", timeout)
    if after.get("document_count") != corpus["documents"]:
        raise ValueError("Runtime document count changed during acceptance")
    return groups


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--processed-dir", required=True, type=Path)
    parser.add_argument("--query", action="append", help="Already-normalized ASCII words, 1–5 per query")
    parser.add_argument("--passes", type=int, default=5)
    parser.add_argument("--timeout", type=float, default=15)
    parser.add_argument("--allow-subset", action="store_true", help="Explicitly label subset validation")
    parser.add_argument("--commit", help="Commit SHA of the running release candidate")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    queries = args.query or list(DEFAULT_QUERIES)
    parsed = urlsplit(args.base_url)
    if (parsed.scheme not in ("http", "https") or not parsed.hostname
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.path not in ("", "/")):
        parser.error("base URL must be an HTTP(S) origin without credentials or path")
    if not 1 <= args.passes <= 30 or not 0 < args.timeout <= 120:
        parser.error("invalid passes/timeout")
    if len(set(queries)) != len(queries) or any(not re.fullmatch(r"[a-z0-9]+(?: [a-z0-9]+){0,4}", q) for q in queries):
        parser.error("queries must be distinct and contain 1–5 normalized ASCII words")
    report = {"kind": "live_exact_search_acceptance", "base_url": args.base_url,
              "client_platform": platform.platform(), "passes": args.passes,
              "measured_at_utc": datetime.now(timezone.utc).isoformat(),
              "reported_release_commit": args.commit,
              "p95_method": "nearest rank; small samples are smoke evidence",
              "scope": "HTTP exact search and detail; not semantic, memory, ingestion or browser latency",
              "passed": False}
    try:
        corpus = scan_corpus(args.processed_dir, queries)
        report.update({k: v for k, v in corpus.items() if k != "matches"})
        full = (corpus["documents"] > 45000 and corpus["median_narrative_words"] >= 100
                and all(corpus["split_counts"].values()))
        report["full_corpus_size_gate"] = full
        if not full and not args.allow_subset:
            raise ValueError("Corpus fails size, narrative length or three-split gate; use --allow-subset only for a labeled subset")
        report["queries"] = validate(args.base_url, corpus, args.passes, args.timeout)
        covered = {row["words"] for row in report["queries"].values() if row["matches"] > 0}
        report["positive_query_lengths"] = sorted(covered)
        report["passed"] = (covered == {1, 2, 3, 4, 5}
                            and all(row["all_samples_below_target"] is not False for row in report["queries"].values()))
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        report["error"] = str(exc)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, allow_nan=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
