"""Build lexicon, forward index and inverted index in one command.

    python -m app.build_indexes   # real data, all 3 splits
    python -m app.build_indexes   --processed-dir tests/fixtures/tiny_processed \ --index-dir /tmp/tiny_idx   # small fixture

Expects processed splits to exist already (python -m app.preprocessing).
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from app import forward_index, inverted_index

DEFAULT_DATA = Path(__file__).resolve().parents[2] / "data"


def build_all(processed_dir: Path, index_dir: Path) -> None:
    # The lexicon builder's own CLI is used so this file does not depend on
    # its internal function names.
    subprocess.run(
        [sys.executable, "-m", "app.lexicon",
         "--processed-dir", str(processed_dir), "--index-dir", str(index_dir)],
        check=True)
    forward_index.run(processed_dir, index_dir)
    inverted_index.run(index_dir)

def main() -> None:
    p = argparse.ArgumentParser(description="Build all three indexes.")
    p.add_argument("--processed-dir", type=Path, default=DEFAULT_DATA / "processed")
    p.add_argument("--index-dir", type=Path, default=DEFAULT_DATA / "indexes")
    args = p.parse_args()
    build_all(args.processed_dir, args.index_dir)

if __name__ == "__main__":
    main()