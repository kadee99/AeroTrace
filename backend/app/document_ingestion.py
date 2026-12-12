"""Serialized, nonblocking document addition using immutable file generations."""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
import shutil
import tempfile
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from types import MappingProxyType
from typing import Callable, Iterable

from app.barrels import BarrelError, Posting
from app.search_engine import SearchEngine

logger = logging.getLogger(__name__)
POINTER_FORMAT = "aerotrace-delta-pointer"
GENERATION_FORMAT = "aerotrace-delta-generation"
STORE_VERSION = 1
_GENERATION_NAME = re.compile(r"generation-[0-9]{8}\Z")
_JOB_ID = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
MAX_TEXT_CHARS = 100_000
MAX_PENDING_JOBS = 8
MAX_JOB_HISTORY = 1024
MAX_ADDED_DOCUMENTS = 10_000


class IngestionError(ValueError):
    """A submitted report or persisted delta generation is invalid."""


class DuplicateDocumentError(IngestionError):
    """The submitted source report ID is already present."""


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise IngestionError(f"cannot read generation metadata: {exc}") from exc
    if not isinstance(value, dict):
        raise IngestionError("generation metadata must be a JSON object")
    return value


def _atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f".{secrets.token_hex(8)}.tmp")
    try:
        temporary.write_text(
            json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _safe_file(root: Path, name: str) -> Path:
    if name not in {"documents.jsonl", "postings.jsonl"}:
        raise IngestionError("unsafe generation filename")
    path = root / name
    if path.is_symlink():
        raise IngestionError("generation data file cannot be a symlink")
    try:
        resolved = path.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise IngestionError(f"missing generation file: {exc}") from exc
    if resolved.parent != root or not resolved.is_file():
        raise IngestionError("generation file escapes its data directory")
    return resolved


class DeltaStore:
    """Append-only generations with one atomically replaced active pointer."""

    def __init__(self, root: Path, baseline_documents, baseline_lexicon):
        self.root = Path(root)
        if self.root.is_symlink():
            raise IngestionError("delta root cannot be a symlink")
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.generation = 0
        self.documents: dict[int, tuple[Path, int, int, dict]] = {}
        self.terms: dict[str, int] = {}
        self.postings: dict[int, list[tuple[Path, int, int]]] = {}
        self._acns = self._baseline_acns(baseline_documents)
        self._base_count = baseline_documents.count
        self._base_max_doc_id = self._baseline_max_id(baseline_documents)
        self._base_term_count = len(baseline_lexicon)
        self._load_active()

    @staticmethod
    def _baseline_max_id(documents) -> int:
        rows = getattr(documents, "_rows", None)
        if isinstance(rows, dict):
            return max(rows, default=0)
        return documents.count

    def _baseline_acns(self, documents) -> set[str]:
        values = set()
        for doc_id in range(1, documents.count + 1):
            metadata = documents.metadata(doc_id)
            if metadata is None:
                raise IngestionError("baseline document IDs must be contiguous from 1")
            acn = metadata.get("acn")
            if isinstance(acn, str) and acn:
                values.add(acn)
        return values

    def _load_active(self) -> None:
        pointer = self.root / "active.json"
        if not pointer.exists():
            return
        if pointer.is_symlink():
            raise IngestionError("delta pointer cannot be a symlink")
        data = _read_json(pointer)
        generation = data.get("generation")
        if (data.get("format") != POINTER_FORMAT or data.get("version") != STORE_VERSION
                or type(generation) is not int or generation < 1):
            raise IngestionError("invalid active delta pointer")
        for number in range(1, generation + 1):
            self._load_generation(number)
        self.generation = generation

    def _load_generation(self, number: int) -> None:
        name = f"generation-{number:08d}"
        if _GENERATION_NAME.fullmatch(name) is None:
            raise IngestionError("invalid generation number")
        directory = self.root / name
        if directory.is_symlink() or not directory.is_dir():
            raise IngestionError(f"missing or unsafe delta generation {number}")
        directory = directory.resolve(strict=True)
        if directory.parent != self.root.resolve(strict=True):
            raise IngestionError("delta generation escapes the configured root")
        manifest_path = directory / "manifest.json"
        if manifest_path.is_symlink():
            raise IngestionError("generation manifest cannot be a symlink")
        manifest = _read_json(manifest_path)
        if (manifest.get("format") != GENERATION_FORMAT
                or manifest.get("version") != STORE_VERSION
                or manifest.get("generation") != number):
            raise IngestionError(f"invalid manifest for delta generation {number}")
        docs_path = _safe_file(directory, "documents.jsonl")
        postings_path = _safe_file(directory, "postings.jsonl")
        documents = manifest.get("documents")
        terms = manifest.get("terms")
        postings = manifest.get("postings")
        if not isinstance(documents, list) or not isinstance(terms, dict) or not isinstance(postings, list):
            raise IngestionError(f"invalid manifest collections in generation {number}")
        for entry in documents:
            if (not isinstance(entry, dict) or type(entry.get("doc_id")) is not int
                    or type(entry.get("offset")) is not int or entry["offset"] < 0
                    or type(entry.get("length")) is not int or entry["length"] <= 0
                    or not isinstance(entry.get("metadata"), dict)
                    or entry["doc_id"] in self.documents):
                raise IngestionError(f"invalid document entry in generation {number}")
            self.documents[entry["doc_id"]] = (
                docs_path, entry["offset"], entry["length"], entry["metadata"]
            )
            acn = entry.get("acn")
            if isinstance(acn, str) and acn:
                if acn in self._acns:
                    raise IngestionError(f"duplicate source report ID in generation: {acn}")
                self._acns.add(acn)
        for term, term_id in terms.items():
            if (not isinstance(term, str) or not term or type(term_id) is not int
                    or term_id < self._base_term_count or term in self.terms):
                raise IngestionError(f"invalid appended term in generation {number}")
            self.terms[term] = term_id
        for entry in postings:
            if (not isinstance(entry, dict) or type(entry.get("term_id")) is not int
                    or type(entry.get("offset")) is not int or entry["offset"] < 0
                    or type(entry.get("length")) is not int or entry["length"] <= 0):
                raise IngestionError(f"invalid posting entry in generation {number}")
            self.postings.setdefault(entry["term_id"], []).append(
                (postings_path, entry["offset"], entry["length"])
            )

    def next_doc_id(self) -> int:
        return max(self._base_max_doc_id, max(self.documents, default=0)) + 1

    def next_term_id(self) -> int:
        return self._base_term_count + len(self.terms)

    def contains_acn(self, acn: str) -> bool:
        return acn in self._acns

    def publish(self, document: dict, new_terms: dict[str, int],
                term_postings: dict[int, Posting]) -> None:
        with self._lock:
            if len(self.documents) >= MAX_ADDED_DOCUMENTS:
                raise IngestionError(
                    f"dynamic generation limit reached ({MAX_ADDED_DOCUMENTS:,} documents)"
                )
            number = self.generation + 1
            stage = Path(tempfile.mkdtemp(prefix=".generation-staging-", dir=self.root))
            final = self.root / f"generation-{number:08d}"
            try:
                if final.exists():
                    if final.is_symlink() or not final.is_dir():
                        raise IngestionError("next generation path is unsafe")
                    shutil.rmtree(final)
                document_path = stage / "documents.jsonl"
                document_line = (
                    json.dumps(document, ensure_ascii=False, separators=(",", ":")) + "\n"
                ).encode("utf-8")
                with document_path.open("wb") as stream:
                    stream.write(document_line)
                document_offset, document_length = 0, len(document_line)

                posting_path = stage / "postings.jsonl"
                posting_entries = []
                with posting_path.open("wb") as stream:
                    for term_id, posting in sorted(term_postings.items()):
                        offset = stream.tell()
                        line = (
                            json.dumps(
                                {"term_id": term_id, "postings": [[*posting]]},
                                separators=(",", ":"),
                            ) + "\n"
                        ).encode("utf-8")
                        stream.write(line)
                        posting_entries.append({
                            "term_id": term_id,
                            "offset": offset,
                            "length": len(line),
                        })

                metadata = {
                    "token_count": document["token_count"],
                    **document["metadata"],
                    "acn": document["acn"],
                    "doc_id": document["doc_id"],
                }
                manifest = {
                    "format": GENERATION_FORMAT,
                    "version": STORE_VERSION,
                    "generation": number,
                    "documents": [{
                        "doc_id": document["doc_id"],
                        "acn": document["acn"],
                        "offset": document_offset,
                        "length": document_length,
                        "metadata": metadata,
                    }],
                    "terms": new_terms,
                    "postings": posting_entries,
                }
                (stage / "manifest.json").write_text(
                    json.dumps(manifest, separators=(",", ":")) + "\n",
                    encoding="utf-8",
                    newline="\n",
                )
                os.replace(stage, final)
                _atomic_json(self.root / "active.json", {
                    "format": POINTER_FORMAT,
                    "version": STORE_VERSION,
                    "generation": number,
                })
            except Exception:
                if stage.exists():
                    shutil.rmtree(stage)
                raise

            docs_path = final / "documents.jsonl"
            posts_path = final / "postings.jsonl"
            self.documents[document["doc_id"]] = (
                docs_path, document_offset, document_length, metadata
            )
            self.terms.update(new_terms)
            for entry in posting_entries:
                self.postings.setdefault(entry["term_id"], []).append(
                    (posts_path, entry["offset"], entry["length"])
                )
            self._acns.add(document["acn"])
            self.generation = number

    def document(self, doc_id: int) -> dict | None:
        entry = self.documents.get(doc_id)
        if entry is None:
            return None
        path, offset, length, _ = entry
        try:
            with path.open("rb") as stream:
                stream.seek(offset)
                record = json.loads(stream.read(length))
        except (OSError, json.JSONDecodeError) as exc:
            raise IngestionError(f"cannot read added document {doc_id}: {exc}") from exc
        if not isinstance(record, dict) or record.get("doc_id") != doc_id:
            raise IngestionError(f"generation catalog points at the wrong document {doc_id}")
        return record

    def read_postings(self, term_id: int) -> list[Posting]:
        result: list[Posting] = []
        for path, offset, length in self.postings.get(term_id, []):
            try:
                with path.open("rb") as stream:
                    stream.seek(offset)
                    record = json.loads(stream.read(length))
            except (OSError, json.JSONDecodeError) as exc:
                raise IngestionError(f"cannot read delta postings: {exc}") from exc
            if (not isinstance(record, dict) or record.get("term_id") != term_id
                    or not isinstance(record.get("postings"), list)):
                raise IngestionError(f"invalid delta postings for term {term_id}")
            for row in record["postings"]:
                if (not isinstance(row, list) or len(row) != 3
                        or type(row[0]) is not int or row[0] < 0
                        or type(row[1]) is not int or row[1] < 1
                        or len(row[2]) != row[1]):
                    raise IngestionError(f"invalid delta posting for term {term_id}")
                if (not isinstance(row[2], list)
                        or any(type(position) is not int or position < 0 for position in row[2])
                        or row[2] != sorted(set(row[2]))):
                    raise IngestionError(f"invalid delta positions for term {term_id}")
                result.append((row[0], row[1], row[2]))
        return result

    def snapshot(self) -> DeltaSnapshot:
        return DeltaSnapshot(
            self.root,
            self.generation,
            self.documents,
            self.terms,
            self.postings,
        )


class DeltaSnapshot:
    """Read-only view of one published delta generation."""

    def __init__(self, root: Path, generation: int, documents: dict, terms: dict,
                 postings: dict):
        self.root = root
        self.generation = generation
        self.documents = MappingProxyType({
            doc_id: (path, offset, length, MappingProxyType(dict(metadata)))
            for doc_id, (path, offset, length, metadata) in documents.items()
        })
        self.terms = MappingProxyType(dict(terms))
        self.postings = MappingProxyType({
            term_id: tuple(entries) for term_id, entries in postings.items()
        })

    def document(self, doc_id: int) -> dict | None:
        return DeltaStore.document(self, doc_id)

    def read_postings(self, term_id: int) -> list[Posting]:
        return DeltaStore.read_postings(self, term_id)


class OverlayLexicon:
    def __init__(self, base, additions: dict[str, int]):
        self.base = base
        self.additions = dict(additions)

    def get_id(self, term: str) -> int | None:
        term_id = self.base.get_id(term)
        return term_id if term_id is not None else self.additions.get(term)

    def items(self):
        yield from self.base.items()
        yield from sorted(self.additions.items(), key=lambda item: item[1])

    def __len__(self) -> int:
        return len(self.base) + len(self.additions)


class OverlayPostings:
    def __init__(self, base, delta: DeltaStore):
        self.base = base
        self.delta = delta

    def doc_freq(self, term_id: int) -> int:
        return self.base.doc_freq(term_id) + len(self.delta.postings.get(term_id, ()))

    def get_many(self, term_ids: Iterable[int]) -> dict[int, list[Posting]]:
        requested = list(dict.fromkeys(term_ids))
        try:
            result = self.base.get_many(requested)
        except BarrelError as exc:
            raise IngestionError("baseline posting reader failed") from exc
        if any(term_id not in result for term_id in requested):
            raise IngestionError("baseline reader omitted a requested term")
        for term_id in requested:
            added = self.delta.read_postings(term_id)
            if added:
                result[term_id] = result[term_id] + added
        return result


class OverlayDocuments:
    def __init__(self, base, delta: DeltaStore):
        self.base = base
        self.delta = delta

    @property
    def count(self) -> int:
        return self.base.count + len(self.delta.documents)

    def metadata(self, doc_id: int) -> dict | None:
        entry = self.delta.documents.get(doc_id)
        return dict(entry[3]) if entry is not None else self.base.metadata(doc_id)

    def get(self, doc_id: int) -> dict | None:
        record = self.delta.document(doc_id)
        return record if record is not None else self.base.get(doc_id)


class AddedDocumentService:
    """Rebuild query-facing adapters around one immutable delta generation."""

    def __init__(self, base_service, delta: DeltaStore, *, normalize_query: Callable,
                 autocomplete=None):
        from app.autocomplete import Autocomplete

        self.base_service = base_service
        self.delta = delta
        self.lexicon = OverlayLexicon(base_service.lexicon, delta.terms)
        self.postings = OverlayPostings(base_service.postings, delta)
        self.documents = OverlayDocuments(base_service.documents, delta)
        self.autocomplete = autocomplete or Autocomplete.from_lexicon(
            self.lexicon, self.postings.doc_freq
        )
        self.engine = SearchEngine(
            self.lexicon, self.postings, self.documents, normalize_query=normalize_query
        )
        if base_service.semantic is None:
            self.semantic = None
        else:
            from app.semantic_search import SemanticSearch
            self.semantic = SemanticSearch(
                self.lexicon,
                self.postings,
                self.documents,
                normalize_query=normalize_query,
                expander=base_service.semantic.expander,
            )
        self.ingestion = base_service.ingestion

    def search(self, query: str, *, mode: str, page: int, page_size: int) -> dict:
        if mode == "semantic":
            if self.semantic is None:
                from app.runtime import SemanticNotReady
                raise SemanticNotReady
            return self.semantic.search(query, page=page, page_size=page_size)
        return self.engine.search(query, page=page, page_size=page_size)

    def suggest(self, prefix: str, limit: int) -> list[str]:
        return self.autocomplete.suggest(prefix, limit)

    def document(self, doc_id: int) -> dict | None:
        return self.documents.get(doc_id)

    def stats(self) -> dict:
        return {
            "document_count": self.documents.count,
            "term_count": len(self.lexicon),
            "index_status": "ready",
            "semantic_ready": self.semantic is not None,
            "autocomplete_ready": True,
            "delta_generation": self.delta.generation,
        }

    def submit_manual(self, report: dict) -> dict:
        return self.ingestion.submit_manual(report)

    def submit_upload(self, filename: str, content: bytes) -> dict:
        return self.ingestion.submit_upload(filename, content)

    def job(self, job_id: str) -> dict | None:
        return self.ingestion.job(job_id)


class DocumentIngestor:
    """Validate submissions, serialize writers and atomically publish snapshots."""

    def __init__(self, baseline, *, data_root: Path, normalize_query: Callable,
                 publish: Callable[[object], None]):
        from app import preprocessing

        self._preprocessing = preprocessing
        self._base = baseline
        self._normalize = normalize_query
        self._publish = publish
        self._delta = DeltaStore(data_root, baseline.documents, baseline.lexicon)
        self._lock = threading.Lock()
        self._jobs: dict[str, dict] = {}
        self._job_order: list[str] = []
        self._pending = 0
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="aerotrace-index")
        self._current = AddedDocumentService(
            baseline, self._delta.snapshot(), normalize_query=normalize_query
        )
        self._publish(self._current)
        baseline.ingestion = self
        self._current.ingestion = self

    def close(self) -> None:
        self._pool.shutdown(wait=True, cancel_futures=False)

    def submit_manual(self, report: dict) -> dict:
        return self._submit({"kind": "manual", "value": report})

    def submit_upload(self, filename: str, content: bytes) -> dict:
        if filename not in {"json", "txt"}:
            raise IngestionError("upload type must be JSON or TXT")
        if not isinstance(content, bytes) or not content or len(content) > 1024 * 1024:
            raise IngestionError("upload must contain 1 byte to 1 MiB")
        return self._submit({"kind": filename, "value": content})

    def job(self, job_id: str) -> dict | None:
        if not isinstance(job_id, str) or _JOB_ID.fullmatch(job_id) is None:
            return None
        with self._lock:
            value = self._jobs.get(job_id)
            return dict(value) if value else None

    def _submit(self, payload: dict) -> dict:
        with self._lock:
            if self._pending >= MAX_PENDING_JOBS:
                raise IngestionError("document indexing queue is full")
            job_id = secrets.token_urlsafe(18)
            job = {"job_id": job_id, "status": "queued"}
            self._jobs[job_id] = job
            self._job_order.append(job_id)
            self._pending += 1
            while len(self._job_order) > MAX_JOB_HISTORY:
                expired = self._job_order.pop(0)
                if self._jobs.get(expired, {}).get("status") in {"queued", "running"}:
                    self._job_order.append(expired)
                    break
                self._jobs.pop(expired, None)
        try:
            self._pool.submit(self._run, job_id, payload)
        except RuntimeError as exc:
            with self._lock:
                self._pending -= 1
                self._jobs[job_id] = {
                    "job_id": job_id, "status": "failed", "error": "indexer unavailable"
                }
            raise IngestionError("document indexer is unavailable") from exc
        return dict(job)

    def _run(self, job_id: str, payload: dict) -> None:
        with self._lock:
            self._jobs[job_id]["status"] = "running"
        try:
            document = self._parse(payload)
            self._commit(document)
            with self._lock:
                self._jobs[job_id] = {
                    "job_id": job_id,
                    "status": "succeeded",
                    "doc_id": document["doc_id"],
                }
        except IngestionError as exc:
            with self._lock:
                self._jobs[job_id] = {
                    "job_id": job_id,
                    "status": "failed",
                    "error": str(exc)[:500],
                }
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError) as exc:
            logger.exception("document indexing job %s failed", job_id)
            with self._lock:
                self._jobs[job_id] = {
                    "job_id": job_id,
                    "status": "failed",
                    "error": "Indexing failed; existing search data remains available.",
                }
        finally:
            with self._lock:
                self._pending -= 1

    def _parse(self, payload: dict) -> dict:
        kind, value = payload["kind"], payload["value"]
        if kind == "manual":
            raw = value
            local = True
        elif kind == "txt":
            try:
                text = value.decode("utf-8-sig")
            except UnicodeDecodeError as exc:
                raise IngestionError("TXT uploads must be valid UTF-8") from exc
            text = self._preprocessing.clean_text(text)
            if not text:
                raise IngestionError("TXT upload contains no meaningful text")
            raw = {"synopsis": text.split(". ", 1)[0][:2000], "narrative": text}
            local = True
        else:
            try:
                raw = json.loads(value.decode("utf-8-sig"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise IngestionError("JSON upload must be valid UTF-8 containing one object") from exc
            if not isinstance(raw, dict):
                raise IngestionError("JSON upload root must be an object")
            local = not (self._preprocessing.ACN_FIELD in raw)

        acn_value = self._preprocessing.clean_text(raw.get(self._preprocessing.ACN_FIELD))
        if not local and (not acn_value or not acn_value.isdecimal()):
            raise IngestionError("source ASRS ACN must contain only digits")
        if not local and self._delta.contains_acn(acn_value):
            raise DuplicateDocumentError(f"source ASRS ACN already exists: {acn_value}")

        texts = {}
        for key, source_field in self._preprocessing.TEXT_FIELDS.items():
            texts[key] = self._preprocessing.clean_text(raw.get(key, raw.get(source_field)))
        if not texts["narrative_1"] and isinstance(raw.get("narrative"), str):
            texts["narrative_1"] = self._preprocessing.clean_text(raw["narrative"])
        if not texts["synopsis"]:
            raise IngestionError("a meaningful synopsis is required")
        if not any(texts[key] for key in ("narrative_1", "narrative_2")):
            raise IngestionError("a meaningful narrative is required")
        if any(len(text) > MAX_TEXT_CHARS for text in texts.values()):
            raise IngestionError(f"each text field is limited to {MAX_TEXT_CHARS:,} characters")

        meta = self._preprocessing.extract_metadata(raw)
        date_input = raw.get("date")
        if isinstance(date_input, str) and date_input:
            normalized_date = date_input.replace("-", "")
            year, month, problem = self._preprocessing.parse_date(normalized_date)
            if problem:
                raise IngestionError("incident date must be a valid YYYY-MM or YYYYMM value")
            meta["date"], meta["year"], meta["month"] = normalized_date, year, month
        else:
            date = self._preprocessing.clean_text(raw.get(self._preprocessing.METADATA_SCALARS["date"]))
            if date:
                year, month, problem = self._preprocessing.parse_date(date)
                if problem:
                    raise IngestionError("source incident date is invalid")
                meta["date"], meta["year"], meta["month"] = date, year, month
        category = raw.get("category")
        if isinstance(category, str) and category.strip():
            meta["primary_problem"] = self._preprocessing.clean_text(category)

        full_text = " ".join(value for value in texts.values() if value)
        tokens = self._preprocessing.tokenize_final(full_text)
        if not tokens:
            raise IngestionError("document contains no searchable terms")
        doc_id = self._delta.next_doc_id()
        record = {
            "doc_id": doc_id,
            "acn": acn_value if not local else f"LOCAL-{doc_id}",
            "split": "local",
            **texts,
            "metadata": meta,
            "token_count": len(tokens),
            "tokens": " ".join(tokens),
            "issues": [],
        }
        return record

    def _commit(self, document: dict) -> None:
        if self._delta.contains_acn(document["acn"]):
            raise DuplicateDocumentError("document ID already exists")
        token_positions: dict[str, list[int]] = {}
        for position, term in enumerate(document["tokens"].split()):
            token_positions.setdefault(term, []).append(position)
        new_terms = {}
        term_ids = {}
        next_term_id = self._delta.next_term_id()
        for term in token_positions:
            term_id = self._current.lexicon.get_id(term)
            if term_id is None:
                term_id = next_term_id
                next_term_id += 1
                new_terms[term] = term_id
            term_ids[term] = term_id
        posting_records = {
            term_ids[term]: (document["doc_id"], len(positions), positions)
            for term, positions in token_positions.items()
        }
        autocomplete_updates = {
            term: self._current.postings.doc_freq(term_ids[term]) + 1
            for term in token_positions
        }
        autocomplete = self._current.autocomplete.with_updates(autocomplete_updates)
        self._delta.publish(document, new_terms, posting_records)
        updated = AddedDocumentService(
            self._base,
            self._delta.snapshot(),
            normalize_query=self._normalize,
            autocomplete=autocomplete,
        )
        updated.ingestion = self
        self._current = updated
        self._publish(updated)
