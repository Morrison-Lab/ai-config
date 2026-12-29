"""Tests for the infra check that scripts/merge-infra-pr runs (ai-config#6656).

The wrapper decides a PR whose paths fall outside INFRA_PATH_PATTERNS by
calling the merge hook's own infra_grant_applies. These tests run the
wrapper's embedded Python against a stub hook, so they pin what the wrapper
adds around that call: changelog.d/ joins the hook's path list, every fetch
budget is raised, and the hook's answer is passed through unchanged.

The end-to-end cases run the whole wrapper with a stub `gh` that refuses
GraphQL, as the cloud proxy does (ai-config#7257), and a stub `git` whose
clone holds a stub hook and checker.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from findbash import native_bash  # noqa: E402
from shell_fixtures import write_fake_exe  # noqa: E402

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


HEAD = "a" * 40

# Answers `gh api` from pull.json through the real jq filter each call passes,
# logs every call, and refuses anything that is not REST.
STUB_GH = '''#!/usr/bin/env python3
import json, os, subprocess, sys
args = sys.argv[1:]
root = os.environ["STUB_ROOT"]
with open(os.path.join(root, "calls"), "a", encoding="utf-8") as fh:
    fh.write(" ".join(args) + "\\n")
if args[0] != "api" or "graphql" in args:
    sys.exit("HTTP 403: GraphQL is not available")
path = next(a for a in args if a.startswith("repos/"))
if path.endswith("/merge"):
    data = {"merged": True, "sha": "c" * 40}
elif path.endswith("/files"):
    data = json.load(open(os.path.join(root, "files.json"), encoding="utf-8"))
else:
    reads = os.path.join(root, "reads")
    n = os.path.getsize(reads) if os.path.exists(reads) else 0
    open(reads, "a", encoding="utf-8").write("x")
    pulls = json.load(open(os.path.join(root, "pulls.json"), encoding="utf-8"))
    data = pulls[min(n, len(pulls) - 1)]
sys.exit(subprocess.run(["jq", "-r", args[args.index("--jq") + 1]],
                        input=json.dumps(data), text=True, encoding="utf-8").returncode)
'''

STUB_GIT = '''#!/usr/bin/env python3
import os, sys
dest = sys.argv[-1]
os.makedirs(os.path.join(dest, "hooks"))
os.makedirs(os.path.join(dest, "scripts"))
with open(os.path.join(dest, "hooks", "no-unauthorized-merge.py"), "w", encoding="utf-8") as fh:
    fh.write("STANDING_MERGE_GRANT_REPOS = frozenset({'morrison-lab/gha'})")
with open(os.path.join(dest, "scripts", "check-pr-fully-clean.py"), "w", encoding="utf-8") as fh:
    fh.write("raise SystemExit(int(__import__('os').environ['STUB_CHECKER_EXIT']))")
'''


def pull(**over):
    data = {"state": "open", "draft": False, "head": {"sha": HEAD},
            "base": {"ref": "main", "repo": {"default_branch": "main"}}}
    return {**data, **over}


def run_wrapper(tmp_path, *pulls, extra=(), checker_exit=0, files=("README.md",)):
    """(exit code, stdout, stderr, logged gh calls) of the wrapper on gha#7."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in (("gh", STUB_GH), ("git", STUB_GIT)):
        write_fake_exe(bin_dir, name, body)
    (tmp_path / "pulls.json").write_text(json.dumps(pulls or (pull(),)), encoding="utf-8")
    (tmp_path / "files.json").write_text(
        json.dumps([{"filename": f} for f in files]), encoding="utf-8")
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
           "STUB_ROOT": str(tmp_path), "STUB_CHECKER_EXIT": str(checker_exit)}
    out = subprocess.run([native_bash(), WRAPPER.as_posix(), "gha", "7", *extra],
                         capture_output=True, text=True, encoding="utf-8", env=env, check=False)
    return out.returncode, out.stdout, out.stderr, (tmp_path / "calls").read_text(encoding="utf-8").splitlines()


def merges(calls):
    return [c for c in calls if "/merge" in c]


def test_merges_by_rest_pinned_to_the_head(tmp_path):
    code, out, err, calls = run_wrapper(tmp_path)
    assert code == 0, err
    assert len(merges(calls)) == 1
    assert merges(calls)[0].startswith(
        "api -X PUT repos/Morrison-Lab/gha/pulls/7/merge -f merge_method=merge "
        f"-f sha={HEAD} --jq ")
    assert "merged: true " + "c" * 40 in out
    assert all(c.startswith("api ") for c in calls)


def test_dry_run_merges_nothing(tmp_path):
    code, out, _, calls = run_wrapper(tmp_path, extra=("--dry-run",))
    assert code == 0 and "dry run" in out and not merges(calls)


def test_refusals_merge_nothing(tmp_path):
    cases = {
        "closed": ([pull(state="closed")], {}, "not open"),
        "draft": ([pull(draft=True)], {}, "is a draft"),
        "stacked": ([pull(base={"ref": "x", "repo": {"default_branch": "main"}})], {},
                    "not the default branch"),
        "no default": ([pull(base={"ref": "main", "repo": {}})], {}, "cannot read default branch"),
        "head moved": ([pull(), pull(head={"sha": "b" * 40})], {}, "head moved"),
        "not clean": ([pull()], {"checker_exit": 1}, "exited 1"),
        "canvas": ([pull()], {"files": ("canvas/x.md",)}, "Canvas"),
    }
    for name, (pulls, kwargs, message) in cases.items():
        root = tmp_path / name.replace(" ", "-")
        root.mkdir()
        code, _, err, calls = run_wrapper(root, *pulls, **kwargs)
        assert code == 2 and message in err and not merges(calls), (name, code, err)
