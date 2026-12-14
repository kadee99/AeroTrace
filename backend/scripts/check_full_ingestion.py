"""Local-only full-corpus ingestion test. Use a new disposable delta directory."""
from __future__ import annotations

import argparse
import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

import httpx

BASE = "http://127.0.0.1:8000"


def search(client, term):
    response = client.get("/api/search", params={"q": term, "mode": "exact"})
    response.raise_for_status()
    return response.json()


def verify(client, report):
    stats = client.get("/api/stats")
    stats.raise_for_status()
    assert stats.json()["document_count"] == report["baseline"] + 3
    for row in report["additions"]:
        found = search(client, row["term"])
        assert found["total"] == 1 and found["results"][0]["doc_id"] == row["doc_id"]
        detail = client.get(f"/api/documents/{row['doc_id']}")
        detail.raise_for_status()
        assert detail.json()["doc_id"] == row["doc_id"]
        suggestions = client.get("/api/suggest", params={"prefix": row["term"][:-2]})
        suggestions.raise_for_status()
        assert row["term"] in suggestions.json()["suggestions"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify-restart", action="store_true")
    args = parser.parse_args()
    with httpx.Client(base_url=BASE, timeout=15, trust_env=False) as client:
        if args.verify_restart:
            report = json.loads(args.output.read_text(encoding="utf-8"))
            assert report["passed"]
            verify(client, report)
            report["restart_verified"] = True
        else:
            stats = client.get("/api/stats")
            stats.raise_for_status()
            baseline = stats.json()["document_count"]
            assert baseline > 45000 and stats.json().get("delta_generation", 0) == 0, "Need fresh full baseline"
            expected = search(client, "engine")["total"]
            stop, started_read = Event(), Event()
            def reader():
                count = 0
                with httpx.Client(base_url=BASE, timeout=15, trust_env=False) as read_client:
                    while not stop.is_set():
                        assert search(read_client, "engine")["total"] == expected
                        count += 1
                        started_read.set()
                return count
            report = {"baseline": baseline, "additions": [], "passed": False,
                      "restart_verified": False, "scope": "synthetic additions to actual full corpus; local only"}
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(reader)
                try:
                    assert started_read.wait(20)
                    for kind in ("manual", "txt", "json"):
                        term = "aerotrace" + uuid.uuid4().hex[:20]
                        assert search(client, term)["total"] == 0
                        text = f"Controlled local test {term}. This is synthetic acceptance data."
                        began = time.monotonic()
                        if kind == "manual":
                            response = client.post("/api/documents", json={"synopsis": term, "narrative": text})
                        else:
                            body = text if kind == "txt" else json.dumps({"synopsis": term, "narrative": text})
                            response = client.post("/api/documents/upload", files={"file": ("test." + kind, body)})
                        assert response.status_code == 202, response.status_code
                        job = response.json()["job_id"]
                        while time.monotonic() - began < 60:
                            result = client.get("/api/jobs/" + job)
                            result.raise_for_status()
                            value = result.json()
                            assert value["status"] != "failed"
                            if value["status"] == "succeeded":
                                found = search(client, term)
                                if found["total"] == 1 and found["results"][0]["doc_id"] == value["doc_id"]:
                                    elapsed = time.monotonic() - began
                                    assert elapsed < 60
                                    report["additions"].append({"kind": kind, "term": term, "doc_id": value["doc_id"], "seconds": elapsed})
                                    break
                            time.sleep(.05)
                        else:
                            raise AssertionError("Addition not searchable within 60 seconds")
                    verify(client, report)
                finally:
                    stop.set()
                report["concurrent_successful_reads"] = future.result()
            assert report["concurrent_successful_reads"] > 0
            report["passed"] = True
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
