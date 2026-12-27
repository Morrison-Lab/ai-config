#!/usr/bin/env python3
"""Tests for hooks/no-second-pr-for-issue.py (ai-config#5714).

Run: python3 hooks/test-no-second-pr-for-issue.py [hook path]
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
        else os.path.join(HERE, "no-second-pr-for-issue.py"))
STUB = """#!/usr/bin/env python3
import json, os, sys
table = json.load(open(os.environ["GH_TABLE"], encoding="utf-8"))
if sys.argv[1] != "api" or sys.argv[2] not in table:
    sys.exit("no route for " + " ".join(sys.argv[1:]))
print(json.dumps(table[sys.argv[2]]))
"""


def table(body, ref="other", source="o/r"):
    return {"repos/o/r/pulls?state=open&per_page=100": [
        {"number": 14, "title": "Fix the grader", "body": body,
         "head": {"ref": ref, "repo": source and {"full_name": source}}}]}


API = "gh api repos/o/r/pulls -f title=T -f head=mine -f base=main -f body='{}'"
OPEN = table("Closes #13")

# name, command, the open PRs, whether the hook denies
CASES = [
    ("the case of ai-config#5714", API.format("Closes #13"), OPEN, True),
    ("another closing word on each side", API.format("Resolves #13"), table("fixes: #13"), True),
    ("the issue's address in the new body",
     API.format("Closes https://github.com/o/r/issues/13"), OPEN, True),
    ("the issue's full name, in another case", API.format("Closes O/R#13"), OPEN, True),
    ("a linked issue in the open PR", API.format("Closes #13"),
     table("Closes [#13](https://github.com/o/r/issues/13)"), True),
    ("one of several issues", API.format("Closes #12. Closes #13."), OPEN, True),
    ("an issue in another repository",
     API.format("Closes a/b#13"), table("Closes a/b#13"), True),
    ("gh pr create", "gh pr create -R o/r -H mine -t T -b 'Closes #13'", OPEN, True),
    ("gh pr create in a checkout", "gh pr create -t T -b 'Closes #13'", OPEN, True),
    ("a body that names another PR", API.format("Closes #13. Stacked on #15."), OPEN, True),
    ("a body that names the PR only in code",
     "gh pr create -R o/r -H mine -t T -b 'Closes #13. It printed `#14`.'", OPEN, True),
    ("a body whose number only starts the same", API.format("Closes #13. See #141."), OPEN, True),
    ("a PR of that number elsewhere", API.format("Closes #13. See a/b#14."), OPEN, True),
    ("a fork's PR from a branch of the same name", API.format("Closes #13"),
     table("Closes #13", "mine", "x/r"), True),
    ("a deleted fork's PR", API.format("Closes #13"), table("Closes #13", "mine", None), True),
    # None of these is a second PR for the same issue.
    ("a new body that quotes the words in a code span",
     "gh pr create -R o/r -H mine -t T -b 'It reads `Closes #13` now.'", OPEN, False),
    ("an open PR that quotes the words in a code span", API.format("Closes #13"),
     table("It reads `Closes #13` now."), False),
    ("another issue", API.format("Closes #12"), OPEN, False),
    ("the same number in another repository", API.format("Closes a/b#13"), OPEN, False),
    ("part of the issue", API.format("Part of #13"), OPEN, False),
    ("an open PR that only mentions it", API.format("Closes #13"), table("Part of #13"), False),
    ("an open PR that quotes the words in code", API.format("Closes #13"),
     table("Write `x`.\n\n```\nCloses #13\n```\n"), False),
    ("an open PR with no body", API.format("Closes #13"), table(None), False),
    ("the PR of the same branch", API.format("Closes #13"), table("Closes #13", "mine"), False),
    ("a stacked PR", API.format("Stacked on #14. Closes #13"), OPEN, False),
    ("a replacement, by address",
     API.format("Replaces https://github.com/o/r/pull/14. Closes #13"), OPEN, False),
    ("a replacement, by full name", API.format("Replaces o/r#14. Closes #13"), OPEN, False),
    ("a body the call does not show", "gh pr create -R o/r -H mine --fill", OPEN, False),
    ("a head on a fork", "gh pr create -R o/r -H someone:mine -b 'Closes #13'", OPEN, False),
    ("a read that fails", API.format("Closes #13"), {}, False),
    ("a command that opens no PR", "gh api repos/o/r/pulls", OPEN, False),
    ("a comment", "gh api repos/o/r/issues/7/comments -f body='Closes #13'", OPEN, False),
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
    return (json.loads(done.stdout)["hookSpecificOutput"] if done.stdout else {}), done.stderr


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
        body = os.path.join(tmp, "body.md")
        with open(body, "w", encoding="utf-8") as fh:
            fh.write("Closes #13\n")
        cases = CASES + [("a body file", f"gh api repos/o/r/pulls -f title=T -f head=mine "
                          f"-f base=main -F body=@{body}", OPEN, True)]
        results = [(name, run(tmp, answers, "Bash", {"command": command})[0]
                    .get("permissionDecision") == "deny", want)
                   for name, command, answers, want in cases]
        mcp = {"owner": "o", "repo": "r", "title": "T", "head": "mine", "base": "main",
               "body": "Closes #13"}
        out, _ = run(tmp, OPEN, "mcp__github__create_pull_request", mcp)
        text = out.get("permissionDecisionReason", "")
        _, unread = run(tmp, {}, "mcp__github__create_pull_request", mcp)
        results += [
            ("the MCP tool", out.get("permissionDecision") == "deny", True),
            ("the message names the PR, the issue and the title",
             "https://github.com/o/r/pull/14 closes o/r#13: Fix the grader" in text, True),
            ("a failed read says so on stderr", "passed unchecked" in unread, True)]
    for name, got, want in results:
        if got != want:
            failed += 1
            print(f"FAIL {name}: got {got}, want {want}")
    print(f"{len(results) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
