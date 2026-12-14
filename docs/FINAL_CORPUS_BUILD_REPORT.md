# Final Corpus Build and Performance Report

**Contributor:** Muhammad Ali Hassan  
**Date:** December 13, 2026

## 1. Environment

- Python: 3.14.5
- Operating System: Windows 11
- CPU: Intel64 Family 6 Model 140 Stepping 1
- Installed RAM: Not recorded in original contributor report

## 2. Dataset Statistics

| Metric | Result |
|---|---:|
| Total documents | 47,723 |
| Unique ACN IDs | 47,723 |
| Median combined searchable-text length | 283 words |
| Unique terms | 64,136 |
| Total tokens | 16,968,683 |
| Inverted-index postings | 7,801,382 |

Both corpus requirements passed:
- More than 45,000 unique ACNs.
- Median combined searchable-text length above 100 words.

## 3. Build Pipeline Results

| Pipeline Step | Execution Time | Status |
|---|---:|---|
| Preprocessing | 31.3 seconds | PASS |
| Lexicon and index generation | 102.5 seconds | PASS |
| Barrel generation | 13.4 seconds | PASS |
| Document catalog | 1.2 seconds | PASS |
| Independent full index audit | 84.8 seconds | PASS |
| Barrel acceptance | 66.4 seconds | PASS |
| Corpus report | 3.2 seconds | PASS |
| Backend autocomplete benchmark | 1.6 seconds | PASS |

**Total execution time: 304.4 seconds (approximately 5 minutes and 4 seconds).**

## 4. Index Audit

The independent full-dataset audit completed successfully.

- Documents checked: 47,723
- Full dataset checked: Yes
- Lexicon terms: 64,136
- Postings: 7,801,382
- Tokens: 16,968,683
- Audit status: PASS

Barrel acceptance also passed:
- Barrels generated: 40
- Reader batches checked: 12,828
- Barrel acceptance status: PASS

Note: Selective I/O performance was not measured in this acceptance run.

## 5. Backend Trie Performance

The autocomplete benchmark used 5,040 lookups across 64,136 terms.

| Metric | Result |
|---|---:|
| Trie build time | 0.27 seconds |
| Median lookup latency | 0.0040 ms |
| p95 lookup latency | 0.0075 ms |
| Memory usage | 48 MB |

These results represent backend Trie lookup performance, not complete HTTP or browser autocomplete latency.

## 6. Evidence Location

Full execution output and pipeline logs:

`data/final/evidence/build_log.txt`

Generated processed documents and indexes:

- `data/final/processed/`
- `data/final/indexes/`

Raw dataset and generated indexes are excluded from this PR.

## 7. Conclusion

The full-corpus preprocessing, index generation, independent index audit, barrel acceptance and backend Trie performance benchmark completed successfully using the real dataset of 47,723 documents.

HTTP and browser autocomplete latency measurements remain part of subsequent integration testing.

**Evidence clarification (14 December):** The original build commit and installed RAM were not recorded. The independent CI full rebuild and acceptance run 49244165605 supersedes this earlier contributor-reported benchmark for release verification. See FINAL_REPORT.md. The listed step durations sum to 304.4 seconds.
