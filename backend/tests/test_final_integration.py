"""Cross-component tests using real files and the default runtime, not API stubs.

The small generated corpus and vector rows are TEST FIXTURES, never ASRS or
pretrained-model evidence. All three contributors' modules run together.
"""
import json
import time

from fastapi.testclient import TestClient
import pytest

from app import preprocessing
from app.barrels import build_barrels
from app.build_indexes import build_all
from app.lexicon import Lexicon
from app.main import create_app
from app.semantic_search import build_filtered_vectors


@pytest.fixture
def real_snapshot(tmp_path, monkeypatch):
    raw, processed, indexes = [tmp_path / name for name in ("raw", "processed", "indexes")]
    raw.mkdir()
    texts = {
        "train": [("101", "Engine and runway", "A pilot reported engine and runway concerns."),
                  ("102", "Motor issue", "Motor and runway issue after landing.")],
        "validation": [("103", "Engine event", "Engine event in cruise.")],
        "test": [("104", "Runway only", "Runway lights were checked.")],
    }
    for split, rows in texts.items():
        with (raw / (split + ".jsonl")).open("w", encoding="utf-8") as out:
            for acn, synopsis, narrative in rows:
                out.write(json.dumps({
                    "acn_num_ACN": acn,
                    "Report 1.2_Synopsis": synopsis,
                    "Report 1_Narrative": narrative,
                    "Time_Date": "202401",
                    "Assessments.1_Primary Problem": "Aircraft",
                }) + "\n")
    assert preprocessing.run(raw, processed, min_records=0, quiet=True,
                             normalization="final") == 0
    build_all(processed, indexes)
    build_barrels(indexes / "inverted_index.jsonl", indexes / "barrels")
    source, model = tmp_path / "fixture.vec", tmp_path / "fixture.npz"
    # Known geometric vectors, intentionally not real FastText data.
    source.write_text("2 300\nengine " + " ".join(["1"] + ["0"] * 299)
                      + "\nmotor " + " ".join(["0.8", "0.6"] + ["0"] * 298) + "\n",
                      encoding="utf-8")
    build_filtered_vectors(source, [term for term, _ in Lexicon.load(indexes / "lexicon.json").items()], model)
    for key, value in {
        "AEROTRACE_PROCESSED_DIR": processed,
        "AEROTRACE_INDEX_DIR": indexes,
        "AEROTRACE_DELTA_DIR": tmp_path / "delta",
        "AEROTRACE_VECTOR_PATH": model,
    }.items():
        monkeypatch.setenv(key, str(value))
    return processed


def search(client, q, mode="exact"):
    response = client.get("/api/search", params={"q": q, "mode": mode})
    assert response.status_code == 200, response.text
    return response.json()


def completed(client, response):
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        response = client.get(f"/api/jobs/{job_id}")
        assert response.status_code == 200, response.text
        job = response.json()
        if job["status"] in {"succeeded", "failed"}:
            assert job["status"] == "succeeded", job
            return job["doc_id"]
        time.sleep(.02)
    pytest.fail("indexing fixture did not finish")


def test_all_modules_real_disk_and_api(real_snapshot):
    with TestClient(create_app(local_writes=True)) as client:
        assert client.get("/api/health").json()["index_ready"] is True
        assert client.get("/api/stats").json()["semantic_ready"] is True
        assert client.get("/api/stats").json()["document_count"] == 4
        assert {r["acn"] for r in search(client, "engine")["results"]} == {"101", "103"}
        assert {r["acn"] for r in search(client, "engine and runway")["results"]} == {"101"}
        assert search(client, "a engine and runway")["total"] == 1
        assert search(client, "runway nonexistent")["total"] == 0
        assert client.get("/api/search", params={"q": "engine zzz"}).status_code == 422
        assert "runway" in client.get("/api/suggest", params={"prefix": "run"}).json()["suggestions"]
        assert client.get("/api/documents/1").json()["acn"] == "101"
        assert {r["acn"] for r in search(client, "motor", "semantic")["results"]} == {"101", "102", "103"}
        assert {r["acn"] for r in search(client, "motor")["results"]} == {"102"}
        manual = completed(client, client.post("/api/documents", json={
            "synopsis": "Zebratrace observation", "narrative": "A zebratrace and runway observation.",
            "date": "2026-12", "category": "Runway",
        }))
        txt = completed(client, client.post("/api/documents/upload", files={
            "file": ("report.txt", b"Foxtrace note. A runway observation.", "text/plain"),
        }))
        original = completed(client, client.post("/api/documents/upload", files={
            "file": ("report.json", json.dumps({
                "acn_num_ACN": "105", "Report 1.2_Synopsis": "Owlsignal",
                "Report 1_Narrative": "Owlsignal and runway observation.",
            }), "application/json"),
        }))
        assert [manual, txt, original] == [5, 6, 7]
        assert search(client, "zebratrace and runway")["results"][0]["doc_id"] == manual
        assert search(client, "foxtrace")["results"][0]["doc_id"] == txt
        assert search(client, "owlsignal")["results"][0]["doc_id"] == original
        assert "zebratrace" in client.get("/api/suggest", params={"prefix": "zebra"}).json()["suggestions"]
        assert client.get("/api/stats").json()["document_count"] == 7
    with TestClient(create_app(local_writes=True)) as client:
        assert client.get("/api/health").json()["index_ready"] is True
        assert client.get("/api/stats").json()["document_count"] == 7
        assert search(client, "zebratrace")["results"][0]["doc_id"] == 5
        assert search(client, "owlsignal")["results"][0]["acn"] == "105"


def test_runtime_refuses_legacy_normalization(real_snapshot):
    audit_path = real_snapshot / "audit_report.json"
    audit = json.loads(audit_path.read_text())
    audit["normalization"] = "m2"
    audit_path.write_text(json.dumps(audit))
    with TestClient(create_app(local_writes=True)) as client:
        assert client.get("/api/health").json()["index_ready"] is False
        assert client.get("/api/search", params={"q": "engine"}).status_code == 503


def test_manual_body_limit(real_snapshot):
    with TestClient(create_app(local_writes=True)) as client:
        response = client.post("/api/documents", json={"synopsis": "x", "narrative": "x" * (2 * 1024 * 1024)})
        assert response.status_code == 413
        assert client.get("/api/stats").json()["document_count"] == 4
