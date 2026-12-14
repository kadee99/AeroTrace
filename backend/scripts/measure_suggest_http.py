"""Time GET /api/suggest on a RUNNING server (median / p95).
    python scripts/measure_suggest_http.py --base-url http://127.0.0.1:8000 \
        --index-dir ../data/final/indexes

This measures HTTP request + JSON + Trie only. 
It is NOT browser keystroke-to-dropdown timing; the <100 ms target must be measured in the browser.
Prefixes are cut from real lexicon words. 
A reply only counts if "suggestions" is a list of at most --limit non-empty strings.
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

MAX_SAMPLES = 100_000
MAX_SUGGESTION_LENGTH = 600  # the API accepts at most 512 input characters

def bounded_int(low: int, high: int):
    def parse(text: str) -> int:
        try:
            value = int(text)
        except ValueError:
            raise argparse.ArgumentTypeError(f"{text!r} is not an integer") from None
        if not low <= value <= high:
            raise argparse.ArgumentTypeError(f"must be between {low} and {high}")
        return value
    return parse

def valid_suggestions(items: object, limit: int) -> bool:
    return (isinstance(items, list) and len(items) <= limit
            and all(isinstance(x, str) and 0 < len(x) <= MAX_SUGGESTION_LENGTH for x in items))

def main() -> int:
    parser = argparse.ArgumentParser(description="Measure /api/suggest latency (HTTP only).")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--index-dir", type=Path, required=True)
    parser.add_argument("--samples", type=bounded_int(1, MAX_SAMPLES), default=300)
    parser.add_argument("--limit", type=bounded_int(1, 10), default=5)
    args = parser.parse_args()

    words = [w for w, _ in Lexicon.load(args.index_dir / "lexicon.json").items()]
    if not words:
        print("the lexicon is empty")
        return 1
    rng = random.Random(1)
    prefixes = ["a", "e", "th", "eng", "run", "engine fai", "zzzzq"]
    prefixes += [w[:rng.randint(1, 5)] for w in rng.sample(words, min(args.samples, len(words)))]

    times, failures, invalid, empty = [], 0, 0, 0
    with httpx.Client(base_url=args.base_url, timeout=5) as client:
        client.get("/api/suggest", params={"prefix": "en"})  # warm-up, not counted
        for prefix in prefixes:
            start = time.perf_counter()
            try:
                reply = client.get("/api/suggest", params={"prefix": prefix, "limit": args.limit})
                reply.raise_for_status()
                items = reply.json()["suggestions"]
            except (httpx.HTTPError, KeyError, TypeError, ValueError):
                failures += 1
                continue
            elapsed = (time.perf_counter() - start) * 1000
            if not valid_suggestions(items, args.limit):
                invalid += 1
                continue
            times.append(elapsed)
            empty += not items
    print("HTTP measurement only: NOT browser keystroke-to-dropdown timing.")
    print(f"python {platform.python_version()} on {platform.platform()}")
    print(f"requests: {len(times)} valid, {failures} failed, {invalid} invalid replies, "
          f"{empty} returned no suggestions")
    if not times:
        print("no valid replies: is the server running and is /api/suggest live?")
        return 1
    times.sort()
    print(f"median: {statistics.median(times):.2f} ms   "
          f"p95: {times[int(0.95 * (len(times) - 1))]:.2f} ms   max: {times[-1]:.2f} ms")
    return 0 if not (failures or invalid) else 1

if __name__ == "__main__":
    raise SystemExit(main())