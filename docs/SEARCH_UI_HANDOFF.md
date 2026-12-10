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

## Ambient illustration and live autocomplete acceptance

The landing illustration is an original perspective dusk approach scene.
Layered clouds, aircraft banking and bobbing, advancing runway lights and a
beacon create continuous CSS/SVG motion. It is illustrative, not live flight
tracking. Pause/resume is user-controlled, hidden tabs pause scene motion,
and reduced-motion preferences disable animation. The browser suite checks
actual aircraft and runway motion, replay, pause/resume and reduced-motion mode. No extra runtime package or external asset is used.

The header connectivity indicator can be clicked to recheck API health; it
does not certify that the search index is ready.

After connecting the real Trie/API, run the following from frontend with
the actual frontend and backend running and Google Chrome installed:

```sh
node scripts/validate-autocomplete.mjs run eng app
```

Choose prefixes with at least three available completions in the real corpus.
The script measures five samples per prefix from the final keyboard input
event to matching visible options after two animation frames. This includes
the debounce, HTTP request, DOM update and rendering opportunity, but is
not a direct measurement of display hardware. It writes live-autocomplete.json
and fails if any sample lacks 3–5 matching suggestions or takes >=100 ms.
The probe is exercised against the browser fixture in CI, without asserting
mocked latency as a production result. Actual data testing remains pending.
Keep the resulting evidence with the release records rather than committing
generated benchmark outputs to source.

The logo and favicon share an original AT-inspired wing/flight-trail monogram.
The UI explicitly distinguishes missing/unavailable search service (404/503)
from a successful exact search returning no reports.
