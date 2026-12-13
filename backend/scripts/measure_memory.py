#!/usr/bin/env python3
"""Sample a local server process tree during a separately executed workload.

RSS sums can double-count shared pages; sampling can miss transient peaks.
The reported threshold applies only to the observed tree, not the whole app
including separate browser or hosting processes. Never substitute this for a
full-corpus acceptance run.
"""
from __future__ import annotations

import argparse
import json
import math
import platform
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path

LIMIT_BYTES = 2_000_000_000


def summarize(samples: list[dict], limit: int = LIMIT_BYTES) -> dict:
    if not samples:
        raise ValueError("No memory samples were captured")
    sizes = [row["rss_bytes"] for row in samples]
    if any(type(size) is not int or size < 0 for size in sizes):
        raise ValueError("Invalid RSS sample")
    ordered = sorted(sizes)
    peak = max(sizes)
    return {
        "sample_count": len(sizes),
        "peak_sampled_rss_bytes": peak,
        "median_rss_bytes": statistics.median(sizes),
        "p95_rss_bytes": ordered[math.ceil(.95 * len(ordered)) - 1],
        "maximum_process_count": max(row["process_count"] for row in samples),
        "limit_bytes": limit,
        "observed_samples_within_limit": peak <= limit,
    }


def sample_tree(root, psutil) -> dict:
    # Verify the root is still the original process, not a recycled PID.
    if not root.is_running():
        raise RuntimeError("The monitored process exited")
    processes = [root, *root.children(recursive=True)]
    rss, count, seen = 0, 0, set()
    for process in processes:
        if process.pid in seen:
            continue
        seen.add(process.pid)
        try:
            rss += process.memory_info().rss
            count += 1
        except psutil.NoSuchProcess:
            if process.pid == root.pid:
                raise RuntimeError("The monitored root exited during sampling") from None
            # A transient child disappeared; don't silently certify this sample.
            raise RuntimeError("A child exited during sampling; rerun on a stable process tree") from None
    if not root.is_running():
        raise RuntimeError("The monitored process exited during sampling")
    return {"rss_bytes": rss, "process_count": count}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", required=True, type=int, help="PID of the local API server root")
    parser.add_argument("--seconds", type=float, default=120)
    parser.add_argument("--interval", type=float, default=.1)
    parser.add_argument("--workload", required=True, help="Describe the separately executed workload")
    parser.add_argument("--commit", help="Commit SHA of the monitored candidate")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.pid <= 0 or not 1 <= args.seconds <= 3600 or not .05 <= args.interval <= 5:
        parser.error("invalid PID, duration or interval")
    if args.interval >= args.seconds or not args.workload.strip():
        parser.error("interval must be shorter than duration and workload must be named")
    try:
        import psutil
    except ImportError:
        parser.error("Install optional benchmark requirements: python -m pip install -r requirements-benchmark.txt")
    report = {
        "kind": "sampled_server_process_tree_rss",
        "platform": platform.platform(),
        "measured_at_utc": datetime.now(timezone.utc).isoformat(),
        "reported_release_commit": args.commit,
        "root_pid": args.pid,
        "reported_workload": args.workload,
        "requested_seconds": args.seconds,
        "interval_seconds": args.interval,
        "limit_bytes": LIMIT_BYTES,
        "scope": "Sampled sum of server tree RSS; excludes unrelated processes; may double-count shared pages or miss short peaks",
        "measurement_complete": False,
        "samples": [],
    }
    started = time.monotonic()
    try:
        root = psutil.Process(args.pid)
        report["root_create_time"] = root.create_time()
        while True:
            elapsed = time.monotonic() - started
            row = sample_tree(root, psutil)
            report["samples"].append({"elapsed_seconds": elapsed, **row})
            if elapsed >= args.seconds:
                break
            time.sleep(min(args.interval, max(0, args.seconds - elapsed)))
        report["summary"] = summarize(report["samples"])
        report["measurement_complete"] = True
    except (psutil.Error, OSError, ValueError, RuntimeError, KeyboardInterrupt) as exc:
        report["error"] = str(exc) or type(exc).__name__
        if report["samples"]:
            report["summary"] = summarize(report["samples"])
    report["actual_seconds"] = time.monotonic() - started
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "samples"}, indent=2))
    return 0 if report["measurement_complete"] and report["summary"]["observed_samples_within_limit"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
