# Exact search engine — integration contract

Related: #6, #11, #33, #34. This first increment implements the independent
retrieval/ranking core, not an API or a finished application. The proposed
interfaces below can be reviewed by the team before the other modules merge.

## Snapshot interface

`SearchEngine(lexicon, postings, documents, normalize_query=...)`

- Lexicon: `get_id(term) -> int | None`.
- Posting reader: `doc_freq(term_id) -> int` and
  `get_many(term_ids) -> dict[int, list[Posting]]`, where each posting is
  `(doc_id, frequency, sorted_positions)`. Posting lists are sorted by unique
  document ID. The existing BarrelIndex already implements this interface.
- Document catalog: `metadata(doc_id)` returns a lightweight dictionary
  containing token_count, date (YYYYMM) or year/month, primary_problem,
  anomalies. Metadata may be nested under "metadata". `get(doc_id)` returns
  the processed record including doc_id, acn, synopsis, narrative fields
  and metadata. Missing IDs return None. No entire narrative corpus in RAM.
- `normalize_query(query) -> list[str]`: required dependency, supplied by
  the same final normalization policy used for the corpus and new content.
  Retain stopwords and ordinary one-letter words; explicitly reject
  unsupported required tokens. **Do not use the old default tokenizer in
  production**: it drops required words. The unit-test adapter is not a
  production normalization policy.
- The caller owns one consistent snapshot generation (including additions);
  do not mutate an engine's lexicon/catalog/postings while a query runs.

Call `engine.search(query, page=1, page_size=20)`. It returns
`{query, mode, total, page, page_size, elapsed_ms, results}`. Exact result
rows contain doc_id, acn, title, snippet, date (YYYY-MM or null), category
(string or null), score and matched_terms. QueryError means invalid input;
SearchDataError means inconsistent snapshot data. API should translate these
to controlled errors without exposing raw internals. The engine currently
supports exact mode only; semantic and optional filters are later increments.

## Algorithm and tradeoffs

1. Normalize and deduplicate the query terms. Resolve each via the lexicon.
   A missing required term yields zero matches, without reading postings.
2. Read only requested terms from barrels; order lists by document frequency.
   Iterate the smallest list and binary-search each other sorted list from
   its previous cursor. A document must occur in every list. For smallest
   list size s and k lists of maximum length L, intersection takes at most
   O(s * k * log L), plus posting reads and decoding. Single term iteration
   is O(s). Query postings stay in memory for the request; measure real RAM.
3. Score each matching document using lightweight metadata. Frequency is
   the mean of tf / (tf + 1 + document_token_count/200). The position signal
   rewards early occurrences, plus proximity of first occurrences for
   multiword queries (an approximation, not phrase matching). Category is
   query-word overlap with primary problem/anomalies. Date is a small
   deterministic recency prior over the ASRS range 1976–2100. Missing
   date/category gives no bonus. Score = 0.70 frequency + 0.15 position +
   0.10 category + 0.05 date. Weights are initial engineering choices,
   subject to real relevance evaluation, not a learned ranking model.
4. Maintain a heap of the top offset+page_size matches, with document ID as
   the stable tie-break. Ranking top results costs O(M log K) for M matches
   and heap capacity K (bounded by matching candidates); deep pagination
   increases memory/work. Fetch full records only for the displayed page.
   Snippets are plain text. Never interpret them as HTML.

Bounds: 512 query characters, 32 normalized terms, page size 1–100 and page
number 1–10,000. Invalid input is rejected rather than truncated. Elapsed
time is engine time, not HTTP/network/UI time.

## Validation and pending work

From backend: `python -m pytest -q tests/test_search_engine.py`. Tests build
real lexicon and barrel files from small known documents and use an explicit
fixture catalog and normalizer. Check all-word semantics including "and"
and "a", repeated and unknown words, actual requested term batches, ranking
signals, lazy detail retrieval, pagination, errors and snapshot isolation.
These are functional tests, not full-corpus performance measurements.
After #33, connect the actual catalog and final normalizer. After #34, test
real generation updates. Coordinate semantic mode, optional filters and
the API in separate increments. Final performance and relevance evidence
must use the rebuilt full corpus, not these fixtures.

## Search scaling and independent correctness checks

The exact intersection has a dedicated single-list path; multi-list traversal
reuses its document-ID key and other-list references instead of allocating a
slice and lambda for every candidate. The algorithm and ranking weights are
unchanged. Randomized tests compare 1–5 sorted posting intersections against
set intersection and full paginated searches against a brute-force text oracle.

From backend, run:

```sh
python scripts/benchmark_search.py --sizes 1000 10000 47723 --passes 3 --output search-scaling.json
```

The tool writes actual disk barrels from a deterministic **synthetic** dense
common-term fixture. It tests single common/rare, 2–5 term broad matches,
selective five-term matches, disjoint terms and missing terms. Each scale
runs in a fresh query subprocess; build allocations are excluded from its
peak RSS. Every timed result must agree with independent expected counts,
valid result membership, stable ordering and repeatable ranked page digests.
It records individual timings, median, nearest-rank p95, maximum, snapshot
open time, platform and query process high-water RSS (where supported).
Three samples are a smoke measurement, not a robust tail-latency estimate;
the OS cache is not flushed.

This stress workload has a tiny vocabulary and short generated reports with
generated metadata. It is **not** evidence for the real ASRS dataset, actual
catalog, semantic vectors, deployment, network/UI latency, or the full RAM
requirement. No synthetic data enters the deployed application. Re-run with
the production snapshot and actual document catalog after #33/#34 using a
representative, independently checked workload. Do not infer real-corpus
pass/fail from these synthetic numbers.
