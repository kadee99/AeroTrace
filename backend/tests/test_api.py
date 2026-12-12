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
    return TestClient(create_app(RuntimeProvider(loader=lambda: service)))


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
        job = client.get("/api/jobs/job-1")
        missing = client.get("/api/jobs/job-2")
        malformed = client.get("/api/jobs/bad%20id")
    assert too_large.status_code == 413
    assert job.json()["status"] == "succeeded"
    assert missing.status_code == 404
    assert malformed.status_code == 422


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
