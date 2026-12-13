"""Download the ASRS splits (or check files you already have) and record them.
    python scripts/download_asrs.py --out-dir ../data/raw

Source : https://huggingface.co/datasets/elihoole/asrs-aviation-reports
Version: commit f1e681e92cddae20d01fc498d685f1cf6a052d34
License: apache-2.0 (as stated on the dataset card)
Existing files are never overwritten. Writes source_record.json with SHA-256.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import urllib.request
from pathlib import Path

DATASET = "elihoole/asrs-aviation-reports"
REVISION = "f1e681e92cddae20d01fc498d685f1cf6a052d34"
SPLITS = ("train", "validation", "test")

def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()

def main() -> int:
    parser = argparse.ArgumentParser(description="Download the ASRS dataset.")
    parser.add_argument("--out-dir", type=Path, required=True)
    out_dir = parser.parse_args().out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    record = {"dataset": DATASET, "revision": REVISION, "license": "apache-2.0", "files": {}}
    for split in SPLITS:
        name = f"asrs-aviation-reports-{split}.jsonl"
        target = out_dir / name
        downloaded = not target.is_file()
        if downloaded:
            url = f"https://huggingface.co/datasets/{DATASET}/resolve/{REVISION}/{name}"
            print(f"downloading {name} ...")
            tmp = target.with_name(name + ".part")
            with urllib.request.urlopen(url, timeout=60) as reply, tmp.open("wb") as out:
                shutil.copyfileobj(reply, out)
            os.replace(tmp, target)
        record["files"][name] = {"bytes": target.stat().st_size, "sha256": sha256(target),
                                 "downloaded_by_this_run": downloaded}
        print(f"{name}: {target.stat().st_size:,} bytes")

    (out_dir / "source_record.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())