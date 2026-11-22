"""Tests for app/preprocessing.py using tiny synthetic fixtures.

Run from the backend/ folder:  python -m pytest
"""

import json
import shutil
from pathlib import Path

from app import preprocessing as pp

FIXTURES = Path(__file__).parent / "fixtures"  # train/validation/test .jsonl (8 records)

def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

def run_fixtures(tmp_path: Path, **kwargs) -> tuple[int, Path]:
    out_dir = tmp_path / "processed"
    code = pp.run(FIXTURES, out_dir, quiet=True, **kwargs)
    return code, out_dir

# text helpers

def test_clean_text_collapses_whitespace_and_control_chars():
    assert pp.clean_text("  a\r\n\r\n b\u00a0c\td\x00e ") == "a b c d e"
    assert pp.clean_text(None) == ""

def test_tokenize_lowercases_splits_and_drops_stopwords():
    assert pp.tokenize("The CRJ-700 landed on Runway 27L.") == [
        "crj700", "crj", "700", "landed", "runway", "27l",
    ]

def test_aviation_terms_keep_joined_form_and_parts():
    toks = pp.tokenize("RNP-Z approach FL350 LNAV/VNAV runway 27L CRJ-700 B737-700")
    assert {"rnpz", "rnp"} <= set(toks)  # the Z suffix is no longer lost
    assert "fl350" in toks
    assert {"lnav", "vnav"} <= set(toks)
    assert "27l" in toks
    assert {"crj700", "crj", "700"} <= set(toks)
    assert {"b737700", "b737"} <= set(toks)

def test_plain_compounds_and_number_ranges_do_not_get_joined_terms():
    toks = pp.tokenize("well-known 10-15 minutes")
    assert "wellknown" not in toks and "1015" not in toks
    assert {"well", "known", "10", "15"} <= set(toks)

def test_tokenize_drops_zzz_placeholder_and_apostrophes():
    assert pp.tokenize("ZZZ tower didn't reply") == ["tower", "didnt", "reply"]

# metadata extraction

def test_metadata_extraction():
    raw = read_jsonl(FIXTURES / "train.jsonl")[1]
    meta = pp.extract_metadata(raw)
    assert meta["date"] == "201808"
    assert (meta["year"], meta["month"]) == (2018, 8)
    assert meta["anomalies"] == ["Deviation - Altitude", "Deviation - Procedural"]
    assert meta["related_acns"] == ["1000003"]  # "1000003.0" normalised, own ACN excluded

def test_aircraft_1_and_2_are_both_extracted():
    raw = read_jsonl(FIXTURES / "train.jsonl")[1]
    aircraft = pp.extract_metadata(raw)["aircraft"]
    assert [a["index"] for a in aircraft] == [1, 2]
    assert aircraft[0]["make_model"] == ["B737-700"]
    assert aircraft[0]["flight_phase"] == "Initial Approach"
    assert aircraft[1]["make_model"] == ["Commercial Fixed Wing"]
    assert aircraft[1]["flight_phase"] == "Cruise"

def test_person_1_and_2_are_both_extracted():
    raw = read_jsonl(FIXTURES / "train.jsonl")[1]
    people = pp.extract_metadata(raw)["people"]
    assert [p["index"] for p in people] == [1, 2]
    assert people[0]["function"] == ["First Officer", "Pilot Flying"]
    assert people[1]["function"] == ["Captain", "Pilot Monitoring"]
    assert people[1]["human_factors"] == ["Communication Breakdown", "Situational Awareness"]

def test_single_aircraft_record_has_no_empty_second_block():
    raw = read_jsonl(FIXTURES / "train.jsonl")[0]
    meta = pp.extract_metadata(raw)
    assert [a["index"] for a in meta["aircraft"]] == [1]
    assert [p["index"] for p in meta["people"]] == [1]

def test_valid_dates():
    assert pp.parse_date("201808") == (2018, 8, None)
    assert pp.parse_date("201201") == (2012, 1, None)
    assert pp.parse_date("202212") == (2022, 12, None)

def test_invalid_months_and_formats_are_rejected():
    assert pp.parse_date("201913") == (None, None, "invalid_date")  # month 13
    assert pp.parse_date("201900") == (None, None, "invalid_date")  # month 0
    assert pp.parse_date("1999") == (None, None, "invalid_date")  # not six digits
    assert pp.parse_date("abcdef") == (None, None, "invalid_date")
    assert pp.parse_date("150001") == (None, None, "invalid_date")  # implausible year
    assert pp.parse_date("") == (None, None, "missing_date")

def test_invalid_date_is_flagged_but_record_kept():
    doc = pp.process_record({"acn_num_ACN": "9", "Time_Date": "201913",
                             "Report 1_Narrative": "text"}, "train", 1)
    assert "invalid_date" in doc["issues"]
    assert doc["metadata"]["month"] is None and doc["acn"] == "9"

def test_metadata_handles_missing_date_and_empty_lists():
    raw = read_jsonl(FIXTURES / "validation.jsonl")[1]
    meta = pp.extract_metadata(raw)
    assert meta["year"] is None and meta["month"] is None
    assert meta["anomalies"] == []

# single record 

def test_process_record_keeps_original_acn_and_separate_text_fields():
    raw = read_jsonl(FIXTURES / "train.jsonl")[1]
    doc = pp.process_record(raw, "train", 7)
    assert doc["acn"] == "1000002" and doc["doc_id"] == 7 and doc["split"] == "train"
    assert "Second reporter" in doc["narrative_2"]
    assert "Second reporter" not in doc["narrative_1"]
    assert doc["token_count"] == len(doc["tokens"].split())
    assert doc["issues"] == []

def test_synopsis_is_searchable_and_kept_separately():
    raw = read_jsonl(FIXTURES / "train.jsonl")[0]
    doc = pp.process_record(raw, "train", 1)
    assert doc["synopsis"].startswith("B737 crew reported")
    assert "deviation" in doc["tokens"].split()  # word that appears only in the synopsis
    assert "deviation" not in doc["narrative_1"].lower()

def test_callback_is_searchable_and_kept_separately():
    raw = read_jsonl(FIXTURES / "train.jsonl")[1]
    doc = pp.process_record(raw, "train", 1)
    assert "inadvertent" in doc["callback_1"]
    assert "inadvertent" not in doc["narrative_1"]
    assert "inadvertent" in doc["tokens"].split()
    assert doc["callback_2"] == ""

def test_callback_only_report_is_still_searchable():
    raw = {"acn_num_ACN": "42", "Time_Date": "201801",
           "Report 1.1_Callback": "Reporter confirmed the shutoff trigger was bumped."}
    doc = pp.process_record(raw, "train", 1)
    assert "shutoff" in doc["tokens"].split()
    assert "no_tokens" not in doc["issues"]
    assert {"missing_narrative", "missing_synopsis"} <= set(doc["issues"])

def test_empty_second_narrative_does_not_crash():
    raw = read_jsonl(FIXTURES / "train.jsonl")[0]
    doc = pp.process_record(raw, "train", 1)
    assert doc["narrative_2"] == "" and doc["callback_2"] == ""
    assert doc["issues"] == []

def test_all_empty_text_is_kept_and_reports_no_tokens():
    doc = pp.process_record({"acn_num_ACN": "7", "Time_Date": "201801"}, "test", 3)
    assert doc["acn"] == "7" and doc["doc_id"] == 3
    assert doc["tokens"] == "" and doc["token_count"] == 0
    assert "no_tokens" in doc["issues"]

def test_record_with_empty_narrative_is_kept_and_flagged():
    raw = read_jsonl(FIXTURES / "train.jsonl")[3]
    doc = pp.process_record(raw, "train", 1)
    assert doc["acn"] == "1000004"
    assert "missing_narrative" in doc["issues"]
    assert doc["token_count"] > 0  # the synopsis still makes it searchable

def _append_lines(path: Path, *lines: str) -> None:
    """Append lines to a file, even if it does not end with a newline."""
    text = path.read_text(encoding="utf-8")
    if text and not text.endswith("\n"):
        text += "\n"
    path.write_text(text + "".join(line + "\n" for line in lines), encoding="utf-8")

def _append_to_test_split(raw_dir: Path, *records: dict) -> None:
    _append_lines(raw_dir / "test.jsonl", *(json.dumps(rec) for rec in records))

def _fixture_copy(tmp_path: Path) -> Path:
    raw_dir = tmp_path / "raw"
    shutil.copytree(FIXTURES, raw_dir)
    return raw_dir

# ---- full pipeline 

def test_pipeline_writes_the_three_processed_files(tmp_path):
    code, out_dir = run_fixtures(tmp_path, min_records=1)
    assert code == 0
    for split in pp.SPLITS:
        assert (out_dir / f"{split}_processed.jsonl").is_file()
    assert (out_dir / "audit_report.json").is_file()

def test_pipeline_preserves_every_record_and_acn(tmp_path):
    _code, out_dir = run_fixtures(tmp_path, min_records=1)
    for split in pp.SPLITS:
        raw_acns = [r["acn_num_ACN"] for r in read_jsonl(FIXTURES / f"{split}.jsonl")]
        out_acns = [d["acn"] for d in read_jsonl(out_dir / f"{split}_processed.jsonl")]
        assert out_acns == raw_acns

def test_audit_report_counts(tmp_path):
    _code, out_dir = run_fixtures(tmp_path, min_records=1)
    report = json.loads((out_dir / "audit_report.json").read_text())
    audit = report["processed"]
    assert audit["total_records"] == 8
    assert audit["valid_unique_acns"] == 8
    assert (audit["missing_acns"], audit["non_numeric_acns"], audit["duplicate_acns"]) == (0, 0, 0)
    assert audit["passed"] is True
    assert report["data_issues"] == {"missing_date": 1, "missing_narrative": 1}

def test_default_threshold_fails_on_tiny_fixtures(tmp_path):
    code, _out_dir = run_fixtures(tmp_path)  # needs > 45,000 records
    assert code == 1

def test_doc_ids_are_contiguous_across_splits(tmp_path):
    _code, out_dir = run_fixtures(tmp_path, min_records=1)
    ids = []
    for split in pp.SPLITS:
        ids += [d["doc_id"] for d in read_jsonl(out_dir / f"{split}_processed.jsonl")]
    assert ids == list(range(1, 9))

def test_output_is_reproducible(tmp_path):
    _c1, out1 = run_fixtures(tmp_path / "a", min_records=1)
    _c2, out2 = run_fixtures(tmp_path / "b", min_records=1)
    for name in [f"{s}_processed.jsonl" for s in pp.SPLITS] + ["audit_report.json"]:
        assert (out1 / name).read_bytes() == (out2 / name).read_bytes()

def test_hugging_face_file_names_are_accepted(tmp_path):
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    for split in pp.SPLITS:
        shutil.copy(FIXTURES / f"{split}.jsonl", raw_dir / f"asrs-aviation-reports-{split}.jsonl")
    assert pp.run(raw_dir, tmp_path / "out", min_records=1, quiet=True) == 0

def test_malformed_line_is_reported_not_crashing(tmp_path):
    raw_dir = tmp_path / "raw"
    shutil.copytree(FIXTURES, raw_dir)
    _append_lines(raw_dir / "test.jsonl", "{this is not json")
    code = pp.run(raw_dir, tmp_path / "out", min_records=1, quiet=True)
    assert code == 1  # surfaced, but the valid records were still processed
    report = json.loads((tmp_path / "out" / "audit_report.json").read_text())
    assert report["raw"]["test"]["malformed_lines"] == 1
    assert report["raw"]["test"]["valid_records"] == 2

def test_missing_raw_file_returns_error_code(tmp_path):
    assert pp.run(tmp_path / "nothing_here", tmp_path / "out", quiet=True) == 2

# ACN auditing

def test_missing_acn_is_kept_and_reported_not_counted_as_valid(tmp_path):
    raw_dir = _fixture_copy(tmp_path)
    _append_to_test_split(raw_dir, {"acn_num_ACN": "", "Time_Date": "201801",
                                    "Report 1_Narrative": "No id here."})
    out_dir = tmp_path / "out"
    assert pp.run(raw_dir, out_dir, min_records=1, quiet=True) == 0
    audit = json.loads((out_dir / "audit_report.json").read_text())["processed"]
    assert audit["total_records"] == 9  # nothing silently deleted
    assert audit["missing_acns"] == 1
    assert audit["valid_unique_acns"] == 8  # the empty ID is not a valid unique ACN
    kept = read_jsonl(out_dir / "test_processed.jsonl")[-1]
    assert kept["acn"] == "" and "missing_acn" in kept["issues"]

def test_non_numeric_acn_is_reported(tmp_path):
    raw_dir = _fixture_copy(tmp_path)
    _append_to_test_split(raw_dir, {"acn_num_ACN": "ABC-1", "Time_Date": "201801"})
    out_dir = tmp_path / "out"
    pp.run(raw_dir, out_dir, min_records=1, quiet=True)
    audit = json.loads((out_dir / "audit_report.json").read_text())["processed"]
    assert audit["non_numeric_acns"] == 1 and audit["valid_unique_acns"] == 8

def test_duplicate_acn_is_detected_and_both_records_kept(tmp_path):
    raw_dir = _fixture_copy(tmp_path)
    _append_to_test_split(raw_dir, {"acn_num_ACN": "1000001", "Time_Date": "201801"})
    out_dir = tmp_path / "out"
    code = pp.run(raw_dir, out_dir, min_records=1, quiet=True)
    audit = json.loads((out_dir / "audit_report.json").read_text())["processed"]
    assert code == 1
    assert audit["duplicate_acns"] == 1 and audit["duplicate_acn_examples"] == ["1000001"]
    assert audit["checks"]["no_duplicate_acns"] is False
    assert audit["total_records"] == 9 and audit["valid_unique_acns"] == 8