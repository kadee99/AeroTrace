"""Access controls cover every mutation path; the public archive stays searchable."""
import secrets
from fastapi.testclient import TestClient

from app.main import create_app
from app.runtime import RuntimeProvider
from app.submission_access import SubmissionAccess
from test_api import ServiceStub


def test_authorized_online_submission_and_expiry():
    now = [1000.0]
    code = secrets.token_urlsafe(32)
    origin = "https://archive.example"
    access = SubmissionAccess(code, origin, ttl=30, clock=lambda: now[0])
    service = ServiceStub()
    service.jobs["job-manual"] = {"job_id": "job-manual", "status": "succeeded", "doc_id": 4}
    with TestClient(create_app(RuntimeProvider(loader=lambda: service), local_writes=False, submission_access=access)) as c:
        assert c.get("/api/submission/access").json() == {"mode": "code"}
        assert c.get("/api/search", params={"q": "runway"}).status_code == 200
        assert c.post("/api/documents", content=b"bad json").status_code == 403
        assert c.post("/api/documents/upload", content=b"bad").status_code == 403
        assert c.get("/api/jobs/job-manual").status_code == 403
        for _ in range(10):
            assert c.post("/api/submission/unlock", headers={"X-Submission-Code": "wrong"}).status_code == 403
        assert c.post("/api/submission/unlock", headers={"X-Submission-Code": "wrong"}).status_code == 429
        assert c.post("/api/submission/unlock", headers={"X-Submission-Code": code, "Origin": "https://other.example"}).status_code == 403
        response = c.post("/api/submission/unlock", headers={"X-Submission-Code": code, "Origin": origin})
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        token = response.json()["token"]
        auth = {"Authorization": "Bearer " + token, "Origin": origin}
        assert c.post("/api/documents", headers={**auth, "Origin": "https://other.example"}, json={}).status_code == 403
        assert c.post("/api/documents", headers={"Authorization": "Bearer " + token + "x"}, json={}).status_code == 403
        assert c.post("/api/documents", headers=auth, json={"synopsis":"Fixture","narrative":"Synthetic report"}).status_code == 202
        assert c.post("/api/documents/upload", headers=auth, files={"file":("report.txt", b"Synthetic report", "text/plain")}).status_code == 202
        assert c.post("/api/documents/upload", headers=auth, files={"file":("report.json", b'{"Report 1_Narrative":"Synthetic report"}', "application/json")}).status_code == 202
        assert c.get("/api/jobs/job-manual", headers=auth).status_code == 200
        for _ in range(9):
            assert c.post("/api/documents", headers=auth, json={"synopsis":"Fixture","narrative":"Synthetic report"}).status_code == 202
        assert c.post("/api/documents", headers=auth, json={}).status_code == 429
        now[0] += 31
        assert c.get("/api/jobs/job-manual", headers=auth).status_code == 403
        assert c.post("/api/documents", headers=auth, json={}).status_code == 403


def test_access_defaults_to_read_only_and_preserves_local_mode():
    for local in (False, True):
        with TestClient(create_app(RuntimeProvider(loader=ServiceStub), local_writes=local)) as c:
            assert c.get("/api/submission/access").json()["mode"] == ("local" if local else "read-only")
            assert c.post("/api/submission/unlock", headers={"X-Submission-Code": secrets.token_urlsafe(32)}).status_code == 403
