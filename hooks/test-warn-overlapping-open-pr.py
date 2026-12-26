#!/usr/bin/env python3
"""Tests for hooks/warn-overlapping-open-pr.py (ai-config#7439, #7248).

Run: python3 hooks/test-warn-overlapping-open-pr.py [hook path]
A stub `gh` on PATH answers from a table, so no case reaches GitHub.
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()
HOOK = (os.path.realpath(sys.argv[1]) if len(sys.argv) > 1
        else os.path.join(HERE, "warn-overlapping-open-pr.py"))
STUB = """#!/usr/bin/env python3
import json, os, sys
table = json.load(open(os.environ["GH_TABLE"], encoding="utf-8"))
if sys.argv[2] not in table:
    sys.exit("no route for " + sys.argv[2])
print(json.dumps(table[sys.argv[2]]))
"""
R = "repos/o/r"


def files(*names):
    return [{"filename": name} for name in names]


def pull(number, ref="other", title="Use Fable without asking"):
    return {"number": number, "title": title, "head": {"ref": ref}}


def table(ours, theirs, ref="other", base="main"):
    return {R: {"default_branch": "main"},
            f"{R}/compare/{base}...mine": {"files": files(*ours)},
            f"{R}/pulls?state=open&per_page=100": [pull(7, ref)],
            f"{R}/pulls/7/files?per_page=100": files(*theirs)}


API = "gh api repos/o/r/pulls -f title=T -f head=mine -f base=main -f body='{}'"
SAME = table(["a", "b", "c"], ["a", "b", "c"])
MOST = table(["a", "b", "c", "d"], ["a", "b", "c", "e"])  # 3 of 5
FEW = table(["a", "b", "c"], ["a", "b", "d"])  # 2 of 4

# name, command, the stub's answers, whether the hook warns
CASES = [
    ("the same files", API.format("Fix."), SAME, True),
    ("60% of the files", API.format("Fix."), MOST, True),
    ("half of the files", API.format("Fix."), FEW, False),
    ("no file in common", API.format("Fix."), table(["a"], ["b"]), False),
    ("a branch with no change yet", API.format("Fix."), table([], ["b"]), False),
    ("the PR of the same branch", API.format("Fix."), table(["a"], ["a"], ref="mine"), False),
    ("a body that names the other PR", API.format("Stacked on #7."), SAME, False),
    ("a body that links the other PR",
     API.format("After https://github.com/o/r/pull/7 merges."), SAME, False),
    ("a body that names a longer number", API.format("Fixes #71."), SAME, True),
    ("gh pr create", "gh pr create -R o/r -B main -H mine -t T -b Fix.", SAME, True),
    ("gh pr create with no base", "gh pr create -R o/r --head mine --fill", SAME, True),
    ("gh pr create in a checkout", "gh pr create --fill", SAME, True),
    ("a head on a fork", "gh pr create -R o/r -H someone:mine --fill", SAME, False),
    ("a head with the owner's name", "gh pr create -R o/r -H o:mine --fill", SAME, True),
    ("a stacked PR's own base", API.format("Fix.").replace("base=main", "base=below"),
     table(["a"], ["b"], base="below"), False),
    ("a read that fails", API.format("Fix."), {}, False),
    ("a command that opens no PR", "gh api repos/o/r/pulls", SAME, False),
    ("a comment on a PR", "gh api repos/o/r/issues/7/comments -f body=hi", SAME, False),
]


def run(tmp, answers, tool, tool_input):
    path = os.path.join(tmp, "table.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(answers, fh)
    env = dict(os.environ, GH_TABLE=path, PATH=tmp + os.pathsep + os.environ["PATH"])
    done = subprocess.run([sys.executable, HOOK], env=env, capture_output=True, encoding="utf-8",
                          input=json.dumps({"tool_name": tool, "tool_input": tool_input,
                                            "cwd": os.path.join(tmp, "repo")}))
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)["hookSpecificOutput"] if done.stdout else {}


def main():
    failed = 0
    with tempfile.TemporaryDirectory() as tmp:
        stub = os.path.join(tmp, "gh")
        with open(stub, "w", encoding="utf-8") as fh:
            fh.write(STUB)
        os.chmod(stub, 0o755)
        repo = os.path.join(tmp, "repo")
        subprocess.run(["git", "init", "-q", "-b", "mine", repo], check=True)
        subprocess.run(["git", "-C", repo, "remote", "add", "origin",
                        "https://github.com/o/r.git"], check=True)
        results = [(name, bool(run(tmp, answers, "Bash", {"command": command})), want)
                   for name, command, answers, want in CASES]
        mcp = {"owner": "o", "repo": "r", "title": "T", "head": "mine", "base": "main", "body": "Fix."}
        out = run(tmp, SAME, "mcp__github__create_pull_request", mcp)
        text = out.get("additionalContext", "")
        results += [
            ("the MCP tool", bool(out), True),
            ("the note names the PR, its title and the share",
             "https://github.com/o/r/pull/7 (100% of the files): Use Fable" in text, True),
            ("it never denies", "permissionDecision" in out, False),
            ("too many open PRs", bool(run(tmp, dict(SAME, **{
                f"{R}/pulls?state=open&per_page=100": [pull(n) for n in range(7, 60)]}),
                "Bash", {"command": API.format("Fix.")})), False)]
    for name, got, want in results:
        if got != want:
            failed += 1
        print(f"{'ok' if got == want else 'FAIL'}: {name}")
    print(f"{len(results) - failed}/{len(results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
