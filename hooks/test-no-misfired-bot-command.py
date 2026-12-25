#!/usr/bin/env python3
"""Tests for hooks/no-misfired-bot-command.py (ai-config#6438, ai-config#6421).

Run: python3 hooks/test-no-misfired-bot-command.py
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
HOOK = os.path.join(HERE, "no-misfired-bot-command.py")

# (name, body, what the refusal must hold, or None to pass)
CASES = [
    ("lds#3633: an answer that ends with the command", "Fixed both findings.\n\n/review", "`/review` line"),
    ("the command between paragraphs", "Fixed.\n/review\nThanks.", "`/review` line"),
    ("a blank line before the command", "\n/review", "`/review` line"),
    ("the command alone", "/review", None),
    ("the command first, then text", "/review\n\nFixed both findings.", None),
    ("the command first and last", "/review the fix\n\n/review", None),
    ("the command shown in a code span", "Post `/review` alone.", None),
    ("the command shown in a fence", "Post this:\n\n```\n/review\n```\n", None),
    ("the command in a quote", "> /review\n\nThat started no run.", None),
    ("a path that holds the word", "See docs/review and\n/reviewer too.", None),
    ("ai-config#6375: a name in a code span", "Finding: the gate tests for `@claude`.", "`@claude`"),
    ("a name in a fence", "```\nif: contains(body, '@jules')\n```", "`@jules`"),
    ("a name in a quote", "> @agy review\n\nThis woke it.", "`@agy`"),
    ("a name in a heading", "## Why the @claude review was skipped", "`@claude`"),
    ("a name in running text", "The @Antigravity run failed.", "`@antigravity`"),
    ("a name in an HTML comment", "Done.\n<!-- @claude -->", "`@claude`"),
    ("a longer name that begins with the bot's", "Thanks @claudette.", "@claude"),
    ("one bot called, another mentioned", "@claude review\n\nThe @jules run failed.", "`@jules`"),
    ("a call", "@claude review", None),
    ("a call after the answer", "Fixed both findings.\n\n@claude please check the second one.", None),
    ("a call that also quotes the name", "@claude the gate tests for `@claude`.", None),
    ("the name without its at-sign", "The Claude reviewer was skipped.", None),
    ("another account", "Thanks @dem-extra1.", None),
]


def run(tool, tool_input, cwd=HERE):
    """The hook's deny reason for one call, or None."""
    done = subprocess.run(
        [sys.executable, "-X", "utf8", HOOK], encoding="utf-8", capture_output=True, check=True,
        input=json.dumps({"tool_name": tool, "tool_input": tool_input, "cwd": cwd}))
    if not done.stdout:
        return None
    out = json.loads(done.stdout)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny"
    return out["permissionDecisionReason"]


def main():
    wrong = 0

    def check(name, ok):
        nonlocal wrong
        print(f"{'ok  ' if ok else 'FAIL'} {name}")
        wrong += not ok

    for name, body, expected in CASES:
        reason = run("mcp__github__add_issue_comment", {"body": body})
        check(name, reason is None if expected is None else expected in (reason or ""))

    bad = "The @claude run failed."
    api = "gh api repos/o/r/issues/5/comments"
    check("gh api -f body", run("Bash", {"command": f"{api} -f body='{bad}'"}))
    check("gh pr comment", run("Bash", {"command": f"gh pr comment 5 --body '{bad}'"}))
    check("an issue body is not a comment",
          run("Bash", {"command": f"gh api repos/o/r/issues -f title=x -f body='{bad}'"}) is None)
    check("another tool", run("Write", {"content": bad}) is None)
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, "b.md"), "w", encoding="utf-8") as fh:
            fh.write("Fixed.\n\n/review\n")
        check("-F body=@file", run("Bash", {"command": f"{api} -F body=@b.md"}, cwd=tmp))
        check("a file not written yet passes",
              run("Bash", {"command": f"{api} -F body=@none.md"}, cwd=tmp) is None)

    print(f"{'FAILED' if wrong else 'passed'}: {wrong} wrong")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
