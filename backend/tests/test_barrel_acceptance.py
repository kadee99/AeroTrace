"""Test the independent acceptance harness without requiring app.barrels.

These fixtures are written directly from known postings; they do not call
the future barrel builder. FakeReader is a test double, not a real reader.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.barrel_acceptance import AcceptanceError, main, verify_barrels


def line(term, postings):
    return (json.dumps({"term_id": term, "postings": postings},
                       separators=(",", ":")) + "\n").encode()


@pytest.fixture
def sample(tmp_path):
    expected = {
        0: [(1, 2, [0, 2])],
        1: [(1, 1, [1]), (2, 1, [0])],
        2: [(2, 1, [1])],
        3: [(3, 1, [0])],
        4: [(3, 1, [1])],
        5: [(4, 30, list(range(30)))],
    }
    source = tmp_path / "inverted_index.jsonl"
    root = tmp_path / "barrels"
    root.mkdir()
    rows = {term: line(term, postings) for term, postings in expected.items()}
    source.write_bytes(b"".join(rows.values()))
    groups = [[0, 1], [2, 3, 4], [5]]
    target = max(sum(len(rows[t]) for t in group) for group in groups[:2])
    # Deliberately create an oversized, dedicated single-term barrel.
    assert len(rows[5]) > target
    entries = {}
    for i, group in enumerate(groups):
        name = f"barrel-{i:06}.jsonl"
        offset = 0
        for term in group:
            entries[str(term)] = {
                "barrel": name, "offset": offset, "length": len(rows[term]),
                "doc_freq": len(expected[term]),
            }
            offset += len(rows[term])
        (root / name).write_bytes(b"".join(rows[t] for t in group))
    manifest = {
        "format": "aerotrace-barrels", "version": 1, "target_bytes": target,
        "terms": entries,
    }
    save_manifest(root, manifest)
    return source, root, manifest, expected


def save_manifest(root, manifest):
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


class FakeReader:
    def __init__(self, expected):
        self.expected = expected
        self.batches = []

    def terms(self):
        return sorted(self.expected)

    def get(self, term_id):
        return self.expected.get(term_id, [])

    def get_many(self, term_ids):
        self.batches.append(term_ids)
        return {term: self.get(term) for term in term_ids}

    def doc_freq(self, term_id):
        return len(self.get(term_id))


def test_storage_exact_counts_and_oversized_term(sample):
    source, root, _, _ = sample
    result = verify_barrels(source, root)
    assert result["status"] == "PASS"
    assert result["scope"] == "storage-only"
    assert result["terms"] == 6
    assert result["postings"] == 7
    assert result["tokens"] == 37
    assert result["barrels"] == 3
    assert result["reader_batches_checked"] == 0
    assert result["selective_io_measured"] is False


def test_reader_contract_and_five_term_batch(sample):
    source, root, _, expected = sample
    reader = FakeReader(expected)
    result = verify_barrels(source, root, reader)
    assert result["scope"] == "storage-and-reader"
    assert result["reader_batches_checked"] == 2
    assert reader.batches[0] == [0, 1, 2, 3, 4, 0]


def test_fake_reader_wrong_postings_detected(sample):
    source, root, _, expected = sample
    expected[0] = []
    with pytest.raises(AcceptanceError, match="reader batch mismatch"):
        verify_barrels(source, root, FakeReader(expected))


@pytest.mark.parametrize("field,value,message", [
    ("barrel", "../outside.jsonl", "unsafe barrel filename"),
    ("barrel", "/tmp/outside.jsonl", "unsafe barrel filename"),
    ("offset", -1, "invalid offset"),
    ("offset", 1, "gap/overlap"),
    ("length", 1000000, "truncated/out-of-bounds"),
    ("length", True, "invalid offset"),
    ("doc_freq", 999, "doc_freq mismatch"),
])
def test_manifest_corruption(sample, field, value, message):
    source, root, manifest, _ = sample
    manifest["terms"]["0"][field] = value
    save_manifest(root, manifest)
    with pytest.raises(AcceptanceError, match=message):
        verify_barrels(source, root)


def test_truncated_file(sample):
    source, root, _, _ = sample
    path = root / "barrel-000000.jsonl"
    path.write_bytes(path.read_bytes()[:-1])
    with pytest.raises(AcceptanceError, match="truncated"):
        verify_barrels(source, root)


def test_missing_file(sample):
    source, root, _, _ = sample
    (root / "barrel-000001.jsonl").unlink()
    with pytest.raises(AcceptanceError, match="missing or unsafe barrel"):
        verify_barrels(source, root)


def test_extra_bytes(sample):
    source, root, _, _ = sample
    path = root / "barrel-000002.jsonl"
    with path.open("ab") as stream:
        stream.write(b"\n")
    with pytest.raises(AcceptanceError, match="trailing/unreferenced"):
        verify_barrels(source, root)


def test_valid_json_wrong_posting(sample):
    source, root, _, _ = sample
    path = root / "barrel-000000.jsonl"
    path.write_bytes(path.read_bytes().replace(b"[0,2]", b"[0,3]", 1))
    with pytest.raises(AcceptanceError, match="stored posting mismatch"):
        verify_barrels(source, root)


def test_duplicate_manifest_keys(sample):
    source, root, _, _ = sample
    path = root / "manifest.json"
    path.write_bytes(path.read_bytes().replace(b'"version": 1', b'"version": 1, "version": 1'))
    with pytest.raises(AcceptanceError, match="duplicate JSON key"):
        verify_barrels(source, root)


def test_extra_unreferenced_barrel(sample):
    source, root, _, _ = sample
    (root / "barrel-999999.jsonl").write_bytes(b"")
    with pytest.raises(AcceptanceError, match="unreferenced"):
        verify_barrels(source, root)


def test_oversized_multi_term_barrel(sample):
    source, root, manifest, _ = sample
    manifest["target_bytes"] = 1
    save_manifest(root, manifest)
    with pytest.raises(AcceptanceError, match="oversized multi-term"):
        verify_barrels(source, root)


def test_symlink_escape(sample, tmp_path):
    source, root, _, _ = sample
    path = root / "barrel-000000.jsonl"
    outside = tmp_path / "outside.jsonl"
    path.rename(outside)
    try:
        path.symlink_to(outside)
    except OSError:
        pytest.skip("symlink unavailable on this system")
    with pytest.raises(AcceptanceError, match="unsafe barrel"):
        verify_barrels(source, root)


def test_empty_source(tmp_path):
    root = tmp_path / "barrels"
    root.mkdir()
    source = tmp_path / "inverted.jsonl"
    source.write_bytes(b"")
    save_manifest(root, {"format": "aerotrace-barrels", "version": 1,
                         "target_bytes": 100, "terms": {}})
    result = verify_barrels(source, root, FakeReader({}))
    assert result["terms"] == result["barrels"] == 0


def test_cli_storage_only(sample, capsys):
    source, root, _, _ = sample
    assert main(["--inverted-path", str(source), "--barrel-dir", str(root),
                 "--storage-only"]) == 0
    assert json.loads(capsys.readouterr().out)["scope"] == "storage-only"
