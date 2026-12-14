"""Record real semantic HTTP smoke evidence without exporting report text."""
from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path

import httpx


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = {"scope": "Real-vector HTTP smoke; not a human relevance judgment",
              "passed": False, "queries": []}
    try:
        with httpx.Client(base_url="http://127.0.0.1:8000", timeout=60) as client:
            stats = client.get("/api/stats")
            stats.raise_for_status()
            if not stats.json().get("semantic_ready"):
                raise ValueError("Semantic runtime not ready")
            for term in ("engine", "runway", "aircraft", "weather", "landing"):
                row = {"query": term}
                for mode in ("exact", "semantic"):
                    times = []
                    for _ in range(3):
                        started = time.perf_counter()
                        response = client.get("/api/search", params={"q": term, "mode": mode})
                        response.raise_for_status()
                        value = response.json()
                        times.append((time.perf_counter() - started) * 1000)
                        if value["mode"] != mode or type(value["total"]) is not int:
                            raise ValueError("Unexpected search response")
                    row[mode] = {"total": value["total"],
                                 "median_ms": statistics.median(times),
                                 "max_ms": max(times),
                                 "expanded_terms": sorted({t for result in value["results"]
                                                           for t in result.get("expanded_terms", [])})}
                if row["semantic"]["total"] < row["exact"]["total"]:
                    raise ValueError("Semantic mode lost exact matches")
                report["queries"].append(row)
            report["passed"] = any(row["semantic"]["expanded_terms"] for row in report["queries"])
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        report["error"] = type(exc).__name__
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
