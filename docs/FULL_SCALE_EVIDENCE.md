# Full-scale performance evidence

Owner: Kareem, milestone #11. These are reproducible measurement instructions,
not recorded benchmark results. No team member needs to implement new code
for these tools. The final corpus, vectors and selected runtime are required
for the actual acceptance run.

## Prepare

Use the audited final corpus and real filtered FastText model. Follow
[RELEASE_ACCEPTANCE.md](RELEASE_ACCEPTANCE.md) to build fresh artifacts and
start the local API. Stop additions until the exact retrieval oracle finishes.
Record the release commit (`git rev-parse HEAD`), CPU, installed RAM, OS,
Python version, dataset/model source and actual index generation. Do not
commit raw reports, generated indexes, vectors or logs containing secrets.

## Exact HTTP correctness and latency

From backend, with the real server running:

```powershell
$sha = git rev-parse HEAD
python scripts/validate_live_search.py --processed-dir ../data/final/processed --passes 20 --commit $sha --output live-exact.json
```

The tool now requires an index-ready response and matching document counts
before and after the workload. It also independently scans indexed tokens,
checks ranked results and pages, and records first, median, nearest-rank p95
and maximum HTTP latency. A count check alone does not prove generation
identity: retain the processed-file hashes and use an immutable snapshot.
Twenty repetitions are still a limited workload; the first request is not
guaranteed to be cold because the OS cache is not flushed.

## Measure server memory during workload

Install the optional benchmark dependency from backend:

```powershell
python -m pip install -r requirements-benchmark.txt
```

Find the listening server PID on Windows (verify this is the root Uvicorn
process; use the single-worker server without reload):

```powershell
$serverPid = (Get-NetTCPConnection -LocalPort 8000 -State Listen).OwningProcess | Select-Object -First 1
$sha = git rev-parse HEAD
python scripts/measure_memory.py --pid $serverPid --seconds 180 --interval 0.1 --workload "Full ASRS exact and semantic search, autocomplete, concurrent local addition" --commit $sha --output server-memory.json
```

Run the read-only exact acceptance first in another terminal, followed by
real semantic queries, autocomplete and local ingestion while sampling is
active. Record what actually ran and the time windows. If the workload takes
longer than the sampling window, repeat with an appropriate duration.
Use a fresh delta directory or rebuild baseline if repeating exact acceptance
after addition. For local additions follow the current release security
instructions; never expose local-only write mode publicly.

The monitor records each observed aggregate RSS sample across the selected
root process and descendants. It fails on lost process access/exit rather than
silently accepting partial data. The conservative threshold is 2,000,000,000
bytes. RSS may double-count shared pages; sampling can miss transient peaks.
This is server-tree evidence, not proof of whole-system RAM. Measure separate
frontend/browser processes too if they are in the course-defined scope, align
samples, and report the combined usage and limitations. Capture startup
separately if required; attaching after startup does not measure startup.

## Evidence table (fill only from actual runs)

| Requirement | Evidence | Result |
| --- | --- | --- |
| Full corpus >45k, median >=100 words, all splits | Independent corpus audit | Not measured here |
| Exact search 1–5 terms | live-exact.json | Not measured here |
| Semantic matching and latency | Actual vector model and related-term results | Not measured here |
| Autocomplete <100 ms keystroke-to-display | Live browser timing | Not measured here |
| Dynamic indexing <60 s, existing searches available | Concurrent actual API/browser test | Not measured here |
| Whole-system RAM <=2 GB | Server-tree samples plus separate app process measurements | Not measured here |
| Deployment | Public HTTPS, persistence, security checks | Not measured here |

Keep the final report explicit about measured versus target values,
configuration, sample size and unverified gates.
