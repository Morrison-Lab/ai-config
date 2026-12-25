#!/usr/bin/env python3
"""Tests for hooks/warn-link-target-nonexistence.py (ai-config#6560).

Run: python3 hooks/test-warn-link-target-nonexistence.py [hooks/warn-link-target-nonexistence.py]
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
HOOK = os.path.realpath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(
    HERE, "warn-link-target-nonexistence.py")
POST = "mcp__hearthbot__post_message"
# The claim in the issue that Ezra questioned, in the words it used.
INCIDENT = "Two mds links point at mcs ids that never existed."
NAMED = "The id `def-numerator` does not exist in mcs."
failures = []


def run(tool, tool_input, commands=(), cwd=None):
    """`commands` holds earlier Bash commands, or (tool name, input) for another tool."""
    with tempfile.TemporaryDirectory() as root:
        transcript = os.path.join(root, "t.jsonl")
        with open(transcript, "w", encoding="utf-8") as fh:
            for call in commands:
                name, given = call if isinstance(call, tuple) else ("Bash", {"command": call})
                fh.write(json.dumps({"type": "assistant", "message": {"content": [
                    {"type": "tool_use", "name": name, "input": given}]}}) + "\n")
        payload = {"tool_name": tool, "tool_input": tool_input, "cwd": cwd or root,
                   "transcript_path": transcript}
        done = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True,
                              text=True, encoding="utf-8", timeout=30)
    if done.returncode or done.stderr:
        failures.append(f"hook exit {done.returncode}: {done.stderr}")
    return bool(done.stdout) and "additionalContext" in json.loads(done.stdout)["hookSpecificOutput"]


def check(label, got, want):
    print(f"  {'ok  ' if got == want else 'FAIL'}   {label}")
    if got != want:
        failures.append(label)


def post(text, commands=()):
    return run(POST, {"text": text}, commands)


def main():
    check("the incident's sentence", post(INCIDENT), True)
    check("an id named by its label", post(NAMED), True)
    check("a page anchor", post("`number-systems.html#numerator` is not defined anywhere."), True)
    check("a claim wrapped over two lines", post("The link target\ndoes not exist."), True)
    check("a history search for that id", post(NAMED, ["git -C mds log --all -S 'def-numerator'"]), False)
    check("a history search for another id", post(NAMED, ["git log --all -S 'def-mean'"]), True)
    both = "`def-numerator` and `def-integer` do not exist in mcs."
    check("two ids, each searched on its own",
          post(both, ["git log --all -S def-numerator", "git log --all -S def-integer"]), False)
    check("two ids, one searched", post(both, ["git log --all -S def-numerator"]), True)
    check("a search of the current files only", post(NAMED, ["grep -rn def-numerator ."]), True)
    check("any history search, when no id is named", post(INCIDENT, ["git log --all -Sdef-numerator"]), False)

    for label, text in (
        ("a target that exists", "The link target `def-mean` is in mds."),
        ("another thing that does not exist", "The file does not exist, so the check is skipped."),
        ("a commit missing from the clone", "Commit 3f2a91c does not exist in this clone."),
        ("a commit that exists", "Commit 3f2a91c is on main."),
        ("a number that is not a SHA", "Run 51703179372 does not exist."),
        ("a run id with no link", "That run id does not exist."),
        ("the words in different sentences", "I fixed the anchor. The old file does not exist."),
        ("quoted output in a fence", "The check said:\n\n```\nlink target def-mean does not exist\n```\n"),
    ):
        check(f"{label}: silent", post(text), False)

    # ai-config#3666: the three claims in the issue rested on local object queries.
    full = "341873f9c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6"
    gone = "`341873f9` does not exist in the repo at all."
    check("a commit called nonexistent", post(gone), True)
    check("a commit called made up", post("The SHA 341873f9 was fabricated."), True)
    check("local object queries only", post(gone, ["git cat-file -t 341873f9", "git log --all | grep 341873f9"]), True)
    check("a forge lookup of the full SHA", post(gone, [f"gh api repos/o/r/commits/{full}"]), False)
    check("a forge lookup of another SHA", post(gone, ["gh api repos/o/r/commits/99aa88bb"]), True)
    check("a fetch of the SHA", post(gone, [f"git -C r fetch origin {full}"]), False)
    check("a GitHub MCP lookup", post(gone, [("mcp__github__get_commit", {"sha": full})]), False)
    check("a lookup through a renamed GitHub server",
          post(gone, [("mcp__github-local__get_commit", {"sha": full})]), False)
    check("two SHAs, one looked up", post("341873f9 and 99aa88bb do not exist.",
                                          [f"gh api repos/o/r/commits/{full}"]), True)

    with tempfile.TemporaryDirectory() as root:
        with open(os.path.join(root, "body.md"), "w", encoding="utf-8") as fh:
            fh.write(INCIDENT)
        for label, command, want in (
            ("gh issue create", "gh issue create -t x --body-file body.md", True),
            ("gh api, a new issue", "gh api repos/o/r/issues -f title=x -F body=@body.md", True),
            ("gh api, a comment", "gh api repos/o/r/issues/5/comments -F body=@body.md", True),
            ("a commit message", "git commit -F body.md", False),
            ("a search for the words", "grep -rn 'link ids that never existed' .", False),
        ):
            check(label, run("Bash", {"command": command}, cwd=root), want)
    check("a GitHub MCP issue", run("mcp__github__issue_write", {"method": "create", "body": INCIDENT}), True)

    done = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True,
                          encoding="utf-8")
    check("bad input: silent, and says so", (done.returncode, done.stdout, bool(done.stderr)), (0, "", True))
    print("\n".join(failures) or "\nall passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
