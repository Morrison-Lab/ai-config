"""Tests for bigread.py: chunk packing, per-part cleanup, and the hard-error paths."""
import importlib.util
import json
import os
import sys

import pytest

_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bigread.py")
_SPEC = importlib.util.spec_from_file_location("bigread", _PATH)
bigread = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(bigread)


def _file(name, patch):
    return {"filename": name, "status": "modified", "patch": patch}


def test_pack_keeps_every_file_exactly_once():
    items = [_file("f%d.qmd" % i, "@@ -1 +1 @@\n-a\n+b\n" * 40) for i in range(200)]
    chunks = bigread.pack(items)
    seen = [n for names, _ in chunks for n in names]
    assert sorted(seen) == sorted(f["filename"] for f in items)
    headers = [t.count("FILE: ") for _, t in chunks]
    assert sum(headers) == len(items)
    assert all(len(text) <= bigread.CHUNK_CHARS for _, text in chunks)


def test_pack_splits_one_huge_patch_without_dropping_lines():
    patch = "\n".join("+line %d" % i for i in range(5000))
    chunks = bigread.pack([_file("big.qmd", patch)])
    assert len(chunks) > 1
    joined = "\n".join(text for _, text in chunks)
    for i in range(5000):
        assert "+line %d\n" % i in joined + "\n"


def test_pack_terminates_on_a_patch_that_is_one_very_long_line():
    patch = "a" * (3 * bigread.CHUNK_CHARS)
    chunks = bigread.pack([_file("min.js", patch)])
    assert 3 <= len(chunks) <= 6
    assert sum(t.count("a") for _, t in chunks) == len(patch)


def test_pack_rejects_a_file_with_no_patch():
    with pytest.raises(SystemExit) as exc:
        bigread.pack([{"filename": "img.png", "status": "added"}])
    assert exc.value.code == 5


def test_list_files_rejects_an_empty_file_list(monkeypatch):
    monkeypatch.setattr(bigread, "run", lambda cmd: "[]")
    with pytest.raises(SystemExit) as exc:
        bigread.list_files("o/r", "1")
    assert exc.value.code == 5


def test_list_files_joins_several_pages(monkeypatch):
    page = json.dumps([_file("a.qmd", "+x")])
    monkeypatch.setattr(bigread, "run", lambda cmd: page + page)
    assert len(bigread.list_files("o/r", "1")) == 2


def _setup_main(monkeypatch, tmp_path, changed, parts):
    """Run main() against stubbed gh calls and stubbed agy parts; return the out-file path."""
    monkeypatch.setattr(bigread, "HERE", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["bigread.py", "o/r", "7", "focus"])
    info = {"headRefOid": "a" * 40, "title": "t", "state": "OPEN", "body": "b", "changedFiles": changed}

    def fake_run(cmd):
        if "--paginate" in cmd:
            return json.dumps([_file("a.qmd", "+x"), _file("b.qmd", "+y")])
        return json.dumps(info)

    monkeypatch.setattr(bigread, "run", fake_run)
    monkeypatch.setattr(bigread, "read_chunk", lambda idx, *a: (idx,) + parts[idx])
    return tmp_path / "out-o_r-7.txt"


def test_main_dies_when_the_files_api_returns_fewer_files_than_changed(monkeypatch, tmp_path):
    _setup_main(monkeypatch, tmp_path, 3, [("CLEAN", "nothing")])
    with pytest.raises(SystemExit) as exc:
        bigread.main()
    assert exc.value.code == 5


def test_main_removes_a_stale_out_file_and_marker_before_failing(monkeypatch, tmp_path):
    out = _setup_main(monkeypatch, tmp_path, 3, [("CLEAN", "nothing")])
    out.write_text("HEAD: old\nSTATE: OPEN\nVERDICT: CLEAN\n", encoding="utf-8")
    (tmp_path / "out-o_r-7.txt.truncated").write_text("99999", encoding="utf-8")
    with pytest.raises(SystemExit):
        bigread.main()
    assert not out.exists()
    assert not (tmp_path / "out-o_r-7.txt.truncated").exists()


def test_main_turns_a_clean_part_that_lists_notes_into_findings(monkeypatch, tmp_path):
    notes = "Non-blocking: a typo in the second paragraph of the exercise text that should be fixed."
    out = _setup_main(monkeypatch, tmp_path, 2, [("CLEAN", notes + "\nVERDICT: CLEAN")])
    bigread.main()
    text = out.read_text(encoding="utf-8")
    assert text.rstrip().endswith("VERDICT: FINDINGS")
    assert "typo in the second paragraph" in text


def test_main_writes_clean_only_when_every_part_is_a_short_clean(monkeypatch, tmp_path):
    out = _setup_main(monkeypatch, tmp_path, 2, [("CLEAN", "Nothing found.\nVERDICT: CLEAN")])
    bigread.main()
    assert out.read_text(encoding="utf-8").rstrip().endswith("VERDICT: CLEAN")


EXPLAINED = ("No findings. I checked each include in this part against the old file list, and every exercise "
             "still appears once.")


def test_main_counts_an_explained_clean_part_as_clean(monkeypatch, tmp_path, capsys):
    out = _setup_main(monkeypatch, tmp_path, 2, [("CLEAN", EXPLAINED + "\nVERDICT: CLEAN")])
    bigread.main()
    assert out.read_text(encoding="utf-8").rstrip().endswith("VERDICT: CLEAN")
    assert "Part 1, counted as clean: " + EXPLAINED in capsys.readouterr().err


def test_main_names_the_parts_with_nothing_to_report(monkeypatch, tmp_path):
    finding = "1. `teh` is a typo.\nVERDICT: FINDINGS"
    out = _setup_main(monkeypatch, tmp_path, 2, [
        ("CLEAN", EXPLAINED + "\nVERDICT: CLEAN"), ("FINDINGS", finding), ("CLEAN", "Nothing found.\nVERDICT: CLEAN")])
    monkeypatch.setattr(bigread, "pack", lambda items: [(["a.qmd"], "x")] * 3)
    bigread.main()
    text = out.read_text(encoding="utf-8")
    assert "Parts with nothing to report: 1, 3." in text
    assert "Part 2 of 3" in text and "Part 1 of 3" not in text
    assert "Part 1, counted as clean: " + EXPLAINED in text and "Part 3, counted" not in text


@pytest.mark.parametrize("body, expected", [
    (EXPLAINED, True),
    ("I compared every list with its source. **Nothing was found.**", True),
    ("No issues, but the title has a typo.", False),
    ("No findings.\n- `teh` in the title", False),
    ("Non-blocking: a typo. No findings", False),
    ("The title has a typo.", False),
    # A known miss: nothing here marks the second sentence as a defect.
    ("No findings.\nThe heading is misspelled.", True),
])
def test_says_nothing_found(body, expected):
    assert bigread.says_nothing_found(body) is expected


def test_a_short_clean_part_with_a_note_is_not_clean():
    assert not bigread.is_clean("CLEAN", "No issues, but the title has a typo.")
    assert bigread.is_clean("CLEAN", "All good.")


def test_read_chunk_retries_findings_that_say_nothing_was_found(monkeypatch):
    answers = [EXPLAINED + "\nVERDICT: FINDINGS", EXPLAINED + "\nVERDICT: CLEAN"]
    monkeypatch.setattr(bigread.subprocess, "run", lambda *a, **k: bigread.subprocess.CompletedProcess(
        a, 0, stdout=answers.pop(0), stderr=""))
    assert bigread.read_chunk(0, 1, ["a.qmd"], "x", "o/r", "7", "", "")[1] == "CLEAN"
    assert not answers


def test_clean_part_drops_the_repeated_answer_and_status_lines():
    out = "1. problem\n\nVERDICT: FINDINGS\n1. problem\n\n**Stopping Point**: done\n\nVERDICT: FINDINGS"
    assert bigread.clean_part(out) == "1. problem"


@pytest.mark.parametrize(
    "error_line",
    [
        "AGY_ERROR timeout",
        "RESOURCE_EXHAUSTED: model quota",
        '{"short_error": "model overloaded"}',
        "Error: upstream request failed",
        "FATAL: connection reset",
        "Rate limit exceeded for model gemini-4-argon-medium",
        "  Quota exhausted on endpoint (HTTP/1.1 429 Too Many Requests)",
        "HTTP/2 429 rate limited",
        "status=429 from backend",
    ],
)
def test_has_agy_error_matches_all_shared_error_patterns(error_line):
    assert bigread.has_agy_error(error_line + "\nVERDICT: FINDINGS")


def test_has_agy_error_ignores_numbered_and_bulleted_finding_lines():
    review = (
        "1. `rf.sh:34` --- quotes `\"short_error\": \"x\"` and `Rate limit exceeded` or `HTTP/1.1 429`.\n"
        "- Also mentions `Error: boom` and `AGY_ERROR` in a bullet.\n"
        "> Quoted `RESOURCE_EXHAUSTED` line.\n"
        "VERDICT: FINDINGS"
    )
    assert not bigread.has_agy_error(review)
