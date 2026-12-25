#!/usr/bin/env python3
"""Tests for hooks/warn-github-math-macro.py (ai-config#3366).

A detector that never ran would pass every silent case, so the run fails
unless the hook also warned on each body in WARNS.

Run: python3 hooks/test-warn-github-math-macro.py [hook path]
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
HOOK = (os.path.realpath(sys.argv[1]) if len(sys.argv) > 1
        else os.path.join(HERE, "warn-github-math-macro.py"))
BAD = r"The density $\operatorname{p}(y)$ is known."

WARNS = [
    ("serocalculator#679: inline math", BAD),
    ("display math over several lines", "So\n\n$$\n\\operatorname{p}(y) = 1\n$$\n"),
    ("the starred form", r"$\operatorname*{argmax} f$"),
    ("a math fence", "```math\n\\operatorname{p}(y)\n```\n"),
    ("GitHub's backticked inline math", r"So $`\operatorname{p}(y)`$ holds."),
    ("a math fence in a list item", "- So\n\n    ```math\n    \\operatorname{p}(y)\n    ```\n"),
    ("a math fence after a code fence",
     "~~~\nx\n~~~\n```math\n\\operatorname{p}(y)\n```\n"),
    ("math after a code span that names the macro", "Not `\\operatorname`:\n\n" + BAD),
]
SILENT = [
    ("the macro in a code span", r"GitHub refuses `$\operatorname{p}(y)$` in math."),
    ("the macro in a code fence", "```tex\n$\\operatorname{p}(y)$\n```\n"),
    ("a math fence shown in a longer fence",
     "````markdown\n```math\n\\operatorname{p}(y)\n```\n````\n"),
    ("a math fence shown in a tilde fence", "~~~\n```math\n\\operatorname{p}(y)\n```\n~~~\n"),
    ("backticked math in a code fence", "```\n$`\\operatorname{p}(y)`$\n```\n"),
    ("backticked math in a double-backtick span", r"Not `` $`\operatorname{p}(y)`$ `` here."),
    ("the macro outside math", r"The macro \operatorname is refused."),
    ("plain math", "The density $p(y)$ is known."),
    ("a longer name", r"$\operatornamewithlimits{p}$"),
]


def run(tool, tool_input, cwd=HERE):
    """The hook's note for one call, or None."""
    done = subprocess.run(
        [sys.executable, "-X", "utf8", HOOK], encoding="utf-8", capture_output=True, check=True,
        input=json.dumps({"tool_name": tool, "tool_input": tool_input, "cwd": cwd}))
    if done.stderr:
        return "stderr: " + done.stderr
    if not done.stdout:
        return None
    out = json.loads(done.stdout)["hookSpecificOutput"]
    assert "permissionDecision" not in out
    return out["additionalContext"]


def main():
    wrong = 0

    def check(name, got, warned):
        nonlocal wrong
        ok = ("[hook: warn-github-math-macro]" in got) if warned and got else (got is None) != warned
        print(f"{'ok  ' if ok else 'FAIL'} {name}")
        wrong += not ok

    for name, body in WARNS:
        check(name, run("mcp__github__add_issue_comment", {"body": body}), True)
    for name, body in SILENT:
        check(name, run("mcp__github__add_issue_comment", {"body": body}), False)

    repo = "gh api repos/o/r"
    for name, tool, tool_input, warned in [
        ("a new issue over MCP", "mcp__github__issue_write", {"body": BAD}, True),
        ("a new pull request over MCP", "mcp__github__create_pull_request", {"body": BAD}, True),
        ("a server under another name", "mcp__github-local__add_issue_comment", {"body": BAD}, True),
        ("a file read over MCP", "mcp__github__get_file_contents", {"body": BAD}, False),
        ("a comment with gh api", "Bash", {"command": f"{repo}/issues/5/comments -f body='{BAD}'"}, True),
        ("a new issue with gh api", "Bash", {"command": f"{repo}/issues -f title=x -f body='{BAD}'"}, True),
        ("a body edit with gh api", "Bash", {"command": f"{repo}/pulls/5 -X PATCH -f body='{BAD}'"}, True),
        ("gh pr create", "Bash", {"command": f"gh pr create --title x --body '{BAD}'"}, True),
        ("gh pr comment", "Bash", {"command": f"gh pr comment 5 --body '{BAD}'"}, True),
        ("gh issue comment", "Bash", {"command": f"gh issue comment 5 --body '{BAD}'"}, True),
        ("gh pr review", "Bash", {"command": f"gh pr review 5 --comment --body '{BAD}'"}, True),
        ("gh issue edit", "Bash", {"command": f"gh issue edit 5 --body '{BAD}'"}, True),
        ("a commit message", "Bash", {"command": f"git commit -m '{BAD}'"}, False),
        ("a file write", "Write", {"content": BAD}, False),
    ]:
        check(name, run(tool, tool_input), warned)
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, "b.md"), "w", encoding="utf-8") as fh:
            fh.write(BAD)
        check("a body file", run("Bash", {"command": f"{repo}/issues -F body=@b.md"}, tmp), True)

    print(f"{'FAILED' if wrong else 'passed'}: {wrong} wrong")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
