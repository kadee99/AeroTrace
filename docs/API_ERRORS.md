# API error reference

Source: `backend/app/main.py` and `backend/app/document_ingestion.py`.
The API normally returns a JSON object of the form `{"error":{"code":"...","message":"..."}}` for rejected requests.

| HTTP status | Error code | Example cause | Client action |
|---|---|---|---|
| 400 | `invalid_input` | Empty TXT upload | Choose a non-empty file. |
| 403 | `write_access_denied` | Public submission or job polling; foreign Origin in local-write mode | Do not retry on the public host. |
| 404 | `not_found` | Unknown document or job ID | Check the ID. |
| 409 | `duplicate_document` | DuplicateDocumentError raised synchronously by ingestion | Do not resubmit the same report. |
| 413 | `payload_too_large` | Upload above the file/body limit | Reduce the upload size. |
| 415 | `unsupported_media_type` | Unsupported filename extension | Use JSON or UTF-8 TXT. |
| 422 | `invalid_request` | Invalid request schema, e.g. page_size=101 | Correct the request parameters. |
| 422 | `invalid_input` | Blank synopsis after trimming or malformed upload | Correct the report. |
| 422 | `invalid_query` | Query rejected by search normalization | Change the query. |
| 422 | `invalid_document` | Synchronous ingestion validation error | Correct the submitted data. |
| 500 | `search_data_error` | Inconsistent search snapshot | Report the error; do not expose internals. |
| 503 | `index_not_ready` | Corpus/index failed to load | Check startup and corpus readiness. |
| 503 | `semantic_not_ready` | Missing or invalid vectors | Use exact mode or prepare vectors. |
| 503 | `ingestion_not_ready` | Ingestion service unavailable | Check local runtime configuration. |

Some errors use a generic message, and route-level 403 responses may use `request_failed`. A 202 response means a job was accepted, not that the report was indexed. An asynchronous duplicate or other indexing failure is represented by a job with `status: failed`, not necessarily a 409 HTTP response. Do not automatically resubmit when a status request fails.

Examples (local server, read-only requests):

```powershell
curl.exe -i "http://127.0.0.1:8000/api/search?q=engine&page_size=101"
curl.exe -i "http://127.0.0.1:8000/api/suggest?prefix=run&limit=0"
```

Both requests should be rejected with 422 by request validation. A health response with `status: ok` and `index_ready: false` is not proof that search is available.
