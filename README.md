# AeroTrace — Aviation Safety Report Search Engine

A CS-250 Data Structures & Algorithms semester project at NUST SEECS. AeroTrace will explore NASA Aviation Safety Reporting System incident narratives through custom, file-based search indexes and a premium aviation-inspired interface.

**Current state:** First-milestone preprocessing, lexicon, forward index and inverted index are integrated; independent validation is available. Disk barrel construction and selective reads are implemented on the issue #5 feature branch. Search/ranking, semantic matching, autocomplete, and upload are planned; the frontend remains a visual preview.

## Group members and proposed ownership

| Name | CMS ID | Proposed primary responsibility |
| --- | --- | --- |
| **Kareem Azzam** | **534345** | Project lead; system decisions, ranking, main UI and UX, integration, performance review |
| **Muhammad Ali Hassan** | **541905** | Dataset validation, lexicon, forward and inverted indexes, autocomplete |
| **Umayrah Masood Malik** | **553742** | Barrels, FastAPI search endpoints, semantic matching, document addition, deployment |

**This is a proposed distribution for the team's discussion, not a final assignment.** All three members may suggest changes; we will agree on a fair division before feature development. Everyone will test and understand their own implementation.

## Dataset

NASA ASRS collection distributed on [Hugging Face](https://huggingface.co/datasets/elihoole/asrs-aviation-reports) by elihoole. Our pre-processing audit: **47,723 unique report IDs** across train (38,655), validation (4,295), and test (4,773); median **225 words**; no missing narratives or duplicate ACNs. After preprocessing we must still retain **more than 45,000 unique records**, using all three splits, as the TA confirmed. Ranking will incorporate incident date and incident category.

The uploader declares Apache-2.0; attribute NASA ASRS and the uploader and respect any applicable upstream conditions. **Do not publish raw reports in this repository.**

## Local setup

Requirements: Python 3.11+, Node 20+, Git, VS Code.

### Backend (terminal 1)

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
uvicorn app.main:app --reload
```

Check http://127.0.0.1:8000/api/health . Search is **not yet implemented**.

### Frontend (terminal 2)

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 . The homepage is a non-searching **design preview** until backend integration.

### Tests
```powershell
cd backend
python -m pytest -q
```

## Documentation

- [Team collaboration workflow](CONTRIBUTING.md)
- [System architecture and index contracts](docs/ARCHITECTURE.md)
- [Milestone plan](docs/ROADMAP.md)
- [December 6 barrel acceptance and submission guide](docs/DEC06_BARREL_ACCEPTANCE.md)
- [Nov 29 validation and submission checklist](docs/NOV29_SUBMISSION_CHECKLIST.md)
- [Premium visual design direction](docs/DESIGN_DIRECTION.md)
- [Local dataset instructions](data/README.md)

All member work should happen through issue-linked feature branches and reviewed pull requests, not one final bulk upload.
