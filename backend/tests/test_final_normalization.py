import json
import pytest

from app import build_indexes, preprocessing
from app.lexicon import Lexicon
from app.query_normalizer import UnsupportedQueryError, normalize_query

def test_stopwords_are_kept():
    assert normalize_query("data structures and algorithms") == [
        "data", "structures", "and", "algorithms"]

def test_one_letter_words_case_and_punctuation():
    assert normalize_query("A Runway, I saw!") == ["a", "runway", "i", "saw"]

def test_aviation_compounds():
    assert normalize_query("RNP-Z") == ["rnpz", "rnp", "z"]
    assert normalize_query("CRJ-700") == ["crj700", "crj", "700"]

def test_repeats_unknown_and_empty():
    assert normalize_query("the the qwxyz") == ["the", "the", "qwxyz"]
    assert normalize_query("  ?! ") == []

@pytest.mark.parametrize("query", ["ZZZ runway", "x" * 41, "café", None])
def test_unsupported_queries_are_rejected(query):
    with pytest.raises(UnsupportedQueryError):
        normalize_query(query)

def test_old_m2_tokenizer_is_unchanged():
    assert preprocessing.tokenize("data and a runway") == ["data", "runway"]

def test_full_build_indexes_stopwords(tmp_path):
    raw, processed, indexes = (tmp_path / n for n in ("raw", "processed", "indexes"))
    raw.mkdir()
    for number, split in enumerate(preprocessing.SPLITS, 1):
        record = {"acn_num_ACN": str(number), "Report 1_Narrative": "a bird and a plane",
                  "Report 1.2_Synopsis": "bird", "Time_Date": "202001"}
        (raw / f"{split}.jsonl").write_text(json.dumps(record) + "\n", encoding="utf-8")

    assert preprocessing.run(raw, processed, min_records=2, quiet=True) == 0
    build_indexes.build_all(processed, indexes)

    lexicon = Lexicon.load(indexes / "lexicon.json")
    assert "and" in lexicon and "a" in lexicon
    report = json.loads((processed / "audit_report.json").read_text(encoding="utf-8"))
    assert report["normalization"] == "final"