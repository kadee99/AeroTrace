import json
from pathlib import Path

from app.build_indexes import build_all


def _write_jsonl(path: Path, records: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(record) + "\n" for record in records),
        encoding="utf-8",
    )


def test_saved_indexes_match_independent_synthetic_expectations(tmp_path: Path):
    processed_dir = tmp_path / "processed"
    index_dir = tmp_path / "indexes"
    processed_dir.mkdir()
    documents = {
        "train": [
            {"doc_id": 0, "acn": "SYN-001", "split": "train",
             "tokens": "runway runway taxiway"},
        ],
        "validation": [
            {"doc_id": 1, "acn": "SYN-002", "split": "validation",
             "tokens": "taxiway runway landing"},
        ],
        "test": [
            {"doc_id": 2, "acn": "SYN-003", "split": "test",
             "tokens": "landing runway runway"},
        ],
    }
    for split, records in documents.items():
        _write_jsonl(processed_dir / f"{split}_processed.jsonl", records)

    build_all(processed_dir, index_dir)

    lexicon = json.loads((index_dir / "lexicon.json").read_text(encoding="utf-8"))
    forward = [
        json.loads(line)
        for line in (index_dir / "forward_index.jsonl").read_text(
            encoding="utf-8"
        ).splitlines()
    ]
    inverted = [
        json.loads(line)
        for line in (index_dir / "inverted_index.jsonl").read_text(
            encoding="utf-8"
        ).splitlines()
    ]

    assert lexicon["terms"] == {"runway": 0, "taxiway": 1, "landing": 2}
    assert [
        (record["doc_id"], record["acn"], record["split"], record["length"],
         record["terms"])
        for record in forward
    ] == [
        (0, "SYN-001", "train", 3, {"0": [0, 1], "1": [2]}),
        (1, "SYN-002", "validation", 3, {"0": [1], "1": [0], "2": [2]}),
        (2, "SYN-003", "test", 3, {"0": [1, 2], "2": [0]}),
    ]
    assert inverted == [
        {"term_id": 0,
         "postings": [[0, 2, [0, 1]], [1, 1, [1]], [2, 2, [1, 2]]]},
        {"term_id": 1,
         "postings": [[0, 1, [2]], [1, 1, [0]]]},
        {"term_id": 2,
         "postings": [[1, 1, [2]], [2, 1, [0]]]},
    ]
