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
from shell_fixtures import sh_path, write_fake_exe  # noqa: E402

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


CLAIM = "gh api repos/o/r/issues/13/comments -f body='{}'"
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
    # Claims (ai-config#7945).
    ("a claim on the issue", CLAIM.format("Claimed: working on this now."), OPEN, True),
    ("a claim in claim-pr's words", CLAIM.format(
        "Claude Code CLI (local session) is working on this. Please hold off until I am done."), OPEN, True),
    ("a bold claim with a method", "ALLOW_X=1 " + CLAIM.format("**Claiming** this.") + " -X POST", OPEN, True),
    ("a claim after another command", "echo x && " + CLAIM.format("Claimed."), OPEN, True),
    ("a claim by gh issue comment", "gh issue comment 13 -R o/r -b 'Claimed.'", OPEN, True),
    ("a claim with the repository first", "gh issue comment -R o/r 13 -b 'Claimed.'", OPEN, True),
    ("a claim by address", "gh issue comment https://github.com/o/r/issues/13 -b 'Claimed.'", OPEN, True),
    ("a claim in a checkout", "gh issue comment 13 -b 'Claimed.'", OPEN, True),
    ("a claim that names the PR", CLAIM.format("Claimed: working on this, to finish #14."), OPEN, False),
    ("a claim on another issue",
     "gh api repos/o/r/issues/7/comments -f body='Claimed: working on this now.'", OPEN, False),
    ("a claim that no open PR meets", CLAIM.format("Claimed."), table("Part of #13"), False),
    ("a comment that claims nothing", CLAIM.format("Releasing my claim."), OPEN, False),
    ("a claim that takes the issue", CLAIM.format("Taking this one."), OPEN, True),
    ("a claim with a dash", CLAIM.format("Claimed - working on this now."), OPEN, True),
    ("a claim that names its session", CLAIM.format("Claimed by session x; working on it."), OPEN, True),
    ("a repository joined to its flag", "gh issue comment 13 --repo=o/r -b 'Claimed.'", OPEN, True),
    ("another repository joined to its flag", "gh issue comment 13 --repo=a/b -b 'Claimed.'", OPEN, False),
    ("another repository joined to -R", "gh issue comment 13 -Ra/b -b 'Claimed.'", OPEN, False),
    ("another repository in GH_REPO", "GH_REPO=a/b gh issue comment 13 -b 'Claimed.'", OPEN, False),
    ("another folder", "cd ../b && gh issue comment 13 -b 'Claimed.'", OPEN, False),
    ("a comment about a claimed result", CLAIM.format("Claimed savings do not hold up."), OPEN, False),
    ("a joined flag before the number", "gh issue comment --repo=o/r 13 -b 'Claimed.'", OPEN, True),
    ("a claim whose text says cd", "gh issue comment 13 -b 'Claimed.\n\nSession worktree: /w/no-cd-x'", OPEN, True),
    ("a number that is the body", "gh issue comment -R o/r -b 'Claimed.' --body 13 7", OPEN, False),
    ("a claimed fix that fails", CLAIM.format("Claimed fix is not working on Windows."), OPEN, False),
    ("a claimed fix", CLAIM.format("Claiming this is fixed is premature: the test fails."), OPEN, False),
    ("a claimed figure", CLAIM.format("Claimed: 40% faster. Measured: 5%."), OPEN, False),
    ("a quoted claim", CLAIM.format("> Claimed: working on this now."), OPEN, False),
    ("a claim on one issue beside a comment on another", "gh api repos/o/r/issues/7/comments "
     "-f body='Claimed.' && " + CLAIM.format("See the log."), OPEN, False),
    ("a read of the comments", "gh api repos/o/r/issues/13/comments --jq length", OPEN, False),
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
        write_fake_exe(tmp, "gh", STUB)
        repo = os.path.join(tmp, "repo")
        subprocess.run(["git", "init", "-q", "-b", "mine", repo], check=True)
        subprocess.run(["git", "-C", repo, "remote", "add", "origin",
                        "https://github.com/o/r.git"], check=True)
        body = os.path.join(tmp, "body.md")
        with open(body, "w", encoding="utf-8") as fh:
            fh.write("Closes #13\n")
        claim = os.path.join(tmp, "claim.md")
        with open(claim, "w", encoding="utf-8") as fh:
            fh.write("Claimed: working on this now.\n")
        cases = CASES + [("a body file", f"gh api repos/o/r/pulls -f title=T -f head=mine "
                          f"-f base=main -F body=@{sh_path(body)}", OPEN, True),
                         ("a claim in a file", "gh api repos/o/r/issues/13/comments "
                          f"-F body=@{sh_path(claim)}", OPEN, True)]
        results = [(name, run(tmp, answers, "Bash", {"command": command})[0]
                    .get("permissionDecision") == "deny", want)
                   for name, command, answers, want in cases]
        mcp = {"owner": "o", "repo": "r", "title": "T", "head": "mine", "base": "main",
               "body": "Closes #13"}
        out, _ = run(tmp, OPEN, "mcp__github__create_pull_request", mcp)
        text = out.get("permissionDecisionReason", "")
        _, unread = run(tmp, {}, "mcp__github__create_pull_request", mcp)
        said, _ = run(tmp, OPEN, "mcp__github__add_issue_comment",
                      {"owner": "o", "repo": "r", "issue_number": 13, "body": "Claimed."})
        told = said.get("permissionDecisionReason", "")
        results += [
            ("a claim by the MCP tool", said.get("permissionDecision") == "deny", True),
            ("its message names the PR, and says what to do about a claim",
             "pull/14 closes o/r#13" in told and "name it by number in the claim" in told, True),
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
