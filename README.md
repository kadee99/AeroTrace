# AeroTrace — Aviation Safety Report Search Engine

A CS-250 Data Structures & Algorithms semester project at NUST SEECS. AeroTrace is designed to explore NASA Aviation Safety Reporting System incident narratives through custom, file-based search indexes and a premium aviation-inspired interface.

**Final release (14 December 2026):** Full 47,723-report corpus rebuilt and independently audited; exact and semantic retrieval, ranking, Trie autocomplete, local dynamic ingestion and restart persistence passed full-corpus CI. The cloud deployment is live on Azure Container Apps: [Open AeroTrace](https://aerotrace-live.kindsky-0438bfe4.uaenorth.azurecontainerapps.io/). Search is public; submissions require a private contributor code and use a mounted Azure Files share. The laptop rehearsal is complete (see [measured results](docs/LAPTOP_ACCEPTANCE.md)); live Azure restart persistence remains to be independently verified. See [final technical report](docs/FINAL_REPORT.md) and [local setup](docs/LOCAL_VIVA_RUNBOOK.md).

## Group members and agreed primary ownership

| Name | CMS ID | Primary responsibility |
| --- | --- | --- |
| **Kareem Azzam** | **534345** | Project lead; system decisions, ranking, main UI and UX, integration, performance review |
| **Muhammad Ali Hassan** | **541905** | Dataset validation, lexicon, forward and inverted indexes, autocomplete |
| **Umayrah Masood Malik** | **553742** | Barrels, FastAPI search endpoints, semantic matching, document addition, deployment |

The final milestone responsibilities and deadlines are tracked in [issue #11](https://github.com/kadee99/AeroTrace/issues/11). Each member tests and understands their own implementation.

## Dataset

NASA ASRS collection distributed on [Hugging Face](https://huggingface.co/datasets/elihoole/asrs-aviation-reports) by elihoole. Our pre-processing audit: **47,723 unique report IDs** across train (38,655), validation (4,295), and test (4,773); median **225 words**; no missing narratives or duplicate ACNs. After preprocessing we must still retain **more than 45,000 unique records**, using all three splits, as the TA confirmed. Ranking incorporates incident date and incident category alongside indexed frequency and position signals.

The uploader declares Apache-2.0; attribute NASA ASRS and the uploader and respect any applicable upstream conditions. **Do not publish raw reports in this repository.**

## Local setup

For the complete reproducible build and Windows viva procedure, start with [LOCAL_VIVA_RUNBOOK.md](docs/LOCAL_VIVA_RUNBOOK.md).

Requirements: Python 3.12 and Node 22 recommended (the CI versions), Git.

### Backend (terminal 1)

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

By default report submission and job polling are disabled. For a local-only viva demonstration, set `$env:AEROTRACE_LOCAL_WRITES = "1"` before launching Uvicorn bound to `127.0.0.1`; never enable this on a public host or tunnel. See the release acceptance guide for rebuilding the final data and preparing vectors before startup.

Check http://127.0.0.1:8000/api/health . `status` reports API process health; `index_ready` separately reports whether a real searchable snapshot loaded. Search routes return a controlled not-ready error until their required corpus and readers are installed.

### Frontend (terminal 2)

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 . The frontend sends actual API requests, but displays an unavailable-service message until the required routes are connected. On Windows, if npm's Vite launcher fails in a directory containing an ampersand, run `node node_modules\vite\bin\vite.js` from frontend instead.

### Tests
```powershell
cd backend
python -m pytest -q
```

In a separate terminal from the repository root:

```powershell
cd frontend
npm install
npm run build
npm run test:browser
```

The browser smoke suite requires installed Google Chrome and mocks API responses. `node tests/browser-live.mjs` exercises the actual HTTP backend with a temporary synthetic fixture; stop existing servers on ports 8000 and 4179 before running it. Neither test establishes full-corpus performance. For actual API validation, follow the [release acceptance guide](docs/RELEASE_ACCEPTANCE.md).

## Documentation

- [Final technical report and evidence](docs/FINAL_REPORT.md)
- [Azure deployment and operating notes](docs/AZURE_DEPLOYMENT.md)
- [Local viva runbook](docs/LOCAL_VIVA_RUNBOOK.md)

- [Final release acceptance guide](docs/RELEASE_ACCEPTANCE.md)
- [Full-scale latency and memory evidence protocol](docs/FULL_SCALE_EVIDENCE.md)
- [Live browser autocomplete benchmark](docs/LIVE_AUTOCOMPLETE_TIMING.md)
- [Search engine contract and scaling](docs/SEARCH_ENGINE_CONTRACT.md)
- [Semantic vector source and preparation](docs/SEMANTIC_SEARCH.md)
- [Frontend API handoff](docs/SEARCH_UI_HANDOFF.md)
- [Team collaboration workflow](CONTRIBUTING.md)
- [System architecture and index contracts](docs/ARCHITECTURE.md)
- [Milestone plan](docs/ROADMAP.md)
- [December 6 barrel acceptance and submission guide](docs/DEC06_BARREL_ACCEPTANCE.md)
- [Nov 29 validation and submission checklist](docs/NOV29_SUBMISSION_CHECKLIST.md)
- [Premium visual design direction](docs/DESIGN_DIRECTION.md)
- [Local dataset instructions](data/README.md)

All member work should happen through issue-linked feature branches and reviewed pull requests, not one final bulk upload.
