import json
import pytest

from app.document_store import CATALOG_FILENAME, DocumentStore, DocumentStoreError
from app.preprocessing import SPLITS

def record(doc_id, text="engine failure"):
    return {"doc_id": doc_id, "acn": str(1000 + doc_id), "synopsis": text,
            "narrative_1": "long narrative é " + text, "token_count": 4,
            "metadata": {"date": "202003", "year": 2020, "month": 3,
                         "primary_problem": "Aircraft", "anomalies": ["Smoke"]}}

def write(folder, split, lines):
    (folder / f"{split}_processed.jsonl").write_text(
        "".join(line + "\n" for line in lines), encoding="utf-8")

@pytest.fixture
def dirs(tmp_path):
    processed = tmp_path / "processed"
    processed.mkdir()
    for doc_id, split in enumerate(SPLITS, 1):
        write(processed, split, [json.dumps(record(doc_id), ensure_ascii=False)])
    return processed, tmp_path / "indexes"

def test_metadata_and_full_record_across_splits(dirs):
    store = DocumentStore.open(*dirs)
    assert store.count == 3
    for doc_id in (1, 2, 3):
        assert store.get(doc_id) == record(doc_id)
        meta = store.metadata(doc_id)
        assert meta["acn"] == str(1000 + doc_id)
        assert meta["year"] == 2020 and meta["anomalies"] == ["Smoke"]
        assert "narrative_1" not in meta  # narratives stay on disk

@pytest.mark.parametrize("bad_id", [0, 99, -1, "1", True, None])
def test_unknown_or_invalid_id_returns_none(dirs, bad_id):
    store = DocumentStore.open(*dirs)
    assert store.metadata(bad_id) is None
    assert store.get(bad_id) is None

def test_metadata_is_a_copy(dirs):
    store = DocumentStore.open(*dirs)
    store.metadata(1)["anomalies"].append("changed")
    assert store.metadata(1)["anomalies"] == ["Smoke"]

def test_empty_corpus(tmp_path):
    for split in SPLITS:
        write(tmp_path, split, [])
    assert DocumentStore.open(tmp_path, tmp_path / "idx").count == 0

def test_missing_split_file(dirs):
    (dirs[0] / "test_processed.jsonl").unlink()
    with pytest.raises(DocumentStoreError, match="missing"):
        DocumentStore.open(*dirs)

@pytest.mark.parametrize("line", [
    "not json", "[1]", "{}", '{"doc_id": "5", "token_count": 1}',
    '{"doc_id": 0, "token_count": 1}', '{"doc_id": 5, "token_count": -1}',
    '{"doc_id": 5, "token_count": "4"}', '{"doc_id": 5, "token_count": 2.5}',
])
def test_malformed_record(dirs, line):
    write(dirs[0], "test", [line])
    with pytest.raises(DocumentStoreError):
        DocumentStore.open(*dirs)

def test_duplicate_id(dirs):
    write(dirs[0], "test", [json.dumps(record(1))])
    with pytest.raises(DocumentStoreError, match="duplicate"):
        DocumentStore.open(*dirs)

def test_saved_catalog_reused_then_rebuilt(dirs):
    DocumentStore.open(*dirs)
    catalog = dirs[1] / CATALOG_FILENAME
    first = catalog.stat().st_mtime_ns
    DocumentStore.open(*dirs)
    assert catalog.stat().st_mtime_ns == first
    write(dirs[0], "test", [json.dumps(record(3, "a different longer text"))])
    assert DocumentStore.open(*dirs).get(3)["synopsis"] == "a different longer text"

def test_damaged_catalog_is_rebuilt(dirs):
    DocumentStore.open(*dirs)
    (dirs[1] / CATALOG_FILENAME).write_text("broken", encoding="utf-8")
    assert DocumentStore.open(*dirs).count == 3

def test_file_changed_while_open_is_detected(dirs):
    store = DocumentStore.open(*dirs)
    write(dirs[0], "test", [json.dumps(record(3, "changed text, new size"))])
    with pytest.raises(DocumentStoreError, match="changed"):
        store.get(3)

@pytest.mark.parametrize("column,value", [(0, 0), (5, -1), (5, "4")])
def test_saved_catalog_with_bad_values_is_rebuilt(dirs, column, value):
    DocumentStore.open(*dirs)
    catalog = dirs[1] / CATALOG_FILENAME
    data = json.loads(catalog.read_text(encoding="utf-8"))
    data["documents"][0][column] = value
    catalog.write_text(json.dumps(data), encoding="utf-8")
    assert DocumentStore.open(*dirs).metadata(1)["token_count"] == 4