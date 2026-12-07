#!/usr/bin/env python3
"""Tests for hooks/no-missing-capability-workaround.py (ai-config#6537).

Run: python3 hooks/test-no-missing-capability-workaround.py
"""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
spec = importlib.util.spec_from_file_location(
    "hook", os.path.join(HERE, "no-missing-capability-workaround.py"))
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)

POST = "mcp__hearthbot__post_message"
FIX = "https://github.com/Morrison-Lab/equation-anchors/pull/9"

# (name, text, should_deny)
CASES = [
    ("the 2026-12-07 message", "What I tried: the pinned squash merge. No review bot runs on that repo.", True),
    ("has no review bot", "The repo has no review bot, so I self-reviewed.", True),
    ("has no automated reviewer", "equation-anchors has no automated reviewer.", True),
    ("has no CI", "This repo has no CI, so I ran the checks by hand.", True),
    ("lacks a review workflow", "It lacks review workflows.", True),
    ("no CI configured", "There is no CI configured here.", True),
    ("with a fixing PR", f"The repo has no review bot, so I opened [PR 9]({FIX}), which adds one.", False),
    ("PR link without a fix verb", f"The repo has no review bot; see [PR 8]({FIX}).", True),
    ("fix in another paragraph", f"The repo has no review bot.\n\n[PR 9]({FIX}) adds one.", True),
    ("in a code span", "The hook matches `has no review bot`.", False),
    ("unrelated no", "There are no conflicts and CI passed.", False),
    ("no reviewer comments", "No reviewer comments are open.", False),
    ("empty", "", False),
]


def denied(text, tool=POST):
    os.environ.pop(hook.OVERRIDE, None)
    return hook.denial({"tool_name": tool, "tool_input": {"text": text}}) is not None


def main() -> int:
    wrong = 0
    for name, text, want in CASES:
        got = denied(text)
        ok = got == want
        wrong += not ok
        print(f"  {'ok  ' if ok else 'FAIL'}   {name}")
    if denied("The repo has no review bot.", tool="Bash"):
        wrong += 1
        print("  FAIL   non-message tool is ignored")
    card = {"question": "Merge it? The repo has no reviewer.", "options": []}
    if hook.denial({"tool_name": "mcp__hearthbot__request_decision", "tool_input": card}) is None:
        wrong += 1
        print("  FAIL   decision card is checked")
    os.environ[hook.OVERRIDE] = "1"
    if hook.denial({"tool_name": POST, "tool_input": {"text": "The repo has no CI."}}):
        wrong += 1
        print("  FAIL   override allows")
    os.environ.pop(hook.OVERRIDE)
    if hook.denial("not a dict") is not None:
        wrong += 1
        print("  FAIL   malformed payload fails open")
    print(f"\n{'all passed' if not wrong else 'FAILED'}: {wrong} wrong")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
