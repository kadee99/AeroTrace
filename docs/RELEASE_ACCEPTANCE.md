# Final release acceptance — protocol and verified status

The original checklist below is retained as the reproducible protocol. The 14 December release results are recorded in [FINAL_REPORT.md](FINAL_REPORT.md) and [AZURE_DEPLOYMENT.md](AZURE_DEPLOYMENT.md). Full-corpus CI and public smoke passed; laptop whole-system measurement and LMS handoff remain pending. Historical checklist rows are not the current status. Issue #11 is the
ownership and schedule source. Run the actual gates on the release candidate;
retain outputs with commit SHA, dataset/index generation, platform and date.

## 1. Rebuild and validate data (Ali, #33)

- Download all three approved ASRS splits; record source, version and license.
- Use the agreed final tokenizer for the initial corpus, queries and additions;
  preserve ordinary stopwords and one-letter words. Rebuild fresh indexes and
  barrels. Audit source-to-storage coverage, IDs and positions independently.
- Verify >45,000 distinct numeric ACNs and median combined searchable-text
  length >=100 words per document. This metric counts the combined searchable
  text fields; it does not represent narrative_1 alone.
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
real index files, runs the actual FastAPI backend and uses Chromium against the
built frontend without intercepting API responses. Tests distinguish archive
readiness from process connectivity, verify exact AND search,
semantic expansion labels, real autocomplete, pagination, report details,
manual/TXT/JSON addition and new-term visibility. Temporary data is not
included in production or committed. This gate is correctness evidence only;
full ASRS latency, RAM, semantic quality and public security remain separate.

Public release is blocked until write authorization, origin/TLS controls,
abuse protection and persistent storage are reviewed on the selected host.
A local API readiness response is not a deployment approval.

## Local submission guard

Public runtime defaults to read-only: both submission endpoints and job status return 403, before request body parsing for the normal API paths. The local viva demo may explicitly set `AEROTRACE_LOCAL_WRITES=1` and bind to `127.0.0.1` only. Never set this flag on a public host or expose the local demo through a tunnel or proxy. Browser Origin filtering is defense in depth, not authentication; nonbrowser clients can omit or forge Origin. For public submission functionality, implement real authorization, rate limits and storage controls first. Keep the public deployment read-only until that work is verified. Existing UI submission controls may return a controlled 403 on a read-only host. Clear the environment variable after the local demo (`Remove-Item Env:AEROTRACE_LOCAL_WRITES`).

## Final corpus build and verification evidence (Dec 13–14)

The following results are from the existing final ASRS corpus and its
verification run. The verification was run against the existing generated
artifacts; it was not a fresh rebuild.

### Corpus results

| Measurement | Verified result |
|---|---:|
| Documents | 47,723 |
| Distinct numeric ACNs | 47,723 |
| Train documents | 38,655 |
| Test documents | 4,773 |
| Validation documents | 4,295 |
| Median combined searchable words per document | 283 |
| Total tokens | 16,968,683 |
| Unique terms | 64,136 |
| Inverted-index postings | 7,801,382 |
| Barrels | 40 |

### Acceptance results

The full-corpus verification completed successfully:

- Independent index audit: PASS.
- Full dataset checked: true.
- Barrel storage-and-reader acceptance: PASS.
- Corpus report acceptance gates: PASS.
- More than 45,000 distinct numeric ACNs: true.
- Median combined searchable-text length of at least 100 words: true.
- Final verification script: all steps passed.

The corpus report measured the document store as follows during the
verification run:

| Operation | Median | P95 |
|---|---:|---:|
| Metadata access | 0.0022 ms | 0.0026 ms |
| Document retrieval (`get`) | 0.1616 ms | 0.2824 ms |

These are measurements from the verification run, not guaranteed performance
for every machine or deployment.

### Barrel and storage scope

The barrel acceptance run checked storage and reader behavior. It reported:

- 40 barrels.
- 7,801,382 postings.
- 12,828 reader batches checked.
- Target barrel size: 4,194,304 bytes.
- Selective I/O measurement: not performed.

Therefore, this evidence supports the storage-and-reader acceptance scope;
it must not be described as a completed selective-I/O performance test.

### Environment and evidence files

The verification environment reported:

- Operating system: Windows 11.
- Python: 3.14.5.
- Architecture: Intel64.
- Processor identifier: Intel64 Family 6 Model 140 Stepping 1.

The exact source/build commit, verification commit and physical RAM reported
by the operating system should be taken from the generated evidence summaries,
not inferred from the current Git branch or a later commit.

Evidence files retained outside Git:

- `data/final/evidence/summary.json` — original build summary, when present.
- `data/final/evidence/build_log.txt` — original build log, when present.
- `data/final/evidence/verify_summary.json` — verification summary.
- `data/final/evidence/verify_log.txt` — verification log.
- `data/final/evidence/build_log.sanitized.txt` — sanitized build log, when
  generated by the verification script.

The generated corpus, processed files, indexes, barrels and evidence remain
outside Git and must not be committed.

### Scope and limitations

This evidence establishes the reported full-corpus counts and the successful
index, barrel and corpus-report gates for the existing final dataset generation.

It does not establish:

- Whole-process memory usage below the 2 GB release target.
- Selective-I/O performance.
- Browser keystroke-to-dropdown autocomplete latency.
- Full-corpus semantic-search quality or real-vector performance.
- Public deployment security, authorization or persistent-storage readiness.

HTTP autocomplete measurements, if collected separately, must be labelled
as HTTP measurements. They are not browser keystroke-to-dropdown timings.
The full UI and public deployment gates remain subject to their respective
tests and reviews.

## 14 December release result

All gates in run [49244165605](https://github.com/kadee99/AeroTrace/actions/runs/49244165605) passed on the full corpus, including restart. Azure image validation and public smoke passed in runs 49271592873 and 49278461481. Public write routes remain disabled. Refer to FINAL_REPORT.md for exact evidence and remaining scope limitations.
