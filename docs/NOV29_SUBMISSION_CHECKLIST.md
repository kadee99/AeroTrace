# AeroTrace — November 29 submission verification

**Requirement:** Submit functional source code that generates the **lexicon**, **forward index**, and **inverted index**, together with **sample data** so the instructor can run and test the implementation.

**Project lead: Kareem Azzam (534345)** — this is an independent validation checklist, not a claim that the index implementations are already complete or merged. Muhammad Ali Hassan owns the indexing code; Umayrah Masood Malik helps with independent test coverage.

## Review and merge sequence

Ali's PRs are *stacked*. Do not merge them independently into `main` while their bases point at each other:

1. [PR #17 — preprocessing](https://github.com/kadee99/AeroTrace/pull/17) targets `main`.
2. [PR #18 — lexicon](https://github.com/kadee99/AeroTrace/pull/18) currently targets `feature/preprocessing`.
3. [PR #20 — forward index](https://github.com/kadee99/AeroTrace/pull/20) currently targets `feature/lexicon`.
4. [PR #21 — inverted index + combined builder](https://github.com/kadee99/AeroTrace/pull/21) currently targets `feature/forward_index.py`.

After review, merge #17, then have Ali retarget/rebase #18 onto the latest `main`, recheck tests, and repeat for #20 and #21. Avoid duplicate file changes and destructive forced pushes. Confirm **actual GitHub permissions and branch protection** before merging.

## Minimum reproducible local test (from repository root)

These commands require all index-related PRs to be integrated **and** the real dataset files to be present *locally* under `data/raw/` (not in Git):

```powershell
cd backend
python -m pip install -r requirements.txt
python -m pytest -q
python -m app.preprocessing
python -m app.build_indexes
python -m app.index_audit --full
```

Expected independent audit: `"status": "PASS"`, reports for train/validation/test, and **more than 45,000 distinct original ACNs** after preprocessing. The original dataset audit identified **47,723** unique reports; record the real postprocessing count instead of inventing a number.

The checker in `backend/app/index_audit.py` independently reads **saved** files rather than calling the builders. It confirms:
- Every processed document has a matching forward record and original ACN.
- Forward term IDs resolve to lexicon words, and their positions match processed tokens.
- Each inverted posting has a valid document ID, word frequency and positions.
- Full-corpus term-level posting fingerprints and counts match processed source tokens.
- Missing, duplicated and malformed records fail the audit; `--full` enforces the >45,000 threshold.

The audit script's tests use **synthetic records only**, so its tests can run on `main` before Ali's work is merged.

## Small sample data for submission

`backend/tests/fixtures/train.jsonl`, `validation.jsonl` and `test.jsonl` are tiny synthetic **raw ASRS-shaped** records prepared in Ali's preprocessing PR. Keep those files in the final repository and provide the commands for processing those fixtures into small index files. For a sample-only run, use command-line options pointing to temporary output directories. Do **not** submit full private raw ASRS data or generated huge index files unless the teacher explicitly requests and redistribution is permitted.

## Final submission gate

- [ ] All 4 PRs individually reviewed, with comments resolved and both CI jobs passing.
- [ ] All 3 required index builders live together on `main` (not only on feature branches).
- [ ] Fresh environment runs tiny sample from preprocessing through inverted index.
- [ ] Real dataset run confirms all 3 splits and **>45,000 unique documents** in the postprocessing audit.
- [ ] Independent checker passes on the actual generated files.
- [ ] Full functional code, sample test data, and clear commands are included in the uploaded submission.
- [ ] Kareem, Muhammad Ali and Umayrah can each explain the implementation and their own contributions.

**Not required in the Nov 29 upload:** finished barrels, premium interface, semantic search, or public deployment. Those are later milestones.
