"""Runtime loading and readiness for one immutable search snapshot."""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from threading import RLock
from typing import Protocol

from app.barrels import BarrelIndex
from app.lexicon import Lexicon
from app.search_engine import SearchEngine

logger = logging.getLogger(__name__)


class IndexNotReady(RuntimeError):
    """The API process is running but has no usable search snapshot."""


class SearchService(Protocol):
    def search(self, query: str, *, mode: str, page: int, page_size: int) -> dict: ...
    def suggest(self, prefix: str, limit: int) -> list[str]: ...
    def document(self, doc_id: int) -> dict | None: ...
    def stats(self) -> dict: ...
    def submit_manual(self, report: dict) -> dict: ...
    def submit_upload(self, filename: str, content: bytes) -> dict: ...
    def job(self, job_id: str) -> dict | None: ...


class ServiceProvider(Protocol):
    def initialize(self) -> None: ...
    def ready(self) -> bool: ...
    def current(self) -> SearchService: ...
    def shutdown(self) -> None: ...


class SnapshotService:
    """Adapters around the readers and search logic for a single generation."""

    def __init__(self, lexicon, postings, documents, autocomplete, engine, *,
                 processed_dir: Path | None = None, index_dir: Path | None = None,
                 normalize_query=None):
        self.lexicon = lexicon
        self.postings = postings
        self.documents = documents
        self.autocomplete = autocomplete
        self.engine = engine
        self.semantic = None
        self.ingestion = None
        self.processed_dir = processed_dir
        self.index_dir = index_dir
        self.normalize_query = normalize_query

    def search(self, query: str, *, mode: str, page: int, page_size: int) -> dict:
        if mode == "semantic":
            if self.semantic is None:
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
        }

    def submit_manual(self, report: dict) -> dict:
        if self.ingestion is None:
            raise IngestionNotReady
        return self.ingestion.submit_manual(report)

    def submit_upload(self, filename: str, content: bytes) -> dict:
        if self.ingestion is None:
            raise IngestionNotReady
        return self.ingestion.submit_upload(filename, content)

    def job(self, job_id: str) -> dict | None:
        if self.ingestion is None:
            raise IngestionNotReady
        return self.ingestion.job(job_id)


class SemanticNotReady(RuntimeError):
    """The requested semantic model has not been loaded."""


class IngestionNotReady(RuntimeError):
    """Dynamic indexing is not available in the active runtime."""


def _data_paths() -> tuple[Path, Path]:
    data_root = Path(__file__).resolve().parents[2] / "data"
    final_root = data_root / "final"
    default_processed = final_root / "processed"
    default_indexes = final_root / "indexes"
    processed = Path(os.environ.get("AEROTRACE_PROCESSED_DIR", default_processed))
    indexes = Path(os.environ.get("AEROTRACE_INDEX_DIR", default_indexes))
    return processed, indexes


def load_service() -> SnapshotService:
    """Load real on-disk modules; never substitute fixture-backed data."""
    from app.query_normalizer import normalize_query as normalizer

    from app.autocomplete import Autocomplete
    from app.document_store import DocumentStore

    processed_dir, index_dir = _data_paths()
    # Never silently serve an old stopword-stripped corpus with the final query policy.
    audit = json.loads((processed_dir / "audit_report.json").read_text(encoding="utf-8"))
    if audit.get("normalization") != "final" or audit.get("processed", {}).get("passed") is not True:
        raise RuntimeError("the final normalized corpus has not passed preprocessing audit")
    lexicon = Lexicon.load(index_dir / "lexicon.json")
    postings = BarrelIndex.open(index_dir / "barrels")
    documents = DocumentStore.open(processed_dir, index_dir)
    if documents.count != audit['processed']['total_records']:
        raise RuntimeError('catalog count does not match preprocessing audit')
    autocomplete = Autocomplete.from_lexicon(lexicon, postings.doc_freq)
    engine = SearchEngine(
        lexicon,
        postings,
        documents,
        normalize_query=normalizer,
    )
    service = SnapshotService(
        lexicon,
        postings,
        documents,
        autocomplete,
        engine,
        processed_dir=processed_dir,
        index_dir=index_dir,
        normalize_query=normalizer,
    )
    vector_path = Path(os.environ.get(
        "AEROTRACE_VECTOR_PATH",
        Path(__file__).resolve().parents[2] / "data" / "embeddings" / "fasttext-aerotrace.npz",
    ))
    if vector_path.is_file():
        from app.semantic_search import SemanticExpander, SemanticSearch, VectorModelError, VectorTable

        try:
            vectors = VectorTable.load(vector_path)
        except VectorModelError as exc:
            logger.warning("semantic search is not ready (%s)", type(exc).__name__)
        else:
            service.semantic = SemanticSearch(
                lexicon,
                postings,
                documents,
                normalize_query=normalizer,
                expander=SemanticExpander(vectors),
            )
    elif os.environ.get("AEROTRACE_VECTOR_PATH"):
        logger.warning("configured semantic model is missing")
    return service


class RuntimeProvider:
    """Publish a complete immutable service or report a controlled not-ready state."""

    def __init__(self, loader=load_service):
        self._loader = loader
        self._service: SearchService | None = None
        self._failure: str | None = None
        self._lock = RLock()
        self._ingestor = None

    def initialize(self) -> None:
        with self._lock:
            if self._service is not None or self._failure is not None:
                return
            try:
                service = self._loader()
                self._service = service
                if (isinstance(service, SnapshotService)
                        and service.processed_dir is not None
                        and service.index_dir is not None):
                    from app.document_ingestion import DocumentIngestor

                    default_delta = (
                        service.index_dir / "delta"
                        if service.index_dir is not None
                        else Path(__file__).resolve().parents[2] / "data" / "indexes" / "delta"
                    )
                    delta_root = Path(os.environ.get("AEROTRACE_DELTA_DIR", default_delta))
                    self._ingestor = DocumentIngestor(
                        service,
                        data_root=delta_root,
                        normalize_query=service.normalize_query,
                        publish=self._publish,
                    )
            except (ImportError, OSError, ValueError, RuntimeError) as exc:
                self._service = None
                self._failure = type(exc).__name__
                logger.warning("search index is not ready (%s)", self._failure)

    def _publish(self, service: SearchService) -> None:
        with self._lock:
            self._service = service

    def shutdown(self) -> None:
        if self._ingestor is not None:
            self._ingestor.close()

    def ready(self) -> bool:
        return self._service is not None

    def current(self) -> SearchService:
        if self._service is None:
            raise IndexNotReady("search index is not ready")
        return self._service

    @property
    def failure_type(self) -> str | None:
        return self._failure
