"""Tests for scripts/check-pr-citations.py (ai-config#1445)."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parent / "check-pr-citations.py"
spec = importlib.util.spec_from_file_location("check_pr_citations", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True,
                   capture_output=True, text=True)


def make_repo(tmp_path: Path, body: str) -> Path:
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.email", "t@example.invalid")  # phi-allow
    git(tmp_path, "config", "user.name", "t")
    (tmp_path / "a.md").write_text("# Title\n", encoding="utf-8")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "branch", "base")
    (tmp_path / "a.md").write_text("# Title\n\n" + body, encoding="utf-8")
    git(tmp_path, "commit", "-qam", "change")
    return tmp_path


def run(root: Path, states: dict, *extra: str) -> str:
    sf = root / "states.json"
    sf.write_text(json.dumps(states), encoding="utf-8")
    out = subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(root), "--base", "base",
         "--states-file", str(sf), *extra],
        capture_output=True, text=True, check=True)
    return out.stdout


def test_self_test_passes():
    assert mod.classify("This is what #1 then did.", "open") == "unhedged-open"
    out = subprocess.run([sys.executable, str(SCRIPT), "--self-test"],
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stdout


def test_unhedged_open_flagged(tmp_path):
    root = make_repo(tmp_path, "That is what #1413 then did.\n")
    out = run(root, {"Morrison-Lab/ai-config#1413": "open"})
    assert "unhedged-open" in out
    assert "1 citations examined, 1 resolved, 1 flagged" in out


def test_stale_hedge_straddling_a_line_break(tmp_path):
    root = make_repo(tmp_path, "Proposed in #1413,\nnot yet merged as of this writing.\n")
    out = run(root, {"Morrison-Lab/ai-config#1413": "merged"})
    assert "stale-hedge" in out


def test_clean_pair_not_flagged(tmp_path):
    root = make_repo(tmp_path, "#1413 added the check. #1414 is not yet merged.\n")
    out = run(root, {"Morrison-Lab/ai-config#1413": "merged",
                     "Morrison-Lab/ai-config#1414": "open"})
    assert "0 flagged" in out and "2 resolved" in out


def test_code_fence_and_span_are_not_claims(tmp_path):
    body = "Use `#1413 then did` as the form.\n\n```\n#1413 then did it.\n```\n"
    root = make_repo(tmp_path, body)
    out = run(root, {"Morrison-Lab/ai-config#1413": "open"})
    assert "0 citations examined" in out


def test_double_quoted_example_is_not_a_claim(tmp_path):
    root = make_repo(tmp_path, 'It flags "which is what #1413 then did" in prose.\n')
    out = run(root, {"Morrison-Lab/ai-config#1413": "open"})
    assert "0 citations examined" in out


def test_self_citation_excluded(tmp_path):
    root = make_repo(tmp_path, "#7102 then did it.\n")
    out = run(root, {"Morrison-Lab/ai-config#7102": "open"}, "--self", "7102")
    assert "0 citations examined" in out and "1 self-citations" in out


def test_issue_is_skipped_and_unresolved_reported(tmp_path):
    root = make_repo(tmp_path, "#5 then did it. #6 then did it.\n")
    out = run(root, {"Morrison-Lab/ai-config#5": "issue"})
    assert "0 flagged" in out
    assert "1 unresolved: Morrison-Lab/ai-config#6" in out


def test_url_form_and_other_repo(tmp_path):
    root = make_repo(
        tmp_path, "See [x](https://github.com/Morrison-Lab/gha/pull/9) then did it.\n")
    out = run(root, {"Morrison-Lab/gha#9": "open"})
    assert "unhedged-open" in out


def run_all(root: Path, states: dict) -> subprocess.CompletedProcess:
    sf = root / "states.json"
    sf.write_text(json.dumps(states), encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(root), "--all", "--states-file", str(sf)],
        capture_output=True, encoding="utf-8", errors="replace")


def test_all_reads_lines_the_diff_never_touched(tmp_path):
    """The #3672 case: the hedge sits in a file nobody is editing."""
    root = make_repo(tmp_path, "Unrelated.\n")
    (root / "old.md").write_text(
        "gha's check ([gha#24](https://github.com/Morrison-Lab/gha/pull/24),\n"
        "**not yet merged** as of 2026-12-14) warns on it.\n", encoding="utf-8")
    git(root, "add", "old.md")
    git(root, "commit", "-q", "-m", "old")
    for state, code in (("merged", 1), ("closed", 1), ("open", 0), ("issue", 0), ("error", 1)):
        out = run_all(root, {"Morrison-Lab/gha#24": state})
        assert out.returncode == code, (state, out.stdout, out.stderr)
        assert ("old.md:1: Morrison-Lab/gha#24" in out.stdout) == (state in ("merged", "closed"))
        assert "1 open-PR hedges examined" in out.stdout


def test_claims_open_wordings():
    def says(sentence):
        return mod.claims_open(sentence, "Morrison-Lab/ai-config", 7, "Morrison-Lab/ai-config")
    for text in ("#7 is not yet merged.", "#7 is still open.", "Once #7 merges, this holds.",
                 "Until it merges, #7 changes nothing.", "The check warns once #7 merges.",
                 "It ships in #7 (open as of 2026-12-02)."):
        assert says(text), text
    for text in ("#7 was not yet merged at the time this entry was written.",
                 "#7 was still open as of 2026-07-31.", "#7 merged on 2026-12-02.",
                 "#8 is still open, unlike the other.", "#7 adds the check. " + "x" * 120 + " it is open"):
        assert not says(text), text


def test_self_hedge_expires_on_merge(tmp_path):
    root = make_repo(tmp_path, "Unrelated.\n")
    (root / "old.md").write_text("Nothing checks this until #50 merges.\n", encoding="utf-8")
    git(root, "add", "old.md")
    assert "old.md,line=1::expires-on-merge" in run(root, {}, "--self", "50")
    assert "expires-on-merge" not in run(root, {}, "--self", "51")


def test_missing_number_fails(tmp_path):
    root = make_repo(tmp_path, "See ai-config#3439 and [#8](https://github.com/o/r/issues/8).\n")
    sf = tmp_path / "states.json"
    sf.write_text(json.dumps({"Morrison-Lab/ai-config#3439": "missing", "o/r#8": "issue"}),
                  encoding="utf-8")
    out = subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(root), "--base", "base",
         "--states-file", str(sf)], capture_output=True, text=True, encoding="utf-8")
    assert out.returncode == 1
    assert "missing: Morrison-Lab/ai-config#3439" in out.stdout
    assert "2 numbers looked up, 1 cited that do not exist" in out.stdout
    assert "0 unresolved" in out.stdout  # the link is o/r#8, never the default repository's #8


def test_cited_numbers_forms():
    def got(text):
        return mod.cited_numbers(text, "Morrison-Lab/ai-config")
    assert got("ai-config#1, gha#2, UCD-SERG/x.y#3 and #4.") == {
        ("Morrison-Lab/ai-config", 1), ("Morrison-Lab/gha", 2),
        ("UCD-SERG/x.y", 3), ("Morrison-Lab/ai-config", 4)}
    assert got("[gha#5](https://github.com/Morrison-Lab/gha/pull/5#issuecomment-9)") == {
        ("Morrison-Lab/gha", 5)}
    assert got("https://github.com/o/r/issues/6.") == {("o/r", 6)}
    for link in ("[#7](<https://github.com/o/r/issues/7>)", "[#7]: https://github.com/o/r/issues/7",
                 '[#7](https://github.com/o/r/issues/7 "title")'):
        assert got(link) == {("o/r", 7)}, link
    assert got("[#7][x], [#7] and [a section](#12)") == set()
    assert got("`#226`, \"#227\", [a section](page.html#12) and &#39;") == set()


def test_live_state():
    def answer(table):
        with mock.patch.object(mod, "gh_read", lambda path, jq: table[path]):
            return mod.live_state("o/r", 1)
    gone = ("", "gh: Not Found (HTTP 404)")
    assert answer({"repos/o/r/issues/1": ("merged", "")}) == "merged"
    assert answer({"repos/o/r/issues/1": gone, "repos/o/r": ("o/r", "")}) == "missing"
    assert answer({"repos/o/r/issues/1": gone, "repos/o/r": gone}) == "issue"
    deleted = ("", "gh: This issue was deleted (HTTP 410)")
    disabled = ("", "gh: Issues has been disabled in this repository. (HTTP 410)")
    assert answer({"repos/o/r/issues/1": deleted}) == "missing"
    limited = ("", "gh: You have exceeded a secondary rate limit. (HTTP 403)")
    for pull, expected in ((("merged", ""), "merged"), (gone, "issue"), (limited, "error")):
        assert answer({"repos/o/r/issues/1": disabled, "repos/o/r/pulls/1": pull}) == expected
    assert answer({"repos/o/r/issues/1": gone, "repos/o/r": limited}) == "error"
    blocked = ("", "gh: Resource not accessible by integration (HTTP 403)")
    assert answer({"repos/o/r/issues/1": gone, "repos/o/r": blocked}) == "issue"
    assert answer({"repos/o/r/issues/1": ("", "secondary rate limit (HTTP 403)")}) == "error"


if __name__ == "__main__":
    import tempfile
    import traceback

    failed = 0
    names = [n for n in sorted(globals()) if n.startswith("test_")]
    for name in names:
        fn = globals()[name]
        try:
            if fn.__code__.co_argcount:
                with tempfile.TemporaryDirectory() as d:
                    fn(Path(d))
            else:
                fn()
            print(f"ok   {name}")
        except Exception:
            failed += 1
            print(f"FAIL {name}")
            traceback.print_exc()
    print(f"\n{len(names) - failed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
