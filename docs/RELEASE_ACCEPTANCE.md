# Final release acceptance — working checklist

This checklist is not a claim that the release has passed. Issue #11 is the
ownership and schedule source. Run the actual gates on the release candidate;
retain outputs with commit SHA, dataset/index generation, platform and date.

## 1. Rebuild and validate data (Ali, #33)

- Download all three approved ASRS splits; record source, version and license.
- Use the agreed final tokenizer for the initial corpus, queries and additions;
  preserve ordinary stopwords and one-letter words. Rebuild fresh indexes and
  barrels. Audit source-to-storage coverage, IDs and positions independently.
- Verify >45,000 distinct ACNs and median narrative length >=100 words.
- Keep generated corpus/indexes/vectors outside Git. Confirm the API reads the
  same snapshot as the independently audited processed files.

## 2. Live exact search (Kareem with API/catalog owners)

From backend, with the real API running, before performing additions:

```powershell
python scripts/validate_live_search.py --processed-dir ../data/final/processed --base-url http://127.0.0.1:8000 --passes 5 --output live-exact.json
```

This read-only acceptance tool requires all three processed files, checks
document/ACN uniqueness and narrative length, and computes expected matches
by scanning indexed token strings rather than using lexicon or postings.
Queries must already be normalized ASCII words, one to five words long.
Defaults exercise common terms, stopwords, one-letter words and an unlikely
missing term. Supply repeated --query options if the defaults do not produce
positive matches at every length. This is a retrieval oracle, **not** an
independent validation of tokenizer correctness.

The API must match expected counts, valid result membership, ACNs, matched
terms, ranked page sizes, stable score/ID ordering, nonoverlapping first two
pages and selected report detail identity. Record actual HTTP timing for
each first-page request (includes client transport/JSON decoding; excludes UI).
The gate requires positive queries at every length 1–5 and all measured
single/five-term HTTP samples below 500/1500 ms, respectively. This is a
conservative HTTP smoke test, not a statistical worst-case guarantee.
A small deployment subset may be explicitly tested with --allow-subset,
but that does not satisfy the local full-corpus requirement. A mismatched
generation or additions made during testing invalidate the oracle.

Use the existing synthetic benchmark separately for controlled scaling.
The tool does not verify all ranked pages, semantic quality, the ranking
formula itself, the whole-system memory limit, or browser responsiveness.

## 3. Additional release gates (owners in #11)

| Gate | Required evidence | State |
|---|---|---|
| Semantic matching | Licensed permitted vectors; related-concept examples and exact-mode separation | Pending integration |
| Trie | 3–5 suggestions when available, actual keystroke-to-display <100 ms | Pending integration |
| Dynamic indexing | JSON, TXT, manual; committed IDs searchable <60 s; concurrent reads and restart persistence | Pending integration |
| Memory | Whole process tree, including vectors and additions, under 2 GB at full scale | Pending measurement |
| Full UI | Real backend, desktop/mobile, keyboard, report detail, search/ingestion errors | Real-HTTP fixture gate; full ASRS browser validation pending |
| Deployment | Public HTTPS URL, persistent data and reproducible install | Pending |

## 4. Security and release review

Verify, do not assume:

- No secrets, raw dataset, personal study notes, embeddings or generated
  indexes in tracked release files; review git history and release contents
  separately. No credentials in screenshots or logs.
- Same-origin frontend/API or narrowly scoped CORS; HTTPS in public deployment.
  Server validates all requests regardless of UI validation.
- Bound query length, page size, upload bytes, concurrent work and queue size.
  Reject malformed/duplicate data and unsafe paths; do not expose stack traces.
- Protect state-changing routes against abuse, including unauthorized uploads,
  repeated submissions, and cross-origin requests. Decide with the team how
  the professor can exercise write functionality without publishing secrets.
- Keep initial and added documents consistent across readers, index generations
  and restarts. Test failed/stalled ingestion and recovery.
- Inspect dependency audit output and review fixes; do not treat a clean build
  as proof of security. Check actual deployment headers and permissions.
- Use approved repository workflow, record clean install/build and actual
  results, verify public URL and final LMS submission separately.

The final report should distinguish measured values, target values,
synthetic evidence, full-corpus evidence, and untested limitations.

## Combined integration candidate (Dec 13)

PR #54 merged the original commits from #51, #52 and #53 into main after
lead approval and combined CI. The default runtime now
requires the final processed directory and its successful final-normalization
audit; it does not silently select milestone-2 data. Rebuild baseline files in
a fresh final directory. Use a fresh delta directory when changing the baseline;
do not reuse an old delta generation across different lexicon/document IDs.

Run from backend:

```powershell
python -m pytest -q tests/test_final_integration.py
python -m app.preprocessing --raw-dir ../data/raw --out-dir ../data/final/processed --normalization final
python -m app.build_indexes --processed-dir ../data/final/processed --index-dir ../data/final/indexes
python -m app.barrels --inverted-path ../data/final/indexes/inverted_index.jsonl --barrel-dir ../data/final/indexes/barrels
python -m app.document_store --processed-dir ../data/final/processed --index-dir ../data/final/indexes
python scripts/corpus_report.py --processed-dir ../data/final/processed --index-dir ../data/final/indexes
$env:AEROTRACE_LOCAL_WRITES = "1" # local ingestion demo only
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Build the actual licensed FastText subset using SEMANTIC_SEARCH.md. The new
cross-component tests deliberately generate a tiny artificial corpus and known
vectors, then invoke the real preprocessing, index builders, barrels, catalog,
Trie, semantic search, FastAPI and ingestion modules without mocking the API.
These are integration correctness tests, NOT full-corpus/real-vector performance
evidence. Public write authorization and baseline/delta compatibility across
rebuilds still require deployment review. Keep the runtime on localhost until
public write protection and deployment configuration are verified.

## Browser-to-disk regression gate

Run the normal backend tests, then from frontend (with Python dependencies installed):

```sh
npm run build
node tests/browser-live.mjs
```

This test owns local ports 8000 and 4179; stop any existing servers first.
It starts a temporary generated corpus and artificial geometric vectors, builds
real index files, runs the actual FastAPI backend and uses Chromium against
the built frontend without intercepting API responses. Tests distinguish
archive readiness from process connectivity, verify exact AND search,
semantic expansion labels, real autocomplete, pagination, report details,
manual/TXT/JSON addition and new-term visibility. Temporary data is not
included in production or committed. This gate is correctness evidence only;
full ASRS latency, RAM, semantic quality and public security remain separate.

Public release is blocked until write authorization, origin/TLS controls,
abuse protection and persistent storage are reviewed on the selected host.
A local API readiness response is not a deployment approval.

## Local submission guard

Public runtime defaults to read-only: both submission endpoints and job status return 403, before request body parsing for the normal API paths. The local viva demo may explicitly set `AEROTRACE_LOCAL_WRITES=1` and bind to `127.0.0.1` only. Never set this flag on a public host or expose the local demo through a tunnel or proxy. Browser Origin filtering is defense in depth, not authentication; nonbrowser clients can omit or forge Origin. For public submission functionality, implement real authorization, rate limits and storage controls first. Keep the public deployment read-only until that work is verified. Existing UI submission controls may return a controlled 403 on a read-only host. Clear the environment variable after the local demo (`Remove-Item Env:AEROTRACE_LOCAL_WRITES`).
