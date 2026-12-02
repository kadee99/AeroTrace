"""Independent milestone-2 acceptance check for the agreed barrel format.

This verifies the persisted files against the original inverted-index JSONL
without using the barrel builder or loading all original postings into RAM.
With a real reader, it also verifies the public single/batch lookup API.

Run from backend/ after building barrels:
    python -m app.barrel_acceptance
    python -m app.barrel_acceptance --inverted-path PATH --barrel-dir PATH

Use --storage-only explicitly to inspect files without testing the reader.
A storage-only pass is not a complete milestone acceptance result.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Iterator, Protocol

DATA = Path(__file__).resolve().parents[2] / "data" / "indexes"
BARREL_NAME = re.compile(r"barrel-[0-9]{6}\.jsonl")
Posting = tuple[int, int, list[int]]


class AcceptanceError(ValueError):
    """The source, stored barrels, manifest or lookup API failed verification."""


class Reader(Protocol):
    def terms(self) -> list[int]: ...
    def get(self, term_id: int) -> list[Posting]: ...
    def get_many(self, term_ids: list[int]) -> dict[int, list[Posting]]: ...
    def doc_freq(self, term_id: int) -> int: ...


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AcceptanceError(message)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"duplicate JSON key: {key!r}")
        result[key] = value
    return result


def decode(raw: bytes, where: str) -> dict:
    try:
        obj = json.loads(raw, object_pairs_hook=unique_object)
    except (ValueError, UnicodeError) as exc:
        raise AcceptanceError(f"{where}: invalid JSON: {exc}") from exc
    require(isinstance(obj, dict), f"{where}: expected JSON object")
    return obj


def nonnegative(value) -> bool:
    return type(value) is int and value >= 0


def parse_record(obj: dict, where: str) -> tuple[int, list[Posting]]:
    term = obj.get("term_id")
    rows = obj.get("postings")
    require(nonnegative(term), f"{where}: invalid term ID")
    require(isinstance(rows, list) and bool(rows), f"{where}: invalid postings list")
    postings = []
    last_doc = -1
    for row in rows:
        require(isinstance(row, list) and len(row) == 3, f"{where}: malformed posting")
        doc, freq, positions = row
        require(nonnegative(doc) and doc > last_doc, f"{where}: unordered document IDs")
        require(type(freq) is int and freq > 0, f"{where}: invalid frequency")
        require(isinstance(positions, list) and len(positions) == freq,
                f"{where}: positions/frequency mismatch")
        require(all(nonnegative(p) for p in positions), f"{where}: invalid position")
        require(all(a < b for a, b in zip(positions, positions[1:])),
                f"{where}: positions are not strictly increasing")
        postings.append((doc, freq, positions))
        last_doc = doc
    return term, postings


def source_records(path: Path) -> Iterator[tuple[int, list[Posting]]]:
    last = -1
    with path.open("rb") as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            where = f"source line {number}"
            term, postings = parse_record(decode(line, where), where)
            require(term > last, f"{where}: source terms must be ascending")
            yield term, postings
            last = term


def safe_file(root: Path, name: str) -> Path:
    require(isinstance(name, str) and BARREL_NAME.fullmatch(name) is not None,
            f"unsafe barrel filename: {name!r}")
    path = root / name
    require(not path.is_symlink() and path.is_file(), f"missing or unsafe barrel: {name}")
    require(path.resolve().parent == root.resolve(), f"barrel escapes root: {name}")
    return path


def read_manifest(root: Path) -> tuple[int, dict]:
    path = root / "manifest.json"
    require(not path.is_symlink() and path.is_file(), "missing or unsafe manifest")
    obj = decode(path.read_bytes(), "manifest")
    require(obj.get("format") == "aerotrace-barrels", "wrong manifest format")
    require(type(obj.get("version")) is int and obj["version"] == 1,
            "unsupported manifest version")
    target = obj.get("target_bytes")
    require(type(target) is int and target > 0, "invalid target size")
    terms = obj.get("terms")
    require(isinstance(terms, dict), "invalid manifest term mapping")
    for key, entry in terms.items():
        require(isinstance(key, str) and key.isascii() and key.isdecimal()
                and str(int(key)) == key, f"invalid manifest term key: {key!r}")
        require(isinstance(entry, dict), f"invalid manifest entry: {key}")
    return target, terms


def verify_barrels(inverted_path: Path, barrel_dir: Path,
                   reader: Reader | None = None) -> dict:
    """Exact source-to-storage comparison, retaining at most a five-term batch.

    This reads every stored record as an offline verification step. It is not
    the production query path and does not measure selective-query I/O.
    """
    root = Path(barrel_dir)
    require(root.is_dir() and not root.is_symlink(), "missing or unsafe barrel directory")
    target, mapping = read_manifest(root)
    seen: set[int] = set()
    counts: dict[str, tuple[int, int]] = {}
    current_name = None
    stream = None
    sizes: dict[str, int] = {}
    batch: dict[int, list[Posting]] = {}
    postings_total = tokens_total = batches = 0
    first_term = last_term = None
    first_postings = None

    def check_batch():
        nonlocal batches
        if not batch:
            return
        if reader is not None:
            ids = list(batch)
            actual = reader.get_many(ids + [ids[0]])
            require(actual == batch, f"reader batch mismatch: {ids}")
            for term, expected in batch.items():
                require(type(reader.doc_freq(term)) is int
                        and reader.doc_freq(term) == len(expected),
                        f"reader document frequency mismatch: {term}")
            batches += 1
        batch.clear()

    try:
        for term, expected in source_records(Path(inverted_path)):
            key = str(term)
            require(key in mapping, f"source term absent from manifest: {term}")
            entry = mapping[key]
            name = entry.get("barrel")
            require(isinstance(name, str) and BARREL_NAME.fullmatch(name) is not None,
                    f"unsafe barrel filename: {name!r}")
            offset, length, df = (entry.get(k) for k in ("offset", "length", "doc_freq"))
            require(nonnegative(offset) and type(length) is int and length > 0,
                    f"invalid offset/length for term {term}")
            require(type(df) is int and df == len(expected), f"manifest doc_freq mismatch: {term}")
            if name != current_name:
                if stream is not None:
                    stream.close()
                require(name not in counts, f"nonadjacent records share barrel: {name}")
                path = safe_file(root, name)
                stream = path.open("rb")
                sizes[name] = path.stat().st_size
                current_name = name
                counts[name] = (0, 0)
            used, records = counts[name]
            require(offset == used, f"gap/overlap in {name} at term {term}")
            require(length <= sizes[name] - offset, f"truncated/out-of-bounds term {term}")
            raw = stream.read(length)
            require(len(raw) == length and raw.endswith(b"\n"),
                    f"incomplete JSONL record for term {term}")
            actual_term, actual = parse_record(decode(raw, name), name)
            require(actual_term == term and actual == expected,
                    f"stored posting mismatch for term {term}")
            counts[name] = (used + length, records + 1)
            seen.add(term)
            postings_total += len(expected)
            tokens_total += sum(row[1] for row in expected)
            if first_term is None:
                first_term, first_postings = term, expected
            last_term = term
            if reader is not None:
                batch[term] = expected
                if len(batch) == 5:
                    check_batch()
        check_batch()
    finally:
        if stream is not None:
            stream.close()

    require({str(term) for term in seen} == set(mapping), "manifest contains extra terms")
    disk_names = {p.name for p in root.iterdir() if BARREL_NAME.fullmatch(p.name)}
    require(disk_names == set(counts), "unreferenced or missing barrel files")
    for name, (used, records) in counts.items():
        require(used == sizes[name], f"trailing/unreferenced bytes: {name}")
        require(used <= target or records == 1, f"oversized multi-term barrel: {name}")

    if reader is not None:
        require(reader.terms() == sorted(seen), "reader vocabulary differs from source")
        if first_term is not None:
            require(reader.get(first_term) == first_postings, "single lookup mismatch")
        unknown = 0 if last_term is None else last_term + 1
        require(reader.get(unknown) == [] and reader.doc_freq(unknown) == 0,
                "unknown term does not return empty postings and zero frequency")
        require(reader.get_many([unknown, unknown]) == {unknown: []},
                "unknown term batch lookup mismatch")
        require(reader.get_many([]) == {}, "empty batch lookup mismatch")

    return {
        "status": "PASS",
        "scope": "storage-and-reader" if reader is not None else "storage-only",
        "terms": len(seen),
        "postings": postings_total,
        "tokens": tokens_total,
        "barrels": len(counts),
        "barrel_bytes": sum(sizes.values()),
        "manifest_bytes": (root / "manifest.json").stat().st_size,
        "target_bytes": target,
        "reader_batches_checked": batches,
        "selective_io_measured": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inverted-path", type=Path, default=DATA / "inverted_index.jsonl")
    parser.add_argument("--barrel-dir", type=Path, default=DATA / "barrels")
    parser.add_argument("--storage-only", action="store_true")
    args = parser.parse_args(argv)
    try:
        reader = None
        if not args.storage_only:
            try:
                from app.barrels import BarrelIndex
            except ImportError as exc:
                raise AcceptanceError("real barrel reader unavailable; use --storage-only "
                                      "only for offline file checks") from exc
            reader = BarrelIndex.open(args.barrel_dir)
        result = verify_barrels(args.inverted_path, args.barrel_dir, reader)
    except Exception as exc:
        print(f"BARREL ACCEPTANCE FAIL: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
