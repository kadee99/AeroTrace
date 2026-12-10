"""Turn a user's search text into index terms.

Pass ``normalize_query`` to the search engine:
    SearchEngine(lexicon, postings, documents, normalize_query=normalize_query)

It uses the same tokenizer as the corpus. A word that can never be in the
index raises ``UnsupportedQueryError`` instead of being silently dropped.
"""
from __future__ import annotations

from app.preprocessing import (
    MAX_TOKEN_LEN,
    NOISE_TOKENS,
    _COMPOUND_SPLIT,
    _TOKEN,
    clean_text,
    tokenize_final,
)

class UnsupportedQueryError(ValueError):
    """The query contains a word that the index cannot represent."""

def normalize_query(query: str) -> list[str]:
    """Return the query's terms in order (repeats kept; empty text gives [])."""
    if not isinstance(query, str):
        raise UnsupportedQueryError("query must be text")
    text = clean_text(query)

    # The index only holds a-z and 0-9, so "café" would turn into "caf".
    if any(ch.isalnum() and not ch.isascii() for ch in text):
        raise UnsupportedQueryError("only English letters and digits can be searched")

    lowered = text.lower().replace("'", "").replace("’", "")
    for match in _TOKEN.findall(lowered):
        for part in _COMPOUND_SPLIT.split(match):
            if part in NOISE_TOKENS:
                raise UnsupportedQueryError(f"'{part}' is a placeholder and is not indexed")
            if len(part) > MAX_TOKEN_LEN:
                raise UnsupportedQueryError(f"words over {MAX_TOKEN_LEN} characters are not indexed")

    return tokenize_final(text)