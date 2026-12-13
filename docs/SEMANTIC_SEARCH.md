# Semantic vector source and preparation

Related to #9 and #11.

## Selected model

Use the official FastText English `wiki-news-300d-1M.vec` text vectors: one
million 300-dimensional vectors trained on Wikipedia 2017, the UMBC webbase
corpus and statmt.org news data. FastText states that these vectors are
distributed under Creative Commons Attribution-ShareAlike 3.0 (CC BY-SA 3.0).
Cite Mikolov et al., “Advances in Pre-Training Distributed Word
Representations” (LREC 2018).

- Model details and license: https://fasttext.cc/docs/en/english-vectors.html
- Download: https://dl.fbaipublicfiles.com/fasttext/vectors-english/wiki-news-300d-1M.vec.zip
- License: https://creativecommons.org/licenses/by-sa/3.0/
- Paper: https://arxiv.org/abs/1712.09405

Do not commit the downloaded source vectors or filtered model. Keep them under
`data/embeddings/`, excluded by `.gitignore`.

## Build the local subset

Download and extract the published text model, then retain only terms found in
the final lexicon:

```powershell
New-Item -ItemType Directory -Force ..\data\embeddings | Out-Null
curl.exe -L "https://dl.fbaipublicfiles.com/fasttext/vectors-english/wiki-news-300d-1M.vec.zip" -o ..\data\embeddings\wiki-news-300d-1M.vec.zip
Expand-Archive ..\data\embeddings\wiki-news-300d-1M.vec.zip -DestinationPath ..\data\embeddings
python scripts\build_semantic_vectors.py --source ..\data\embeddings\wiki-news-300d-1M.vec --lexicon ..\data\final\indexes\lexicon.json --output ..\data\embeddings\fasttext-aerotrace.npz
```

The builder streams the source, checks its declared count and dimensionality,
caps the filtered vocabulary at 100,000, L2-normalizes retained rows and writes
the local subset atomically. It reports absent terms; it does not invent
fallback vectors. A filtered model is loaded only after format, source,
license, shape, finite-value and normalization checks pass.

NumPy `float32` vectors require at most 120 MB for the matrix at 100,000 terms,
excluding bounded Python index structures.

## Search behavior and readiness

The runtime loads vectors from `AEROTRACE_VECTOR_PATH` or defaults to
`data/embeddings/fasttext-aerotrace.npz`. If vectors are missing or invalid,
exact search remains available and semantic requests return HTTP 503 with
`semantic_not_ready`. `GET /api/stats` reports `semantic_ready`.

For each normalized query concept, semantic mode retains the original term
and adds at most two corpus-vocabulary neighbors with cosine similarity at
least 0.55. Neighbors are ordered by similarity with lexical tie-breaking.
Retrieval uses OR across alternatives for a concept and AND across concepts.
Queries over five normalized terms are rejected to bound posting reads.
Results include `expanded_terms` only for alternatives that matched the
displayed document. Exact retrieval is unchanged.

With a local model, run:

```powershell
python scripts\benchmark_semantic.py --model ..\data\embeddings\fasttext-aerotrace.npz --term engine --term runway --repeats 100
```

The tool measures cold and warm expansion latency and vector-matrix size; it
does not measure end-to-end search/API latency or whole-process peak memory.
Full-corpus quality, latency and RAM remain acceptance measurements, not
results established by these unit tests.
