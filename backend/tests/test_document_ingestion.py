from __future__ import annotations

import json
import re
import sys
import time
import types
from pathlib import Path
from threading import Event

import pytest

from app.document_ingestion import (
    DeltaStore,
    DocumentIngestor,
    IngestionError,
)
from app.lexicon import Lexicon
from app.runtime import SnapshotService
from app.search_engine import SearchEngine


class FixtureAutocomplete:
    def __init__(self, words):
        self.words = dict(words)

    @classmethod
    def from_lexicon(cls, lexicon, doc_freq):
        return cls({word: doc_freq(term_id) for word, term_id in lexicon.items()})

    def with_updates(self, updates):
        return FixtureAutocomplete({**self.words, **updates})

    def suggest(self, prefix, limit=5):
        return sorted(word for word in self.words if word.startswith(prefix))[:limit]


class FixturePostings:
    def __init__(self, rows):
        self.rows = rows

    def doc_freq(self, term_id):
        return len(self.rows.get(term_id, []))

    def get_many(self, term_ids):
        return {term_id: self.rows.get(term_id, []) for term_id in term_ids}


class FixtureDocuments:
    def __init__(self):
        self.rows = {
            1: {
                "doc_id": 1,
                "acn": "1234567",
                "synopsis": "Engine event",
                "narrative_1": "Engine event during flight.",
                "token_count": 4,
                "metadata": {"date": "202001", "year": 2020, "month": 1,
                             "primary_problem": "Engine", "anomalies": []},
            }
        }
        self._rows = {doc_id: row for doc_id, row in self.rows.items()}
        self.count = len(self.rows)

    def metadata(self, doc_id):
        record = self.rows.get(doc_id)
        if record is None:
            return None
        return {"doc_id": doc_id, "acn": record["acn"],
                "token_count": record["token_count"], **record["metadata"]}

    def get(self, doc_id):
        return self.rows.get(doc_id)


def normalize(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def install_adapters(monkeypatch):
    autocomplete_module = types.ModuleType("app.autocomplete")
    autocomplete_module.Autocomplete = FixtureAutocomplete
    monkeypatch.setitem(sys.modules, "app.autocomplete", autocomplete_module)
    from app import preprocessing
    monkeypatch.setattr(preprocessing, "tokenize_final", normalize, raising=False)


def make_ingestor(tmp_path, monkeypatch):
    install_adapters(monkeypatch)
    lexicon = Lexicon()
    term_id = lexicon.add_term("engine")
    postings = FixturePostings({term_id: [(1, 1, [0])]})
    documents = FixtureDocuments()
    autocomplete = FixtureAutocomplete.from_lexicon(lexicon, postings.doc_freq)
    engine = SearchEngine(lexicon, postings, documents, normalize_query=normalize)
    base = SnapshotService(lexicon, postings, documents, autocomplete, engine)
    published = []
    ingestor = DocumentIngestor(
        base,
        data_root=tmp_path / "delta",
        normalize_query=normalize,
        publish=published.append,
    )
    return ingestor, base, published


def wait_for_terminal(ingestor, job_id, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = ingestor.job(job_id)
        if result and result["status"] in {"succeeded", "failed"}:
            return result
        time.sleep(0.005)
    raise AssertionError("indexing job did not finish before timeout")


def test_manual_document_is_committed_and_searchable(tmp_path, monkeypatch):
    ingestor, base, published = make_ingestor(tmp_path, monkeypatch)
    try:
        queued = ingestor.submit_manual({
            "synopsis": "Engine alert",
            "narrative": "Engine alert during approach.",
            "date": "2026-12",
            "category": "Engine",
        })
        result = wait_for_terminal(ingestor, queued["job_id"])
        current = published[-1]

        assert result == {"job_id": queued["job_id"], "status": "succeeded", "doc_id": 2}
        assert current.document(2)["tokens"] == "engine alert engine alert during approach"
        assert "approach" in current.delta.terms
        assert current.lexicon.additions["approach"] == current.delta.terms["approach"]
        assert current.search("engine aircraft", mode="exact", page=1, page_size=20)["total"] == 0
        approach_id = current.lexicon.get_id("approach")
        assert approach_id is not None
        assert current.postings.get_many([approach_id])[approach_id] == [(2, 1, [5])]
        assert current.search("engine approach", mode="exact", page=1, page_size=20)["total"] == 1
        assert current.document(2)["acn"] == "LOCAL-2"
        assert current.documents.metadata(2)["date"] == "202612"
        assert current.lexicon.get_id("alert") is not None
        assert ingestor.job(queued["job_id"])["status"] == "succeeded"
    finally:
        ingestor.close()


def test_txt_and_original_asrs_json_uploads_and_duplicate_rejection(tmp_path, monkeypatch):
    ingestor, _, published = make_ingestor(tmp_path, monkeypatch)
    source = {
        "acn_num_ACN": "7654321",
        "Report 1.2_Synopsis": "Approach observation",
        "Report 1_Narrative": "The aircraft encountered a weather event.",
        "Time_Date": "202612",
        "Assessments.1_Primary Problem": "Weather",
    }
    try:
        txt = ingestor.submit_upload("txt", b"Hydraulic alert. A clear narrative about flight.")
        assert wait_for_terminal(ingestor, txt["job_id"])["status"] == "succeeded"
        json_job = ingestor.submit_upload("json", json.dumps(source).encode("utf-8"))
        json_result = wait_for_terminal(ingestor, json_job["job_id"])
        assert json_result["status"] == "succeeded"
        assert published[-1].document(json_result["doc_id"])["acn"] == "7654321"

        duplicate = ingestor.submit_upload("json", json.dumps(source).encode("utf-8"))
        failed = wait_for_terminal(ingestor, duplicate["job_id"])
        assert failed["status"] == "failed"
        assert "already exists" in failed["error"]
        assert published[-1].documents.count == 3
    finally:
        ingestor.close()


def test_published_generations_survive_restart(tmp_path, monkeypatch):
    ingestor, base, _ = make_ingestor(tmp_path, monkeypatch)
    try:
        job = ingestor.submit_manual({
            "synopsis": "Runway report",
            "narrative": "Runway event after landing.",
            "date": None,
            "category": None,
        })
        assert wait_for_terminal(ingestor, job["job_id"])["status"] == "succeeded"
    finally:
        ingestor.close()

    restarted, _, published = make_ingestor(tmp_path, monkeypatch)
    try:
        current = published[-1]
        assert current.delta.generation == 1
        assert current.document(2)["acn"] == "LOCAL-2"
        assert current.search("runway landing", mode="exact", page=1, page_size=10)["total"] == 1
    finally:
        restarted.close()


def test_query_snapshot_remains_unchanged_while_writer_is_waiting(tmp_path, monkeypatch):
    ingestor, _, published = make_ingestor(tmp_path, monkeypatch)
    entered, release = Event(), Event()
    original_publish = ingestor._delta.publish

    def delayed_publish(*args, **kwargs):
        entered.set()
        assert release.wait(3)
        original_publish(*args, **kwargs)

    ingestor._delta.publish = delayed_publish
    try:
        job = ingestor.submit_manual({
            "synopsis": "Cabin pressure",
            "narrative": "Cabin pressure warning during cruise.",
            "date": None,
            "category": None,
        })
        assert entered.wait(2)
        before = published[-1]
        assert before.search("cabin warning", mode="exact", page=1, page_size=10)["total"] == 0
        assert before.search("engine", mode="exact", page=1, page_size=10)["total"] == 1
        release.set()
        assert wait_for_terminal(ingestor, job["job_id"])["status"] == "succeeded"
        after = published[-1]
        assert after is not before
        assert after.search("cabin warning", mode="exact", page=1, page_size=10)["total"] == 1
        assert before.search("cabin warning", mode="exact", page=1, page_size=10)["total"] == 0
    finally:
        release.set()
        ingestor.close()


def test_two_serial_additions_get_distinct_append_only_ids(tmp_path, monkeypatch):
    ingestor, _, published = make_ingestor(tmp_path, monkeypatch)
    try:
        first = ingestor.submit_manual({
            "synopsis": "First report",
            "narrative": "First report about a landing.",
            "date": None,
            "category": None,
        })
        second = ingestor.submit_manual({
            "synopsis": "Second report",
            "narrative": "Second report about an engine.",
            "date": None,
            "category": None,
        })
        assert wait_for_terminal(ingestor, first["job_id"])["doc_id"] == 2
        assert wait_for_terminal(ingestor, second["job_id"])["doc_id"] == 3
        assert published[-1].documents.count == 3
        assert published[-1].delta.generation == 2
    finally:
        ingestor.close()


def test_corrupt_active_pointer_is_rejected(tmp_path, monkeypatch):
    ingestor, base, _ = make_ingestor(tmp_path, monkeypatch)
    ingestor.close()
    pointer = tmp_path / "delta" / "active.json"
    pointer.write_text('{"format":"wrong","version":1,"generation":1}', encoding="utf-8")
    with pytest.raises(IngestionError, match="invalid active delta pointer"):
        DeltaStore(tmp_path / "delta", base.documents, base.lexicon)


def test_failed_pointer_publication_keeps_old_snapshot_and_allows_retry(tmp_path, monkeypatch):
    ingestor, _, published = make_ingestor(tmp_path, monkeypatch)
    import app.document_ingestion as ingestion_module

    original_replace = ingestion_module.os.replace
    fail_once = True

    def fail_active_pointer(source, destination):
        nonlocal fail_once
        if Path(destination).name == "active.json" and fail_once:
            fail_once = False
            raise OSError("simulated pointer publication failure")
        return original_replace(source, destination)

    monkeypatch.setattr(ingestion_module.os, "replace", fail_active_pointer)
    report = {
        "synopsis": "Hydraulic report",
        "narrative": "Hydraulic alert during flight.",
        "date": None,
        "category": None,
    }
    try:
        failed = ingestor.submit_manual(report)
        assert wait_for_terminal(ingestor, failed["job_id"])["status"] == "failed"
        assert published[-1].documents.count == 1
        assert not (tmp_path / "delta" / "active.json").exists()

        succeeded = ingestor.submit_manual(report)
        assert wait_for_terminal(ingestor, succeeded["job_id"])["status"] == "succeeded"
        assert published[-1].documents.count == 2
        assert published[-1].search("hydraulic flight", mode="exact", page=1, page_size=10)["total"] == 1
    finally:
        ingestor.close()


def test_duplicate_asrs_acn_is_rejected_after_restart(tmp_path, monkeypatch):
    source = {
        "acn_num_ACN": "7654321",
        "Report 1.2_Synopsis": "Weather observation",
        "Report 1_Narrative": "The aircraft encountered a weather event.",
    }
    payload = json.dumps(source).encode("utf-8")
    ingestor, _, _ = make_ingestor(tmp_path, monkeypatch)
    try:
        first = ingestor.submit_upload("json", payload)
        result = wait_for_terminal(ingestor, first["job_id"])
        assert result["status"] == "succeeded"
        doc_id = result["doc_id"]
    finally:
        ingestor.close()

    restarted, _, published = make_ingestor(tmp_path, monkeypatch)
    try:
        before = published[-1]
        assert before.document(doc_id)["acn"] == "7654321"
        assert before.documents.count == 2
        duplicate = restarted.submit_upload("json", payload)
        rejected = wait_for_terminal(restarted, duplicate["job_id"])
        assert rejected["status"] == "failed"
        assert "already exists" in rejected["error"]
        assert published[-1].documents.count == before.documents.count
        assert published[-1].delta.generation == before.delta.generation
    finally:
        restarted.close()
