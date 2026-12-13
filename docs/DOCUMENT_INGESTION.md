# Document ingestion lifecycle

Source: `backend/app/document_ingestion.py`, `backend/app/runtime.py`, `backend/app/main.py`.

## Request and job flow

1. In explicitly enabled local-write mode, submit a manual report to `POST /api/documents` or an original ASRS JSON object / UTF-8 TXT file to `POST /api/documents/upload` (multipart field `file`). The API checks request shape, file extension and bounds.
2. The service assigns a job ID and returns HTTP 202 with `status: queued`. A serialized background worker changes the job to `running` and parses, normalizes and indexes the content.
3. The writer uses append-only document and term IDs. It rejects existing ASRS ACNs and builds a new on-disk delta generation, rather than rebuilding the full baseline for each addition.
4. Generation files are prepared before the active pointer (`active.json`) is atomically replaced. Query-facing overlays are published as a new snapshot. Existing requests retain their earlier snapshot; subsequent searches can read the committed generation.
5. Poll `GET /api/jobs/{job_id}`. `succeeded` includes the committed document ID; `failed` reports a controlled error. A queued response is not indexing success. After success, query the indexed term and retrieve the document by ID.

Manual and TXT entries receive a local report ID and are not official ASRS records. Duplicate ACN rejection applies to source ASRS identifiers; it does not imply general duplicate-text detection.

## Restart and recovery

The active pointer identifies committed delta generations. Startup reloads these files against the same baseline. Do not reuse delta data with a rebuilt or different baseline. Committed documents are intended to survive restart; job tracking is in memory and old job IDs should not be assumed to survive restart. Check the document/search result before retrying a request whose outcome is uncertain.

A failed staging or pointer publication must not become a visible committed document. The regression tests exercise this behavior, restart persistence and read consistency. Use a separate temporary delta directory for testing. The public deployment must keep local writes disabled; the local guard is not authentication for internet-facing uploads.

## Acceptance checks

For each of the three input formats, record actual job completion time, committed ID, search visibility and restart behavior. Verify concurrent searches remain available. The course target is indexing under 60 seconds; do not infer that it is satisfied from fixture tests alone.
