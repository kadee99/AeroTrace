"""AeroTrace lexicon: every distinct term gets one stable integer ``term_id``.

The lexicon is a hash table (a Python ``dict``) from term -> term_id, plus a list that maps term_id -> term (the list index *is* the term_id), so both directions are O(1).

Build it from the processed files written by ``app.preprocessing``::

    data/processed/{train,validation,test}_processed.jsonl -> data/indexes/lexicon.json

Run from the ``backend/`` folder::

    python -m app.preprocessing     # once, creates data/processed/
    python -m app.lexicon           # builds data/indexes/lexicon.json

Rules that keep ids stable:

* ids are 0, 1, 2, ... assigned in order of first appearance (train, then
  validation, then test; documents in file order, which is the doc_id order
  that app.preprocessing writes), so the same input always gives the same
  lexicon, byte for byte;
* an id never changes once assigned; adding terms to a loaded lexicon only
  appends new ids at the end.

Only the standard library is used. ``data/indexes/`` is git-ignored.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator

from app.preprocessing import DEFAULT_OUT_DIR, REPO_ROOT, SPLITS, iter_jsonl, processed_path

DEFAULT_PROCESSED_DIR = DEFAULT_OUT_DIR
DEFAULT_INDEX_DIR = REPO_ROOT / "data" / "indexes"
LEXICON_FILENAME = "lexicon.json"

FORMAT_NAME = "aerotrace-lexicon"
FORMAT_VERSION = 1

class LexiconError(ValueError):
    """The lexicon file or the data it is built from is invalid."""

class Lexicon:
    """term <-> term_id mapping (0-based, contiguous, never reassigned)."""

    def __init__(self) -> None:
        self._term_to_id: dict[str, int] = {}  # the hash table
        self._id_to_term: list[str] = []  # index == term_id

    # basic container behaviour

    def __len__(self) -> int:
        return len(self._id_to_term)

    def __contains__(self, term: object) -> bool:
        return term in self._term_to_id

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Lexicon):
            return NotImplemented
        return self._id_to_term == other._id_to_term

    def items(self) -> Iterator[tuple[str, int]]:
        """Yield ``(term, term_id)`` in term_id order."""
        for term_id, term in enumerate(self._id_to_term):
            yield term, term_id

    # building and lookup

    def add_term(self, term: str) -> int:
        """Return the id of ``term``, giving it the next free id if it is new."""
        if not isinstance(term, str) or not term:
            raise ValueError(f"a term must be a non-empty string, got {term!r}")
        term_id = self._term_to_id.get(term)
        if term_id is not None:
            return term_id
        term_id = len(self._id_to_term)
        self._term_to_id[term] = term_id
        self._id_to_term.append(term)
        return term_id

    def add_terms(self, terms: Iterable[str]) -> list[int]:
        """``add_term`` for each term; returns their ids in the same order."""
        return [self.add_term(t) for t in terms]

    def get_id(self, term: str) -> int | None:
        """The id of ``term``, or ``None`` if it is not in the lexicon."""
        return self._term_to_id.get(term)

    def get_term(self, term_id: int) -> str:
        """The term for ``term_id``; raises ``KeyError`` if there is none."""
        if not isinstance(term_id, int) or not 0 <= term_id < len(self._id_to_term):
            raise KeyError(term_id)
        return self._id_to_term[term_id]

    # saving and loading

    def save(self, path: Path) -> None:
        """Write the lexicon as JSON (written to a temp file, then renamed)."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "format": FORMAT_NAME,
            "version": FORMAT_VERSION,
            "term_count": len(self),
            "terms": dict(self.items()),  # written in term_id order
        }
        tmp = path.with_name(path.name + ".tmp")
        with tmp.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=1)
            handle.write("\n")
        tmp.replace(path)

    @classmethod
    def load(cls, path: Path) -> "Lexicon":
        """Read a lexicon file and check it is complete and consistent."""
        path = Path(path)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise LexiconError(f"lexicon file not found: {path}") from None
        except json.JSONDecodeError as exc:
            raise LexiconError(f"lexicon file is not valid JSON: {path} ({exc})") from None

        if not isinstance(data, dict) or data.get("format") != FORMAT_NAME:
            raise LexiconError(f"not an AeroTrace lexicon file: {path}")
        if data.get("version") != FORMAT_VERSION:
            raise LexiconError(f"unsupported lexicon version {data.get('version')!r}")
        terms = data.get("terms")
        if not isinstance(terms, dict):
            raise LexiconError("lexicon file has no 'terms' table")
        if data.get("term_count") != len(terms):
            raise LexiconError(
                f"term_count {data.get('term_count')!r} does not match "
                f"the {len(terms)} terms in the file"
            )

        slots: list[str | None] = [None] * len(terms)
        for term, term_id in terms.items():
            if not term:
                raise LexiconError("lexicon file contains an empty term")
            if type(term_id) is not int or not 0 <= term_id < len(terms):
                raise LexiconError(f"bad term_id for {term!r}: {term_id!r}")
            if slots[term_id] is not None:
                raise LexiconError(f"term_id {term_id} is used by more than one term")
            slots[term_id] = term
        # Every id is in range and unique, so ids are exactly 0..N-1.

        lexicon = cls()
        lexicon._id_to_term = slots  # type: ignore[assignment]
        lexicon._term_to_id = {term: i for i, term in enumerate(slots)}
        return lexicon

# Building from the processed files

@dataclass
class BuildStats:
    documents: int = 0
    tokens: int = 0

def build_from_processed(processed_dir: Path) -> tuple[Lexicon, BuildStats]:
    """Read all three processed splits and give every distinct term an id."""
    lexicon = Lexicon()
    stats = BuildStats()
    for split in SPLITS:
        path = processed_path(Path(processed_dir), split)
        if not path.is_file():
            raise LexiconError(
                f"missing processed file: {path}\n"
                "       run `python -m app.preprocessing` first"
            )
        for line_no, record in iter_jsonl(path):
            if record is None:
                raise LexiconError(f"unreadable line {line_no} in {path.name}")
            tokens_value = record.get("tokens")
            if not isinstance(tokens_value, str):
                raise LexiconError(f"invalid 'tokens' field at line {line_no} in {path.name}")
            tokens = tokens_value.split()
            lexicon.add_terms(tokens)
            stats.documents += 1
            stats.tokens += len(tokens)
    return lexicon, stats

def run(
    processed_dir: Path = DEFAULT_PROCESSED_DIR,
    index_dir: Path = DEFAULT_INDEX_DIR,
    quiet: bool = False,
) -> int:
    """Build, save, reload and verify the lexicon. Returns an exit code."""

    def say(message: str = "") -> None:
        if not quiet:
            print(message)

    processed_dir, index_dir = Path(processed_dir), Path(index_dir)
    target = index_dir / LEXICON_FILENAME
    say("AeroTrace lexicon")
    say(f"  processed dir: {processed_dir}")
    say(f"  lexicon file : {target}")
    say()

    try:
        lexicon, stats = build_from_processed(processed_dir)
    except LexiconError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    lexicon.save(target)
    try:
        reloaded = Lexicon.load(target)
    except LexiconError as exc:
        print(f"ERROR: saved lexicon cannot be reloaded: {exc}", file=sys.stderr)
        return 1

    checks = {
        "reload_matches_built_lexicon": reloaded == lexicon,
        "lexicon_not_empty": len(reloaded) > 0,
    }
    say(f"  Documents read    : {stats.documents:,}")
    say(f"  Tokens read       : {stats.tokens:,}")
    say(f"  Distinct terms    : {len(reloaded):,}")
    for name, ok in checks.items():
        say(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    return 0 if all(checks.values()) else 1

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the AeroTrace lexicon.")
    parser.add_argument("--processed-dir", type=Path, default=DEFAULT_PROCESSED_DIR)
    parser.add_argument("--index-dir", type=Path, default=DEFAULT_INDEX_DIR)
    args = parser.parse_args(argv)
    return run(args.processed_dir, args.index_dir)

if __name__ == "__main__":
    sys.exit(main())