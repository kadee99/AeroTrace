import asyncio

from fastapi.testclient import TestClient

from app.main import create_app
from app.runtime import RuntimeProvider, SnapshotService
from app.search_engine import QueryError


class ServiceStub:
    def __init__(self, record=None):
        self.calls = []
        self.record = record
        self.jobs = {}
        self.manual = None
        self.upload = None

    def search(self, query, *, mode="exact", page, page_size):
        self.calls.append((query, mode, page, page_size))
        if query == "invalid":
            raise QueryError("query has no supported terms")
        return {
            "query": query,
            "mode": mode,
            "total": 0,
            "page": page,
            "page_size": page_size,
            "elapsed_ms": 0.1,
            "results": [],
        }

    def suggest(self, prefix, limit):
        return [prefix + "way"][:limit]

    def document(self, doc_id):
        return self.record if self.record and self.record.get("doc_id") == doc_id else None

    def stats(self):
        return {
            "document_count": 4,
            "term_count": 3,
            "index_status": "ready",
            "semantic_ready": False,
            "autocomplete_ready": True,
        }

    def submit_manual(self, report):
        self.manual = report
        return {"job_id": "job-manual", "status": "queued"}

    def submit_upload(self, filename, content):
        self.upload = (filename, content)
        return {"job_id": "job-upload", "status": "queued"}

    def job(self, job_id):
        return self.jobs.get(job_id)


def client_for(service):
    return TestClient(create_app(RuntimeProvider(loader=lambda: service), local_writes=True))


def test_search_passes_bounded_options_to_snapshot():
    service = ServiceStub()
    with client_for(service) as client:
        response = client.get(
            "/api/search",
            params={"q": "runway", "mode": "exact", "page": 2, "page_size": 7},
        )
    assert response.status_code == 200
    assert service.calls == [("runway", "exact", 2, 7)]
    assert response.json()["page_size"] == 7


def test_semantic_mode_is_not_rewritten_to_exact():
    service = ServiceStub()
    with client_for(service) as client:
        response = client.get("/api/search", params={"q": "engine", "mode": "semantic"})
    assert response.status_code == 200
    assert service.calls == [("engine", "semantic", 1, 20)]
    assert response.json()["mode"] == "semantic"


def test_search_rejects_bad_options_and_translates_query_errors():
    with client_for(ServiceStub()) as client:
        bad_page = client.get("/api/search", params={"q": "runway", "page_size": 101})
        bad_mode = client.get("/api/search", params={"q": "runway", "mode": "approximate"})
        invalid = client.get("/api/search", params={"q": "invalid"})
    assert bad_page.status_code == bad_mode.status_code == 422
    assert invalid.json() == {
        "error": {"code": "invalid_query", "message": "query has no supported terms"}
    }


def test_suggest_uses_snapshot_adapter():
    with client_for(ServiceStub()) as client:
        response = client.get("/api/suggest", params={"prefix": "run", "limit": 1})
    assert response.json() == {"suggestions": ["runway"]}


def test_document_detail_and_stats_are_from_snapshot():
    record = {
        "doc_id": 7,
        "acn": "LOCAL-7",
        "synopsis": "Runway event",
        "narrative_1": "A report narrative.",
        "tokens": "runway event report",
        "metadata": {"date": "202612", "primary_problem": "Runway"},
    }
    with client_for(ServiceStub(record)) as client:
        detail = client.get("/api/documents/7")
        stats = client.get("/api/stats")
        missing = client.get("/api/documents/99")
    assert detail.json()["narrative_1"] == "A report narrative."
    assert "tokens" not in detail.json()
    assert stats.json()["document_count"] == 4
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"


def test_manual_document_is_validated_and_queued():
    service = ServiceStub()
    with client_for(service) as client:
        response = client.post("/api/documents", json={
            "synopsis": " Engine issue ",
            "narrative": " The aircraft returned safely. ",
            "date": "2026-12",
            "category": " Engine ",
        })
        bad_date = client.post("/api/documents", json={
            "synopsis": "Report", "narrative": "Details", "date": "2026-13"
        })
    assert response.status_code == 202
    assert response.json()["status"] == "queued"
    assert service.manual == {
        "synopsis": "Engine issue",
        "narrative": "The aircraft returned safely.",
        "date": "2026-12",
        "category": "Engine",
    }
    assert bad_date.status_code == 422


def test_upload_rejects_unsafe_files_and_queues_valid_content():
    service = ServiceStub()
    with client_for(service) as client:
        accepted = client.post(
            "/api/documents/upload",
            files={"file": ("..\\outside\\report.TXT", b"Safe report text", "text/plain")},
        )
        unsupported = client.post(
            "/api/documents/upload",
            files={"file": ("report.exe", b"data", "application/octet-stream")},
        )
        malformed = client.post(
            "/api/documents/upload",
            files={"file": ("report.json", b"[]", "application/json")},
        )
    assert accepted.status_code == 202
    assert service.upload == ("txt", b"Safe report text")
    assert unsupported.status_code == 415
    assert malformed.status_code == 422


def test_upload_bounds_size_and_job_ids():
    service = ServiceStub()
    service.jobs["job-1"] = {"job_id": "job-1", "status": "succeeded", "doc_id": 4}
    with client_for(service) as client:
        too_large = client.post(
            "/api/documents/upload",
            files={"file": ("large.txt", b"x" * (1024 * 1024 + 1), "text/plain")},
        )
        oversized_request = client.post(
            "/api/documents/upload",
            files={"file": ("large.exe", b"x" * (2 * 1024 * 1024), "application/octet-stream")},
        )
        job = client.get("/api/jobs/job-1")
        missing = client.get("/api/jobs/job-2")
        malformed = client.get("/api/jobs/bad%20id")
    assert too_large.status_code == 413
    assert oversized_request.status_code == 413
    assert oversized_request.json()["error"]["code"] == "payload_too_large"
    assert job.json()["status"] == "succeeded"
    assert missing.status_code == 404
    assert malformed.status_code == 422


def test_upload_bounds_stream_without_content_length():
    app = create_app(RuntimeProvider(loader=ServiceStub), local_writes=True)
    boundary = b"aerotrace-test"
    body = (
        b"--" + boundary
        + b'\r\nContent-Disposition: form-data; name="file"; filename="report.txt"'
        + b"\r\nContent-Type: text/plain\r\n\r\n"
        + b"x" * (2 * 1024 * 1024)
        + b"\r\n--" + boundary + b"--\r\n"
    )
    chunks = [body[index:index + 64 * 1024] for index in range(0, len(body), 64 * 1024)]

    async def send_request():
        messages = []
        chunk_index = 0

        async def receive():
            nonlocal chunk_index
            if chunk_index == len(chunks):
                return {"type": "http.disconnect"}
            chunk = chunks[chunk_index]
            chunk_index += 1
            return {
                "type": "http.request",
                "body": chunk,
                "more_body": chunk_index < len(chunks),
            }

        async def send(message):
            messages.append(message)

        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/documents/upload",
            "raw_path": b"/api/documents/upload",
            "query_string": b"",
            "root_path": "",
            "headers": [(b"content-type", b"multipart/form-data; boundary=aerotrace-test")],
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
        }
        async with app.router.lifespan_context(app):
            await app(scope, receive, send)
        return messages

    messages = asyncio.run(send_request())
    response = next(message for message in messages if message["type"] == "http.response.start")
    response_body = next(message["body"] for message in messages
                         if message["type"] == "http.response.body")
    assert response["status"] == 413
    assert b'"code":"payload_too_large"' in response_body


def test_missing_index_and_semantic_model_return_503():
    not_ready = RuntimeProvider(loader=lambda: (_ for _ in ()).throw(RuntimeError("missing")))
    with TestClient(create_app(not_ready)) as client:
        response = client.get("/api/search", params={"q": "runway"})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "index_not_ready"

    service = SnapshotService(object(), object(), object(), object(), ServiceStub())
    with client_for(service) as client:
        exact = client.get("/api/search", params={"q": "engine"})
        semantic = client.get("/api/search", params={"q": "engine", "mode": "semantic"})
    assert exact.status_code == 200
    assert semantic.status_code == 503
    assert semantic.json()["error"]["code"] == "semantic_not_ready"


def test_public_default_denies_writes_before_body_validation(monkeypatch):
    monkeypatch.delenv('AEROTRACE_LOCAL_WRITES', raising=False)
    service = ServiceStub()
    with TestClient(create_app(RuntimeProvider(loader=lambda: service))) as client:
        assert client.get('/api/search', params={'q': 'runway'}).status_code == 200
        assert client.post('/api/documents', content=b'not json').status_code == 403
        assert client.post('/api/documents/upload', content=b'x').status_code == 403
        assert client.get('/api/jobs/job-1').status_code == 403
    assert service.manual is None and service.upload is None


def test_local_demo_rejects_foreign_browser_origin():
    service = ServiceStub()
    with client_for(service) as client:
        for path in ['/api/documents', '/api/documents/upload']:
            assert client.post(path, headers={'Origin': 'https://example.org'}).status_code == 403
        assert client.post('/api/documents', headers={'Origin': 'http://localhost:5173'}, json={'synopsis': 'Test', 'narrative': 'Test report'}).status_code == 202


def test_rejects_blank_manual_reports_before_ingestion():
    service = ServiceStub()
    with client_for(service) as client:
        for payload in (
            {"synopsis": "   ", "narrative": "A valid narrative"},
            {"synopsis": "A valid synopsis", "narrative": "   "},
        ):
            response = client.post("/api/documents", json=payload)
            assert response.status_code == 422
            assert response.json()["error"]["code"] == "invalid_input"
    assert service.manual is None


def test_rejects_empty_and_non_utf8_uploads_before_ingestion():
    service = ServiceStub()
    with client_for(service) as client:
        empty = client.post("/api/documents/upload", files={
            "file": ("empty.txt", b"", "text/plain")
        })
        invalid = client.post("/api/documents/upload", files={
            "file": ("invalid.txt", b"\xff\xfe", "text/plain")
        })
    assert empty.status_code == 400
    assert empty.json()["error"]["code"] == "invalid_input"
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "invalid_input"
    assert service.upload is None


def test_suggest_rejects_out_of_range_limits():
    with client_for(ServiceStub()) as client:
        for limit in (0, 11):
            response = client.get("/api/suggest", params={"prefix": "run", "limit": limit})
            assert response.status_code == 422
            assert response.json()["error"]["code"] == "invalid_request"
