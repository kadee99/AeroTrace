"""Time GET /api/suggest on a RUNNING server (median / p95).

    python scripts/measure_suggest_http.py --base-url http://127.0.0.1:8000 \
        --index-dir ../data/final/indexes

This covers HTTP + JSON + Trie, not the browser. Keystroke-to-dropdown must be
measured in the browser (see NEXT_STEPS.md, step 6). Prefixes are cut from real
lexicon words, so they are representative of what users could type.
"""
from __future__ import annotations

import argparse
import platform
import random
import statistics
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.lexicon import Lexicon  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Measure /api/suggest latency.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--index-dir", type=Path, required=True)
    parser.add_argument("--samples", type=int, default=300)
    args = parser.parse_args()

    words = [w for w, _ in Lexicon.load(args.index_dir / "lexicon.json").items()]
    rng = random.Random(1)
    prefixes = ["a", "e", "th", "eng", "run", "engine fai", "zzzzq"]
    prefixes += [w[:rng.randint(1, 5)] for w in rng.sample(words, min(args.samples, len(words)))]

    times, failures, empty = [], 0, 0
    with httpx.Client(base_url=args.base_url, timeout=5) as client:
        client.get("/api/suggest", params={"prefix": "en"})  # warm-up, not counted
        for prefix in prefixes:
            start = time.perf_counter()
            try:
                reply = client.get("/api/suggest", params={"prefix": prefix, "limit": 5})
                reply.raise_for_status()
                items = reply.json()["suggestions"]
            except (httpx.HTTPError, KeyError, ValueError):
                failures += 1
                continue
            times.append((time.perf_counter() - start) * 1000)
            empty += not items
    if not times:
        print("no successful requests: is the server running and is /api/suggest live?")
        return 1
    times.sort()
    print(f"python {platform.python_version()} on {platform.platform()}")
    print(f"requests: {len(times)} ok, {failures} failed, {empty} returned no suggestions")
    print(f"median: {statistics.median(times):.2f} ms   "
          f"p95: {times[int(0.95 * (len(times) - 1))]:.2f} ms   max: {times[-1]:.2f} ms")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())