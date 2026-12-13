"""Print the real numbers of a built corpus (run after building everything).
    python scripts/corpus_report.py --processed-dir ../data/final/processed \
        --index-dir ../data/final/indexes
"""
from __future__ import annotations

import argparse
import json
import platform
import random
import statistics
import sys
import time
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.document_store import DocumentStore  # noqa: E402
from app.lexicon import Lexicon  # noqa: E402
from app.preprocessing import SPLITS, TEXT_FIELDS, iter_jsonl, processed_path  # noqa: E402

def timed_ms(function, ids) -> dict:
    times = []
    for doc_id in ids:
        start = time.perf_counter()
        function(doc_id)
        times.append((time.perf_counter() - start) * 1000)
    times.sort()
    return {"median_ms": round(statistics.median(times), 4),
            "p95_ms": round(times[int(0.95 * (len(times) - 1))], 4)}

def main() -> int:
    parser = argparse.ArgumentParser(description="Report corpus facts.")
    parser.add_argument("--processed-dir", type=Path, required=True)
    parser.add_argument("--index-dir", type=Path, required=True)
    parser.add_argument("--require-gates", action="store_true",
                        help="exit 1 unless >45,000 ACNs and median >= 100 words (full runs)")
    args = parser.parse_args()

    acns, ids, words, tokens = set(), [], [], 0
    split_counts = dict.fromkeys(SPLITS, 0)
    for split in SPLITS:
        for _, record in iter_jsonl(processed_path(args.processed_dir, split)):
            if str(record["acn"]).isdigit():
                acns.add(record["acn"])
            ids.append(record["doc_id"])
            split_counts[split] += 1
            words.append(len(" ".join(record.get(k, "") for k in TEXT_FIELDS).split()))
            tokens += record["token_count"]

    DocumentStore.open(args.processed_dir, args.index_dir)  # make sure it is built
    tracemalloc.start()
    store = DocumentStore.open(args.processed_dir, args.index_dir)
    held, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    sample = random.Random(1).sample(ids, min(1000, len(ids)))

    sizes = {p.name: p.stat().st_size for p in args.index_dir.iterdir() if p.is_file()}
    barrels = args.index_dir / "barrels"
    if barrels.is_dir():
        sizes["barrels/"] = sum(p.stat().st_size for p in barrels.iterdir())

    print(json.dumps({
        "environment": {"python": platform.python_version(), "os": platform.platform(),
                        "cpu": platform.processor()},
        "documents": len(ids),
        "unique_numeric_acns": len(acns),
        "split_counts": split_counts,
        # words in ALL searchable text fields combined (synopsis, both narratives,
        # both callbacks), not narrative_1 alone
        "median_searchable_words_per_document": statistics.median(words),
        "total_tokens": tokens,
        "unique_terms": len(Lexicon.load(args.index_dir / "lexicon.json")),
        "gate_over_45000_acns": len(acns) > 45000,
        "gate_median_100_words": statistics.median(words) >= 100,
        "gates_required": args.require_gates,
        "file_bytes": sizes,
        "document_store": {"memory_held_mb": round(held / 1e6, 1),
                           "memory_peak_while_opening_mb": round(peak / 1e6, 1),
                           "metadata": timed_ms(store.metadata, sample),
                           "get": timed_ms(store.get, sample)},
    }, indent=2))
    gates_ok = len(acns) > 45000 and statistics.median(words) >= 100
    if args.require_gates and not gates_ok:
        print("GATE FAIL: need >45,000 unique numeric ACNs and median >= 100 words",
              file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(main())