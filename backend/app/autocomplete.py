"""Prefix Trie autocomplete (#7).
    auto = Autocomplete.from_lexicon(lexicon, barrel_index.doc_freq)
    auto.suggest("engine fai")  -> ["engine failure", "engine failed", ...]

Every Trie node remembers the best 10 words below it, so a lookup only walks the typed letters: O(prefix length + limit), never a scan of the lexicon.
Order: higher document frequency first, then alphabetical.

An Autocomplete object is never changed after it is built. 
``with_updates`` returns a new one, so searches running on the old one are not affected.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Callable, Mapping

from app.preprocessing import MAX_TOKEN_LEN

MAX_SUGGESTIONS = 10   # words cached at each node
MAX_INPUT_LENGTH = 512

_WORD = re.compile(r"[a-z0-9]+")  # what the tokenizer can produce

# The word (or compound such as crj-7) at the very end of the input.
_TAIL = re.compile(r"[a-z0-9]+(?:[-/][a-z0-9]+)*\Z")

class _Node:
    __slots__ = ("children", "top", "freq")

    def __init__(self, children=None, top=None, freq=0):
        self.children: dict[str, _Node] = children if children is not None else {}
        # sorted list of (-doc_freq, word): smallest tuple = best suggestion
        self.top: list[tuple[int, str]] = top if top is not None else []
        self.freq = freq  # doc_freq of the word ending here (0 if none)

    def copy(self) -> "_Node":
        return _Node(dict(self.children), list(self.top), self.freq)

class Autocomplete:
    def __init__(self, root: _Node):
        self._root = root

    @classmethod
    def from_lexicon(cls, lexicon, doc_freq: Callable[[int], int] | None = None) -> "Autocomplete":
        """``lexicon.items()`` gives (word, term_id); ``doc_freq(term_id)`` ranks."""
        entries = sorted(
            (-(doc_freq(term_id) if doc_freq else 0), word)
            for word, term_id in lexicon.items()
            if len(word) <= MAX_TOKEN_LEN
        )
        root = _Node()
        # Best words are inserted first, so "append until full" gives the top 10.
        for entry in entries:
            node = root
            for letter in entry[1]:
                child = node.children.get(letter)
                if child is None:
                    child = node.children[letter] = _Node()
                node = child
                if len(node.top) < MAX_SUGGESTIONS:
                    node.top.append(entry)
            node.freq = -entry[0]
        return cls(root)

    def with_updates(self, doc_freqs: Mapping[str, int]) -> "Autocomplete":
        """New object with added or more frequent words.

        ``doc_freqs`` maps word -> NEW TOTAL document frequency. Totals must not
        go down (documents are only added). Only the nodes on the changed words'
        paths are copied; everything else is shared with the old object.
        """
        for word, total in doc_freqs.items():  # check everything first
            if (not isinstance(word, str) or len(word) > MAX_TOKEN_LEN
                    or not _WORD.fullmatch(word)):
                raise ValueError(f"invalid word: {word!r}")
            if type(total) is not int or total < 0:
                raise ValueError(f"invalid document frequency for {word!r}: {total!r}")
            old = self._frequency(word)
            if total < old:  # e.g. the new-document count was passed, not the total
                raise ValueError(f"total for {word!r} went down: {old} -> {total}")

        root = self._root.copy()
        fresh = {id(root)}  # nodes already copied during this call
        for word, total in doc_freqs.items():
            node = root
            for letter in word:
                child = node.children.get(letter)
                if child is None or id(child) not in fresh:
                    child = child.copy() if child else _Node()
                    node.children[letter] = child
                    fresh.add(id(child))
                node = child
                others = [e for e in node.top if e[1] != word]
                node.top = sorted(others + [(-total, word)])[:MAX_SUGGESTIONS]
            node.freq = total
        return Autocomplete(root)

    def _find(self, prefix: str) -> _Node | None:
        node = self._root
        for letter in prefix:
            node = node.children.get(letter)
            if node is None:
                return None
        return node

    def _frequency(self, word: str) -> int:
        node = self._find(word)
        return node.freq if node else 0

    def _complete(self, prefix: str) -> list[str]:
        node = self._find(prefix)
        return [word for _, word in node.top] if node else []

    def suggest(self, prefix: str, limit: int = 5) -> list[str]:
        """Complete the last word; earlier words are kept in front of it."""
        if (not isinstance(prefix, str) or len(prefix) > MAX_INPUT_LENGTH
                or type(limit) is not int or limit < 1):
            return []
        text = unicodedata.normalize("NFKC", prefix).lower()
        text = text.replace("'", "").replace("’", "")
        text = re.sub(r"\s+", " ", text).lstrip()

        match = _TAIL.search(text)
        if not match:  # empty, or ends with a space or punctuation
            return []
        start = match.start()
        if start and text[start - 1].isalnum():  # e.g. non-English letter glued on
            return []

        tail = match.group()
        words: list[str] = []
        if "-" in tail or "/" in tail:  # try crj-7 as crj7 first
            words = self._complete(re.sub(r"[-/]", "", tail))
        if not words:
            last = re.split(r"[-/]", tail)[-1]
            start = len(text) - len(last)
            words = self._complete(last)

        context = text[:start]
        return [context + word for word in words[:min(limit, MAX_SUGGESTIONS)]]