"""Build (or re-verify) the final corpus and write sanitized evidence.

Full acceptance build (run from backend/):
    python scripts/run_final_build.py --raw-dir ../data/raw --final-dir ../data/final

Re-run only the audits/gates on artifacts that already exist (no rebuild):
    python scripts/run_final_build.py --final-dir ../data/final --verify-only

Reduced-size dry run (labelled, never acceptance evidence):
    python scripts/run_final_build.py --raw-dir X --final-dir Y --reduced --min-records 2

Evidence goes to <final-dir>/evidence/ (outside Git): 
a sanitized log plus a machine-readable summary (commit, machine, split counts, gates, step results).
Needs roughly 2.5 GB free RAM for the inverted-index step of a full build.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

FULL_MIN_RECORDS = 45_000
FULL_FLAG = "--full"  # index_audit's full-dataset gate

class Evidence:
    """Collects step results and writes a log with local paths removed."""

    def __init__(self, log: Path, hide: dict[str, str]):
        self.log, self.steps = log, []
        # longest paths first, so a folder is replaced before its parent
        self._hide = sorted(hide.items(), key=lambda kv: -len(kv[0]))

    def clean(self, text: str) -> str:
        for real, placeholder in self._hide:
            for variant in {real, real.replace("\\", "/")}:
                text = text.replace(variant, placeholder)
        return text

    def write(self, text: str) -> None:
        with self.log.open("a", encoding="utf-8") as handle:
            handle.write(self.clean(text))

def run(name: str, args: list[str], evidence: Evidence) -> str:
    """Run one step; stop the whole script if it fails. Returns its stdout."""
    print(f"\n=== {name}", flush=True)
    start = time.perf_counter()
    result = subprocess.run([sys.executable, *args], capture_output=True, text=True)
    seconds = round(time.perf_counter() - start, 1)
    evidence.write(f"\n=== {name}  ({seconds} s, exit {result.returncode})\n"
                   f"$ python {' '.join(args)}\n{result.stdout}{result.stderr}")
    evidence.steps.append({"step": name, "seconds": seconds, "exit_code": result.returncode})
    print(evidence.clean(result.stdout[-1200:] + result.stderr[-1200:]))
    print(f"--> {name}: exit {result.returncode}, {seconds} s", flush=True)
    if result.returncode != 0:
        raise SystemExit(f"STOPPED: '{name}' failed. See {evidence.log}")
    return result.stdout

def has_flag(module: str, flag: str) -> bool:
    out = subprocess.run([sys.executable, "-m", module, "--help"],
                         capture_output=True, text=True)
    return flag in out.stdout

def git_state() -> dict:
    def git(*a: str) -> str:
        try:
            return subprocess.run(["git", *a], capture_output=True, text=True,
                                  timeout=20).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""
    return {"commit": git("rev-parse", "HEAD") or "unknown",
            "branch": git("branch", "--show-current") or "unknown",
            "uncommitted_changes": bool(git("status", "--porcelain"))}

def physical_ram_gb() -> float | None:
    """Physical RAM reported by the operating system, in GiB."""
    try:
        if os.name == "nt":
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong),
                            ("total_phys", ctypes.c_ulonglong),
                            ("avail_phys", ctypes.c_ulonglong),
                            ("total_page", ctypes.c_ulonglong),
                            ("avail_page", ctypes.c_ulonglong),
                            ("total_virtual", ctypes.c_ulonglong),
                            ("avail_virtual", ctypes.c_ulonglong),
                            ("avail_ext", ctypes.c_ulonglong)]
            status = Status()
            status.length = ctypes.sizeof(status)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
            return round(status.total_phys / 2**30, 1)
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30, 1)
    except (OSError, ValueError, AttributeError):
        return None

def main() -> int:
    parser = argparse.ArgumentParser(description="Final corpus build and audit.")
    parser.add_argument("--raw-dir", type=Path)
    parser.add_argument("--final-dir", type=Path, required=True)
    parser.add_argument("--verify-only", action="store_true",
                        help="re-run audits and gates on existing artifacts, no rebuild")
    parser.add_argument("--reduced", action="store_true",
                        help="allow a smaller corpus; result is NOT acceptance evidence")
    parser.add_argument("--min-records", type=int, default=FULL_MIN_RECORDS)
    args = parser.parse_args()

    full = not args.reduced
    if full and args.min_records != FULL_MIN_RECORDS:
        parser.error("--min-records can only be changed together with --reduced")
    if args.min_records < 1:
        parser.error("--min-records must be positive")
    if not args.verify_only and args.raw_dir is None:
        parser.error("--raw-dir is required unless --verify-only is used")

    processed, indexes = args.final_dir / "processed", args.final_dir / "indexes"
    evidence_dir = args.final_dir / "evidence"
    mode = "FULL ACCEPTANCE" if full else "REDUCED-SIZE RUN (not acceptance evidence)"

    if args.verify_only:
        for needed in (processed, indexes / "barrels", indexes / "lexicon.json"):
            if not needed.exists():
                raise SystemExit(f"--verify-only needs existing artifacts, missing: {needed}")
        evidence_dir.mkdir(exist_ok=True)
        log_name, summary_name = "verify_log.txt", "verify_summary.json"
    else:
        if processed.exists() or indexes.exists():
            raise SystemExit(f"{args.final_dir} already has output. Use a new folder "
                             "(barrels refuses to overwrite), or use --verify-only.")
        evidence_dir.mkdir(parents=True)
        log_name, summary_name = "build_log.txt", "summary.json"

    repo = Path.cwd().resolve().parent
    hide = {str(args.final_dir.resolve()): "<FINAL_DIR>", str(repo): "<REPO>",
            str(Path.home()): "<HOME>"}
    if args.raw_dir is not None:
        hide[str(args.raw_dir.resolve())] = "<RAW_DIR>"
    evidence = Evidence(evidence_dir / log_name, hide)
    log = evidence.log
    log.write_text("", encoding="utf-8")
    ram = physical_ram_gb()
    evidence.write(f"MODE: {mode}\npython {platform.python_version()} | {platform.platform()} "
                   f"| {platform.processor()} | physical RAM {ram} GiB (as reported by the OS)\n")

    if not args.verify_only:
        run("1 preprocess (normalization final)",
            ["-m", "app.preprocessing", "--raw-dir", str(args.raw_dir),
             "--out-dir", str(processed), "--min-records", str(args.min_records),
             "--normalization", "final"], evidence)
        run("2 lexicon + forward + inverted",
            ["-m", "app.build_indexes", "--processed-dir", str(processed),
             "--index-dir", str(indexes)], evidence)
        run("3 barrels",
            ["-m", "app.barrels", "--inverted-path", str(indexes / "inverted_index.jsonl"),
             "--barrel-dir", str(indexes / "barrels")], evidence)
        run("4 document catalog",
            ["-m", "app.document_store", "--processed-dir", str(processed),
             "--index-dir", str(indexes)], evidence)

    # The corpus must really use the final normalization.
    report_file = processed / "audit_report.json"
    try:
        normalization = json.loads(report_file.read_text(encoding="utf-8")).get("normalization")
    except (OSError, ValueError):
        normalization = None
    if normalization != "final":
        raise SystemExit(f"processed data is not built with normalization 'final' "
                         f"(found {normalization!r}). Rebuild with the final normalization.")

    audit = ["-m", "app.index_audit", "--processed-dir", str(processed),
             "--index-dir", str(indexes)]
    if full:
        if not has_flag("app.index_audit", FULL_FLAG):
            raise SystemExit(f"app.index_audit has no {FULL_FLAG} option. A full run must "
                             "enforce the full-dataset gate: fix the flag name in this script.")
        audit.append(FULL_FLAG)
    run("5 independent index audit" + (" (full gate)" if full else " (reduced)"), audit, evidence)
    run("6 barrel acceptance",
        ["-m", "app.barrel_acceptance", "--inverted-path",
         str(indexes / "inverted_index.jsonl"), "--barrel-dir", str(indexes / "barrels")],
        evidence)

    report = ["scripts/corpus_report.py", "--processed-dir", str(processed),
              "--index-dir", str(indexes)]
    if full:
        report.append("--require-gates")  # exit 1 if >45,000 ACNs / median >= 100 fails
    corpus = json.loads(run("7 corpus report" + (" (gates enforced)" if full else ""),
                            report, evidence))
    if not args.verify_only:
        run("8 autocomplete (backend only)",
            ["scripts/benchmark_autocomplete.py", "--index-dir", str(indexes)], evidence)

    summary = {
        "mode": mode,
        "result": "PASS" if full else "REDUCED-SIZE RUN: NOT ACCEPTANCE EVIDENCE",
        "finished_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_code": git_state(),
        "machine": {"python": platform.python_version(), "os": platform.platform(),
                    "cpu": platform.processor(), "physical_ram_gib_reported_by_os": ram},
        "normalization": normalization,
        "steps_this_run": evidence.steps,
        "note": ("audits re-run on existing artifacts; build timings are in build_log.txt"
                 if args.verify_only else "timings are from this build"),
        "corpus_report": corpus,
    }
    (evidence_dir / summary_name).write_text(json.dumps(summary, indent=2), encoding="utf-8")

    # Also keep a sanitized copy of an earlier, unsanitized build log (if any).
    old = evidence_dir / "build_log.txt"
    if args.verify_only and old.is_file():
        (evidence_dir / "build_log.sanitized.txt").write_text(
            evidence.clean(old.read_text(encoding="utf-8")), encoding="utf-8")

    print(f"\nALL STEPS PASSED ({mode}).\nLog: {log}\nSummary: {evidence_dir / summary_name}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())