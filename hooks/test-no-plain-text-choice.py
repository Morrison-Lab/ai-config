#!/usr/bin/env python3
"""Tests for hooks/no-plain-text-choice.py (ai-config#5826).

Run: python3 hooks/test-no-plain-text-choice.py
"""
import importlib.util
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
SCRIPT = os.path.join(HERE, "no-plain-text-choice.py")
spec = importlib.util.spec_from_file_location("hook", SCRIPT)
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)

POST = "mcp__hearthbot__post_message"

# (name, text, should_deny)
CASES = [
    ("start now or file is left to its own hook", "Should I start it now or file an issue?", False),
    ("lettered list", "Which one?\n(a) Keep the cap\n(b) Remove the cap", True),
    ("numbered list", "Which do you prefer?\n1. Hook\n2. Memory", True),
    ("bulleted letters", "Pick one?\n- A) Hook\n- B) Memory", True),
    ("option labels", "Option A is a hook. Option B is a memory. Which do you want?", True),
    ("results list then yes/no question", "Status: done.\n1. Fixed X\n2. Fixed Y\nShould I merge?", False),
    ("go-ahead ask, quoted reply",
     "I need your OK to push. Reply \"push it\" and I'll push and open the PR.", True),
    ("go-ahead ask, curly quotes", "Reply \u201cgo\u201d and I\u2019ll merge main.", True),
    ("say the word", "It's ready; say the word and I'll push.", True),
    ("statement asking to approve", "I need you to approve the runner change.", True),
    ("statement that a step would need an OK", "This would need your OK.", True),
    ("your call, two actions", "Your call: approve the PR or close it.", True),
    ("your call, alone", "I would merge it. It's your call.", True),
    ("bold statement on a list line", "- **I need you to approve the push.**", True),
    ("numbered statement", "1. I need you to approve the push.", True),
    ("statement after a lead-in", "Just a note: I need you to approve the push.", True),
    ("statement after so", "So this would need your OK.", True),
    ("statement in a plus list", "+ I need you to approve the push.", True),
    ("statement in a heading", "### I need you to approve the push.", True),
    ("statement in a table cell", "| Push | I need you to approve the push. |", True),
    ("statement in quote marks", "\"I need you to approve the push\" was the old wording.", False),
    ("the word type is no typed line", "I need you to approve the type change.", True),
    ("your call with no full stop", "I would merge it. It's your call", True),
    ("your call inside a sentence", "Your call log is empty.", False),
    ("negated statement", "There is nothing I need you to approve.", False),
    ("negated need", "Nothing here would need your OK.", False),
    ("past call with its two choices", "That was your call: Postgres or SQLite, and I used Postgres.", False),
    ("following a call", "Per your call: no rebase or force-push, so I merged main.", False),
    ("statement in an unpadded table cell", "|Push|I need you to approve the push.|", True),
    ("statement in a blockquote", "> I need you to approve the push.", False),
    ("a line to type in the next sentence",
     "I need you to approve the push. Type the line below:\n```\nok push\n```", False),
    ("a line to type after another wording",
     "This would need your OK. Type this here:\n```\nok push\n```", False),
    ("known limit: a statement after a comma", "Also, I need you to approve the push.", False),
    ("known limit: a statement after and", "I checked and I need you to approve the push.", False),
    ("a named action and a line to type",
     "I need you to approve the push by typing the line below.\n```\nok push\n```", False),
    ("a line to type after 'I need your OK'",
     "I need your OK. Type the line below:\n```\nok push\n```", False),
    ("a line to type with no word for it",
     "I need you to approve the push. Type this:\n```\nok push\n```", False),
    ("a line to type that the message does not give in a fenced block",
     "I need you to approve it by typing the line below.", True),
    ("a fenced block with no ask to type it",
     "I need your OK to run this:\n```\nmake sweep\n```", True),
    ("reporting a past call", "That was your call, and I followed it.", False),
    ("no approval is needed", "You do not need to approve anything.", False),
    ("something else is needed", "The guard would need your account's token.", False),
    ("reporting someone's reply", "Ezra replied and I pushed the branch.", False),
    ("open question", "What should the hook be named?", False),
    ("list, no question", "Steps:\n1. Clone\n2. Edit", False),
    ("question, one option only", "Which file?\n1. hooks.json", False),
    ("fenced typed line", "Type this:\n```\nmwc lds 5 abc\n```\nOK?", False),
    ("empty", "", False),
]


def denied(text, tool=POST):
    os.environ.pop(hook.OVERRIDE, None)
    return hook.denial({"tool_name": tool, "tool_input": {"text": text}}) is not None


def main() -> int:
    bad = 0

    def check(name, ok):
        nonlocal bad
        bad += not ok
        print(("ok   " if ok else "FAIL ") + name)

    for name, text, want in CASES:
        check(name, denied(text) == want)
    check("request_decision ignored", not denied("Which one?\n(a) X\n(b) Y",
                                                  tool="mcp__hearthbot__request_decision"))
    check("message_thread ignored", not denied("Which one?\n(a) X\n(b) Y",
                                                tool="mcp__hearthbot__message_thread"))
    os.environ[hook.OVERRIDE] = "1"
    check("override clears it", hook.denial(
        {"tool_name": POST, "tool_input": {"text": "Pick one?\n(a) X\n(b) Y"}}) is None)
    os.environ.pop(hook.OVERRIDE)
    r = subprocess.run([sys.executable, SCRIPT], input="not json", capture_output=True, text=True)
    check("bad stdin exits 0 silently", r.returncode == 0 and not r.stdout)
    payload = json.dumps({"tool_name": POST, "tool_input": {"text": "Pick one?\n(a) X\n(b) Y"}})
    r = subprocess.run([sys.executable, SCRIPT], input=payload, capture_output=True, text=True,
                       env={k: v for k, v in os.environ.items() if k != hook.OVERRIDE})
    check("subprocess denies", '"permissionDecision": "deny"' in r.stdout)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
