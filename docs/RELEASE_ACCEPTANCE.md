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
python scripts/validate_live_search.py --processed-dir ../data/processed --base-url http://127.0.0.1:8000 --passes 5 --output live-exact.json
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
| Full UI | Real backend, desktop/mobile, keyboard, report detail, search/ingestion errors | Mocked browser checks only |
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
