# AeroTrace Copilot project instructions

AeroTrace is a CS-250 **student DSA implementation**, not a production search service. Optimize for understandable, original student-level algorithms, tests and a convincing viva demonstration.

Members: Kareem Azzam (534345), Muhammad Ali Hassan (541905), Umayrah Masood Malik (553742).

Rules:
- We must implement our own lexicon, forward index, positional inverted index, disk-barrel partitioning, query handling, ranking, Trie autocomplete, and semantic matching.
- All index storage must be file-based; no database / hosted search engine / Elasticsearch / Lucene.
- Dataset: all 3 NASA ASRS splits, 47,723 initial unique IDs, **more than 45,000** after preprocessing.
- Match all query words for multi-word queries; store positions and frequencies; rank using 2+ metadata fields, especially incident date and incident category.
- Semantic search can use pre-trained Word2Vec/GloVe/FastText, but implement similarity/expansion ourselves. No transformers or LLM embeddings.
- Measure queries (<500ms one word, <1.5s five words), autocomplete (<100ms), new-document indexing (<60s) and RAM (≤2GB for our corpus).
- Dynamic additions: ASRS-style JSON, TXT, or manual form. Index updates should not block searches.
- Responsive, accessible premium aviation design; don't claim the visual preview is a working search engine.
- Before writing code, read the assigned issue and docs. Keep changes within scope, create focused tests and explain tradeoffs.
- Every member must review and understand code suggested by AI; never fabricate commits, authorship or benchmark numbers.
- Do not commit raw data, generated indexes, embeddings, or secrets. Do not copy previous student project implementations.
