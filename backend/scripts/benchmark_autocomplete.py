"""Measure Trie build time, memory and lookup latency (backend only).
    python scripts/benchmark_autocomplete.py --index-dir ../data/final/indexes

This does NOT measure keystroke-to-dropdown time; measure that in the browser.
"""
from __future__ import annotations

import argparse
import platform
import random
import statistics
import sys
import time
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.autocomplete import Autocomplete  
from app.barrels import BarrelIndex 
from app.lexicon import Lexicon  

def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark autocomplete.")
    parser.add_argument("--index-dir", type=Path, required=True)
    args = parser.parse_args()

    lexicon = Lexicon.load(args.index_dir / "lexicon.json")
    index = BarrelIndex.open(args.index_dir / "barrels")

    start = time.perf_counter()
    auto = Autocomplete.from_lexicon(lexicon, index.doc_freq)
    build_seconds = time.perf_counter() - start
    del auto
    tracemalloc.start()  # second build, only to measure memory
    auto = Autocomplete.from_lexicon(lexicon, index.doc_freq)
    memory = tracemalloc.get_traced_memory()[0]
    tracemalloc.stop()

    rng = random.Random(1)
    words = [word for word, _ in lexicon.items()]
    prefixes = ["a", "e", "th", "eng", "run", "alti", "qqqq", "engine fai"]
    prefixes += [w[:rng.randint(1, 6)] for w in rng.sample(words, min(1000, len(words)))]

    times = []
    for _ in range(5):
        for prefix in prefixes:
            begin = time.perf_counter()
            auto.suggest(prefix)
            times.append((time.perf_counter() - begin) * 1000)
    times.sort()

    print(f"python {platform.python_version()} on {platform.platform()}")
    print(f"terms: {len(words):,}   lookups: {len(times):,}")
    print(f"build: {build_seconds:.2f} s   memory: {memory / 1e6:.1f} MB")
    print(f"lookup median: {statistics.median(times):.4f} ms   "
          f"p95: {times[int(0.95 * (len(times) - 1))]:.4f} ms")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())