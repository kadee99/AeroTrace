#!/usr/bin/env python3
"""Synthetic exact-search scaling benchmark; NOT the real ASRS corpus.

Build real disk barrels, then measure each scale in a fresh query subprocess
so build allocations do not inflate the query-process high-water RSS.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import re
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.barrels import BarrelIndex, build_barrels
from app.lexicon import Lexicon
from app.search_engine import SearchEngine

COMMON = ("runway", "and", "engine", "failure", "approach")
TERMS = COMMON + ("crosswind", "cabin", "weather", "pressure")
QUERIES = (
    ("single_common", "runway"),
    ("single_rare", "crosswind"),
    ("two", "runway and"),
    ("three", "runway and engine"),
    ("four", "runway and engine failure"),
    ("five_broad", "runway and engine failure approach"),
    ("five_selective", "runway and engine failure crosswind"),
    ("disjoint", "cabin weather"),
    ("missing", "runway nonexistent"),
)


def tokens_for(doc_id: int) -> list[str]:
    # A deliberately dense common-term workload. Real ASRS vocabulary,
    # narrative length, and term distributions are not represented here.
    terms = list(COMMON)
    terms.extend(["runway"] * (doc_id % 4))
    terms.extend(["engine"] * (doc_id % 3))
    if doc_id % 97 == 0:
        terms.append("crosswind")
    if doc_id % 2 == 0:
        terms.append("cabin")
    else:
        terms.append("weather")
    if doc_id % 5 == 0:
        terms.append("pressure")
    return terms


class SyntheticCatalog:
    """Generated records, not the production file document catalog."""

    def __init__(self, count: int):
        self.count = count

    def metadata(self, doc_id: int) -> dict | None:
        if not 1 <= doc_id <= self.count:
            return None
        # Same token count as the generated fixture, without recreating
        # its complete text on every candidate score.
        length = 6 + doc_id % 4 + doc_id % 3 + int(doc_id % 97 == 0) + int(doc_id % 5 == 0)
        return {"token_count": length,
                "date": f"{2000 + doc_id % 26:04d}{1 + doc_id % 12:02d}",
                "primary_problem": "Engine Failure" if doc_id % 3 else "Weather"}

    def get(self, doc_id: int) -> dict | None:
        meta = self.metadata(doc_id)
        if meta is None:
            return None
        text = " ".join(tokens_for(doc_id))
        return {"doc_id": doc_id, "acn": f"SYNTHETIC-{doc_id}",
                "synopsis": text, "narrative_1": text,
                "token_count": meta["token_count"], "metadata": meta}


def normalize(query: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", query.lower())


def build_fixture(root: Path, count: int) -> None:
    lexicon = Lexicon()
    lexicon.add_terms(TERMS)
    lexicon.save(root / "lexicon.json")
    # One term at a time: avoid retaining all posting lists while building.
    source = root / "inverted.jsonl"
    with source.open("w", encoding="utf-8") as stream:
        for term, term_id in lexicon.items():
            rows = []
            for doc_id in range(1, count + 1):
                positions = [i for i, token in enumerate(tokens_for(doc_id)) if token == term]
                if positions:
                    rows.append([doc_id, len(positions), positions])
            if rows:
                stream.write(json.dumps({"term_id": term_id, "postings": rows},
                                        separators=(",", ":")) + "\n")
    build_barrels(source, root / "barrels", target_bytes=256 * 1024)


def expected_count(label: str, count: int) -> int:
    # Independent arithmetic oracle for this fixed fixture distribution.
    if label in ("single_rare", "five_selective"):
        return count // 97
    if label in ("disjoint", "missing"):
        return 0
    return count


def peak_rss_bytes() -> int | None:
    try:
        import resource
    except ImportError:
        return None
    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(value if sys.platform == "darwin" else value * 1024)


def measure(root: Path, count: int, passes: int) -> dict:
    started = perf_counter()
    engine = SearchEngine(Lexicon.load(root / "lexicon.json"),
                          BarrelIndex.open(root / "barrels"),
                          SyntheticCatalog(count), normalize_query=normalize)
    open_ms = (perf_counter() - started) * 1000
    groups = {}
    for label, query in QUERIES:
        timings = []
        digest = None
        total = expected_count(label, count)
        for _ in range(passes):
            before = perf_counter()
            result = engine.search(query)
            timings.append((perf_counter() - before) * 1000)
            rows = result["results"]
            if result["total"] != total or len(rows) != min(total, 20):
                raise RuntimeError(f"{label}: incorrect match count/page size")
            seen = set()
            for row in rows:
                doc_id = row["doc_id"]
                if (doc_id in seen or not 1 <= doc_id <= count
                        or not set(query.split()) <= set(tokens_for(doc_id))):
                    raise RuntimeError(f"{label}: invalid or duplicate hit")
                seen.add(doc_id)
            order = [(row["score"], -row["doc_id"]) for row in rows]
            if order != sorted(order, reverse=True):
                raise RuntimeError(f"{label}: ranking order is invalid")
            current = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
            if digest is not None and current != digest:
                raise RuntimeError(f"{label}: nondeterministic ranked results")
            digest = current
        groups[label] = {
            "query": query, "matches": total, "samples_ms": timings,
            "median_ms": statistics.median(timings),
            "p95_ms": sorted(timings)[math.ceil(.95 * len(timings)) - 1],
            "max_ms": max(timings), "ranked_page_sha256": digest,
        }
    return {"documents": count, "snapshot_open_ms": open_ms,
            "query_process_peak_rss_bytes": peak_rss_bytes(), "queries": groups}


def run(sizes: list[int], passes: int) -> dict:
    results = []
    for count in sizes:
        with tempfile.TemporaryDirectory(prefix="aerotrace-search-bench-") as temp:
            root = Path(temp)
            build_fixture(root, count)
            proc = subprocess.run([sys.executable, str(Path(__file__).resolve()),
                                   "--worker", str(root), "--sizes", str(count),
                                   "--passes", str(passes)],
                                  check=True, capture_output=True, text=True)
            results.append(json.loads(proc.stdout))
    return {
        "workload": "synthetic_dense_common_terms_real_disk_barrels",
        "production_evidence": False,
        "catalog": "generated metadata and records; no production catalog",
        "platform": platform.platform(), "python": platform.python_version(),
        "passes": passes, "cache_note": "OS cache not flushed; first access is not cold-cache evidence",
        "rss_note": "fresh query process high-water RSS, not full application or vector RAM",
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", nargs="+", type=int, default=[1000, 10000, 47723])
    parser.add_argument("--passes", type=int, default=3)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not all(1 <= size <= 100000 for size in args.sizes) or not 1 <= args.passes <= 20:
        parser.error("sizes must be 1–100000; passes must be 1–20")
    if args.worker and len(args.sizes) != 1:
        parser.error("worker requires one size")
    report = (measure(args.worker, args.sizes[0], args.passes) if args.worker
              else run(args.sizes, args.passes))
    payload = json.dumps(report, indent=2, allow_nan=False) + "\n"
    if args.output:
        args.output.write_text(payload, encoding="utf-8")
    print(payload, end="")


if __name__ == "__main__":
    main()
