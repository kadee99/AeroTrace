# Controlled API, semantic and ingestion test evidence

Contributor: Umayrah Masood Malik

> These tests use controlled fixtures, not the full ASRS corpus or real FastText quality measurements.

- Date/time: Sunday, December 13, 2026 10:48:48 PM
- Tested commit: 752e1ff3266dddfd916f83317e81b28e61be0396
- OS: Windows 11 Pro
- Python: Python 3.12.10
- Command: `python -m pytest -q tests/test_api.py tests/test_semantic_search.py tests/test_document_ingestion.py`
- Result: 28 passed, 1 warning in 2.68s

- API validation: All API validation tests in `tests/test_api.py` passed with zero failures (only a non-blocking `StarletteDeprecationWarning` from `fastapi.testclient`).
- Semantic matching: All semantic search tests in `tests/test_semantic_search.py` passed against the controlled fixtures.
- Ingestion/restart duplicate regression: All document ingestion and restart duplicate regression tests in `tests/test_document_ingestion.py` passed without creating duplicate records.
- Remaining limitations: Tests executed solely against controlled fixtures rather than the full ASRS corpus; full-corpus latency, real FastText relevance quality, whole-system RAM usage, public deployment, and live indexing under 60 seconds remain untested in this run.

## Terminal output

```text
............................                                             [100%]
============================== warnings summary ===============================
.venv\Lib\site-packages\fastapi\testclient.py:1
  <repo-root>\backend\.venv\Lib\site-packages\fastapi\testclient.py:1: StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.
    from starlette.testclient import TestClient as TestClient  # noqa

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
28 passed, 1 warning in 2.68s
```

This is controlled correctness evidence. Full-corpus latency, actual FastText relevance, whole-system RAM, public deployment, and live indexing under 60 seconds require separate evidence.

**Follow-up (14 December):** Full-corpus live ingestion and restart persistence subsequently passed in GitHub Actions run 49244165605; see FINAL_REPORT.md. The original controlled results above remain unchanged.
