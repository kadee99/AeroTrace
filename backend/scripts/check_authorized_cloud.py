"""Verify a private test contribution session against a real container.

Requires AEROTRACE_TEST_CODE and BASE_URL environment variables.
Run only on an isolated test volume, not the production archive.
After container restart, use --verify-restart to check persisted reports.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import time
import uuid

import httpx


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify-restart", action="store_true")
    args = parser.parse_args()
    code = os.environ["AEROTRACE_TEST_CODE"]
    base = os.environ.get("BASE_URL", "http://127.0.0.1:8000")
    with httpx.Client(base_url=base, timeout=15, trust_env=False) as client:
        stats = client.get("/api/stats").raise_for_status().json()
        assert client.get("/api/submission/access").json() == {"mode": "code"}
        assert client.post("/api/documents", content=b"invalid").status_code == 403
        assert client.post("/api/documents/upload", content=b"invalid").status_code == 403
        assert client.post("/api/submission/unlock", headers={"X-Submission-Code": "wrong"}).status_code == 403
        session = client.post("/api/submission/unlock", headers={"X-Submission-Code": code}).raise_for_status().json()
        headers = {"Authorization": "Bearer " + session["token"]}
        if args.verify_restart:
            evidence = json.loads(args.output.read_text(encoding="utf-8"))
            assert stats["document_count"] == evidence["baseline"] + len(evidence["additions"])
            for addition in evidence["additions"]:
                data = client.get("/api/search", params={"q": addition["term"]}).raise_for_status().json()
                assert any(hit["doc_id"] == addition["doc_id"] for hit in data["results"])
            evidence["restart_verified"] = True
        else:
            assert stats["document_count"] == 47723
            evidence = {"baseline": stats["document_count"], "additions": [], "restart_verified": False}
            for kind in ("manual", "txt", "json"):
                term = "cloudfixture" + uuid.uuid4().hex[:20]
                start = time.monotonic()
                if kind == "manual":
                    response = client.post("/api/documents", headers=headers, json={"synopsis": "Synthetic cloud test", "narrative": term})
                else:
                    payload = term.encode() if kind == "txt" else json.dumps({
                        "synopsis": "Synthetic cloud test",
                        "narrative": term
                    }).encode()
                    response = client.post("/api/documents/upload", headers=headers, files={
                        "file": ("fixture." + kind, payload, "text/plain" if kind == "txt" else "application/json")})
                assert response.status_code == 202, response.status_code
                job_id = response.json()["job_id"]
                assert client.get("/api/jobs/" + job_id).status_code == 403
                while time.monotonic() - start < 60:
                    job = client.get("/api/jobs/" + job_id, headers=headers).raise_for_status().json()
                    if job["status"] == "succeeded":
                        break
                    assert job["status"] != "failed"
                    time.sleep(.1)
                else:
                    raise AssertionError("Indexing timed out")
                data = client.get("/api/search", params={"q": term}).raise_for_status().json()
                assert data["total"] == 1 and data["results"][0]["doc_id"] == job["doc_id"]
                assert time.monotonic() - start < 60
                evidence["additions"].append({"kind": kind, "term": term, "doc_id": job["doc_id"], "seconds": time.monotonic() - start})
            assert client.get("/api/stats").json()["document_count"] == 47726
        evidence["passed"] = True
        args.output.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
        print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    main()
