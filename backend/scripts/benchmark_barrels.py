#!/usr/bin/env python3
"""Reproducible baseline and optional barrel benchmark."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import random
import statistics
import subprocess
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
sys.path.insert(0, str(BACKEND))
DEFAULT_INDEX = REPO / "data/indexes/inverted_index.jsonl"
DEFAULT_WORKLOAD = REPO / "data/indexes/benchmark_workload.json"
GROUPS = ("common", "rare", "missing", "five_term")
SEED = 2026


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def make_workload(index_path: Path) -> dict:
    rows = []
    with index_path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                record = json.loads(line)
                rows.append((record["term_id"], len(record["postings"])))
    if not rows:
        raise ValueError("The inverted index is empty; no workload can be generated.")

    ranked = sorted(rows, key=lambda row: (-row[1], row[0]))
    common = [term for term, _ in ranked[:20]]
    min_df = min(df for _, df in rows)
    rare_pool = sorted(term for term, df in rows if df == min_df)
    rare = rare_pool[::max(1, len(rare_pool) // 20)][:20]
    missing_start = max(term for term, _ in rows) + 1
    missing = list(range(missing_start, missing_start + 20))

    rng = random.Random(SEED)
    popular = [term for term, _ in ranked[:500]]
    all_terms = [term for term, _ in rows]
    five_term = []
    for _ in range(10):
        query = rng.sample(popular, min(3, len(popular)))
        query += rng.sample(rare, min(2, len(rare)))
        while len(query) < 5:
            query.append(rng.choice(all_terms))
        five_term.append(query[:5])

    return {
        "seed": SEED,
        "source_sha256": sha256_file(index_path),
        "terms": len(rows),
        "common": common,
        "rare": rare,
        "missing": missing,
        "five_term": five_term,
    }


def p95(samples: list[float]) -> float:
    """Nearest-rank percentile; samples are milliseconds."""
    return sorted(samples)[math.ceil(0.95 * len(samples)) - 1]


def measure_queries(get, get_many, workload: dict, passes: int) -> dict:
    result = {}
    for group in GROUPS:
        queries = workload[group]

        if not queries:
            raise ValueError(f"empty benchmark workload: {group}")
        timings, first, repeated = [], [], []
        for iteration in range(passes):
            started = time.perf_counter()
            for query in queries:
                before = time.perf_counter()
                if group == "five_term":
                    get_many(query)
                else:
                    get(query)
                elapsed = (time.perf_counter() - before) * 1000
                (first if iteration == 0 else repeated).append(elapsed)
            timings.append(time.perf_counter() - started)
        median = statistics.median(timings)
        result[group] = {
            "queries": len(queries),
            "median_pass_seconds": median,
            "mean_ms_per_query": median * 1000 / len(queries),
            "first_pass_ms": first,
            "repeated_pass_ms": repeated,
        }
    return result


def result_digests(get, get_many, workload: dict) -> dict:
    result = {}
    for group in GROUPS:
        digest = hashlib.sha256()
        for query in workload[group]:
            value = get_many(query) if group == "five_term" else get(query)
            digest.update(json.dumps(value, sort_keys=True, separators=(",", ":")).encode())
        result[group] = digest.hexdigest()
    return result


def peak_rss_bytes():
    # resource reports bytes on macOS and KiB on Linux.
    try:
        import resource
        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(value if sys.platform == "darwin" else value * 1024)
    except (ImportError, AttributeError):
        return None


def child(args) -> int:
    workload = json.loads(args.workload.read_text(encoding="utf-8"))
    if args.child == "build":
        from app.barrels import build_barrels
        started = time.perf_counter()
        build_barrels(args.inverted_path, args.barrel_dir, target_bytes=args.target_bytes)
        print(json.dumps({"build_seconds": time.perf_counter() - started,
                          "peak_rss_bytes": peak_rss_bytes()}))
        return 0

    if args.child == "baseline":
        from app.inverted_index import InvertedIndex
        started = time.perf_counter()
        index = InvertedIndex.load(args.inverted_path)
        get = index.get
        get_many = lambda terms: {term: index.get(term) for term in dict.fromkeys(terms)}
    else:
        from app.barrels import BarrelIndex
        started = time.perf_counter()
        index = BarrelIndex.open(args.barrel_dir)
        get, get_many = index.get, index.get_many

    output = {
        "startup_seconds": time.perf_counter() - started,
        "peak_rss_after_startup_bytes": peak_rss_bytes(),
    }
    output["workloads"] = measure_queries(get, get_many, workload, args.passes)
    output["digests"] = result_digests(get, get_many, workload)
    output["peak_rss_bytes"] = peak_rss_bytes()
    print(json.dumps(output))
    return 0


def run_child(args, kind: str) -> dict:
    command = [
        sys.executable, str(Path(__file__).resolve()),
        "--child", kind,
        "--inverted-path", str(args.inverted_path),
        "--workload", str(args.workload),
        "--passes", str(args.passes),
        "--target-bytes", str(args.target_bytes),
    ]
    if args.barrel_dir:
        command += ["--barrel-dir", str(args.barrel_dir)]
    completed = subprocess.run(command, capture_output=True, text=True)
    if completed.returncode:
        raise RuntimeError(f"{kind} subprocess failed:\n{completed.stderr}")
    return json.loads(completed.stdout.strip().splitlines()[-1])


def aggregate(runs: list[dict]) -> dict:
    result = {
        "runs": len(runs),
        "startup_seconds_median": statistics.median(r["startup_seconds"] for r in runs),
        "peak_rss_bytes_max": max(
            (r["peak_rss_bytes"] for r in runs if r["peak_rss_bytes"] is not None),
            default=None,
        ),
        "digests": runs[0]["digests"],
        "digests_consistent": all(r["digests"] == runs[0]["digests"] for r in runs),
        "workloads": {},
    }
    for group in GROUPS:
        first = [v for r in runs for v in r["workloads"][group]["first_pass_ms"]]
        repeated = [v for r in runs for v in r["workloads"][group]["repeated_pass_ms"]]
        result["workloads"][group] = {
            "first_pass_median_ms": statistics.median(first),
            "first_pass_p95_ms": p95(first),
            "repeated_pass_median_ms": statistics.median(repeated) if repeated else None,
            "repeated_pass_p95_ms": p95(repeated) if repeated else None,
            "queries": runs[0]["workloads"][group]["queries"],
            "median_pass_seconds": statistics.median(
                r["workloads"][group]["median_pass_seconds"] for r in runs
            ),
            "mean_ms_per_query": statistics.median(
                r["workloads"][group]["mean_ms_per_query"] for r in runs
            ),
        }
    return result


def print_summary(label: str, data: dict):
    print(f"\n{label} ({data['runs']} fresh processes)")
    print(f"  startup median: {data['startup_seconds_median']:.6f} s")
    rss = data["peak_rss_bytes_max"]
    print(f"  max process RSS: {rss / 1048576:.1f} MiB" if rss is not None else "  max process RSS: unavailable")
    for group, values in data["workloads"].items():
        print(
            f"  {group:10} {values['queries']:>3} queries | "
            f"{values['median_pass_seconds'] * 1000:.3f} ms/pass | "
            f"{values['mean_ms_per_query']:.4f} ms/query"
        )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inverted-path", type=Path, default=DEFAULT_INDEX)
    parser.add_argument("--workload", type=Path, default=DEFAULT_WORKLOAD)
    parser.add_argument("--regenerate-workload", action="store_true")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--passes", type=int, default=5)
    parser.add_argument("--barrel-dir", type=Path)
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--target-bytes", type=int, default=4 * 1024 * 1024)
    parser.add_argument("--output", type=Path, help="optional JSON report path; do not commit generated reports")
    parser.add_argument("--child", choices=("baseline", "barrels", "build"), help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args.child:
        return child(args)
    if args.runs < 1 or args.passes < 1 or args.target_bytes < 1:
        parser.error("--runs, --passes and --target-bytes must be positive")
    if args.build and not args.barrel_dir:
        parser.error("--build requires --barrel-dir")
    if not args.inverted_path.is_file():
        print(f"Inverted index not found: {args.inverted_path}", file=sys.stderr)
        return 2

    source_hash = sha256_file(args.inverted_path)
    if args.regenerate_workload or not args.workload.exists():
        workload = make_workload(args.inverted_path)
        args.workload.parent.mkdir(parents=True, exist_ok=True)
        args.workload.write_text(json.dumps(workload, indent=2), encoding="utf-8")
    else:
        workload = json.loads(args.workload.read_text(encoding="utf-8"))
        if workload.get("source_sha256") != source_hash:
            print("Workload fingerprint does not match this inverted index; use --regenerate-workload.", file=sys.stderr)
            return 2

    report = {
        "environment": {"platform": platform.platform(), "python": platform.python_version(),
                        "cache_note": "First pass per workload in a fresh process; OS cache not flushed. Not cold disk latency.",
                        "memory_note": "Peak RSS covers the whole subprocess, including digest serialization."},
        "input": {
            "inverted_path": str(args.inverted_path),
            "inverted_sha256": source_hash,
            "inverted_bytes": args.inverted_path.stat().st_size,
            "workload_path": str(args.workload),
            "runs": args.runs,
            "passes": args.passes,
        },
        "baseline": aggregate([run_child(args, "baseline") for _ in range(args.runs)]),
        "barrels": None,
    }
    print_summary("BASELINE: InvertedIndex.load", report["baseline"])
    exit_code = 0 if report["baseline"]["digests_consistent"] else 1

    if args.barrel_dir:
        try:
            import app.barrels  # noqa: F401
        except ImportError as exc:
            report["barrels"] = {"status": "NOT EXECUTED", "reason": str(exc)}
            print("\nBarrel comparison NOT EXECUTED: app.barrels is unavailable.")
            exit_code = 1
        else:
            build_result = None
            if args.build:
                if args.barrel_dir.exists():
                    parser.error("--build requires --barrel-dir not to exist")
                build_result = run_child(args, "build")
            elif not (args.barrel_dir / "manifest.json").is_file():
                parser.error("No manifest.json found; use --build or provide a built barrel directory")

            barrels = aggregate([run_child(args, "barrels") for _ in range(args.runs)])
            same = (barrels["digests"] == report["baseline"]["digests"]
                    and barrels["digests_consistent"] and report["baseline"]["digests_consistent"])
            report["barrels"] = {
                "status": "EXECUTED",
                "build": build_result,
                "manifest_bytes": (args.barrel_dir / "manifest.json").stat().st_size,
                "barrel_count": len(list(args.barrel_dir.glob("barrel-*.jsonl"))),
                "barrel_bytes": sum(p.stat().st_size for p in args.barrel_dir.glob("barrel-*.jsonl")),
                "results_identical_to_baseline": same,
                **barrels,
            }
            print_summary("BARRELS: BarrelIndex.open + get/get_many", barrels)
            print(f"  results identical to baseline: {same}")
            if not same:
                print("  WARNING: results differ or are inconsistent; do not compare timing results.")
                exit_code = 1

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"\nJSON report written to {args.output}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())