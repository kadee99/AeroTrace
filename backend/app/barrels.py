"""Build and query disk-backed barrels for the positional inverted index."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Iterable, NoReturn

DEFAULT_INDEX_DIR = Path(__file__).resolve().parents[2] / "data" / "indexes"
DEFAULT_TARGET_BYTES = 4 * 1024 * 1024
_BARREL_NAME = re.compile(r"barrel-[0-9]{6}\.jsonl\Z")
_MANIFEST_FIELDS = {"barrel", "offset", "length", "doc_freq"}

Posting = tuple[int, int, list[int]]


class BarrelError(ValueError):
    """A source index, barrel manifest, or barrel record is invalid."""


def _is_int(value: object) -> bool:
    return type(value) is int


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key!r}")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> NoReturn:
    raise ValueError(f"invalid JSON constant: {value}")


def _decode_json(raw: bytes, where: str) -> object:
    try:
        return json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_json_constant,
        )
    except (UnicodeDecodeError, ValueError) as exc:
        raise BarrelError(f"{where}: invalid JSON: {exc}") from exc


def _parse_record(raw: bytes, where: str) -> tuple[int, list[Posting]]:
    obj = _decode_json(raw, where)
    if not isinstance(obj, dict):
        raise BarrelError(f"{where}: expected a JSON object")

    term_id = obj.get("term_id")
    if not _is_int(term_id) or term_id < 0:
        raise BarrelError(f"{where}: term_id must be a non-negative integer")
    rows = obj.get("postings")
    if not isinstance(rows, list) or not rows:
        raise BarrelError(f"{where}: postings must be a non-empty list")

    postings: list[Posting] = []
    last_doc_id = -1
    for row in rows:
        if not isinstance(row, list) or len(row) != 3:
            raise BarrelError(f"{where}: malformed posting for term {term_id}")
        doc_id, frequency, positions = row
        if not _is_int(doc_id) or doc_id < 0 or doc_id <= last_doc_id:
            raise BarrelError(f"{where}: document IDs must be non-negative and ascending")
        if not _is_int(frequency) or frequency <= 0:
            raise BarrelError(f"{where}: posting frequency must be a positive integer")
        if (not isinstance(positions, list)
                or len(positions) != frequency
                or any(not _is_int(position) or position < 0 for position in positions)
                or any(left >= right for left, right in zip(positions, positions[1:]))):
            raise BarrelError(f"{where}: invalid positions or frequency for term {term_id}")
        postings.append((doc_id, frequency, positions))
        last_doc_id = doc_id
    return term_id, postings


def _validate_term_id(term_id: object) -> int:
    if not _is_int(term_id) or term_id < 0:
        raise BarrelError("term_id must be a non-negative integer")
    return term_id


def _safe_barrel_path(root: Path, name: str) -> Path:
    if not isinstance(name, str) or _BARREL_NAME.fullmatch(name) is None:
        raise BarrelError(f"unsafe barrel filename: {name!r}")
    path = root / name
    if path.is_symlink():
        raise BarrelError(f"unsafe barrel file is a symlink: {name}")
    try:
        resolved = path.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise BarrelError(f"cannot resolve barrel file {name}: {exc}") from exc
    if resolved.parent != root or not resolved.is_file():
        raise BarrelError(f"missing or unsafe barrel file: {name}")
    return resolved


def _source_records(path: Path):
    try:
        source = path.open("rb")
    except OSError as exc:
        raise BarrelError(f"cannot open inverted index {path}: {exc}") from exc

    with source:
        previous_term_id = -1
        for line_number, raw in enumerate(source, 1):
            if not raw.strip():
                continue
            where = f"{path}:{line_number}"
            term_id, postings = _parse_record(raw, where)
            if term_id <= previous_term_id:
                raise BarrelError(f"{where}: term IDs must be strictly ascending")
            yield term_id, postings, raw if raw.endswith(b"\n") else raw + b"\n"
            previous_term_id = term_id


def build_barrels(
    inverted_path: Path,
    barrel_dir: Path,
    *,
    target_bytes: int = DEFAULT_TARGET_BYTES,
) -> Path:
    """Stream an inverted JSONL index into term-aligned barrel files.

    The destination must be new or an existing empty directory. A single
    record larger than the target is stored alone in its own barrel.
    """
    inverted_path = Path(inverted_path)
    barrel_dir = Path(barrel_dir)
    if not _is_int(target_bytes) or target_bytes <= 0:
        raise BarrelError("target_bytes must be a positive integer")
    if not inverted_path.is_file():
        raise BarrelError(f"missing inverted index: {inverted_path}")

    parent = barrel_dir.parent
    try:
        parent.mkdir(parents=True, exist_ok=True)
        if barrel_dir.is_symlink():
            raise BarrelError(f"barrel destination must not be a symlink: {barrel_dir}")
        if barrel_dir.exists():
            if not barrel_dir.is_dir() or any(barrel_dir.iterdir()):
                raise BarrelError(f"barrel destination already exists and is not empty: {barrel_dir}")
    except OSError as exc:
        raise BarrelError(f"cannot prepare barrel destination {barrel_dir}: {exc}") from exc

    staging: Path | None = None
    try:
        staging = Path(tempfile.mkdtemp(prefix=f".{barrel_dir.name}.staging-", dir=parent))
        manifest_terms: dict[str, dict[str, object]] = {}
        barrel_number = -1
        barrel_stream = None
        barrel_size = 0

        def open_next_barrel():
            nonlocal barrel_number, barrel_stream, barrel_size
            if barrel_stream is not None:
                barrel_stream.close()
            barrel_number += 1
            if barrel_number > 999999:
                raise BarrelError("barrel count exceeds the six-digit filename limit")
            name = f"barrel-{barrel_number:06d}.jsonl"
            barrel_stream = (staging / name).open("wb")
            barrel_size = 0
            return name

        try:
            for term_id, postings, record in _source_records(inverted_path):
                length = len(record)
                if length > target_bytes:
                    if barrel_stream is not None:
                        barrel_stream.close()
                        barrel_stream = None
                    name = open_next_barrel()
                    offset = 0
                    barrel_stream.write(record)
                    barrel_stream.close()
                    barrel_stream = None
                    barrel_size = 0
                else:
                    if barrel_stream is None or barrel_size + length > target_bytes:
                        name = open_next_barrel()
                    offset = barrel_size
                    barrel_stream.write(record)
                    barrel_size += length

                manifest_terms[str(term_id)] = {
                    "barrel": name,
                    "offset": offset,
                    "length": length,
                    "doc_freq": len(postings),
                }

            if barrel_stream is not None:
                barrel_stream.close()
                barrel_stream = None

            manifest = {
                "format": "aerotrace-barrels",
                "version": 1,
                "target_bytes": target_bytes,
                "terms": manifest_terms,
            }
            manifest_path = staging / "manifest.json"
            with manifest_path.open("w", encoding="utf-8", newline="\n") as stream:
                json.dump(manifest, stream, separators=(",", ":"))
                stream.write("\n")

            if barrel_dir.exists():
                barrel_dir.rmdir()
            os.replace(staging, barrel_dir)
            staging = None
            return barrel_dir / "manifest.json"
        finally:
            if barrel_stream is not None:
                barrel_stream.close()
    except BarrelError:
        raise
    except (OSError, ValueError) as exc:
        raise BarrelError(f"failed to build barrels in {barrel_dir}: {exc}") from exc
    finally:
        if staging is not None and staging.exists():
            shutil.rmtree(staging)


class BarrelIndex:
    """Metadata-only reader that fetches just requested posting records."""

    def __init__(self, root: Path, terms: dict[int, dict[str, object]]):
        self._root = root
        self._terms = terms
        self._term_ids = sorted(terms)

    @classmethod
    def open(cls, barrel_dir: Path) -> "BarrelIndex":
        root = Path(barrel_dir)
        if root.is_symlink() or not root.is_dir():
            raise BarrelError(f"missing or unsafe barrel directory: {root}")
        try:
            root = root.resolve(strict=True)
            manifest_path = root / "manifest.json"
            if manifest_path.is_symlink():
                raise BarrelError("manifest must not be a symlink")
            if manifest_path.resolve(strict=True).parent != root:
                raise BarrelError("manifest path escapes barrel directory")
            raw_manifest = manifest_path.read_bytes()
        except BarrelError:
            raise
        except (OSError, RuntimeError) as exc:
            raise BarrelError(f"cannot read barrel manifest in {root}: {exc}") from exc

        manifest = _decode_json(raw_manifest, "manifest")
        if not isinstance(manifest, dict):
            raise BarrelError("manifest must be a JSON object")
        if manifest.get("format") != "aerotrace-barrels":
            raise BarrelError("invalid or missing barrel manifest format")
        if not _is_int(manifest.get("version")) or manifest["version"] != 1:
            raise BarrelError("unsupported or missing barrel manifest version")
        target_bytes = manifest.get("target_bytes")
        if not _is_int(target_bytes) or target_bytes <= 0:
            raise BarrelError("manifest target_bytes must be a positive integer")
        raw_terms = manifest.get("terms")
        if not isinstance(raw_terms, dict):
            raise BarrelError("manifest terms must be a mapping")

        terms: dict[int, dict[str, object]] = {}
        seen_barrels: set[str] = set()
        current_barrel = None
        expected_offset = 0
        previous_term_id = -1
        for raw_term_id, entry in raw_terms.items():
            if (not isinstance(raw_term_id, str) or not raw_term_id.isascii()
                    or not raw_term_id.isdecimal()):
                raise BarrelError(f"invalid manifest term ID: {raw_term_id!r}")
            try:
                term_id = int(raw_term_id)
            except ValueError as exc:
                raise BarrelError(f"invalid manifest term ID: {raw_term_id!r}") from exc
            if str(term_id) != raw_term_id:
                raise BarrelError(f"non-canonical manifest term ID: {raw_term_id!r}")
            if not isinstance(entry, dict) or set(entry) != _MANIFEST_FIELDS:
                raise BarrelError(f"invalid manifest entry for term {term_id}")

            name = entry["barrel"]
            offset, length, doc_freq = (entry[key] for key in ("offset", "length", "doc_freq"))
            if not isinstance(name, str) or _BARREL_NAME.fullmatch(name) is None:
                raise BarrelError(f"unsafe barrel filename for term {term_id}: {name!r}")
            if not _is_int(offset) or offset < 0 or not _is_int(length) or length <= 0:
                raise BarrelError(f"invalid offset/length for term {term_id}")
            if not _is_int(doc_freq) or doc_freq <= 0:
                raise BarrelError(f"invalid doc_freq for term {term_id}")
            if term_id <= previous_term_id:
                raise BarrelError("manifest term IDs must be strictly ascending")
            if name != current_barrel:
                if name in seen_barrels:
                    raise BarrelError(f"barrel records are not contiguous: {name}")
                if offset != 0:
                    raise BarrelError(f"first record offset must be zero in {name}")
                seen_barrels.add(name)
                current_barrel = name
                expected_offset = 0
            if offset != expected_offset:
                raise BarrelError(f"gap or overlap in {name} before term {term_id}")
            expected_offset = offset + length
            terms[term_id] = entry
            previous_term_id = term_id

        return cls(root, terms)

    def _checked_id(self, term_id: object) -> int:
        return _validate_term_id(term_id)

    def get(self, term_id: int) -> list[Posting]:
        term_id = self._checked_id(term_id)
        return self.get_many((term_id,))[term_id]

    def get_many(self, term_ids: Iterable[int]) -> dict[int, list[Posting]]:
        try:
            requested = dict.fromkeys(self._checked_id(term_id) for term_id in term_ids)
        except TypeError as exc:
            raise BarrelError("term_ids must be an iterable of non-negative integers") from exc

        results = {term_id: [] for term_id in requested}
        grouped: dict[str, list[tuple[int, dict[str, object]]]] = {}
        for term_id in requested:
            entry = self._terms.get(term_id)
            if entry is not None:
                grouped.setdefault(entry["barrel"], []).append((term_id, entry))

        for entries in grouped.values():
            entries.sort(key=lambda item: item[1]["offset"])
            name = entries[0][1]["barrel"]
            path = _safe_barrel_path(self._root, name)
            try:
                file_size = path.stat().st_size
                with path.open("rb") as stream:
                    for term_id, entry in entries:
                        offset = entry["offset"]
                        length = entry["length"]
                        if offset + length > file_size:
                            raise BarrelError(f"manifest record exceeds {name} file size")
                        stream.seek(offset)
                        raw = stream.read(length)
                        if len(raw) != length or not raw.endswith(b"\n"):
                            raise BarrelError(f"truncated or incomplete barrel record for term {term_id}")
                        actual_term_id, postings = _parse_record(raw, f"{name} at byte {offset}")
                        if actual_term_id != term_id:
                            raise BarrelError(
                                f"barrel record term ID mismatch: expected {term_id}, got {actual_term_id}"
                            )
                        if len(postings) != entry["doc_freq"]:
                            raise BarrelError(f"barrel record doc_freq mismatch for term {term_id}")
                        results[term_id] = postings
            except BarrelError:
                raise
            except OSError as exc:
                raise BarrelError(f"cannot read barrel {name}: {exc}") from exc
        return results

    def doc_freq(self, term_id: int) -> int:
        term_id = self._checked_id(term_id)
        entry = self._terms.get(term_id)
        return 0 if entry is None else entry["doc_freq"]

    def terms(self) -> list[int]:
        return list(self._term_ids)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inverted-path", type=Path,
                        default=DEFAULT_INDEX_DIR / "inverted_index.jsonl")
    parser.add_argument("--barrel-dir", type=Path, default=DEFAULT_INDEX_DIR / "barrels")
    parser.add_argument("--target-bytes", type=int, default=DEFAULT_TARGET_BYTES)
    args = parser.parse_args(argv)
    try:
        manifest_path = build_barrels(
            args.inverted_path, args.barrel_dir, target_bytes=args.target_bytes
        )
    except BarrelError as exc:
        print(f"BARREL BUILD FAIL: {exc}", file=sys.stderr)
        return 1
    print(f"barrel manifest: {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
