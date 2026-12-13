"""Local-only synthetic browser fixture. Never deploy this launcher or its data."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import uvicorn
from app import preprocessing
from app.barrels import build_barrels
from app.build_indexes import build_all
from app.lexicon import Lexicon
from app.semantic_search import build_filtered_vectors


def main():
    with tempfile.TemporaryDirectory(prefix="aerotrace-browser-fixture-") as tmp:
        root = Path(tmp)
        raw, processed, indexes = [root / name for name in ("raw", "processed", "indexes")]
        raw.mkdir()
        rows = {
            "train": [("101", "Engine and runway", "A pilot reported engine and runway concerns."),
                      ("102", "Motor issue", "Motor and runway issue after landing.")],
            "validation": [("103", "Engine event", "Engine event in cruise.")],
            "test": [("104", "Runway only", "Runway lights were checked.")],
        }
        rows["train"].extend(
            (str(200 + i), f"Runway training {i}", "Synthetic runway training observation.")
            for i in range(22)
        )
        for split, records in rows.items():
            with (raw / (split + ".jsonl")).open("w", encoding="utf-8") as out:
                for acn, synopsis, narrative in records:
                    out.write(json.dumps({
                        "acn_num_ACN": acn,
                        "Report 1.2_Synopsis": synopsis,
                        "Report 1_Narrative": narrative,
                        "Time_Date": "202401",
                        "Assessments.1_Primary Problem": "Aircraft",
                    }) + "\n")
        if preprocessing.run(raw, processed, min_records=0, quiet=True,
                             normalization="final") != 0:
            raise RuntimeError("fixture preprocessing failed")
        build_all(processed, indexes)
        build_barrels(indexes / "inverted_index.jsonl", indexes / "barrels")
        source, model = root / "fixture.vec", root / "fixture.npz"
        source.write_text("2 300\nengine " + " ".join(["1"] + ["0"] * 299)
                          + "\nmotor " + " ".join(["0.8", "0.6"] + ["0"] * 298) + "\n",
                          encoding="utf-8")
        build_filtered_vectors(source, [term for term, _ in Lexicon.load(indexes / "lexicon.json").items()], model)
        os.environ.update({
            "AEROTRACE_LOCAL_WRITES": "1",
            "AEROTRACE_PROCESSED_DIR": str(processed),
            "AEROTRACE_INDEX_DIR": str(indexes),
            "AEROTRACE_DELTA_DIR": str(root / "delta"),
            "AEROTRACE_VECTOR_PATH": str(model),
        })
        print("SYNTHETIC BROWSER TEST FIXTURE: not ASRS or pretrained vectors", flush=True)
        uvicorn.run("app.main:app", host="127.0.0.1", port=8000, workers=1)


if __name__ == "__main__":
    main()
