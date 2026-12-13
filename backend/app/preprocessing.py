"""AeroTrace preprocessing: raw ASRS JSONL splits -> processed JSONL files.

Reads the three raw splits from ``data/raw/`` and writes one processed file per
split to ``data/processed/``::

    data/raw/train.jsonl       ->  data/processed/train_processed.jsonl
    data/raw/validation.jsonl  ->  data/processed/validation_processed.jsonl
    data/raw/test.jsonl        ->  data/processed/test_processed.jsonl

The raw files may also use the Hugging Face names, e.g. asrs-aviation-reports-train.jsonl``.

Each output line is one document, ready for the lexicon / forward index / inverted index builders. Everything is plain files; no database is involved.

Run from the ``backend/`` folder::
    python -m app.preprocessing
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

# Paths and constants
SPLITS = ("train", "validation", "test")

# backend/app/preprocessing.py -> parents[0]=app, [1]=backend, [2]=repo root
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RAW_DIR = REPO_ROOT / "data" / "raw"
DEFAULT_OUT_DIR = REPO_ROOT / "data" / "processed"

# Acceptance threshold from the task: keep more than 45,000 unique records.
MIN_UNIQUE_RECORDS = 45_000

# Raw column names (the ASRS export has ~120 columns; we use only these).
ACN_FIELD = "acn_num_ACN"
ACCESSION_FIELDS = (
    "Person 1.10_ASRS Report Number.Accession Number",
    "Person 2.10_ASRS Report Number.Accession Number",
)

# output key -> raw column. Every one of these is kept separately in the
# processed document AND included (in this order) in the searchable text.
TEXT_FIELDS = {
    "synopsis": "Report 1.2_Synopsis",
    "narrative_1": "Report 1_Narrative",
    "callback_1": "Report 1.1_Callback",
    "narrative_2": "Report 2_Narrative",
    "callback_2": "Report 2.1_Callback",
}

# Dates must look like YYYYMM with a plausible year (ASRS began in 1976).
MIN_YEAR = 1976
MAX_YEAR = 2100

# Report-level metadata (single value) -> raw column.
METADATA_SCALARS = {
    "date": "Time_Date",  # YYYYMM
    "time_of_day": "Time.1_Local Time Of Day",
    "locale": "Place_Locale Reference",
    "state": "Place.1_State Reference",
    "flight_conditions": "Environment_Flight Conditions",
    "light": "Environment.3_Light",
    "primary_problem": "Assessments.1_Primary Problem",
}

# Report-level metadata. ASRS separates multiple values with ";".
METADATA_LISTS = {
    "anomalies": "Events_Anomaly",
    "contributing_factors": "Assessments_Contributing Factors / Situations",
    "weather_elements": "Environment.1_Weather Elements / Visibility",
    "detector": "Events.3_Detector",
    "result": "Events.5_Result",
    "component": "Component_Aircraft Component",
}

# Aircraft 1 and Aircraft 2 share one column layout:
# "Aircraft {n}" + suffix  ->  (output key, is_multi_valued)
AIRCRAFT_FIELDS = {
    "_ATC / Advisory": ("atc_advisory", False),
    ".1_Aircraft Operator": ("operator", False),
    ".2_Make Model Name": ("make_model", True),
    ".3_Aircraft Zone": ("zone", False),
    ".4_Crew Size": ("crew_size", False),
    ".5_Operating Under FAR Part": ("far_part", False),
    ".6_Flight Plan": ("flight_plan", False),
    ".7_Mission": ("mission", False),
    ".8_Nav In Use": ("nav_in_use", True),
    ".9_Flight Phase": ("flight_phase", False),
    ".10_Route In Use": ("route_in_use", True),
    ".11_Airspace": ("airspace", False),
    ".12_Maintenance Status.Maintenance Deferred": ("maintenance_deferred", False),
    ".13_Maintenance Status.Records Complete": ("maintenance_records_complete", False),
    ".14_Maintenance Status.Released For Service": ("released_for_service", False),
    ".15_Maintenance Status.Required / Correct Doc On Board": ("doc_on_board", False),
    ".16_Maintenance Status.Maintenance Type": ("maintenance_type", False),
    ".17_Maintenance Status.Maintenance Items Involved": ("maintenance_items", True),
    ".18_Cabin Lighting": ("cabin_lighting", False),
    ".19_Number Of Seats.Number": ("seats", False),
    ".20_Passengers On Board.Number": ("passengers_on_board", False),
    ".21_Crew Size Flight Attendant.Number Of Crew": ("flight_attendants", False),
    ".22_Airspace Authorization Provider (UAS)": ("uas_airspace_provider", False),
    ".23_Operating Under Waivers / Exemptions / Authorizations (UAS)": (
        "uas_operating_under_waiver",
        False,
    ),
    ".24_Waivers / Exemptions / Authorizations (UAS)": ("uas_waivers", True),
    ".25_Airworthiness Certification (UAS)": ("uas_airworthiness", False),
    ".26_Weight Category (UAS)": ("uas_weight_category", False),
    ".27_Configuration (UAS)": ("uas_configuration", False),
    ".28_Flight Operated As (UAS)": ("uas_operated_as", False),
    ".29_Flight Operated with Visual Observer (UAS)": ("uas_visual_observer", False),
    ".30_Control Mode (UAS)": ("uas_control_mode", False),
    ".31_Flying In / Near / Over (UAS)": ("uas_flying_near", True),
    ".32_Passenger Capable (UAS)": ("uas_passenger_capable", False),
    ".33_Type (UAS)": ("uas_type", False),
    ".34_Number of UAS Being Controlled (UAS)": ("uas_count", False),
}

# Person 1 and Person 2 (the accession number, suffix .10, is used for
# related_acns instead).
PERSON_FIELDS = {
    "_Location Of Person": ("location", False),
    ".1_Location In Aircraft": ("location_in_aircraft", False),
    ".2_Reporter Organization": ("reporter_organization", False),
    ".3_Function": ("function", True),
    ".4_Qualification": ("qualification", True),
    ".5_Experience": ("experience", True),
    ".6_Cabin Activity": ("cabin_activity", True),
    ".7_Human Factors": ("human_factors", True),
    ".8_Communication Breakdown": ("communication_breakdown", True),
    ".9_UAS Communication Breakdown": ("uas_communication_breakdown", True),
}

# Small built-in English stop-word list (no NLTK needed). "no" and "not" are
# deliberately kept because negation matters in safety narratives.
STOPWORDS = frozenset(
    """
    a about above after again all also am an and any are as at be because been
    before being below between both but by can could did do does doing down
    during each few for from further had has have having he her here hers him
    his how i if in into is it its itself just me more most my myself nor of
    off on once only or other our ours out over own same she should so some
    such than that the their theirs them then there these they this those
    through to too under until up very was we were what when where which while
    who whom why will with would you your yours
    """.split()
)

# ASRS anonymises names of airports/airlines/etc. as "ZZZ": pure noise.
NOISE_TOKENS = frozenset({"zzz"})

MAX_TOKEN_LEN = 40

# Versioned normalization contract (#33).
# "final": keeps stop-words and one-letter words ("a", "I") and drops only the ASRS "zzz" placeholder and very long tokens.
NORMALIZATION_FINAL = "final"
NORMALIZATION_M2 = "m2"

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_WHITESPACE = re.compile(r"\s+")
_TOKEN = re.compile(r"[a-z0-9]+(?:[-/][a-z0-9]+)*")  # words, incl. CRJ-700, LNAV/VNAV
_COMPOUND_SPLIT = re.compile(r"[-/]")
_FLOAT_ID = re.compile(r"^(\d+)\.0+$")
_DIGITS = re.compile(r"^\d+$")

# Text normalisation and tokenisation
def clean_text(value: object) -> str:
    """Return ``value`` as tidy text: NFKC, no control chars, single spaces."""
    if value is None:
        return ""
    text = unicodedata.normalize("NFKC", str(value))
    text = _CONTROL_CHARS.sub(" ", text)
    return _WHITESPACE.sub(" ", text).strip()

def _keep(token: str, stopwords: frozenset[str]) -> bool:
    if token in stopwords or token in NOISE_TOKENS:
        return False
    if len(token) > MAX_TOKEN_LEN:
        return False
    return len(token) >= 2 or token.isdigit()

def _wants_joined_form(parts: list[str]) -> bool:
    """Should a hyphen/slash compound also be indexed as one joined term?

    Yes for aviation-style designators: it contains a letter and either a
    digit ("B737-700" -> b737700) or a very short part ("RNP-Z" -> rnpz).
    No for plain compounds ("well-known") or pure numbers ("10-15").
    """
    joined = "".join(parts)
    if joined.isdigit() or any(p in NOISE_TOKENS for p in parts):
        return False
    return any(c.isdigit() for c in joined) or any(len(p) <= 2 for p in parts)

def tokenize(text: str, stopwords: frozenset[str] = STOPWORDS) -> list[str]:
    """Lower-case and split text into index terms.

    * apostrophes are removed first ("isn't" -> "isnt")
    * hyphen/slash compounds keep their parts ("LNAV/VNAV" -> lnav, vnav)
    * aviation designators ALSO keep a joined form, so a one-letter suffix is
      not lost: "RNP-Z" -> rnpz, rnp   "CRJ-700" -> crj700, crj, 700
    * stop-words, the ASRS "zzz" placeholder, 1-letter words and absurdly
      long tokens are dropped (single digits are kept)

    Queries must go through this same function so they match the index.
    """
    text = text.lower().replace("'", "").replace("\u2019", "")
    tokens: list[str] = []
    for match in _TOKEN.findall(text):
        parts = _COMPOUND_SPLIT.split(match)
        if len(parts) > 1 and _wants_joined_form(parts):
            joined = "".join(parts)
            if _keep(joined, stopwords):
                tokens.append(joined)
        tokens.extend(p for p in parts if _keep(p, stopwords))
    return tokens

def _keep_final(token: str) -> bool:
    # Only two things are excluded: the "zzz" placeholder and overlong tokens.
    return token not in NOISE_TOKENS and len(token) <= MAX_TOKEN_LEN

def tokenize_final(text: str) -> list[str]:
    """Final tokenizer: like ``tokenize`` but keeps every ordinary word.

    Use it for the corpus, for newly added documents and for queries.
    """
    text = clean_text(text).lower().replace("'", "").replace("\u2019", "")
    tokens: list[str] = []
    for match in _TOKEN.findall(text):
        parts = _COMPOUND_SPLIT.split(match)
        if len(parts) > 1 and _wants_joined_form(parts):
            joined = "".join(parts)
            if _keep_final(joined):
                tokens.append(joined)
        tokens.extend(p for p in parts if _keep_final(p))
    return tokens

# Metadata extraction

def split_multi(value: object) -> list[str]:
    """Split an ASRS multi-value cell ("A; B; C") into a clean list."""
    return [p for p in (clean_text(x) for x in clean_text(value).split(";")) if p]

def normalize_related_id(value: object) -> str:
    """'1299694.0' -> '1299694'. Used only for *related* report numbers."""
    text = clean_text(value)
    match = _FLOAT_ID.match(text)
    return match.group(1) if match else text

def parse_date(value: object) -> tuple[int | None, int | None, str | None]:
    """Validate a YYYYMM date -> (year, month, problem).

    ``problem`` is None when valid, else "missing_date" or "invalid_date"
    (not six digits, year outside MIN_YEAR..MAX_YEAR, or month not 1-12).
    """
    text = clean_text(value)
    if not text:
        return None, None, "missing_date"
    if re.fullmatch(r"\d{6}", text):
        year, month = int(text[:4]), int(text[4:])
        if MIN_YEAR <= year <= MAX_YEAR and 1 <= month <= 12:
            return year, month, None
    return None, None, "invalid_date"

def _extract_group(raw: dict, prefix: str, fields: dict) -> dict:
    """Collect the non-empty fields of one aircraft/person block."""
    group: dict = {}
    for suffix, (key, multi) in fields.items():
        value = raw.get(prefix + suffix)
        item = split_multi(value) if multi else clean_text(value)
        if item:
            group[key] = item
    return group

def extract_aircraft(raw: dict) -> list[dict]:
    """Aircraft 1 and Aircraft 2, as ``[{"index": 1, ...}, {"index": 2, ...}]``."""
    blocks = []
    for n in (1, 2):
        group = _extract_group(raw, f"Aircraft {n}", AIRCRAFT_FIELDS)
        if group:
            blocks.append({"index": n, **group})
    return blocks

def extract_people(raw: dict) -> list[dict]:
    """Person 1 and Person 2, as ``[{"index": 1, ...}, {"index": 2, ...}]``."""
    blocks = []
    for n in (1, 2):
        group = _extract_group(raw, f"Person {n}", PERSON_FIELDS)
        if group:
            blocks.append({"index": n, **group})
    return blocks

def extract_metadata(raw: dict) -> dict:
    """Pick the searchable/filterable fields out of one raw record."""
    meta: dict = {}
    for key, column in METADATA_SCALARS.items():
        meta[key] = clean_text(raw.get(column))
    for key, column in METADATA_LISTS.items():
        meta[key] = split_multi(raw.get(column))
    meta["year"], meta["month"], _problem = parse_date(raw.get(METADATA_SCALARS["date"]))
    meta["aircraft"] = extract_aircraft(raw)
    meta["people"] = extract_people(raw)

    own = clean_text(raw.get(ACN_FIELD))
    related = []
    for column in ACCESSION_FIELDS:
        rid = normalize_related_id(raw.get(column))
        if rid and rid != own and rid not in related:
            related.append(rid)
    meta["related_acns"] = related
    return meta

# Record processing
def process_record(
    raw: dict,
    split: str,
    doc_id: int,
    stopwords: frozenset[str] = STOPWORDS,
    normalization: str = NORMALIZATION_M2,
) -> dict:
    """Turn one raw ASRS record into one processed document.

    The synopsis, both narratives and both callbacks are kept as separate
    fields and all feed the searchable ``tokens``. The original ACN is kept
    exactly as it appears in the raw file (only surrounding whitespace is
    stripped). A record is never dropped because of a data problem; problems
    are listed in ``issues`` instead.
    """
    acn = clean_text(raw.get(ACN_FIELD))
    texts = {key: clean_text(raw.get(column)) for key, column in TEXT_FIELDS.items()}

    issues = []
    if not acn:
        issues.append("missing_acn")
    elif not _DIGITS.match(acn):
        issues.append("non_numeric_acn")
    if not texts["narrative_1"] and not texts["narrative_2"]:
        issues.append("missing_narrative")
    if not texts["synopsis"]:
        issues.append("missing_synopsis")
    date_problem = parse_date(raw.get(METADATA_SCALARS["date"]))[2]
    if date_problem:
        issues.append(date_problem)

    full_text = " ".join(t for t in texts.values() if t)
    if normalization == NORMALIZATION_FINAL:
        tokens = tokenize_final(full_text)
    elif normalization == NORMALIZATION_M2:
        tokens = tokenize(full_text, stopwords)
    else:
        raise ValueError(f"unknown normalization: {normalization!r}")
    if not tokens:
        issues.append("no_tokens")

    return {
        "doc_id": doc_id,
        "acn": acn,
        "split": split,
        **texts,
        "metadata": extract_metadata(raw),
        "token_count": len(tokens),
        # one space-joined string keeps the file small; use .split() to read
        "tokens": " ".join(tokens),
        "issues": issues,
    }

# File helpers
def iter_jsonl(path: Path) -> Iterator[tuple[int, dict | None]]:
    """Yield ``(line_number, record)`` for each non-blank line.
    ``record`` is ``None`` if the line is not a valid JSON object.
    """
    with path.open("r", encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                yield line_no, None
                continue
            yield line_no, record if isinstance(record, dict) else None

def find_raw_file(raw_dir: Path, split: str) -> Path | None:
    """Find the raw file for a split under either naming style."""
    for name in (f"{split}.jsonl", f"asrs-aviation-reports-{split}.jsonl"):
        candidate = raw_dir / name
        if candidate.is_file():
            return candidate
    return None

def processed_path(out_dir: Path, split: str) -> Path:
    return out_dir / f"{split}_processed.jsonl"

# Preprocessing one split
@dataclass
class SplitStats:
    split: str
    source: Path
    lines_read: int = 0
    malformed: int = 0
    written: int = 0
    token_total: int = 0
    acns: list[str] = field(default_factory=list)
    issues: Counter = field(default_factory=Counter)

def preprocess_split(
    split: str,
    source: Path,
    dest: Path,
    first_doc_id: int,
    stopwords: frozenset[str] = STOPWORDS,
    limit: int | None = None,
    normalization: str = NORMALIZATION_M2,
) -> SplitStats:
    """Stream ``source`` -> ``dest`` one record at a time (low memory)."""
    stats = SplitStats(split=split, source=source)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    doc_id = first_doc_id

    with tmp.open("w", encoding="utf-8", newline="\n") as out:
        for _line_no, raw in iter_jsonl(source):
            if limit is not None and stats.written >= limit:
                break
            stats.lines_read += 1
            if raw is None:
                stats.malformed += 1
                continue
            doc = process_record(raw, split, doc_id, stopwords, normalization)
            out.write(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))
            out.write("\n")
            stats.written += 1
            stats.token_total += doc["token_count"]
            stats.acns.append(doc["acn"])
            stats.issues.update(doc["issues"])
            doc_id += 1

    tmp.replace(dest)  # only appears once fully written
    return stats

# Audit 
def audit_processed(
    out_dir: Path,
    expected_acns: dict[str, list[str]],
    min_records: int,
) -> dict:
    """Re-read the processed files from disk and check them against the raw ACNs."""
    splits: dict[str, dict] = {}
    all_acns: list[str] = []
    all_ids: list[int] = []

    for split in SPLITS:
        path = processed_path(out_dir, split)
        acns: list[str] = []
        malformed = 0
        empty_tokens = 0
        if path.is_file():
            for _n, rec in iter_jsonl(path):
                if rec is None:
                    malformed += 1
                    continue
                acns.append(rec.get("acn", ""))
                all_ids.append(rec.get("doc_id", -1))
                if not rec.get("tokens"):
                    empty_tokens += 1
        splits[split] = {
            "records": len(acns),
            "malformed_lines": malformed,
            "docs_without_tokens": empty_tokens,
            "acns_match_raw": acns == expected_acns.get(split),
        }
        all_acns.extend(acns)

    total = len(all_acns)
    counts = Counter(all_acns)
    missing = counts.get("", 0)
    non_numeric = sum(c for a, c in counts.items() if a and not _DIGITS.match(a))
    duplicated = {a: c for a, c in counts.items() if a and c > 1}
    duplicate_extra_copies = sum(c - 1 for c in duplicated.values())
    valid_unique = sum(1 for a in counts if a and _DIGITS.match(a))

    checks = {
        "no_malformed_output_lines": all(s["malformed_lines"] == 0 for s in splits.values()),
        "every_raw_record_kept_in_order": all(s["acns_match_raw"] for s in splits.values()),
        "doc_ids_unique_and_contiguous": sorted(all_ids) == list(range(1, total + 1)),
        "no_duplicate_acns": duplicate_extra_copies == 0,
        f"valid_unique_acns_above_{min_records}": valid_unique > min_records,
    }
    return {
        "splits": splits,
        "total_records": total,
        # ACN quality: missing / non-numeric records are kept and reported.
        "valid_unique_acns": valid_unique,
        "missing_acns": missing,
        "non_numeric_acns": non_numeric,
        "duplicate_acns": duplicate_extra_copies,
        "duplicate_acn_examples": sorted(duplicated)[:10],
        "checks": checks,
        "passed": all(checks.values()),
    }

# Full pipeline
def run(
    raw_dir: Path = DEFAULT_RAW_DIR,
    out_dir: Path = DEFAULT_OUT_DIR,
    min_records: int = MIN_UNIQUE_RECORDS,
    keep_stopwords: bool = False,
    limit: int | None = None,
    quiet: bool = False,
    normalization: str = NORMALIZATION_FINAL,
) -> int:
    """Preprocess all three splits, audit the result, return a process exit code."""

    def say(message: str = "") -> None:
        if not quiet:
            print(message)

    raw_dir, out_dir = Path(raw_dir), Path(out_dir)
    sources: dict[str, Path] = {}
    for split in SPLITS:
        found = find_raw_file(raw_dir, split)
        if found is None:
            print(
                f"ERROR: no raw file for '{split}' in {raw_dir}\n"
                f"       expected {split}.jsonl or asrs-aviation-reports-{split}.jsonl",
                file=sys.stderr,
            )
            return 2
        sources[split] = found

    stopwords = frozenset() if keep_stopwords else STOPWORDS
    say("AeroTrace preprocessing")
    say(f"  raw dir      : {raw_dir}")
    say(f"  processed dir: {out_dir}")
    say(f"  normalization: {normalization}")
    say()

    all_stats: dict[str, SplitStats] = {}
    next_id = 1
    for split in SPLITS:
        stats = preprocess_split(
            split, sources[split], processed_path(out_dir, split), next_id, stopwords, limit,
            normalization,
        )
        all_stats[split] = stats
        next_id += stats.written
        say(
            f"  {split:<10} {stats.written:>7,} records  "
            f"({stats.malformed} malformed lines)  -> {processed_path(out_dir, split).name}"
        )

    # Audit again, this time from the files on disk.
    expected = {s: st.acns for s, st in all_stats.items()}
    audit = audit_processed(out_dir, expected, min_records)

    raw_total = sum(st.written + st.malformed for st in all_stats.values())
    issue_totals: Counter = Counter()
    for st in all_stats.values():
        issue_totals.update(st.issues)

    report = {
        "normalization": normalization,
        "raw": {
            s: {
                "source_file": st.source.name,
                "non_blank_lines": st.lines_read,
                "malformed_lines": st.malformed,
                "valid_records": st.written,
            }
            for s, st in all_stats.items()
        },
        "raw_total_lines": raw_total,
        "processed": audit,
        "total_tokens": sum(st.token_total for st in all_stats.values()),
        "data_issues": dict(sorted(issue_totals.items())),
    }
    (out_dir / "audit_report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    say()
    say(f"  TOTAL records after preprocessing : {audit['total_records']:,}")
    say(f"  Valid unique ACN IDs              : {audit['valid_unique_acns']:,}")
    say(
        f"  Missing / non-numeric / duplicate : {audit['missing_acns']} / "
        f"{audit['non_numeric_acns']} / {audit['duplicate_acns']}"
    )
    say(f"  Total tokens                      : {report['total_tokens']:,}")
    if issue_totals:
        say(f"  Data issues (records kept anyway) : {dict(sorted(issue_totals.items()))}")
    for name, ok in audit["checks"].items():
        say(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    say(f"  Audit report: {out_dir / 'audit_report.json'}")

    malformed_total = sum(st.malformed for st in all_stats.values())
    if malformed_total:
        say(f"  WARNING: {malformed_total} unreadable raw line(s) could not be kept.")
    return 0 if audit["passed"] and malformed_total == 0 else 1

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Preprocess the ASRS JSONL splits.")
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW_DIR)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument(
        "--min-records",
        type=int,
        default=MIN_UNIQUE_RECORDS,
        help="audit fails unless MORE than this many unique records remain",
    )
    parser.add_argument(
    "--keep-stopwords",
    action="store_true",
    help="Keep stopwords when using M2 normalization"
    )
    parser.add_argument(
        "--limit", type=int, default=None, help="only process N records per split (dev runs)"
    )
    parser.add_argument(
        "--normalization",
        choices=(NORMALIZATION_FINAL, NORMALIZATION_M2),
        default=NORMALIZATION_FINAL,
        help="'m2' reproduces the milestone 1-2 tokens",
    )
    args = parser.parse_args(argv)
    return run(args.raw_dir, args.out_dir, args.min_records, args.keep_stopwords,
               args.limit, normalization=args.normalization)

if __name__ == "__main__":
    sys.exit(main())