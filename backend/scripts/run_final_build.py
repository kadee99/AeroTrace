"""Run the whole final-corpus build + audits in order and save a log.

    python scripts/run_final_build.py --raw-dir ../data/raw --final-dir ../data/final

Steps: preprocess -> lexicon/forward/inverted -> barrels -> catalog ->
index audit -> barrel acceptance -> corpus report. Stops at the first failure.
Everything printed is saved in <final-dir>/evidence/ so you can paste real numbers.
Run from backend/. Needs roughly 2.5 GB free RAM for the inverted-index step.
"""
from __future__ import annotations

import argparse
import platform
import subprocess
import sys
import time
from pathlib import Path


def run(name: str, args: list[str], log: Path) -> None:
    print(f"\n=== {name}", flush=True)
    start = time.perf_counter()
    result = subprocess.run([sys.executable, *args], capture_output=True, text=True)
    seconds = time.perf_counter() - start
    with log.open("a", encoding="utf-8") as handle:
        handle.write(f"\n=== {name}  ({seconds:.1f} s, exit {result.returncode})\n")
        handle.write("$ python " + " ".join(args) + "\n")
        handle.write(result.stdout + result.stderr)
    print(result.stdout[-1500:] + result.stderr[-1500:])
    print(f"--> {name}: exit {result.returncode}, {seconds:.1f} s", flush=True)
    if result.returncode != 0:
        raise SystemExit(f"STOPPED: '{name}' failed. See {log}")


def supports(module: str, flag: str) -> bool:
    """True if `python -m module --help` mentions the flag."""
    out = subprocess.run([sys.executable, "-m", module, "--help"],
                         capture_output=True, text=True)
    return flag in out.stdout


def main() -> int:
    parser = argparse.ArgumentParser(description="Final corpus build and audit.")
    parser.add_argument("--raw-dir", type=Path, required=True)
    parser.add_argument("--final-dir", type=Path, required=True)
    parser.add_argument("--min-records", type=int, default=45_000,
                        help="only lower this for synthetic dry runs")
    args = parser.parse_args()

    processed = args.final_dir / "processed"
    indexes = args.final_dir / "indexes"
    if processed.exists() or indexes.exists():
        raise SystemExit(f"{args.final_dir} already has output. Use a new folder "
                         "(barrels refuses to overwrite).")
    evidence = args.final_dir / "evidence"
    evidence.mkdir(parents=True)
    log = evidence / "build_log.txt"
    log.write_text(f"python {platform.python_version()} | {platform.platform()} | "
                   f"{platform.processor()}\n", encoding="utf-8")

    run("1 preprocess (final normalization)",
        ["-m", "app.preprocessing", "--raw-dir", str(args.raw_dir),
         "--out-dir", str(processed), "--min-records", str(args.min_records)], log)
    run("2 lexicon + forward + inverted",
        ["-m", "app.build_indexes", "--processed-dir", str(processed),
         "--index-dir", str(indexes)], log)
    run("3 barrels",
        ["-m", "app.barrels", "--inverted-path", str(indexes / "inverted_index.jsonl"),
         "--barrel-dir", str(indexes / "barrels")], log)
    run("4 document catalog",
        ["-m", "app.document_store", "--processed-dir", str(processed),
         "--index-dir", str(indexes)], log)

    audit = ["-m", "app.index_audit", "--processed-dir", str(processed),
             "--index-dir", str(indexes)]
    if args.min_records == 45_000 and supports("app.index_audit", "--full"):
        audit.append("--full")  # enforce the >45,000 gate on real data
    run("5 independent index audit", audit, log)

    run("6 barrel acceptance",
        ["-m", "app.barrel_acceptance", "--inverted-path",
         str(indexes / "inverted_index.jsonl"), "--barrel-dir", str(indexes / "barrels")], log)
    run("7 corpus report",
        ["scripts/corpus_report.py", "--processed-dir", str(processed),
         "--index-dir", str(indexes)], log)
    run("8 autocomplete (backend only)",
        ["scripts/benchmark_autocomplete.py", "--index-dir", str(indexes)], log)

    print(f"\nALL STEPS PASSED. Log: {log}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())