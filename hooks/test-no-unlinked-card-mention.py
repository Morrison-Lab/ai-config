#!/usr/bin/env python3
"""Tests for hooks/no-unlinked-card-mention.py.

Run: python3 hooks/test-no-unlinked-card-mention.py [hooks/no-unlinked-card-mention.py]
"""
import json
import os
import subprocess
import sys

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(__file__), "no-unlinked-card-mention.py")
POST = "mcp__hearthbot__post_message"
L = "(#cmsg_01A/cmsg_01B)"

# (name, tool, text, expected phrase quoted in the denial; None = silent)
CASES = [
    # The post Ezra corrected on 2026-12-24.
    ("the corrected post", POST,
     "- **Tap my card in this thread.**\n  It asks whether to add the label.", "my card"),
    ("the open card", POST, "Please answer the open card.", "the open card"),
    ("named by subject", POST, "The mixed-ok label card is open.", "The mixed-ok label card"),
    ("two cards", POST, "Both cards still need you.", "Both cards"),
    ("a decision card", POST, "I left a decision card.", "a decision card"),
    ("an approval card", POST, "Tap the approval card now.", "the approval card"),
    ("a multiple-choice card", POST,
     "Answer my multiple-choice card.", "my multiple-choice card"),
    ("reply", "mcp__hearthbot__reply","Tap the card.", "the card"),
    ("update_message", "mcp__hearthbot__update_message", "Tap the card.", "the card"),
    ("edit_message", "mcp__hearthbot__edit_message", "Tap the card.", "the card"),
    ("thread link alone does not open the card", POST,
     "Tap the card in [Fix the lint](#cmsg_01A).", "the card"),
    ("link in another paragraph", POST, f"Tap the card.\n\n[here]{L}", "the card"),
    ("second item unlinked", POST,
     f"- [the label card]{L}\n- the split card", "the split card"),
    ("CRLF paragraphs", POST, f"Tap the card.\r\n\r\n[here]{L}", "the card"),
    ("linked card", POST, f"Tap [the label card]{L}.", None),
    ("linked in a later sentence", POST, f"Tap the card.\nIt is [here]{L}.", None),
    ("URL naming only the thread", POST,
     "Tap the card: https://claude.ai/code/project/c?thread=cmsg_01Pz", "the card"),
    ("URL naming the thread and the card", POST,
     "Tap the card: https://claude.ai/code/project/c?thread=cmsg_01Pz&message=cmsg_02Qr",
     None),
    ("URL naming the card before the thread", POST,
     "Tap the card: https://claude.ai/code/project/c?message=cmsg_02Qr&thread=cmsg_01Pz",
     None),
    ("a decision card about a review", POST,
     "Tap the review decision card.", "the review decision card"),
    ("review card", POST, "The review card is posted.", None),
    ("cards in general", POST, "Decision cards move while people tap.", None),
    ("a card someone could post", POST, "I can post the ask that needs a card.", None),
    # "a/an ... card" passes on purpose: it usually names no particular card.
    ("a card, no kind named", POST, "Answer an open card before Friday.", None),
    ("flash cards", POST, "The flash cards are in the notes.", None),
    ("credit card", POST, "Do not send your credit card.", None),
    ("graphics card", POST, "The graphics card is busy.", None),
    ("card-sorting", POST, "The card-sorting exercise is ready.", None),
    ("cardinality", POST, "The cardinality of the set is 3.", None),
    ("no card", POST, "Done.", None),
    ("inline code", POST, "The phrase `my card` is blocked.", None),
    ("fenced code", POST, "```\nmy card\n```\nDone.", None),
    ("other tool", "Bash", "echo my card", None),
]
MALFORMED = ["", "not json", "[]",
             json.dumps({"tool_name": POST, "tool_input": []}),
             json.dumps({"tool_name": POST, "tool_input": {"text": 5}})]


def run(stdin, **env):
    clean = {k: v for k, v in os.environ.items() if k != "ALLOW_UNLINKED_CARD"}
    return subprocess.run([sys.executable, HOOK], input=stdin, text=True,
                          capture_output=True, env={**clean, **env})


def event(tool, text):
    return json.dumps({"tool_name": tool, "tool_input": {"text": text}})


def main():
    failures = []
    for name, tool, text, expected in CASES:
        proc = run(event(tool, text))
        ok = proc.returncode == 0
        if expected is None:
            ok = ok and proc.stdout == ""
        else:
            hso = json.loads(proc.stdout or "{}").get("hookSpecificOutput", {})
            reason = hso.get("permissionDecisionReason", "")
            ok = (ok and hso.get("permissionDecision") == "deny"
                  and f'decision card ("{expected}")' in reason
                  and "close_decision" in reason)
        if not ok:
            failures.append(f"{name}: {proc.stdout!r} {proc.stderr!r}")
    for bad in MALFORMED:
        proc = run(bad)
        if proc.returncode != 0 or proc.stdout:
            failures.append(f"malformed input {bad!r}")
    if run(event(POST, "Tap my card."), ALLOW_UNLINKED_CARD="1").stdout:
        failures.append("override ignored")
    for failure in failures:
        print("FAIL", failure)
    print("ok" if not failures else f"{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
