# First milestone: index-generation quickstart

From `backend/`, use Python 3.10 or later and run:

```sh
python -m pip install -r requirements.txt
python -m pytest -q
python -m app.preprocessing --raw-dir tests/fixtures --out-dir ../data/processed --min-records 1
python -m app.build_indexes
python -m app.index_audit
```

This small synthetic fixture run uses all three splits. It is a development-only check and deliberately does not require 45,000 documents. **The preprocessing command replaces files in the chosen output directory; use a separate scratch directory or clean checkout if you already have full processed data.** For isolated output, pass `--out-dir`, `--processed-dir`, and `--index-dir` consistently to the relevant commands.

For the real ASRS dataset, place all three raw JSONL files in `data/raw/` and run `python -m app.preprocessing`, `python -m app.build_indexes`, then `python -m app.index_audit --full`. The full run must retain more than 45,000 unique reports; do not commit full dataset or generated indexes. Local full-data results were reported in PR #25; the CI suite uses small fixtures rather than the full corpus.

The first deliverable is the functional lexicon, forward index and inverted index generation code plus a representative test sample. Barrels, search/ranking, UI and deployment remain separate later milestones.
