"""FastAPI transport for the AeroTrace search service."""
from __future__ import annotations

import json
import logging
import os
import re
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, File, HTTPException, Path as ApiPath, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.types import ASGIApp, Receive, Scope, Send

from app.runtime import (
    IndexNotReady,
    IngestionNotReady,
    RuntimeProvider,
    SemanticNotReady,
    ServiceProvider,
)
from app.search_engine import QueryError, SearchDataError
from app.submission_access import SubmissionAccess
from app.document_ingestion import DuplicateDocumentError, IngestionError

logger = logging.getLogger(__name__)
MAX_UPLOAD_BYTES = 1024 * 1024
MAX_UPLOAD_BODY_BYTES = MAX_UPLOAD_BYTES + 64 * 1024
_DATE = re.compile(r"[0-9]{4}-(?:0[1-9]|1[0-2])\Z")
_UPLOAD_TOO_LARGE = {
    "error": {
        "code": "payload_too_large",
        "message": "The uploaded report exceeds the size limit.",
    }
}
_UPLOAD_TOO_LARGE_BODY = json.dumps(_UPLOAD_TOO_LARGE, separators=(",", ":")).encode("utf-8")


_LOCAL_WRITE_ORIGINS = frozenset({
    "http://localhost:5173", "http://127.0.0.1:5173",
    "http://localhost:4179", "http://127.0.0.1:4179",
    "http://localhost:8000", "http://127.0.0.1:8000",
})


class LocalWriteGuard:
    """Reject public submissions before parsing or buffering request bodies."""

    def __init__(self, app: ASGIApp, *, enabled: bool, access: SubmissionAccess | None = None):
        self.app = app
        self.enabled = enabled
        self.access = access

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            path = scope["path"].rstrip("/")
            protected = (
                scope["method"] == "POST"
                and path in {"/api/documents", "/api/documents/upload"}
            ) or (scope["method"] == "GET" and path.startswith("/api/jobs/"))
            if protected:
                origins = [value for name, value in scope.get("headers", [])
                           if name.lower() == b"origin"]
                if self.access is not None:
                    allowed = self.access.authorized(scope)
                    if allowed and scope["method"] == "POST" and not self.access.allow_write():
                        response = JSONResponse(status_code=429, content={"error": {"code": "rate_limited", "message": "Submission rate limit reached."}})
                        await response(scope, receive, send)
                        return
                else:
                    allowed = self.enabled and (not origins or (len(origins) == 1 and origins[0].decode("latin-1") in _LOCAL_WRITE_ORIGINS))
                if not allowed:
                    response = JSONResponse(status_code=403, content={"error": {"code": "write_access_denied", "message": "Report submission requires contributor access."}})
                    await response(scope, receive, send)
                    return
                scope.setdefault("state", {})["submission_authorized"] = True
        await self.app(scope, receive, send)


class UploadBodyLimitMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (scope["type"] != "http" or scope["method"] != "POST"
                or scope["path"] not in {"/api/documents", "/api/documents/upload"}):
            await self.app(scope, receive, send)
            return

        lengths = [
            value for name, value in scope.get("headers", [])
            if name.lower() == b"content-length"
        ]
        try:
            if any(int(value) > MAX_UPLOAD_BODY_BYTES for value in lengths):
                response = JSONResponse(status_code=413, content=_UPLOAD_TOO_LARGE)
                await response(scope, receive, send)
                return
        except ValueError:
            response = JSONResponse(status_code=400, content={
                "error": {"code": "invalid_request", "message": "The request is invalid."}
            })
            await response(scope, receive, send)
            return

        received = 0
        too_large = False
        response_started = False
        response_body_sent = False

        async def bounded_receive():
            nonlocal received, too_large
            if too_large:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > MAX_UPLOAD_BODY_BYTES:
                    too_large = True
                    return {"type": "http.disconnect"}
            return message

        async def bounded_send(message):
            nonlocal response_started, response_body_sent
            if too_large and message["type"] == "http.response.start":
                response_started = True
                message = {
                    "type": "http.response.start",
                    "status": 413,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(_UPLOAD_TOO_LARGE_BODY)).encode("ascii")),
                    ],
                }
            elif too_large and message["type"] == "http.response.body":
                message = {
                    **message,
                    "body": _UPLOAD_TOO_LARGE_BODY if not response_body_sent else b"",
                }
                response_body_sent = True
            await send(message)

        await self.app(scope, bounded_receive, bounded_send)
        if too_large and not response_started:
            response = JSONResponse(status_code=413, content=_UPLOAD_TOO_LARGE)
            await response(scope, receive, send)


class ManualDocument(BaseModel):
    synopsis: str = Field(min_length=1, max_length=2000)
    narrative: str = Field(min_length=1, max_length=100_000)
    date: str | None = None
    category: str | None = Field(default=None, max_length=200)

def create_app(
    provider: ServiceProvider | None = None, *, local_writes: bool | None = None,
    submission_access: SubmissionAccess | None = None
) -> FastAPI:
    runtime = provider or RuntimeProvider()
    writes_enabled = (
        os.environ.get("AEROTRACE_LOCAL_WRITES") == "1"
        if local_writes is None else local_writes
    )

    def require_local_writes(request: Request) -> None:
        # Route-level backstop even if the application is mounted under a prefix.
        if not getattr(request.state, "submission_authorized", False):
            raise HTTPException(status_code=403, detail="Report submission requires contributor access.")

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        runtime.initialize()
        try:
            yield
        finally:
            runtime.shutdown()

    application = FastAPI(
        title="AeroTrace",
        description="CS-250 DSA student project",
        lifespan=lifespan,
    )
    application.state.runtime = runtime
    application.add_middleware(UploadBodyLimitMiddleware)
    application.add_middleware(LocalWriteGuard, enabled=writes_enabled, access=submission_access)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    @application.exception_handler(RequestValidationError)
    async def invalid_request(_: Request, __: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"error": {"code": "invalid_request", "message": "The request is invalid."}},
        )

    @application.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        messages = {
            400: ("invalid_input", "The request was not accepted."),
            404: ("not_found", "The requested resource was not found."),
            413: ("payload_too_large", "The uploaded report exceeds the size limit."),
            415: ("unsupported_media_type", "Only JSON or UTF-8 TXT uploads are accepted."),
            422: ("invalid_input", "The request was not accepted."),
        }
        code, message = messages.get(exc.status_code, ("request_failed", "The request failed."))
        if exc.status_code not in messages and isinstance(exc.detail, str):
            message = exc.detail
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": code, "message": message}},
            headers=exc.headers,
        )

    @application.exception_handler(IndexNotReady)
    async def service_not_ready(_: Request, __: IndexNotReady) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={"error": {"code": "index_not_ready", "message": "The search index is not ready."}},
        )

    @application.exception_handler(SemanticNotReady)
    @application.exception_handler(IngestionNotReady)
    async def capability_not_ready(_: Request, exc: RuntimeError) -> JSONResponse:
        if isinstance(exc, SemanticNotReady):
            code, message = "semantic_not_ready", "Semantic search is not ready."
        else:
            code, message = "ingestion_not_ready", "Document indexing is not ready."
        return JSONResponse(status_code=503, content={"error": {"code": code, "message": message}})

    @application.exception_handler(QueryError)
    async def query_error(_: Request, exc: QueryError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"error": {"code": "invalid_query", "message": str(exc)}},
        )

    @application.exception_handler(SearchDataError)
    async def data_error(_: Request, exc: SearchDataError) -> JSONResponse:
        logger.error("search snapshot data error: %s", exc)
        return JSONResponse(
            status_code=500,
            content={"error": {"code": "search_data_error", "message": "Search could not be completed."}},
        )

    @application.exception_handler(IngestionError)
    async def ingestion_error(_: Request, exc: IngestionError) -> JSONResponse:
        status = 409 if isinstance(exc, DuplicateDocumentError) else 422
        code = "duplicate_document" if status == 409 else "invalid_document"
        return JSONResponse(
            status_code=status,
            content={"error": {"code": code, "message": str(exc)}},
        )

    @application.get("/api/health")
    def health() -> dict[str, str | bool]:
        ready = runtime.ready()
        return {
            "status": "ok",
            "service": "aerotrace-api",
            "index_ready": ready,
            "index_status": "ready" if ready else "not_ready",
        }

    @application.get("/api/submission/access")
    def submission_status() -> dict:
        return {"mode": "code" if submission_access is not None else "local" if writes_enabled else "read-only"}

    @application.post("/api/submission/unlock")
    def unlock_submission(request: Request) -> JSONResponse:
        if submission_access is None:
            return JSONResponse(status_code=403, content={"error": {"code": "disabled", "message": "Online submissions are disabled."}})
        status, payload = submission_access.unlock(request.scope)
        return JSONResponse(status_code=status, content=payload or {"error": {"code": "access_denied", "message": "Contributor access denied."}}, headers={"Cache-Control": "no-store"})

    @application.get("/api/search")
    def search(
        q: str = Query(..., min_length=1, max_length=512),
        mode: Literal["exact", "semantic"] = "exact",
        page: int = Query(1, ge=1, le=10_000),
        page_size: int = Query(20, ge=1, le=100),
    ) -> dict:
        return runtime.current().search(q, mode=mode, page=page, page_size=page_size)

    @application.get("/api/suggest")
    def suggest(
        prefix: str = Query("", max_length=512),
        limit: int = Query(5, ge=1, le=10),
    ) -> dict[str, list[str]]:
        return {"suggestions": runtime.current().suggest(prefix, limit)}

    @application.get("/api/documents/{doc_id}")
    def document(doc_id: int = ApiPath(..., ge=1)) -> dict:
        record = runtime.current().document(doc_id)
        if record is None:
            raise HTTPException(status_code=404)
        metadata = record.get("metadata")
        result = {
            "doc_id": doc_id,
            "acn": str(record.get("acn", "")),
            "metadata": metadata if isinstance(metadata, dict) else {},
        }
        for field in ("synopsis", "narrative_1", "narrative_2", "callback_1", "callback_2"):
            result[field] = record.get(field)
        return result

    @application.get("/api/stats")
    def stats() -> dict:
        return runtime.current().stats()

    @application.post("/api/documents", status_code=202, dependencies=[Depends(require_local_writes)])
    def submit_manual(report: ManualDocument) -> dict:
        synopsis, narrative = report.synopsis.strip(), report.narrative.strip()
        if not synopsis or not narrative:
            raise HTTPException(status_code=422, detail="Synopsis and narrative must contain text.")
        if report.date is not None and not _DATE.fullmatch(report.date):
            raise HTTPException(status_code=422, detail="Date must use YYYY-MM format.")
        return runtime.current().submit_manual({
            "synopsis": synopsis,
            "narrative": narrative,
            "date": report.date,
            "category": report.category.strip() or None if report.category else None,
        })

    @application.post("/api/documents/upload", status_code=202, dependencies=[Depends(require_local_writes)])
    async def upload_document(file: UploadFile = File(...)) -> dict:
        filename = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
        parts = filename.rsplit(".", 1)
        extension = "." + parts[-1].lower() if len(parts) == 2 else ""
        if extension not in {".json", ".txt"}:
            await file.close()
            raise HTTPException(status_code=415)
        try:
            content = await file.read(MAX_UPLOAD_BYTES + 1)
        finally:
            await file.close()
        if not content:
            raise HTTPException(status_code=400, detail="The uploaded file is empty.")
        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413)
        try:
            decoded = content.decode("utf-8")
            if extension == ".json" and not isinstance(json.loads(decoded), dict):
                raise ValueError("JSON root must be an object.")
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            raise HTTPException(status_code=422, detail="The upload must be valid UTF-8 JSON or TXT.") from None
        return runtime.current().submit_upload(extension[1:], content)

    @application.get("/api/jobs/{job_id}", dependencies=[Depends(require_local_writes)])
    def job(job_id: str = ApiPath(..., min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")) -> dict:
        result = runtime.current().job(job_id)
        if result is None:
            raise HTTPException(status_code=404)
        return result

    return application


app = create_app()
