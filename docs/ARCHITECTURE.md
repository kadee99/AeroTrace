# Architecture and Proposed Interfaces

```text
ASRS train + validation + test (47,723 unique original ACNs)
  └─> parser + audit + tokenizer
        ├─> lexicon [word -> term ID]
        ├─> forward index [document ID -> term IDs + positions]
        └─> inverted index [term ID -> document IDs + frequency + positions]
              └─> disk barrels [term ranges -> selective posting reads]
                        └─> Python query engine + ranking + semantic expansion
                              └─> FastAPI REST API <-> React/TypeScript interface
```

**File-based indexing only.** Keep source data and generated search indexes local, not in Git. Preserve source report ACNs and original narratives for result snippets.

## Proposed contracts (agree as a team before implementation)

- Index entry: `term_id`, `doc_id`, `frequency`, `positions`.
- Document metadata: `doc_id`, `incident_date`, `incident_category`, `aircraft_model`, and optional fields.
- Multiword retrieval: AND intersection, so every normalized query term is present.
- Ranking: term frequency, position plus at least incident date and category. Explain the weights and test their effects.
- On-disk barrels: partition postings and maintain a small term→barrel lookup; load only needed portions for queries.
- Semantic: limited expansion through allowed pretrained word vectors with explicitly coded similarity logic.
- Trie: 3–5 suggestions from lexicon, responding within 100ms.
- Document addition: parse/validate JSON, TXT and manual form, assign non-colliding IDs and update indexes with searches still available.

## Planned routes (only health endpoint exists today)

```text
GET  /api/health
GET  /api/search?q=runway+incursion&page=1
GET  /api/suggest?prefix=run
POST /api/documents
POST /api/documents/upload
GET  /api/stats
```

A response contract and realistic fixture-based examples must be jointly agreed before building the search UI.

## Testing strategy

Unit tests for tokenization, IDs, lexicon, positional postings, AND query, barrel save/load, metadata ranking, semantic expansion, Trie prefixes, and ingestion. Run full-corpus benchmarks locally and log real latencies and memory. Never invent results.
