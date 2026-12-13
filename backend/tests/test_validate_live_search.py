"""Independent acceptance harness tests; no live deployment is implied."""
import json
from urllib.parse import parse_qs, urlsplit

import pytest

from scripts.validate_live_search import scan_corpus, validate


def write_corpus(root):
    for split, start, end in (("train", 1, 22), ("validation", 22, 24), ("test", 24, 27)):
        with (root / f"{split}_processed.jsonl").open("w", encoding="utf-8") as stream:
            for i in range(start, end):
                tokens = "runway and engine failure approach" if i != 26 else "weather"
                stream.write(json.dumps({"doc_id": i, "acn": str(i + 100),
                                         "tokens": tokens, "narrative_1": tokens}) + "\n")


def fixture_fetch(corpus, fault=None):
    def fetch(base, path, timeout):
        if path == "/api/health":
            return {"status": "ok", "index_ready": fault != "not_ready"}
        if path == "/api/stats":
            return {"document_count": corpus["documents"] + (1 if fault == "wrong_corpus" else 0)}
        if path.startswith("/api/documents/"):
            doc_id = int(path.rsplit("/", 1)[1])
            return {"doc_id": doc_id, "acn": str(doc_id + 100)}
        params = parse_qs(urlsplit(path).query)
        query, page = params["q"][0], int(params["page"][0])
        expected = corpus["matches"][query]
        ids = sorted(expected)[(page-1)*20:page*20]
        if fault == "overlap" and page == 2:
            ids[0] = 1
        rows = [{"doc_id": i, "acn": expected[i], "score": 1.0,
                 "title": "fixture", "snippet": "fixture", "matched_terms": query.split()}
                for i in ids]
        if fault == "wrong_acn" and rows:
            rows[0]["acn"] = "unrelated"
        if fault == "wrong_order" and len(rows) > 1:
            rows.reverse()
        return {"query": query, "mode": "exact", "page": page, "page_size": 20,
                "total": len(expected) + (1 if fault == "wrong_total" else 0),
                "results": rows}
    return fetch


def test_scan_and_validate(tmp_path):
    write_corpus(tmp_path)
    queries = ["runway", "runway and", "runway and engine failure approach", "missing"]
    corpus = scan_corpus(tmp_path, queries)
    assert corpus["documents"] == 26
    assert corpus["split_counts"] == {"train": 21, "validation": 2, "test": 3}
    assert corpus["median_narrative_words"] == 5
    assert len(corpus["matches"]["runway"]) == 25
    assert not corpus["matches"]["missing"]
    report = validate("http://fixture.invalid", corpus, 2, 1, fixture_fetch(corpus))
    assert report["runway"]["matches"] == 25
    assert len(report["runway"]["http_samples_ms"]) == 2
    assert report["runway"]["first_ms"] == report["runway"]["http_samples_ms"][0]
    assert report["runway"]["p95_ms"] == report["runway"]["max_ms"]
    assert report["missing"]["matches"] == 0


@pytest.mark.parametrize("fault", ["overlap", "wrong_acn", "wrong_order", "wrong_total", "not_ready", "wrong_corpus"])
def test_bad_api_results_fail(tmp_path, fault):
    write_corpus(tmp_path)
    corpus = scan_corpus(tmp_path, ["runway"])
    with pytest.raises(ValueError):
        validate("http://fixture.invalid", corpus, 1, 1, fixture_fetch(corpus, fault))


def test_duplicate_source_record_fails(tmp_path):
    write_corpus(tmp_path)
    path = tmp_path / "test_processed.jsonl"
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"doc_id": 1, "acn": "999", "tokens": "runway",
                                 "narrative_1": "runway"}) + "\n")
    with pytest.raises(ValueError, match="duplicate"):
        scan_corpus(tmp_path, ["runway"])


def test_missing_split_fails(tmp_path):
    write_corpus(tmp_path)
    (tmp_path / "validation_processed.jsonl").unlink()
    with pytest.raises(FileNotFoundError):
        scan_corpus(tmp_path, ["runway"])
