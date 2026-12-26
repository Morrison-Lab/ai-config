#!/usr/bin/env python3
"""Tests for hooks/no-preview-feedback-without-triage.py; optional arg: hook path."""
import json
import os
import subprocess
import sys
import tempfile

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-preview-feedback-without-triage.py")
POST = "mcp__hearthbot__post_message"
# The founding shape (lds#3507 review, 2026-12-01), as a hearthbot wake reaches the transcript.
WAKE = ('<wake reason="mention"><message from="human" id="cmsg_x">'
        "this figure has no alt text "
        "https://morrison-lab.github.io/lds/pr-preview/pr-3507/chapters/bias-variance.html#fig-tradeoff"
        "</message></wake>")
BAD = "On it. I'll add alt text to that figure on the PR's branch."
GOOD = "That figure is in scope for the PR, so I'll fix it on its branch."
SEPARATE = "That figure predates the PR, so I filed it as a separate issue and started a thread on it."


def user(text):
    return {"type": "user", "message": {"content": text}}


def posted(text):
    return {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": POST, "input": {"text": text}}]}}


def run(lines, text, tool=POST, env=None):
    with tempfile.TemporaryDirectory() as d:
        tp = os.path.join(d, "t.jsonl")
        with open(tp, "w", encoding="utf-8") as fh:
            fh.write("\n".join(json.dumps(x) for x in lines) + "\n")
        p = subprocess.run([sys.executable, HOOK], input=json.dumps(
            {"tool_name": tool, "tool_input": {"text": text}, "transcript_path": tp}),
            capture_output=True, text=True, timeout=20, env={**os.environ, **(env or {})})
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else {}
    return out.get("permissionDecision") == "deny"


CASES = [
    ("the founding reply denies", [user(WAKE)], BAD, True, {}),
    ("an in-scope reply passes", [user(WAKE)], GOOD, False, {}),
    ("a separate-issue reply passes", [user(WAKE)], SEPARATE, False, {}),
    ("a Triage line passes", [user(WAKE)], "Triage: 1 belongs here, 2 does not.\nOn it.", False, {}),
    ("unrelated to passes", [user(WAKE)], "That item is unrelated to the PR; filed it.", False, {}),
    ("a later reply after a triaged one passes", [user(WAKE), posted(GOOD)], BAD, False, {}),
    ("a second untriaged reply still denies", [user(WAKE), posted(BAD)], BAD, True, {}),
    ("triage only in a quote still denies", [user(WAKE)], "> in scope\n\nOn it.", True, {}),
    ("triage only in code still denies", [user(WAKE)], "On it (`in scope`).", True, {}),
    ("a message with no preview link passes", [user("the figure on the main site lacks alt text")], BAD, False, {}),
    ("a pull request link is no preview link (ai-config#6476)",
     [user("what's wrong with annotation gate in https://github.com/Morrison-Lab/lds/pull/3661?")],
     BAD, False, {}),
    ("a pull request link after an older preview message passes (ai-config#6476)",
     [user(WAKE), user("what about https://github.com/Morrison-Lab/lds/pull/3661?")], BAD, False, {}),
    ("a quoted preview link passes",
     [user("> https://x.github.io/lds/pr-preview/pr-1/a.html\n\nwhat is this?")], BAD, False, {}),
    ("a later plain message clears it", [user(WAKE), user("thanks")], BAD, False, {}),
    ("another tool passes", [user(WAKE)], BAD, False, {"tool": "mcp__hearthbot__react"}),
    ("the override passes", [user(WAKE)], BAD, False,
     {"env": {"ALLOW_PREVIEW_FEEDBACK_WITHOUT_TRIAGE": "1"}}),
]


def main():
    failed = 0
    for name, lines, text, want, kw in CASES:
        got = run(lines, text, **kw)
        if got != want:
            failed += 1
            print(f"FAIL: {name}: denied={got}, want {want}")
    p = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True, timeout=20)
    if p.returncode != 0 or p.stdout.strip():
        failed += 1
        print("FAIL: bad input must fail open")
    total = len(CASES) + 1
    print(f"{total - failed}/{total} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
