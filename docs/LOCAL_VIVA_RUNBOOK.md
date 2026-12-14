# AeroTrace — local release and viva runbook

Local execution requires no cloud hosting or paid service. The separate public Azure deployment is documented in AZURE_DEPLOYMENT.md. The browser and API run on
the same computer. Never expose the local write-enabled API to the Internet.

## First setup (Windows PowerShell)

Install Python 3.12, Node.js 22, Git and Google Chrome beforehand. From the
repository root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt -r backend\requirements-benchmark.txt
npm install --prefix frontend --no-audit --no-fund
npm run build --prefix frontend
```

Place the three original ASRS JSONL files in data/raw (see data/README.md).
Download the approved FastText wiki-news-300d-1M.vec.zip source described
in docs/SEMANTIC_SEARCH.md and extract the .vec file into data/embeddings.
No credentials or paid API are needed.

If data/final already contains an audited corpus, verify it instead of
overwriting it. Otherwise build from scratch (repository root):

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) "backend"
Push-Location backend
..\.venv\Scripts\python.exe scripts/run_final_build.py --raw-dir ../data/raw --final-dir ../data/final
..\.venv\Scripts\python.exe scripts/build_semantic_vectors.py --source ../data/embeddings/wiki-news-300d-1M.vec --lexicon ../data/final/indexes/lexicon.json --output ../data/embeddings/fasttext-aerotrace.npz
Pop-Location
```

For an existing corpus use the same run_final_build command with
--verify-only and omit --raw-dir. Do not reuse delta data across different
baseline builds. Build-time RAM is separate from search-runtime RAM.

## Start for the viva

Open two PowerShell terminals at the repository root. Terminal 1:

```powershell
$env:AEROTRACE_LOCAL_WRITES = "1"
$env:OPENBLAS_NUM_THREADS = "1"
$env:OMP_NUM_THREADS = "1"
$env:AEROTRACE_DELTA_DIR = Join-Path (Get-Location) "data/final/viva-delta"
Set-Location backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Terminal 2:

```powershell
npm run preview --prefix frontend -- --host 127.0.0.1 --port 4173 --strictPort
```

Open http://127.0.0.1:4173 in Chrome. In a separate terminal check:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
Invoke-RestMethod http://127.0.0.1:8000/api/stats
```

Require index_ready, semantic_ready and autocomplete_ready. On a new
delta directory the document count should be 47,723. An existing viva
delta can include previously added reports. Do not silently delete it.

## Demonstrate

1. Exact search: runway, engine failure, a runway, and runway and engine failure approach.
2. Semantic mode: engine; show expanded terms when actually returned.
3. Autocomplete: type run, eng or appro; observe the real suggestions.
4. Open a report and paginate the result list.
5. Add a clearly labelled synthetic report manually; search a distinctive new
   term and open the new result. Repeat with TXT and JSON if required.
6. Restart the API using the same baseline and viva-delta path, and search
   the new term again to show persistence.

Do not introduce synthetic demo entries before running baseline benchmarks.
Use a separately named fresh delta directory for acceptance tests. Keep the
real dataset, vectors, generated indexes and test artifacts outside Git.

## Acceptance and offline rehearsal

Before adding reports, use docs/FULL_SCALE_EVIDENCE.md and
docs/LIVE_AUTOCOMPLETE_TIMING.md to collect measured values. The CI
full-release workflow also records real-data acceptance artifacts; these
are machine-specific and do not guarantee performance on your laptop.
Save copies of evidence before GitHub Actions retention expires. Run
the complete offline demo at least once after dependencies/data are installed.

Stop both servers with Ctrl+C. Clear AEROTRACE_LOCAL_WRITES in the backend
terminal. The separate Azure public deployment has private-code contribution access; this loopback-only runbook remains the independent offline viva demonstration.
