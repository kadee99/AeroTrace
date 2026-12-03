# December 6 milestone: barrel acceptance and submission

## Status and ownership

The November 29 indexing stack is integrated. This milestone adds disk barrels; query ranking, autocomplete, UI and document addition remain later work. See #5 (Umayrah: builder and reader), #27 (Ali: test/benchmark preparation), and #28 (Kareem: independent verification, integration, submission). Kareem approves teammate PRs before merging. Do not commit raw datasets or generated indexes.

## Barrel implementation

`backend/app/barrels.py` implements the issue #5 interface using only the Python standard library. The default CLI partitions `data/indexes/inverted_index.jsonl` into `data/indexes/barrels/` with a 4 MiB soft target:

```sh
python -m app.barrels
python -m app.barrels --inverted-path PATH --barrel-dir PATH --target-bytes 4194304
```

The version 1 `manifest.json` maps each term ID to a numbered JSONL barrel and its byte offset, record length (including its newline), and document frequency. `BarrelIndex.open()` loads only this manifest; `get()` and `get_many()` seek to requested records, opening each needed barrel at most once per batch. `terms()` and `doc_freq()` use manifest metadata only. Repeated requested IDs are deduplicated, unknown non-negative IDs return empty postings/zero frequency, and invalid IDs or corrupt files raise `BarrelError`.

The builder validates source ordering and posting structure, writes into a temporary staging directory, and publishes only after success. It refuses to overwrite a non-empty destination; rebuild into a new directory. A record exceeding the target is kept intact in a barrel by itself. Empty input produces an empty manifest and no barrel files.

Run the focused implementation tests, independent acceptance test, and independent contract checker from `backend/`:

```sh
python -m pytest -q tests/test_barrels.py tests/test_barrel_acceptance.py
python -m scripts.run_barrel_checks
```

## Independent acceptance gate

The module `app.barrel_acceptance` independently streams the original inverted-index JSONL and checks the saved manifest and barrels, including exact posting equality, term/document IDs, frequencies, positions, byte boundaries, coverage, oversized-term isolation, unsafe filenames and symlinks. With the real reader available, it also checks every five-term batch, duplicates, single and unknown lookups, and document frequencies. Its unit tests use hand-written files and a fake reader, so passing those tests **does not prove** the actual barrel implementation works.

This is an offline exhaustive checker. It deliberately reads all records; it does not establish the reader's selective I/O efficiency. Verify selective reads and RAM/latency separately against #27's harness with actual file-open/read instrumentation and measured benchmark output.

## Reproducible synthetic sample run

From a clean checkout, in `backend/`, with Python 3.11 or newer:

```sh
python -m pip install -r requirements.txt
python -m pytest -q
python -m app.preprocessing --raw-dir tests/fixtures --out-dir ../data/indexes/milestone2-scratch/processed --min-records 1
python -m app.build_indexes --processed-dir ../data/indexes/milestone2-scratch/processed --index-dir ../data/indexes/milestone2-scratch/indexes
python -m app.index_audit --processed-dir ../data/indexes/milestone2-scratch/processed --index-dir ../data/indexes/milestone2-scratch/indexes
python -m app.barrels --inverted-path ../data/indexes/milestone2-scratch/indexes/inverted_index.jsonl --barrel-dir ../data/indexes/milestone2-scratch/barrels --target-bytes 128
python -m app.barrel_acceptance --inverted-path ../data/indexes/milestone2-scratch/indexes/inverted_index.jsonl --barrel-dir ../data/indexes/milestone2-scratch/barrels
```

The tiny 128-byte target forces multiple files on the existing synthetic fixtures; it is not the proposed production default (4 MiB). Use a new scratch destination for subsequent rebuilds. Do not overwrite existing barrel output. If the team changes the CLI contract, update the commands after review. Delete only your own scratch files when finished; do not remove real dataset directories.

### Verified local synthetic run

On Windows with Python 3.14.5, the fixture pipeline completed on December 4, 2026:

- All three splits produced 8 documents, 27 terms, 89 postings, and 95 tokens.
- A 128-byte target produced 16 barrels (1,668 barrel bytes) and a 2,077-byte manifest.
- The independent `storage-and-reader` acceptance check passed; the benchmark's baseline and barrel result digests matched across three fresh processes.
- This is a functional synthetic check only. The benchmark workload is too small to support a performance conclusion, Windows did not report peak RSS, and selective I/O was not measured by the exhaustive acceptance checker.

The full ASRS corpus was not available for this run. Do not present these fixture counts or measurements as full-corpus results.

## Full dataset (local, not committed)

Run the existing preprocessing/indexing pipeline against all three ASRS splits, then the original index audit in `--full` mode. Build barrels with the agreed production target in a fresh local directory. Run the independent barrel acceptance checker against those files, not synthetic substitutes. Record exact input size, number of terms/postings/tokens, barrel count and disk bytes. Run selective-read instrumentation and comparative benchmark with the same workloads, separately measured process memory, first/repeated access and platform/Python version. State any unavailable metrics rather than inventing them.

With the real index available, the benchmark harness compares fresh-process baseline and barrel readers using the same generated workload:

```sh
python -m scripts.benchmark_barrels --inverted-path PATH --barrel-dir NEW_PATH --build --target-bytes 4194304 --runs 3 --passes 5 --output REPORT.json
python -m app.barrel_acceptance --inverted-path PATH --barrel-dir NEW_PATH
```

Use a new barrel directory and report file for each build. The harness reports build time, startup, first/repeated access, process peak RSS and result digests; it does not flush the operating-system file cache. Keep reports and all generated indexes local.

`--storage-only` is available for debugging the disk structure; the normal acceptance command requires the real reader. A pass labelled "storage-only" is not final acceptance.

## Final submission checklist

- [ ] Reviewed and approved implementation and independent validation PRs.
- [ ] Combined backend tests and frontend build pass.
- [ ] Small sample regenerates the original index and all barrel files in a clean directory; actual reader acceptance passes.
- [ ] Exact postings and selective-read behavior verified; corruption/path handling and rebuild safety tested.
- [ ] Full-data measurements recorded with source and limitations.
- [ ] Prepare runnable ZIP with required Python source, raw/processed sample as appropriate, run instructions, verified results and optional proposal-style report. Do not include full corpus or credentials.
- [ ] User submits to LMS before December 6, 11:59 PM Pakistan time.

Only check off results that have actually been verified. Original milestone 1 files and history must remain intact.
