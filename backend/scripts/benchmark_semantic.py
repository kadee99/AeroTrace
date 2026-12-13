"""Measure local expansion latency and vector matrix size."""
from __future__ import annotations

import argparse
import json
import platform
import statistics
import time
from pathlib import Path

from app.semantic_search import SemanticExpander, VectorTable


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--term", action="append", default=[])
    parser.add_argument("--repeats", type=int, default=100)
    args = parser.parse_args()
    if not 1 <= args.repeats <= 10_000:
        parser.error("--repeats must be between 1 and 10000")
    vectors = VectorTable.load(args.model)
    expander = SemanticExpander(vectors)
    report = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "vocabulary_terms": len(vectors.terms),
        "dimension": vectors.vectors.shape[1],
        "vector_matrix_mib": round(vectors.vectors.nbytes / (1024 * 1024), 2),
        "measurements": [],
    }
    for term in args.term or ["engine", "runway", "aircraft"]:
        started = time.perf_counter()
        expansion = expander.expand([term])[term]
        cold_ms = (time.perf_counter() - started) * 1000
        samples = []
        for _ in range(args.repeats):
            started = time.perf_counter()
            expander.expand([term])
            samples.append((time.perf_counter() - started) * 1000)
        samples.sort()
        report["measurements"].append({
            "term": term,
            "expansion": expansion,
            "cold_ms": cold_ms,
            "warm_median_ms": statistics.median(samples),
            "warm_p95_ms": samples[int(0.95 * (len(samples) - 1))],
            "warm_samples": len(samples),
        })
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
