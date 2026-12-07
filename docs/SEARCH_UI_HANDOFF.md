# Search UI handoff — first increment

Related: #10, #11. The UI now sends real HTTP requests through the existing Vite
proxy or same-origin deployment. No canned results, artificial timing values,
or fabricated document counts are used. Until #8 implements the routes, the UI
shows an unavailable-service error. A successful health check indicates API
process connectivity only, not index readiness.

## API contract to confirm with #8
- GET /api/search?q=...&mode=exact|semantic&page=1&page_size=20:
  response described in SEARCH_ENGINE_CONTRACT.md. Echo the original query,
  requested mode and page; return actual counts, engine elapsed_ms and ranked
  results. Semantic mode must not silently return exact-only output.
- GET /api/suggest?prefix=...&limit=5: {suggestions:[string]}, final-token
  completions. UI replaces only the final query token. A 25 ms debounce is
  provisional and must be evaluated with the true keystroke-to-display target.
- GET /api/documents/{doc_id}: processed record (doc_id, acn, synopsis,
  narrative_1/2, callback_1/2, metadata). Null/absent optional text fields
  are permitted.
- GET /api/health: {status:"ok", ...}. Stats/readiness and ingestion jobs
  will be connected in the next increment after agreeing their schema.

## Verification
Run `npm install`, `npm run test`, `npm run build`, and `npm run dev` from
frontend/. The build runs the Node transport regression suite before strict
TypeScript checks and production bundling. Tests use mocked HTTP responses
only; those fixtures are not exposed as a deployed search service.

Before release, run browser QA at desktop/mobile widths, keyboard and
screen-reader checks, real API/semantic/autocomplete flows, and add-report
workflow tests. Measure actual latency and tune debounce; do not cite engine
time as full UI response time. The visual system uses local system fonts,
plain text highlighting, responsive layouts, and decorative SVG explicitly
labelled illustrative. No third-party font requests or new dependencies.
