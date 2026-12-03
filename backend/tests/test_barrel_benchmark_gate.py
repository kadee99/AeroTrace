"""Regression checks for the acceptance tooling, independent of app.barrels."""
from __future__ import annotations

import json
import sys
from types import SimpleNamespace

from barrel_fixtures import write_inverted_index
from scripts import benchmark_barrels as bench
from scripts import run_barrel_checks as checks


def args_for(tmp_path, extra=()):
    return [
        "--inverted-path", str(write_inverted_index(tmp_path / "source.jsonl")),
        "--workload", str(tmp_path / "workload.json"),
        "--output", str(tmp_path / "report.json"),
        "--runs", "2", "--passes", "2", *extra,
    ]


def test_real_sample_baseline(tmp_path):
    assert bench.main(args_for(tmp_path)) == 0
    report = json.loads((tmp_path / "report.json").read_text())
    assert report["barrels"] is None
    assert report["environment"]["python"]
    assert report["baseline"]["digests_consistent"]
    for group in bench.GROUPS:
        stats = report["baseline"]["workloads"][group]
        assert stats["first_pass_p95_ms"] >= stats["first_pass_median_ms"] >= 0
        assert stats["repeated_pass_p95_ms"] >= stats["repeated_pass_median_ms"] >= 0


def test_requested_comparison_missing_is_not_success(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "app.barrels", None)
    assert bench.main(args_for(tmp_path, ["--barrel-dir", str(tmp_path / "barrels")])) == 1
    report = json.loads((tmp_path / "report.json").read_text())
    assert report["barrels"]["status"] == "NOT EXECUTED"


def test_mismatched_comparison_exits_nonzero(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "app.barrels", SimpleNamespace())
    out = tmp_path / "barrels"
    out.mkdir()
    (out / "manifest.json").write_text("{}")
    (out / "barrel-000000.jsonl").write_text("sample")

    def mock_child(args, kind):
        return {
            "startup_seconds": 0.01,
            "peak_rss_bytes": 4096,
            "digests": {g: kind for g in bench.GROUPS},
            "workloads": {
                g: {"queries": 1, "median_pass_seconds": 0.01,
                    "mean_ms_per_query": 10, "first_pass_ms": [10],
                    "repeated_pass_ms": [5]}
                for g in bench.GROUPS
            },
        }

    monkeypatch.setattr(bench, "run_child", mock_child)
    assert bench.main(args_for(tmp_path, ["--barrel-dir", str(out)])) == 1
    report = json.loads((tmp_path / "report.json").read_text())
    assert not report["barrels"]["results_identical_to_baseline"]
    assert report["barrels"]["barrel_count"] == 1


def test_no_selected_contract_check_is_not_success(monkeypatch):
    monkeypatch.setattr(checks.importlib, "import_module",
                        lambda _: SimpleNamespace(build_barrels=lambda: None,
                                                  BarrelIndex=SimpleNamespace(open=lambda: None)))
    assert checks.main(["--only", "impossible-check-name"]) == 2
