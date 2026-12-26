#!/usr/bin/env python3
"""Tests for hooks/warn-ready-stacked-pr.py (ai-config#7111).

Run: python3 hooks/test-warn-ready-stacked-pr.py [hooks/warn-ready-stacked-pr.py]
"""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "warn-ready-stacked-pr.py")


def run(payload):
    """(the warning or None, stderr) of one hook run."""
    p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                       capture_output=True, encoding="utf-8", timeout=20)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else {}
    assert "permissionDecision" not in out, "the hook must only warn"
    return out.get("additionalContext"), p.stderr


def bash(command, **extra):
    return {"tool_name": "Bash", "tool_input": {"command": command}, **extra}


def mcp(tool="mcp__github__create_pull_request", **fields):
    return {"tool_name": tool, "tool_input": {"title": "t", "head": "h", **fields}}


API = "gh api repos/o/r/pulls -f title=t -f head=h "
CASES = [
    # (name, payload, the base the warning names or None)
    ("gh pr create --base", bash("gh pr create --base feat-a --title t --body b"), "feat-a"),
    ("gh pr new, --base=", bash("gh pr new --base=feat-a -t t -b b"), "feat-a"),
    ("-B with a space", bash("gh pr create -B feat-a -t t -b b"), "feat-a"),
    ("-B attached", bash("gh pr create -Bfeat-a -t t -b b"), "feat-a"),
    ("after another command", bash("git push -u origin h && gh pr create -B feat-a -f"), "feat-a"),
    ("the title mentions a draft", bash('gh pr create -B feat-a -t "--draft" -b b'), "feat-a"),
    ("an explicit --draft=false", bash("gh pr create -B feat-a --draft=false -f"), "feat-a"),
    ("-d=false", bash("gh pr create -d=false -B feat-a -f"), "feat-a"),
    ("gh api", bash(API + "-f base=feat-a"), "feat-a"),
    ("gh api with a slash in the branch", bash(API + "-f base=claude/x-1"), "claude/x-1"),
    ("gh api, draft=false", bash(API + "-f base=feat-a -F draft=false"), "feat-a"),
    ("gh api, refs/heads/", bash(API + "-f base=refs/heads/feat-a"), "feat-a"),
    ("mcp", mcp(base="feat-a"), "feat-a"),
    ("mcp under another server name", mcp("mcp__github_lab__create_pull_request", base="feat-a"), "feat-a"),
    ("mcp, draft false", mcp(base="feat-a", draft=False), "feat-a"),
    ("only the second PR is stacked", bash(
        "gh pr create -B main -f; gh pr create -B feat-a -f"), "feat-a"),

    ("--draft", bash("gh pr create --draft --base feat-a -t t -b b"), None),
    ("-d", bash("gh pr create -d -B feat-a -f"), None),
    ("-d in a cluster", bash("gh pr create -fd -B feat-a"), None),
    ("-d in a cluster that takes a value", bash("gh pr create -dB feat-a -f"), None),
    ("-d=true", bash("gh pr create -d=true -B feat-a -f"), None),
    ("gh api -F draft=true", bash(API + "-f base=feat-a -F draft=true"), None),
    ("mcp draft", mcp(base="feat-a", draft=True), None),
    ("base main", bash("gh pr create --base main -t t -b b"), None),
    ("base master", bash(API + "-f base=master"), None),
    ("mcp base main", mcp(base="main"), None),
    ("no base", bash("gh pr create -t t -b b"), None),
    ("mcp no base", mcp(), None),
    ("a base in a variable", bash('gh pr create --base "$BASE" -f'), None),
    ("listing PRs by base", bash("gh api -X GET repos/o/r/pulls -f base=feat-a"), None),
    ("editing a PR", bash("gh api -X PATCH repos/o/r/pulls/3 -f base=feat-a"), None),
    ("quoted in a commit message", bash("git commit -m 'gh pr create --base feat-a'"), None),
    ("another tool", {"tool_name": "Read", "tool_input": {"file_path": "/x"}}, None),
    ("an unbalanced quote", bash("gh pr create --base feat-a --title 'x"), None),
]

wrong = 0


def check(name, ok, detail=""):
    global wrong
    wrong += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}{'' if ok else f': {detail}'}")


for name, payload, base in CASES:
    note, _ = run(payload)
    check(name, (f"against `{base}`" in note) if base and note else note is None and base is None, note)

with tempfile.TemporaryDirectory() as repo:
    git = ["git", "-C", repo]
    subprocess.run(["git", "init", "-q", "-b", "main", repo], check=True)
    subprocess.run([*git, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/develop"], check=True)
    check("the checkout's own default branch", run(bash("gh pr create -B develop -f", cwd=repo))[0] is None)
    check("another branch in that checkout", bool(run(bash("gh pr create -B feat-a -f", cwd=repo))[0]))

note, err = run({"tool_name": "Bash", "tool_input": {"command": "gh pr create -B feat-a -f"}, "cwd": ["/x"]})
check("trouble fails open and says so", note is None and "not checked" in err, (note, err))

print(f"\n{wrong} wrong")
sys.exit(1 if wrong else 0)
