# Runtime and deployment configuration

Source: `backend/app/runtime.py`, `backend/app/main.py`, and `RELEASE_ACCEPTANCE.md`.
Paths below are relative to the repository root when using the built-in defaults.

| Environment variable | Default | Purpose |
|---|---|---|
| `AEROTRACE_PROCESSED_DIR` | `data/final/processed` | Final normalized processed corpus and audit report |
| `AEROTRACE_INDEX_DIR` | `data/final/indexes` | Matching lexicon, barrels and catalog |
| `AEROTRACE_VECTOR_PATH` | `data/embeddings/fasttext-aerotrace.npz` | Filtered permitted FastText model |
| `AEROTRACE_DELTA_DIR` | `delta` inside the selected index directory | Persistent added-document generations |
| `AEROTRACE_LOCAL_WRITES` | Disabled unless exactly `1` | Explicit local-only submission and job-status access |

Use matching processed and index directories from one audited generation. For a rebuilt baseline, select a fresh delta directory. The API startup checks the final-normalization audit and catalog count. Missing or invalid vectors leave semantic mode unavailable; verify `/api/health` and `/api/stats` separately.

## Local demonstration (PowerShell, from backend)

```powershell
$env:AEROTRACE_LOCAL_WRITES = "1"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Stop the local server before clearing the flag:

```powershell
Remove-Item Env:AEROTRACE_LOCAL_WRITES -ErrorAction SilentlyContinue
```

The local flag is not internet-facing authorization; never enable it on a public server or expose that local demo via a tunnel. Use one server worker for the current in-process writer and runtime snapshot. Do not run multiple independent writers against the same delta directory.

For public hosting, retain read-only mode, serve over HTTPS, use same-origin frontend/API routing or an approved narrow CORS configuration, and provide persistent storage for the data. Add host-level abuse controls and verify actual configuration and headers. If public uploads are required, implement and review real write authorization first. Do not commit credentials, raw corpus, generated indexes or vector files.

This reference describes runtime configuration, not a claim that a public deployment has already passed acceptance.
