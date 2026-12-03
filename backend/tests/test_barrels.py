"""Tests for streaming barrel construction and selective posting reads."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.barrel_acceptance import verify_barrels
from app.barrels import BarrelError, BarrelIndex, build_barrels, main
from barrel_fixtures import (
    EXPECTED,
    LARGE_TARGET,
    TINY_TARGET,
    record_sizes,
    write_empty_index,
    write_inverted_index,
)


@pytest.fixture
def source(tmp_path: Path) -> Path:
    return write_inverted_index(tmp_path / "inverted_index.jsonl")


def test_build_and_reader_match_source_and_independent_acceptance(source, tmp_path):
    barrel_dir = tmp_path / "barrels"
    manifest_path = build_barrels(source, barrel_dir, target_bytes=TINY_TARGET)

    assert manifest_path == barrel_dir / "manifest.json"
    index = BarrelIndex.open(barrel_dir)
    assert index.terms() == sorted(EXPECTED)
    assert {term: index.get(term) for term in index.terms()} == EXPECTED
    assert verify_barrels(source, barrel_dir, index)["scope"] == "storage-and-reader"

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    oversized = next(term for term, size in record_sizes().items() if size > TINY_TARGET)
    oversized_barrels = {
        entry["barrel"] for term, entry in manifest["terms"].items()
        if int(term) == oversized
    }
    assert len(oversized_barrels) == 1
    assert [
        term for term, entry in manifest["terms"].items()
        if entry["barrel"] in oversized_barrels
    ] == [str(oversized)]


def test_build_output_is_deterministic(source, tmp_path):
    first_dir = tmp_path / "first"
    second_dir = tmp_path / "second"
    build_barrels(source, first_dir, target_bytes=TINY_TARGET)
    build_barrels(source, second_dir, target_bytes=TINY_TARGET)

    def files_by_name(root):
        return {
            path.name: path.read_bytes()
            for path in sorted(root.iterdir(), key=lambda item: item.name)
        }

    assert files_by_name(first_dir) == files_by_name(second_dir)


def test_manifest_offsets_count_crlf_and_added_final_newline(source, tmp_path):
    source_lines = source.read_bytes().splitlines()
    source.write_bytes(b"\r\n".join(source_lines[:-1]) + b"\r\n" + source_lines[-1])
    barrel_dir = tmp_path / "barrels"
    build_barrels(source, barrel_dir, target_bytes=LARGE_TARGET)
    manifest = json.loads((barrel_dir / "manifest.json").read_text(encoding="utf-8"))
    barrel_name = manifest["terms"]["0"]["barrel"]
    barrel_bytes = (barrel_dir / barrel_name).read_bytes()

    expected_records = [line + b"\r\n" for line in source_lines[:-1]]
    expected_records.append(source_lines[-1] + b"\n")
    offset = 0
    for (term_id, entry), expected_record in zip(
        manifest["terms"].items(), expected_records
    ):
        assert entry["barrel"] == barrel_name
        assert entry["offset"] == offset
        assert entry["length"] == len(expected_record)
        assert barrel_bytes[offset:offset + entry["length"]] == expected_record
        assert int(term_id) in EXPECTED
        offset += entry["length"]

    assert offset == len(barrel_bytes)
    index = BarrelIndex.open(barrel_dir)
    assert verify_barrels(source, barrel_dir, index)["scope"] == "storage-and-reader"


def test_get_many_deduplicates_reads_only_requested_records_once_per_barrel(
    source, tmp_path, monkeypatch
):
    barrel_dir = tmp_path / "barrels"
    build_barrels(source, barrel_dir, target_bytes=TINY_TARGET)
    index = BarrelIndex.open(barrel_dir)
    manifest = json.loads((barrel_dir / "manifest.json").read_text(encoding="utf-8"))
    requested = [0, 5, 20, 999, 0]
    wanted = {term: entry for term, entry in manifest["terms"].items()
              if int(term) in {0, 5, 20}}
    opened: list[str] = []
    reads: list[tuple[str, int]] = []
    original_open = Path.open

    class ReadSpy:
        def __init__(self, path: Path, stream):
            self.path = path
            self.stream = stream

        def __enter__(self):
            self.stream.__enter__()
            return self

        def __exit__(self, *args):
            return self.stream.__exit__(*args)

        def seek(self, offset):
            return self.stream.seek(offset)

        def read(self, size=-1):
            reads.append((self.path.name, size))
            return self.stream.read(size)

    def tracked_open(path, *args, **kwargs):
        stream = original_open(path, *args, **kwargs)
        if path.name.startswith("barrel-"):
            opened.append(path.name)
            return ReadSpy(path, stream)
        return stream

    monkeypatch.setattr(Path, "open", tracked_open)
    result = index.get_many(requested)

    assert result == {0: EXPECTED[0], 5: EXPECTED[5], 20: EXPECTED[20], 999: []}
    assert len(opened) == len(set(opened))
    assert set(opened) == {entry["barrel"] for entry in wanted.values()}
    assert set(reads) == {
        (manifest["terms"][str(term)]["barrel"],
         manifest["terms"][str(term)]["length"])
        for term in {0, 5, 20}
    }
    assert len(reads) == 3


def test_get_many_reads_records_in_file_order(source, tmp_path, monkeypatch):
    barrel_dir = tmp_path / "barrels"
    build_barrels(source, barrel_dir, target_bytes=LARGE_TARGET)
    index = BarrelIndex.open(barrel_dir)
    manifest = json.loads((barrel_dir / "manifest.json").read_text(encoding="utf-8"))
    requested = [20, 0, 9]
    seek_offsets: list[int] = []
    original_open = Path.open

    class ReadSpy:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            self.stream.__enter__()
            return self

        def __exit__(self, *args):
            return self.stream.__exit__(*args)

        def seek(self, offset):
            seek_offsets.append(offset)
            return self.stream.seek(offset)

        def read(self, size=-1):
            return self.stream.read(size)

    def tracked_open(path, *args, **kwargs):
        stream = original_open(path, *args, **kwargs)
        if path.name.startswith("barrel-"):
            return ReadSpy(stream)
        return stream

    monkeypatch.setattr(Path, "open", tracked_open)
    result = index.get_many(requested)

    assert result == {term: EXPECTED[term] for term in requested}
    expected_offsets = sorted(manifest["terms"][str(term)]["offset"] for term in requested)
    assert seek_offsets == expected_offsets


def test_metadata_lookups_do_not_open_barrel_files(source, tmp_path, monkeypatch):
    barrel_dir = tmp_path / "barrels"
    build_barrels(source, barrel_dir, target_bytes=TINY_TARGET)
    index = BarrelIndex.open(barrel_dir)
    original_open = Path.open

    def reject_barrel_open(path, *args, **kwargs):
        if path.name.startswith("barrel-"):
            raise AssertionError("metadata lookup opened a barrel")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", reject_barrel_open)
    assert index.doc_freq(0) == len(EXPECTED[0])
    assert index.doc_freq(999) == 0
    assert index.terms() == sorted(EXPECTED)


@pytest.mark.parametrize("term_id", [-1, True, "0", 0.0])
def test_invalid_term_ids_raise_clear_error(source, tmp_path, term_id):
    barrel_dir = tmp_path / "barrels"
    build_barrels(source, barrel_dir, target_bytes=TINY_TARGET)
    index = BarrelIndex.open(barrel_dir)

    for lookup in (index.get, index.doc_freq):
        with pytest.raises(BarrelError, match="non-negative integer"):
            lookup(term_id)
    with pytest.raises(BarrelError, match="non-negative integer"):
        index.get_many([0, term_id])


def test_truncated_requested_record_fails_instead_of_looking_missing(source, tmp_path):
    barrel_dir = tmp_path / "barrels"
    build_barrels(source, barrel_dir, target_bytes=TINY_TARGET)
    index = BarrelIndex.open(barrel_dir)
    entry = json.loads((barrel_dir / "manifest.json").read_text())["terms"]["0"]
    path = barrel_dir / entry["barrel"]
    path.write_bytes(path.read_bytes()[:entry["offset"] + entry["length"] - 1])

    with pytest.raises(BarrelError, match="file size|truncated|incomplete"):
        index.get(0)


@pytest.mark.parametrize(
    ("stage", "message"),
    [
        ("root", "cannot read barrel manifest"),
        ("manifest", "cannot read barrel manifest"),
        ("barrel", "cannot resolve barrel file"),
    ],
)
def test_path_resolution_failures_are_reported_as_barrel_errors(
    source, tmp_path, monkeypatch, stage, message
):
    barrel_dir = tmp_path / "barrels"
    build_barrels(source, barrel_dir, target_bytes=TINY_TARGET)
    index = BarrelIndex.open(barrel_dir)
    original_resolve = Path.resolve
    failing_path = {
        "root": barrel_dir,
        "manifest": barrel_dir / "manifest.json",
        "barrel": barrel_dir / json.loads(
            (barrel_dir / "manifest.json").read_text(encoding="utf-8")
        )["terms"]["0"]["barrel"],
    }[stage]

    def fail_with_symlink_loop(path, *args, **kwargs):
        if path == failing_path:
            raise RuntimeError("symlink loop")
        return original_resolve(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", fail_with_symlink_loop)
    with pytest.raises(BarrelError, match=message):
        if stage == "barrel":
            index.get(0)
        else:
            BarrelIndex.open(barrel_dir)


def test_malformed_source_does_not_publish_or_leave_staging(tmp_path):
    source = tmp_path / "invalid.jsonl"
    source.write_text('{"term_id":1,"postings":[[3,2,[0]]]}\n', encoding="utf-8")
    destination = tmp_path / "barrels"

    with pytest.raises(BarrelError, match="positions or frequency"):
        build_barrels(source, destination, target_bytes=64)

    assert not destination.exists()
    assert list(tmp_path.glob(".barrels.staging-*")) == []


def test_storage_failure_does_not_publish_or_leave_staging(source, tmp_path, monkeypatch):
    destination = tmp_path / "barrels"
    original_open = Path.open

    def fail_barrel_creation(path, *args, **kwargs):
        if path.name.startswith("barrel-") and ".barrels.staging-" in str(path.parent):
            raise OSError("simulated storage failure")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fail_barrel_creation)
    with pytest.raises(BarrelError, match="failed to build barrels"):
        build_barrels(source, destination, target_bytes=TINY_TARGET)

    assert not destination.exists()
    assert list(tmp_path.glob(".barrels.staging-*")) == []


def test_existing_nonempty_destination_is_unchanged(source, tmp_path):
    destination = tmp_path / "barrels"
    destination.mkdir()
    marker = destination / "keep.txt"
    marker.write_text("unchanged", encoding="utf-8")

    with pytest.raises(BarrelError, match="already exists"):
        build_barrels(source, destination, target_bytes=TINY_TARGET)

    assert marker.read_text(encoding="utf-8") == "unchanged"
    assert list(destination.iterdir()) == [marker]


def test_empty_source_builds_empty_manifest_and_returns_unknowns(tmp_path):
    source = write_empty_index(tmp_path / "empty.jsonl")
    barrel_dir = tmp_path / "barrels"
    build_barrels(source, barrel_dir, target_bytes=100)
    index = BarrelIndex.open(barrel_dir)

    assert index.terms() == []
    assert index.get(5) == []
    assert index.get_many([5, 5]) == {5: []}
    assert index.doc_freq(5) == 0


def test_cli_builds_barrels_and_reports_manifest(source, tmp_path, capsys):
    barrel_dir = tmp_path / "barrels"
    result = main([
        "--inverted-path", str(source),
        "--barrel-dir", str(barrel_dir),
        "--target-bytes", str(TINY_TARGET),
    ])

    assert result == 0
    assert capsys.readouterr().out.strip() == f"barrel manifest: {barrel_dir / 'manifest.json'}"
    assert BarrelIndex.open(barrel_dir).terms() == sorted(EXPECTED)


def test_cli_reports_build_errors_without_traceback(tmp_path, capsys):
    result = main([
        "--inverted-path", str(tmp_path / "missing.jsonl"),
        "--barrel-dir", str(tmp_path / "barrels"),
    ])

    captured = capsys.readouterr()
    assert result == 1
    assert captured.out == ""
    assert captured.err.startswith("BARREL BUILD FAIL: missing inverted index:")


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("format", "other-format", "format"),
        ("version", True, "version"),
        ("target_bytes", 0, "target_bytes"),
        ("terms", [], "terms"),
    ],
)
def test_open_rejects_invalid_manifest_metadata(source, tmp_path, field, value, message):
    barrel_dir = tmp_path / "barrels"
    build_barrels(source, barrel_dir, target_bytes=TINY_TARGET)
    manifest_path = barrel_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest[field] = value
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(BarrelError, match=message):
        BarrelIndex.open(barrel_dir)


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_open_rejects_nonstandard_json_constants(source, tmp_path, constant):
    barrel_dir = tmp_path / "barrels"
    build_barrels(source, barrel_dir, target_bytes=TINY_TARGET)
    manifest_path = barrel_dir / "manifest.json"
    raw_manifest = manifest_path.read_text(encoding="utf-8").rstrip()
    manifest_path.write_text(
        raw_manifest[:-1] + f',"extra":{constant}}}\n',
        encoding="utf-8",
    )

    with pytest.raises(BarrelError, match="invalid JSON constant"):
        BarrelIndex.open(barrel_dir)


@pytest.mark.parametrize(
    "filename",
    [
        "../outside.jsonl",
        "C:\\outside\\barrel-000000.jsonl",
        "subdir/barrel-000000.jsonl",
        "untrusted.jsonl",
    ],
)
def test_open_rejects_unsafe_manifest_barrel_names(source, tmp_path, filename):
    barrel_dir = tmp_path / "barrels"
    build_barrels(source, barrel_dir, target_bytes=TINY_TARGET)
    manifest_path = barrel_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["terms"]["0"]["barrel"] = filename
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(BarrelError, match="unsafe barrel filename"):
        BarrelIndex.open(barrel_dir)


@pytest.mark.parametrize(
    ("corruption", "message"),
    [
        ("wrong-term", "term ID mismatch"),
        ("wrong-doc-freq", "doc_freq mismatch"),
        ("past-eof", "file size"),
        ("missing-file", "cannot resolve barrel file"),
    ],
)
def test_lookup_rejects_corrupt_requested_record(source, tmp_path, corruption, message):
    barrel_dir = tmp_path / "barrels"
    build_barrels(source, barrel_dir, target_bytes=1)
    manifest_path = barrel_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entry = manifest["terms"]["2"]
    barrel_path = barrel_dir / entry["barrel"]

    if corruption == "wrong-term":
        barrel_path.write_bytes(
            barrel_path.read_bytes().replace(b'"term_id":2', b'"term_id":3', 1)
        )
    elif corruption == "wrong-doc-freq":
        entry["doc_freq"] += 1
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    elif corruption == "past-eof":
        entry["length"] += 100
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    else:
        barrel_path.unlink()

    index = BarrelIndex.open(barrel_dir)
    with pytest.raises(BarrelError, match=message):
        index.get(2)


@pytest.mark.parametrize(
    "raw",
    [
        b'{"term_id":0,"postings":[[1,1,[0]]]}\n{"term_id":0,"postings":[[2,1,[0]]]}\n',
        b'{"term_id":1,"postings":[[1,1,[0]]]}\n{"term_id":0,"postings":[[2,1,[0]]]}\n',
        b'{"term_id":0,"term_id":1,"postings":[[1,1,[0]]]}\n',
    ],
)
def test_invalid_source_order_and_duplicate_keys_leave_no_output(tmp_path, raw):
    source = tmp_path / "invalid.jsonl"
    source.write_bytes(raw)
    destination = tmp_path / "barrels"

    with pytest.raises(BarrelError):
        build_barrels(source, destination, target_bytes=TINY_TARGET)

    assert not destination.exists()
    assert list(tmp_path.glob(".barrels.staging-*")) == []


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_builder_rejects_nonstandard_json_constants_without_publishing(tmp_path, constant):
    source = tmp_path / "invalid.jsonl"
    source.write_text(
        f'{{"term_id":0,"postings":[[1,1,[0]]],"extra":{constant}}}\n',
        encoding="utf-8",
    )
    destination = tmp_path / "barrels"

    with pytest.raises(BarrelError, match="invalid JSON constant"):
        build_barrels(source, destination, target_bytes=TINY_TARGET)

    assert not destination.exists()
    assert list(tmp_path.glob(".barrels.staging-*")) == []
