# Semantic matching: worked example and complexity

Source: `backend/app/semantic_search.py`; model acquisition is described in `SEMANTIC_SEARCH.md`.

Cosine similarity compares the direction of vectors: cos(a,b) = (a · b) / (||a|| ||b||). The stored rows are L2-normalized, so the implementation can compute the similarities using a matrix-vector dot product.

For a deliberately artificial two-dimensional example, take query vector (1,0), candidate A (0.8,0.6), and candidate B (0,1). Each has length 1. Their cosine similarities with the query are 0.8 and 0, respectively. With the default threshold 0.55, A qualifies and B does not. These numbers are teaching examples, not measured FastText similarities.

`SemanticExpander._neighbors` retains the original term, excludes its own row from candidate selection, orders eligible neighbors by descending similarity and lexical tie-break, and returns at most two alternatives by default. Out-of-vocabulary terms retain only themselves; the stored text-vector subset cannot generate vectors for unknown terms.

With V retained vectors of dimension d, one uncached lookup takes O(Vd) for the matrix-vector product, O(V) to filter, and O(E log E) to sort E eligible neighbors. The float32 matrix occupies approximately 4Vd bytes (not including Python structures). The bounded LRU cache holds up to 4,096 neighbor lookups; repeated lookups can reuse results. Query-time posting reads and result ranking add separate work.

Semantic retrieval unions alternative postings inside each concept and intersects concept groups. For an illustrative query `engine runway`, if the actual model selects `motor` for `engine`, a report containing `motor runway` may qualify in semantic mode but not in exact mode unless it also contains `engine`. Actual neighbors depend on the loaded model and lexicon. The displayed `expanded_terms` identifies alternatives that matched a result.

Limitations: cosine similarity does not prove synonymy, and general English embeddings can produce irrelevant aviation associations. The threshold and candidate cap bound expansion but do not guarantee relevance. Missing vectors are reported as unavailable; exact mode remains separate. The semantic search wrapper limits normalized queries to five terms.
