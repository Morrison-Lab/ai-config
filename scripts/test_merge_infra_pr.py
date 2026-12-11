"""Tests for the infra check that scripts/merge-infra-pr runs (ai-config#6656).

The wrapper decides a PR whose paths fall outside INFRA_PATH_PATTERNS by
calling the merge hook's own infra_grant_applies. These tests run the
wrapper's embedded Python against a stub hook, so they pin what the wrapper
adds around that call: changelog.d/ joins the hook's path list, every fetch
budget is raised, and the hook's answer is passed through unchanged.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

WRAPPER = Path(__file__).resolve().parent / "merge-infra-pr"

STUB_HOOK = '''
import re
INFRA_PATH_PATTERNS = (re.compile(r"\\.github/.+"),)
FETCH_BUDGET_S = 6.0
SPLIT_EXTRA_S = 3.0
OTHER_LIMIT = 4.0
def is_infra_path(path):
    return any(p.fullmatch(path) for p in INFRA_PATH_PATTERNS)
def infra_grant_applies(target, number, sha):
    print("budgets", FETCH_BUDGET_S, SPLIT_EXTRA_S, OTHER_LIMIT)
    print("changelog", is_infra_path("changelog.d/x.md"))
    print("args", target, number, sha)
    return sha == "a" * 40
'''


def verdict_script() -> str:
    """The Python body of the wrapper's `verdict=$(python3 -I -c '...'` call."""
    text = WRAPPER.read_text(encoding="utf-8")
    m = re.search(r"verdict=\$\(python3 -I -c '(.*?)'\s", text, re.S)
    assert m, "the wrapper's verdict call was not found"
    return m.group(1)


def run(tmp_path: Path, sha: str) -> list[str]:
    hook = tmp_path / "hook.py"
    hook.write_text(STUB_HOOK, encoding="utf-8")
    out = subprocess.run(
        [sys.executable, "-I", "-c", verdict_script(), str(hook), "Morrison-Lab/mcsg", "218", sha],
        capture_output=True, text=True, check=True,
    )
    return out.stdout.splitlines()


def test_yes_when_the_hook_grants(tmp_path):
    lines = run(tmp_path, "a" * 40)
    assert lines[-1] == "yes"
    assert "args Morrison-Lab/mcsg 218 " + "a" * 40 in lines


def test_no_when_the_hook_refuses(tmp_path):
    assert run(tmp_path, "b" * 40)[-1] == "no"


def test_changelog_fragments_count_as_infra_inside_the_hook(tmp_path):
    assert "changelog True" in run(tmp_path, "a" * 40)


def test_only_fetch_budgets_are_raised(tmp_path):
    assert "budgets 60.0 60.0 4.0" in run(tmp_path, "a" * 40)
