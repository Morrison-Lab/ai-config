"""Tests for scripts/check-pr-citations.py (ai-config#1445)."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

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
