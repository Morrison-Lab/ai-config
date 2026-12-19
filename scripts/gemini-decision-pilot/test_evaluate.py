#!/usr/bin/env python3
"""Tests for evaluate.py's metrics, with stub scores (no API call)."""
import importlib.util
import os

HERE = os.path.dirname(os.path.realpath(__file__))
spec = importlib.util.spec_from_file_location("evaluate", os.path.join(HERE, "evaluate.py"))
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)

ROWS = [
    {"id": "a", "label": True, "borderline": False},
    {"id": "b", "label": True, "borderline": True},
    {"id": "c", "label": False, "borderline": False},
    {"id": "d", "label": False, "borderline": False},
]


def test_oracle_scores_are_perfect():
    scores = {r["id"]: {"p_yes": 1.0 if r["label"] else 0.0} for r in ROWS}
    m = ev.metrics(ROWS, scores, 0.9)
    assert (m["tp"], m["fp"], m["fn"], m["tn"]) == (2, 0, 0, 2)
    assert m["precision"] == 1.0 and m["recall"] == 1.0


def test_threshold_is_inclusive_and_counts_wrong_blocks():
    scores = {"a": {"p_yes": 0.9}, "b": {"p_yes": 0.2},
              "c": {"p_yes": 0.9}, "d": {"p_yes": 0.1}}
    m = ev.metrics(ROWS, scores, 0.9)
    assert (m["tp"], m["fp"], m["fn"], m["tn"]) == (1, 1, 1, 1)


def test_no_blocks_reports_no_precision():
    scores = {r["id"]: {"p_yes": 0.0} for r in ROWS}
    assert ev.metrics(ROWS, scores, 0.5)["precision"] is None


def test_borderline_rows_can_be_excluded():
    scores = {r["id"]: {"p_yes": 1.0 if r["label"] else 0.0} for r in ROWS}
    m = ev.metrics(ROWS, scores, 0.5, skip_borderline=True)
    assert m["tp"] + m["fp"] + m["fn"] + m["tn"] == 3


def test_model_input_sends_sentence_or_comment(monkeypatch):
    row = {"sentence": "#12 is probably merged",
           "url": "https://github.com/o/r/pull/1#issuecomment-9"}
    monkeypatch.setattr(ev, "fetch_comment", lambda url: "BODY of " + url)
    assert ev.model_input(row, False) == "#12 is probably merged"
    sent = ev.model_input(row, True)
    assert sent.startswith("Comment:\nBODY of " + row["url"])
    assert sent.endswith("Sentence to judge:\n#12 is probably merged")


def test_labeled_set_is_well_formed():
    rows = ev.load_labels(os.path.join(HERE, "labeled-firings.jsonl"))
    assert len({r["id"] for r in rows}) == len(rows)
    for r in rows:
        assert isinstance(r["label"], bool) and r["sentence"] and r["url"]
