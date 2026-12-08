"""The scaling tool must measure real disk barrels and fail on wrong counts."""
from scripts.benchmark_search import (
    SyntheticCatalog, build_fixture, expected_count, measure, run, tokens_for,
)
import pytest


def test_synthetic_catalog_matches_fixture_tokens():
    catalog = SyntheticCatalog(200)
    for doc_id in range(1,201):
        assert catalog.metadata(doc_id)["token_count"] == len(tokens_for(doc_id))
    assert catalog.metadata(0) is None
    assert catalog.get(201) is None


def test_benchmark_fresh_process_is_explicitly_synthetic():
    report = run([120], 2)
    assert report["production_evidence"] is False
    result = report["results"][0]
    assert result["documents"] == 120
    assert result["queries"]["five_broad"]["matches"] == 120
    assert result["queries"]["five_selective"]["matches"] == 1
    assert result["queries"]["missing"]["matches"] == 0
    assert all(len(q["samples_ms"]) == 2 for q in result["queries"].values())


def test_incorrect_snapshot_count_fails(tmp_path):
    build_fixture(tmp_path, 120)
    with pytest.raises(RuntimeError, match="incorrect match count"):
        measure(tmp_path, 121, 1)
