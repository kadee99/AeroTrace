"""Tests for Kareem's independent index audit (no dependency on index builders)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.index_audit import IndexAuditError, audit_indexes, main


def write_jsonl(path: Path, records: list[dict]) -> None:
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")


@pytest.fixture
def sample(tmp_path: Path) -> tuple[Path, Path]:
    processed = tmp_path / "processed"
    indexes = tmp_path / "indexes"
    processed.mkdir()
    indexes.mkdir()
    source = {
        "train": [
            {"doc_id": 1, "acn": "1001", "split": "train",
             "tokens": "runway runway landing"},
        ],
        "validation": [
            {"doc_id": 2, "acn": "1002", "split": "validation",
             "tokens": "engine runway"},
        ],
        "test": [
            {"doc_id": 3, "acn": "1003", "split": "test",
             "tokens": "engine"},
        ],
    }
    for split, records in source.items():
        write_jsonl(processed / f"{split}_processed.jsonl", records)
    (indexes / "lexicon.json").write_text(json.dumps({
        "format": "aerotrace-lexicon",
        "version": 1,
        "term_count": 3,
        "terms": {"runway": 0, "landing": 1, "engine": 2},
    }), encoding="utf-8")
    write_jsonl(indexes / "forward_index.jsonl", [
        {"doc_id": 1, "acn": "1001", "split": "train", "length": 3,
         "terms": {"0": [0, 1], "1": [2]}},
        {"doc_id": 2, "acn": "1002", "split": "validation", "length": 2,
         "terms": {"0": [1], "2": [0]}},
        {"doc_id": 3, "acn": "1003", "split": "test", "length": 1,
         "terms": {"2": [0]}},
    ])
    write_jsonl(indexes / "inverted_index.jsonl", [
        {"term_id": 0, "postings": [[1, 2, [0, 1]], [2, 1, [1]]]},
        {"term_id": 1, "postings": [[1, 1, [2]]]},
        {"term_id": 2, "postings": [[2, 1, [0]], [3, 1, [0]]]},
    ])
    return processed, indexes


def test_correct_persisted_indexes_pass_independent_audit(sample):
    processed, indexes = sample
    result = audit_indexes(processed, indexes)
    assert result == {
        "status": "PASS",
        "documents": 3,
        "splits": {"train": 1, "validation": 1, "test": 1},
        "lexicon_terms": 3,
        "postings": 5,
        "tokens": 6,
        "full_dataset_checked": False,
    }


def test_command_line_passes_on_small_fixture(sample, capsys):
    processed, indexes = sample
    assert main(["--processed-dir", str(processed),
                 "--index-dir", str(indexes)]) == 0
    assert '"status": "PASS"' in capsys.readouterr().out


def test_full_dataset_gate_rejects_small_fixture(sample):
    processed, indexes = sample
    with pytest.raises(IndexAuditError, match="must retain >45,000"):
        audit_indexes(processed, indexes, full=True)


def test_wrong_forward_positions_detected(sample):
    processed, indexes = sample
    forward = indexes / "forward_index.jsonl"
    rows = [json.loads(line) for line in forward.read_text().splitlines()]
    rows[0]["terms"]["0"] = [0, 2]
    write_jsonl(forward, rows)
    with pytest.raises(IndexAuditError, match="forward postings differ"):
        audit_indexes(processed, indexes)


def test_missing_inverted_posting_detected(sample):
    processed, indexes = sample
    inverse = indexes / "inverted_index.jsonl"
    rows = [json.loads(line) for line in inverse.read_text().splitlines()]
    rows[0]["postings"].pop()
    write_jsonl(inverse, rows)
    with pytest.raises(IndexAuditError, match="inverted index disagrees"):
        audit_indexes(processed, indexes)


def test_bad_frequency_detected(sample):
    processed, indexes = sample
    inverse = indexes / "inverted_index.jsonl"
    rows = [json.loads(line) for line in inverse.read_text().splitlines()]
    rows[0]["postings"][0][1] = 99
    write_jsonl(inverse, rows)
    with pytest.raises(IndexAuditError, match="invalid inverted positions/frequency"):
        audit_indexes(processed, indexes)


def test_missing_processed_document_detected(sample):
    processed, indexes = sample
    write_jsonl(processed / "test_processed.jsonl", [])
    with pytest.raises(IndexAuditError, match="different document counts"):
        audit_indexes(processed, indexes)


def test_duplicate_source_acn_detected(sample):
    processed, indexes = sample
    source = processed / "test_processed.jsonl"
    record = json.loads(source.read_text())
    record["acn"] = "1001"
    write_jsonl(source, [record])
    with pytest.raises(IndexAuditError, match="duplicate or invalid source ACN"):
        audit_indexes(processed, indexes)


def test_corrupt_lexicon_is_rejected(sample):
    processed, indexes = sample
    lexicon = indexes / "lexicon.json"
    obj = json.loads(lexicon.read_text())
    obj["terms"]["landing"] = 0
    lexicon.write_text(json.dumps(obj), encoding="utf-8")
    with pytest.raises(IndexAuditError, match="duplicate lexicon ID"):
        audit_indexes(processed, indexes)


def test_wrong_forward_identity_detected(sample):
    processed, indexes = sample
    forward = indexes / "forward_index.jsonl"
    rows = [json.loads(line) for line in forward.read_text().splitlines()]
    rows[0]["acn"] = "WRONG"
    write_jsonl(forward, rows)
    with pytest.raises(IndexAuditError, match="forward index identity"):
        audit_indexes(processed, indexes)
