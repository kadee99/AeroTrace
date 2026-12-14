# Laptop acceptance — 14 December 2026

Measured on Windows 11, Python 3.12.10, 15.8 GiB physical RAM, Intel64 Family 6 Model 183, reported base commit `8e1ab39af00ec46360ce514ce05da6c86541d1e2`. Build summary reports a dirty worktree (local generated SVG/dependency changes; exact diff not captured). Evidence supplied by the project lead, retained unmodified in the submission archive. The diagnostic scripts and temporary frontend optimization were local experiments; their results are not attributed to a clean commit. The optimization was reverted before the settled-page test.

| Measurement | Observed |
|---|---|
| Full eight-step rebuild and audit | PASS, 306.5 seconds total step time |
| Corpus | 47,723 unique reports, 64,136 terms, median narrative 225 words; median combined searchable text 283 |
| Exact HTTP, 20 passes per nine query strings | PASS; 136.02 ms maximum single-word; 540.74 ms maximum five-word |
| Extra exact samples in semantic smoke | aircraft 241.93 ms, landing 405.32 ms maximum |
| Real-vector semantic smoke | PASS; aircraft 599.37 ms maximum (above 500 ms if semantic mode is subject to the same bound) |
| HTTP autocomplete (terminal result) | 307 valid, 0 failed/invalid; 0.87 ms median, 1.85 ms maximum |
| Browser autocomplete, settled page | 100 samples, maximum 44.80 ms, five suggestions each; PASS for settled-page protocol |
| Browser autocomplete, cold page | FAIL; up to 510.4 ms, initialization/frame scheduling outliers |
| Server RSS | 410.11 MB peak / 1,077 samples / 120 seconds |
| Isolated backend, frontend, Chrome | 1,216.07 MB peak / 268 samples / 60 seconds; within 2 GB |
| All Chrome processes including unrelated tabs | 4,349.59 MB peak, outside limit; not isolated application measurement |
| Ingestion | manual 0.078 s, TXT 0.109 s, JSON 0.063 s; 32 concurrent successful reads; restart verified |

All slow samples retained. Diagnostic run showed suggestions present in DOM at 31.7 ms, then 349.1 ms to the second animation frame. Reordering the prefixes moved the outlier to the first prefix (31.0 ms DOM, 371.5 ms frame wait). Settled protocol waits for input scroll/focus, document fonts and two animation frames before typing; no query warm-up or altered threshold. This does not establish unconditional cold-start latency. The aborted optimized run with connection refused measured no queries. The measured RSS sum is sampled and can double-count shared pages/miss brief peaks.

The subsequent public deployment uses private-code contributions and Azure Files; live readiness and code mode confirmed separately. Complete ingestion and restart were demonstrated locally and on a test-mounted container; cloud restart persistence is not established by those tests. Public UI polish and authorization changes are separate from the measured laptop revision. No claim of passing strict cold-start timing or semantic worst-case latency.
