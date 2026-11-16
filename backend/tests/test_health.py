from fastapi.testclient import TestClient
from app.main import app

def test_health_reports_api_process_only():
    res = TestClient(app).get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "service": "aerotrace-api"}
