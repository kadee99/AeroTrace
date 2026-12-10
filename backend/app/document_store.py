"""File-based document access.

    store = DocumentStore.open(processed_dir, index_dir)
    store.count            -> number of documents
    store.metadata(doc_id) -> small dict held in memory, or None
    store.get(doc_id)      -> full processed record read from disk, or None

A catalog remembers, for every doc_id, which split file holds it and at which byte offset. 
Narratives stay on disk. 
The catalog is saved to
    ``index_dir/document_catalog.json`` 
and rebuilt if a processed file changes.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from app.preprocessing import SPLITS, processed_path

CATALOG_FILENAME = "document_catalog.json"
CATALOG_FORMAT = "aerotrace-catalog"
CATALOG_VERSION = 1
TITLE_LENGTH = 160

# Order of the values in one catalog row.
FIELDS = ("doc_id", "split_no", "offset", "length", "acn", "token_count", "date", "year", "month", "primary_problem", "anomalies", "title")

class DocumentStoreError(ValueError):
    """The processed files or the catalog are missing or inconsistent."""

def _is_int(value: object) -> bool:
    return type(value) is int  # rejects True/False and "5"

def _split_file(processed_dir: Path, split: str) -> Path:
    # File names come from the fixed SPLITS list, never from user input.
    path = processed_path(processed_dir, split)
    if path.is_symlink() or not path.is_file():
        raise DocumentStoreError(f"missing or unsafe processed file: {path}")
    return path

def _signature(path: Path) -> list[int]:
    info = path.stat()
    return [info.st_size, info.st_mtime_ns]

def _scan(processed_dir: Path) -> tuple[list[list[int]], list[list]]:
    """Read every record once; return file signatures and catalog rows."""
    signatures, rows, seen = [], [], set()
    for split_no, split in enumerate(SPLITS):
        path = _split_file(processed_dir, split)
        signatures.append(_signature(path))
        offset = 0
        with path.open("rb") as stream:  # binary, so offsets are exact bytes
            for line_no, line in enumerate(stream, 1):
                length = len(line)
                if line.strip():
                    where = f"{path.name} line {line_no}"
                    try:
                        record = json.loads(line)
                        doc_id = record["doc_id"]
                        meta = record.get("metadata") or {}
                        year = meta.get("year")
                        row = [
                            doc_id, split_no, offset, length,
                            record.get("acn"),
                            record["token_count"],
                            meta.get("date") if year else None,
                            year,
                            meta.get("month"),
                            meta.get("primary_problem") or None,
                            meta.get("anomalies") or [],
                            (record.get("synopsis") or "")[:TITLE_LENGTH],
                        ]
                    except (ValueError, KeyError, TypeError, AttributeError) as exc:
                        raise DocumentStoreError(f"{where}: bad record ({exc!r})") from exc
                    if not _is_int(doc_id) or doc_id < 1:  # IDs start at 1
                        raise DocumentStoreError(f"{where}: invalid doc_id {doc_id!r}")
                    token_count = record["token_count"]
                    if not _is_int(token_count) or token_count < 0:
                        raise DocumentStoreError(f"{where}: invalid token_count {token_count!r}")
                    if doc_id in seen:
                        raise DocumentStoreError(f"{where}: duplicate doc_id {doc_id}")
                    seen.add(doc_id)
                    rows.append(row)
                offset += length
    return signatures, rows

def _load_saved(path: Path, current: list[list[int]]) -> list[list] | None:
    """Rows from a saved catalog, or None if it is absent, stale or damaged."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if (data["format"], data["version"], data["files"]) != (
                CATALOG_FORMAT, CATALOG_VERSION, current):
            return None
        rows, seen = data["documents"], set()
        for row in rows:
            doc_id, split_no, offset, length = row[:4]
            if (len(row) != len(FIELDS)
                    or not all(map(_is_int, (doc_id, split_no, offset, length)))
                    or doc_id < 1 or doc_id in seen
                    or not 0 <= split_no < len(SPLITS)
                    or offset < 0 or length <= 0
                    or offset + length > current[split_no][0]
                    or not _is_int(row[5]) or row[5] < 0):  # token_count
                return None
            seen.add(doc_id)
        return rows
    except (OSError, ValueError, KeyError, TypeError):
        return None

class DocumentStore:
    def __init__(self, processed_dir: Path, signatures: list, rows: list[list]):
        self._processed_dir = processed_dir
        self._signatures = signatures
        self._rows = {row[0]: tuple(row) for row in rows}  # doc_id -> row

    @classmethod
    def open(cls, processed_dir: Path, index_dir: Path) -> "DocumentStore":
        processed_dir, index_dir = Path(processed_dir), Path(index_dir)
        current = [_signature(_split_file(processed_dir, s)) for s in SPLITS]
        catalog = index_dir / CATALOG_FILENAME
        rows = _load_saved(catalog, current)
        if rows is None:
            current, rows = _scan(processed_dir)
            index_dir.mkdir(parents=True, exist_ok=True)
            payload = {"format": CATALOG_FORMAT, "version": CATALOG_VERSION,
                       "files": current, "documents": rows}
            tmp = catalog.with_name(catalog.name + ".tmp")
            tmp.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
            os.replace(tmp, catalog)  # readers never see a half-written file
        return cls(processed_dir, current, rows)

    @property
    def count(self) -> int:
        return len(self._rows)

    def _row(self, doc_id: int) -> tuple | None:
        return self._rows.get(doc_id) if _is_int(doc_id) else None

    def metadata(self, doc_id: int) -> dict | None:
        """Small ranking and display fields. No disk access."""
        row = self._row(doc_id)
        if row is None:
            return None
        values = dict(zip(FIELDS, row))
        for internal in ("split_no", "offset", "length"):
            del values[internal]
        values["anomalies"] = list(values["anomalies"])  # caller gets a copy
        return values

    def get(self, doc_id: int) -> dict | None:
        """The full processed record, read from its byte offset."""
        row = self._row(doc_id)
        if row is None:
            return None
        _, split_no, offset, length = row[:4]
        path = _split_file(self._processed_dir, SPLITS[split_no])
        if _signature(path) != self._signatures[split_no]:
            raise DocumentStoreError(f"{path.name} changed after the store was opened")
        try:
            with path.open("rb") as stream:  # new handle per call: thread safe
                stream.seek(offset)
                record = json.loads(stream.read(length))
        except (OSError, ValueError) as exc:
            raise DocumentStoreError(f"cannot read document {doc_id}: {exc}") from exc
        if record.get("doc_id") != doc_id:
            raise DocumentStoreError(f"catalog points at the wrong record for {doc_id}")
        return record

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the document catalog.")
    parser.add_argument("--processed-dir", type=Path, required=True)
    parser.add_argument("--index-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        store = DocumentStore.open(args.processed_dir, args.index_dir)
    except DocumentStoreError as exc:
        print(f"CATALOG FAIL: {exc}")
        return 1
    print(f"catalog: {store.count} documents -> {args.index_dir / CATALOG_FILENAME}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())