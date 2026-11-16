# November 29, 2026 — First DSA Delivery

**Official requirement (project brief, p. 8):** Submit functional code to generate **lexicon, forward index, and inverted index**, **plus sample data with which the teacher can test the code**. Barrels (Dec 6), full UI/semantic search (Dec 16), deployment and viva are separate milestones.

**This division is proposed and open to team discussion.** Nobody should be silently overloaded. Everyone should code, test, commit and understand their component.

## 1. Responsibility map

| Person | Main assigned first-deadline module | Additional milestone duty |
| --- | --- | --- |
| **Muhammad Ali Hassan (541905)** | ASRS train/validation/test ingestion, shared tokenizer, durable lexicon | Re-audit record count (>45,000), document field contract |
| **Umayrah Masood Malik (553742)** | Durable forward index from lexicon + normalized documents | Provide tiny synthetic fixture and read-back tests |
| **Kareem Azzam (534345)** | Durable positional inverted index from forward index | Set contracts, integrate pipeline, reproducible command, cross-review, test and package submission |

**Use full proposal names and personal GitHub accounts.** Ali is the first-milestone coordinator for dataset/lexicon; Kareem coordinates whole-project architecture and final integration.

## 2. Agree minimal contracts by November 18

**Document:** unique string ACN ID, narrative, and metadata including incident date and category. Raw ASRS field names must be mapped in Ali's parser, preserving all three input splits.

**Tokenizer:** one shared Python function. Decide how to lowercase, split punctuation, preserve tokens, and assign **zero-based token positions**. Avoid inconsistent tokenizers across scripts.

**Lexicon** (Ali): `token -> stable integer term_id`, persisted in file, reloadable. No SQL/NoSQL/indexing library.

**Forward index** (Umayrah): `doc_id -> sequence (or grouped list) of (term_id, position)`, persisted. Use stable original ACN IDs. Read-back must match source-derived terms/positions.

**Inverted index** (Kareem): `term_id -> list of (doc_id, frequency, positions)`, persisted and queryable by term ID. Its postings must be derived from the forward index, not directly from raw narratives.

File representations can be JSON/JSONL for readability in the semester project; agree file format and schema once before separate implementation. Ignore raw datasets and generated indexes in Git.

## 3. Date-by-date internal checkpoints

- **Nov 17–18:** Kareem posts agreed schemas / common fixture; all three review.
- **Nov 19–21:** Ali writes parser and tokenizer, validates all 3 input splits and starts lexicon.
- **Nov 20–23:** Umayrah builds forward indexing against shared synthetic fixture first, then Ali's actual lexicon.
- **Nov 22–26:** Kareem builds inverted index against sample forward-index fixtures, then integrates actual artifacts.
- **Nov 26–27:** All three run correctness tests and a real build over all 47,723 audited records. Assert **more than 45,000 unique ACNs survive** preprocessing; log actual count.
- **Nov 28:** Kareem prepares submission instructions, functional build script, synthetic test data and final checks. Others reproduce the commands.
- **Nov 29:** Submit required functional code and sample test data.

Parallel work is intentional: nobody waits for the entire dataset pipeline before writing tests.

## 4. Acceptance checks

- From a clean environment, following README commands builds all three **file-based** indexes.
- Tiny synthetic documents demonstrate word IDs, per-document positions and inverted postings; e.g., if "runway" occurs twice in document A and once in document B, its posting has A frequency 2 and B frequency 1.
- Lexicon IDs are unique; every term ID in the forward and inverted indexes resolves to a lexicon word.
- Every document in the forward index appears under appropriate term IDs in inverted postings, with correct frequencies and positions.
- Reopening generated files reproduces the same index contents.
- The final data audit includes all three splits and confirms >45,000 unique report IDs after preprocessing.
- Include script(s), relevant requirements, README commands, sample synthetic dataset, and a brief explanation of chosen data structures.
- No raw NASA dataset, generated indexes or credentials are committed to GitHub.
- Each contributor opens their own issue-linked PR, includes tests and demonstrates understanding of the code.

## 5. GitHub work items

- Ali: [dataset/validation #2](https://github.com/kadee99/AeroTrace/issues/2), [lexicon #3](https://github.com/kadee99/AeroTrace/issues/3).
- Umayrah: [forward index #15](https://github.com/kadee99/AeroTrace/issues/15).
- Kareem: [contracts/integration #1](https://github.com/kadee99/AeroTrace/issues/1), [inverted index #4](https://github.com/kadee99/AeroTrace/issues/4).

**Branch examples:** `feat/ali/lexicon`, `feat/umayrah/forward-index`, `feat/kareem/inverted-index`.

This first milestone should **not** be delayed by a complete polished UI, semantic search, barrels or cloud deployment.
