# AeroTrace — Team Workflow

## Team

- **Kareem Azzam (534345):** Project lead, architecture decisions, ranking, key interface experience, integration, final review.
- **Muhammad Ali Hassan (541905):** Data ingestion, preprocessing, lexicon, forward/inverted indexes, Trie autocomplete.
- **Umayrah Masood Malik (553742):** Disk barrels, API, semantic matching, new-document ingestion, deployment.

Assignments describe intended ownership, not work already completed. Each person must understand and defend their own contributions at the viva.

## Set up GitHub + VS Code + Copilot

1. Accept Kareem's invitation to the private GitHub repository.
2. Install Git, Python 3.11+, Node.js 20+, and Visual Studio Code.
3. Install VS Code extensions **GitHub Copilot** (with Copilot Chat functionality) and **Python**. GitHub Copilot may require activation/eligibility on your account.
4. Sign into **your own GitHub account** in VS Code and authorize Copilot.
5. Press Ctrl+Shift+P → **Git: Clone** → paste https://github.com/kadee99/AeroTrace.git → choose directory → Open folder. You can alternatively run `git clone https://github.com/kadee99/AeroTrace.git`.
6. Set `git config --global user.name "Your Full Name"` and `git config --global user.email "YOUR_VERIFIED_GITHUB_EMAIL"`. Do not use someone else's Git identity.
7. Follow the local setup in README. Opening the repo folder is enough for Copilot to work in the workspace; there is no separate Copilot-to-repository sync step.

## Development flow

1. Choose your own assigned GitHub issue and discuss the expected behavior.
2. `git switch main` and `git pull origin main`.
3. Create a personal branch, for example `feat/muhammad-ali/lexicon`, `feat/umayrah/barrels`, or `feat/kareem/search-experience`.
4. Implement a coherent feature, run tests, manually review any AI-suggested changes, then commit with a specific message.
5. `git push -u origin YOUR_BRANCH`; open a pull request against `main` linked to the issue.
6. Ask another team member for review, address comments, then merge. Avoid direct commits to `main` during feature work.
7. Update tests and docs as the behavior changes.

**Git grading:** Minimum 20 meaningful commits overall, by all three teammates and spread across the project. Quality and genuine contribution matter more than commit quantity. Do not invent authorship or split meaningless commits.

**Coursework constraints:** Custom file-based lexicon, forward/inverted index and barrels; no database for indexing; multiword query requires all terms; semantic logic built by the group with only permitted Word2Vec/GloVe/FastText embeddings; all dataset splits; >45,000 records after preprocessing; metadata in ranking; responsive UI; online demonstration.

**Benchmarks:** Single word <500ms; 5 words <1.5s; suggestions <100ms; RAM ≤2GB under 100k documents; newly added document indexed <60s without blocking search.

**Sensitive data:** Never commit large datasets, generated indexes, API credentials, private keys, or raw reports.
