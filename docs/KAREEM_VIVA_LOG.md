# Kareem Azzam — AeroTrace Leadership, Contribution & Viva Log

**Student:** Kareem Azzam (CMS 534345)  
**Role:** Project lead / coordination, technical integration, design and eventual ranking/search UI.  
**Last audited:** 23 November 2026.

This is a **living evidence log**, not a claim of completed work that has not been verified. It separates **DONE**, **IN PROGRESS**, and **PLANNED** work. Update with links to merged PRs, tests, actual results, and decisions after every project work session.

**Important academic integrity:** Several setup and validation contributions were prepared *with ChatGPT assistance at Kareem's direction* and submitted through Kareem's GitHub account. The GitHub author name is not proof the code was manually written. Before the viva, Kareem must personally understand, test and be able to explain every line of work attributed to him. No invented contributions or scores.

## DONE — verified in GitHub

| Evidence | What was actually achieved | How Kareem should explain it |
| --- | --- | --- |
| [PR #12](https://github.com/kadee99/AeroTrace/pull/12), merged | Established shared repo scaffold, GitHub contribution workflow, starter FastAPI health endpoint, React design-preview shell, architecture and milestone docs, automated starter checks | Overall system layout, what is just scaffolding versus completed indexing, how branches/CI prevent integration mistakes; setup prepared with assistant support |
| [PR #14](https://github.com/kadee99/AeroTrace/pull/14), merged | Added `.github/CODEOWNERS` naming `@kadee99` as owner for project files | Code ownership vs *actual* protection enforcement, why only reviewed team PRs should be integrated; GitHub ruleset enforcement must still be verified separately |
| [PR #22](https://github.com/kadee99/AeroTrace/pull/22), merged; GitHub Actions passed on its head | Added the independent output auditor `backend/app/index_audit.py`, 10 synthetic tests in `backend/tests/test_index_audit.py`, and `docs/NOV29_SUBMISSION_CHECKLIST.md` | Explain independent validation of lexicon/forward/inverted files from processed token strings, token positions, frequencies, ACN uniqueness, three splits and >45k gate. **No actual full 47,723-record run has yet been independently verified** |

### How the audit works (viva study notes)

1. Load `lexicon.json`, validate unique contiguous term IDs and reverse mapping.
2. Stream the processed train, validation and test JSONL records alongside saved `forward_index.jsonl`. Confirm each document identity, original ACN, split, and token counts. Rebuild expected `term_id -> positions` for each document independently from its tokens.
3. Validate forward index positions against expected source token positions.
4. Read saved `inverted_index.jsonl`, checking term order, document order, positions, frequencies and bounds.
5. Compare a per-term summary of posting counts, token counts and **128-bit BLAKE2b-based fingerprints** (XOR of individual posting fingerprints) between source-derived expectations and inverted output. Using fingerprints saves memory compared with holding all postings, but is **probabilistic**, not a formal collision-free proof.
6. In `--full` mode fail when total unique documents is `<=45,000`; report counts by train/validation/test. All results must be measured, not assumed.

**Viva demonstration:** `cd backend`; `python -m pytest -q`; once Ali's modules are on `main` and local ASRS files are available: `python -m app.preprocessing`, `python -m app.build_indexes`, `python -m app.index_audit --full`.

## IN PROGRESS — November 29 deadline (not yet complete)

- [ ] **PR review / coordination**: inspect Ali's [preprocessing #17](https://github.com/kadee99/AeroTrace/pull/17), [lexicon #18](https://github.com/kadee99/AeroTrace/pull/18), [forward #20](https://github.com/kadee99/AeroTrace/pull/20), [inverted #21](https://github.com/kadee99/AeroTrace/pull/21). All were open as of the latest review. Their branches are stacked, so plan merge/rebase/retarget sequencing before any approvals. Record code review findings and actual approvals.
- [ ] **End-to-end integration / dry run**: all 3 source splits, retained unique ACNs >45,000, correct indexed documents/postings, tests, full dataset independent audit. Attach **real** output and date.
- [ ] **Submission prep**: provide full functional generator source, small representative test data, minimal setup commands, and reproducible verification; confirm submitted before November 29.
- [ ] **Safety settings**: confirm whether GitHub ruleset targeting `main` is truly enforced for this private repository (not merely configured as Active). `CODEOWNERS` alone does not restrict merges.
- [ ] **Viva readiness**: read and run the audit code yourself, then explain its data structures, checks, limits and failure modes without relying on an assistant.

**Ali's index code is not Kareem's independent code contribution.** Review/coordination is separate from original implementation; record assistance or fixes honestly if roles change.

## PLANNED — later project milestones

- [ ] [Issue #6](https://github.com/kadee99/AeroTrace/issues/6): single-word and multiword AND retrieval and frequency/position + at least two metadata field ranking.
- [ ] [Issue #10](https://github.com/kadee99/AeroTrace/issues/10): implement and integrate premium responsive search UI/results experience, not just the current visual preview.
- [ ] Coordinate integration/QA after [Dec 6 barrel milestone](https://github.com/kadee99/AeroTrace/issues/5), monitor performance and prepare final submission **Dec 16**, group viva **Dec 18**.
- [ ] Resolve stop-word policy with team: default preprocessing removes common words such as `and`; ensure query and document normalization and multi-word search meet the course requirement before final submission.

## Decision and evidence log

| Date | Decision / status | Evidence or next action |
| --- | --- | --- |
| Nov 2026 | Selected NASA ASRS reports; original audit reported 47,723 unique ACNs, 225-word median; TA approved subject to >45,000 after preprocessing | Confirm **actual processed count** using Ali's builder and independent audit |
| Nov 2026 | Kareem created/managed personal private repository and coordinated team responsibilities over WhatsApp | Team agreement: Ali leads Nov 29 indexing, Umayrah tests/helps and prepares barrels, Kareem reviews/integrates |
| Nov 23 | Independent audit PR #22 merged and its CI succeeded | Review code and practice explaining it |
| Nov 23 | PR #17 checked again: GitHub currently reports it **mergeable**; earlier nonmergeable status was transient | Do not ask Ali to fix a non-existent merge conflict. Ask for full integrated actual-data run/proof and any resulting fixes |
| TBD | Reviews, merge order, full-corpus results, submission and viva practice | Add dated evidence; do not check off prematurely |

**How to keep current:** After each work session, append verifiable actions (issue/PR URL, exact commit, test outputs) and update checkboxes; future assistant conversations can reopen this file in GitHub. This document does not monitor GitHub or update itself in the background.
