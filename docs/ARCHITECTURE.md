# Integrated architecture — AeroTrace

```text
ASRS train + validation + test
  -> final normalization and corpus audit
  -> processed JSONL + byte-offset document catalog
  -> lexicon + positional forward/inverted indexes
  -> disk barrels and selective posting reader
  -> immutable runtime snapshot
       |-- exact AND retrieval and ranking
       |-- bounded cosine expansion (when vectors are available)
       |-- Trie autocomplete
       |-- document detail by ID
  -> FastAPI REST API <-> React/TypeScript frontend

Local document submissions -> validation -> background indexing
  -> persistent delta generation -> updated runtime snapshot
```

## Implemented contracts

- Lexicon maps normalized terms to stable IDs. Forward index maps document
  IDs to indexed terms and positions. Inverted index maps term IDs to
  ascending document IDs, frequencies and positions.
- Final normalization retains ordinary stopwords and one-letter words;
  initial indexing, queries and local additions use the shared policy.
- The document catalog provides lightweight ranking metadata and lazy
  access to source records. Barrels support selective posting reads.
- Exact search intersects required terms, drives intersection with the
  shortest posting list and binary-searches other sorted lists. Unknown
  required terms return no matches. It does not implement quoted phrase
  matching or arbitrary Boolean expressions.
- Ranking combines length-adjusted frequency (70%), position/proximity
  (15%), category overlap (10%) and date prior (5%). First-occurrence
  proximity is an approximation, not a minimum-window phrase algorithm.
  A bounded top-results heap and document ID tie-break support pagination.
- Semantic mode is separate from exact mode. With the permitted filtered
  FastText model, cosine expansion keeps originals and adds at most two
  alternatives per concept above the configured threshold (default 0.55).
  OR within a concept, AND across concepts; missing vectors return a
  readiness error rather than fabricated semantic results.
- Trie nodes cache ranked completions. Lookup traverses prefix characters
  and returns bounded suggestions; actual UI latency is a separate gate.
- Local ingestion supports JSON, TXT and manual entries and exposes queued
  job state. It is designed to publish consistent updated generations while
  existing queries use their captured snapshot. Full-scale concurrency,
  persistence and performance need acceptance evidence.
- Public runtime denies submissions and job polling by default. Explicit
  loopback-only local opt-in permits the viva demo; it is not public
  authentication. Public deployment needs separate hosting/security review.

## Implemented REST routes

```text
GET  /api/health
GET  /api/search?q=runway+incursion&mode=exact&page=1
GET  /api/suggest?prefix=run
GET  /api/documents/{doc_id}
GET  /api/stats
POST /api/documents
POST /api/documents/upload
GET  /api/jobs/{job_id}
```

## Complexity and evidence

For k sorted posting lists with shortest length s and largest length L,
intersection is bounded by O(s k log L), excluding disk reads/decoding.
A single list is O(s). For M candidates and heap capacity K, ranking heap
maintenance is O(M log K) when K > 1, plus scoring and sorting the retained
heap. For the first 100 ranked rows, a 64-query per-snapshot LRU stores only IDs, scores and the full match count. Cache misses still run the complete intersection and ranking; deeper pages bypass the cache. New ingestion generations create a new engine and cache. Each displayed result is still read from disk. Report first-request and repeated-request latency separately. Trie prefix
lookup is O(P + R) for prefix length P and bounded result count R.

See [search contract](SEARCH_ENGINE_CONTRACT.md), [semantic matching](SEMANTIC_SEARCH.md),
[autocomplete](AUTOCOMPLETE.md) and [release acceptance](RELEASE_ACCEPTANCE.md).
The full-data benchmark protocol and browser timing protocol describe remaining
measurements; synthetic correctness tests are not production latency/RAM proof.
Keep generated data, raw reports and vectors out of Git.
