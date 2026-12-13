# Trie autocomplete (#7)

## Interface
- `Autocomplete.from_lexicon(lexicon, doc_freq)`; `doc_freq` is `BarrelIndex.doc_freq`
- `suggest(prefix, limit=5) -> list[str]`: each item is the whole input with its last word
  completed. A trailing space or punctuation gives `[]`. At most 10.
- `with_updates({word: new_total_doc_freq}) -> Autocomplete`: totals must not decrease.

## Design and complexity
Each node caches its best 10 words, ordered by (-document frequency, word).
- Build: O(V log V + C) for V words with C characters in total.
- Lookup: O(L + k) for a prefix of L letters and k results.
- Update: only nodes on changed words' paths are copied; the old object is unchanged.
- Memory: O(number of nodes), at most 10 cached references per node.

## For the endpoint owner (#8, #34)
Build once at startup, not per request. After new documents are committed, call
`with_updates` and publish the result in the same snapshot as the new lexicon and postings.

    GET /api/suggest?prefix=...&limit=5  ->  {"suggestions": snapshot.autocomplete.suggest(prefix, limit)}

## For the UI owner
Ignore or cancel older responses so they cannot replace newer ones:

    controller?.abort();
    controller = new AbortController();
    fetch(`/api/suggest?prefix=${encodeURIComponent(text)}`, { signal: controller.signal })

Replace the input with the chosen suggestion. The target is under 100 ms from keystroke
to dropdown, including any debounce delay. This must be measured in the browser.

## Measure (backend only)
    python scripts/benchmark_autocomplete.py --index-dir ../data/final/indexes