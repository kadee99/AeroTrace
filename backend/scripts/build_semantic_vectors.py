"""Filter the published FastText English vectors to the final AeroTrace lexicon."""
from __future__ import annotations

import argparse
from pathlib import Path

from app.lexicon import Lexicon
from app.semantic_search import build_filtered_vectors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="Extracted FastText .vec file")
    parser.add_argument("--lexicon", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    lexicon = Lexicon.load(args.lexicon)
    result = build_filtered_vectors(args.source, (term for term, _ in lexicon.items()), args.output)
    for key, value in result.items():
        print(f"{key}: {value}")
    print(f"filtered vectors: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
