#!/usr/bin/env python3
"""Tests for hooks/no-start-on-file-only-issue.py (ai-config#7767).

Run: python3 hooks/test-no-start-on-file-only-issue.py [hook path]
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
        else os.path.join(HERE, "no-start-on-file-only-issue.py"))
STUB = """#!/usr/bin/env python3
import json, os, sys
table = json.load(open(os.environ["GH_TABLE"], encoding="utf-8"))
if sys.argv[1] != "api" or sys.argv[2] not in table:
    sys.exit("no route for " + " ".join(sys.argv[1:]))
print(json.dumps(table[sys.argv[2]]))
"""


def issue(title, *labels):
    return {"title": title, "labels": [{"name": name} for name in labels]}


TABLE = {"repos/Morrison-Lab/rme/issues/2116": issue("Move figures to the shared theme", "P3", "file-only"),
         "repos/Morrison-Lab/rme/issues/20": issue("Set a global theme", "P3"),
         "repos/Morrison-Lab/rme/issues/9": dict(issue("A pull request", "file-only"), pull_request={})}
API = "gh api repos/Morrison-Lab/rme/pulls -f title=T -f head=mine -f base=main -f body='{}'"
URL = "https://github.com/Morrison-Lab/rme/issues/2116"
# The line that all eight PRs of 2026-12-29 carried.
REAL = ("Part of [Morrison-Lab/rme#2116](https://github.com/Morrison-Lab/rme/issues/2116) and "
        "[Morrison-Lab/rme#20](https://github.com/Morrison-Lab/rme/issues/20).")

# name, PR body, whether the hook denies
BODIES = [
    ("the line of the eight PRs", REAL, True),
    ("the held issue named second", "Part of #20 and #2116.", True),
    ("a closing keyword", "Closes #2116", True),
    ("other words for the same claim", "Completes the plan in #2116", True),
    ("bold words", "**Part of:** #2116", True),
    ("a bold reference", "Part of **#2116**", True),
    ("the short name", "Part of rme#2116", True),
    ("the full name", "Part of Morrison-Lab/rme#2116", True),
    ("the address", f"Addresses {URL}", True),
    ("a related address in angle brackets", f"Related to <{URL}>", False),
    ("related issues after a comma", "Related to #20, #2116", False),
    ("an issue with no such label", "Closes #20", False),
    ("a related issue", "Related to #2116", False),
    ("a related issue in bold", "**Related to:** #2116", False),
    ("a related issue as a link", f"Related to [rme#2116]({URL}).", False),
    ("two related issues", "Related to #20 and #2116.", False),
    ("a related issue that the PR also does", "Related to #2116. Implements #2116.", True),
    ("another issue is the related one", "Related to #20. Part of #2116.", True),
    ("an issue called not related", "Not related to #2116, but it moves the figures.", True),
    ("the words in code", "It read `Part of #2116`.", False),
    ("a code block that never closes", "Output:\n\n```\nPart of #2116\n", False),
    ("an HTML comment", "<!-- Closes #2116 --> Fix a typo.", False),
    ("a quoted line", "> Part of #2116\n\nFix a typo.", False),
    ("the claim after a quoted line", "> a note\n\nPart of #2116", True),
    ("a number that only starts the same", "Closes #20, unlike #21160", False),
    ("no issue", "Fix a typo.", False),
    ("a pull request that has the label", "Follows #9", False),
    ("an issue that cannot be read", "Closes #7", False),
    ("a held issue after one that cannot be read", "Closes #7. Part of #2116.", True),
]
START, SEND = "mcp__hearthbot__start_thread", "mcp__hearthbot__message_thread"
QUEUE = "; Starts-now: nothing open outranks or ties it -- I listed every open issue"
# name, tool, text, whether the hook denies
THREADS = [
    ("a start from the backlog", START, f"Intake: backlog -- {URL}, P3{QUEUE}", True),
    ("a start by short name", START, f"Intake: backlog -- rme#2116, P3{QUEUE}", True),
    ("a bold label", START, f"**Intake:** backlog -- {URL}, P3{QUEUE}", True),
    ("new work by message", SEND, f"Intake: backlog -- {URL}, P3{QUEUE}\nWhy-not-new-thread: x", True),
    ("a start with the priority first", START, f"Intake: backlog -- P3, rme#2116{QUEUE}", True),
    ("another issue", START, f"Intake: backlog -- rme#20, P3{QUEUE}", False),
    ("a note that gives no work", SEND, f"Intake: backlog -- {URL}, P3\nNo-new-work: a status note", False),
    ("a start that also says no new work", START, f"Intake: backlog -- {URL}, P3{QUEUE}\nNo-new-work: x", True),
    ("a bare number", START, f"Intake: backlog -- #2116, P3{QUEUE}", True),
    ("the issue just filed", START,
     f"Intake: accurate -- 85 files set a local theme; Filed: {URL}; Priority: P3{QUEUE}", True),
    ("a new concern whose evidence cites it", START,
     f"Intake: accurate -- the sweep of {URL} started from it; Filed: rme#20; Priority: P1", False),
    ("a backlog note after the priority", START,
     f"Intake: backlog -- rme#20, P3 (split from rme#2116){QUEUE}", False),
    ("an ask that is no issue", START, f"Intake: not an issue -- summarize {URL} for Ezra", False),
    ("no intake line", START, f"Read {URL}", False),
]


def run(tmp, tool, tool_input, cwd="repo"):
    env = dict(os.environ, GH_TABLE=os.path.join(tmp, "table.json"),
               PATH=tmp + os.pathsep + os.environ["PATH"])
    done = subprocess.run([sys.executable, HOOK], env=env, capture_output=True, encoding="utf-8",
                          input=json.dumps({"tool_name": tool, "tool_input": tool_input,
                                            "cwd": os.path.join(tmp, cwd)}))
    assert done.returncode == 0, done.stderr
    return (json.loads(done.stdout)["hookSpecificOutput"] if done.stdout else {}), done.stderr


def main():
    failed = 0
    with tempfile.TemporaryDirectory() as tmp:
        write_fake_exe(tmp, "gh", STUB)
        with open(os.path.join(tmp, "table.json"), "w", encoding="utf-8") as fh:
            json.dump(TABLE, fh)
        repo = os.path.join(tmp, "repo")
        subprocess.run(["git", "init", "-q", "-b", "mine", repo], check=True)
        subprocess.run(["git", "-C", repo, "remote", "add", "origin",
                        "https://github.com/Morrison-Lab/rme.git"], check=True)
        body = os.path.join(tmp, "body.md")
        with open(body, "w", encoding="utf-8") as fh:
            fh.write(REAL + "\n")

        def denies(tool, tool_input):
            return run(tmp, tool, tool_input)[0].get("permissionDecision") == "deny"

        def bash(command):
            return denies("Bash", {"command": command})

        mcp = {"owner": "Morrison-Lab", "repo": "rme", "title": "T", "head": "mine", "base": "main"}
        create = "mcp__github__create_pull_request"
        results = [(name, bash(API.format(text)), want) for name, text, want in BODIES]
        results += [(name, denies(tool, {"instructions": text}), want)
                    for name, tool, text, want in THREADS]
        text = run(tmp, create, dict(mcp, body=REAL))[0].get("permissionDecisionReason", "")
        _, unread = run(tmp, create, dict(mcp, body="Closes #7"))
        results += [
            ("a body file", bash("gh api repos/Morrison-Lab/rme/pulls -f title=T -f head=mine "
                                 f"-f base=main -F body=@{sh_path(body)}"), True),
            ("gh pr create in a checkout", bash("gh pr create -t T -b 'Closes #2116'"), True),
            ("the title of the GitHub tool", denies(create, dict(mcp, title="Fix #2116", body="A typo.")), True),
            ("the Copilot tool", denies(create + "_with_copilot", {
                "owner": "Morrison-Lab", "repo": "rme", "title": "T",
                "problem_statement": "Do #2116"}), True),
            ("a start outside a checkout", bool(run(tmp, START, {
                "instructions": f"Intake: backlog -- {URL}, P3"}, cwd="")[0]), True),
            ("a comment opens no PR",
             bash("gh api repos/Morrison-Lab/rme/issues/20/comments -f body='Part of #2116'"), False),
            ("the message names the issue and its title",
             f"- {URL}: Move figures to the shared theme" in text, True),
            ("the message names no other issue", "issues/20:" in text, False),
            ("a failed read says so on stderr", "rme#7 unchecked" in unread, True)]
    for name, got, want in results:
        if got != want:
            failed += 1
            print(f"FAIL {name}: got {got}, want {want}")
    print(f"{len(results) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
