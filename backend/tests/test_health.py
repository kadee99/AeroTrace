from fastapi.testclient import TestClient
from app.main import create_app
from app.runtime import RuntimeProvider


def test_health_distinguishes_process_and_index_readiness():
    provider = RuntimeProvider(loader=lambda: None)
    res = TestClient(create_app(provider)).get("/api/health")
    assert res.status_code == 200
    assert res.json() == {
        "status": "ok",
        "service": "aerotrace-api",
        "index_ready": False,
        "index_status": "not_ready",
    }


def test_health_reports_ready_after_snapshot_load():
    provider = RuntimeProvider(loader=lambda: object())
    client = TestClient(create_app(provider))
    with client:
        response = client.get("/api/health")
    assert response.json()["index_ready"] is True
    assert response.json()["index_status"] == "ready"
