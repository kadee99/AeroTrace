# Final corpus, normalization and document catalog (#33)

## Source
- https://huggingface.co/datasets/elihoole/asrs-aviation-reports
- Get or verify: `python scripts/download_asrs.py --out-dir ../data/raw`

## Normalization "final"
- NFKC, lower case, apostrophes removed; words are a-z and 0-9.
- Stop-words and one-letter words are kept.
- Compounds keep their parts; aviation designators also keep a joined form.
- Excluded: the `zzz` placeholder and tokens over 40 characters. A query containing
  them, or non-English letters, raises `UnsupportedQueryError` (a `ValueError`).
- Known limits: a query `CRJ-700` needs `crj700`, `crj` and `700`, so it does not match
  a report that only wrote `CRJ700`. Accented words in reports are not searchable as written.
- Milestone 1-2 tokens: `python -m app.preprocessing --normalization m2`

## Interfaces
- `app.query_normalizer.normalize_query(query) -> list[str]`
- `app.preprocessing.tokenize_final(text) -> list[str]` (use for newly added documents)
- `DocumentStore.open(processed_dir, index_dir)`, `.count`, `.metadata(doc_id)`, `.get(doc_id)`
- `metadata` keys: doc_id, acn, token_count, date (YYYYMM or None), year, month,
  primary_problem, anomalies, title
- The store covers the baseline corpus only. Added documents belong to the delta overlay (#34).

## Costs
Catalog build reads every record once: O(total bytes). `metadata` is O(1) in memory.
`get` is O(1) lookup plus one seek and one record read.

## Build (from backend/)
    python -m app.preprocessing --out-dir ../data/final/processed
    python -m app.build_indexes --processed-dir ../data/final/processed --index-dir ../data/final/indexes
    python -m app.barrels --inverted-path ../data/final/indexes/inverted_index.jsonl --barrel-dir ../data/final/indexes/barrels
    python -m app.document_store --processed-dir ../data/final/processed --index-dir ../data/final/indexes
    python scripts/corpus_report.py --processed-dir ../data/final/processed --index-dir ../data/final/indexes
