#!/usr/bin/env python3
"""Test the no-unspecified-wait-on-user guard.

Run: python3 hooks/test-no-unspecified-wait-on-user.py hooks/no-unspecified-wait-on-user.py
"""
import json
import os
import subprocess
import sys

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-unspecified-wait-on-user.py")

TOOL = "mcp__hearthbot__post_message"
CASES = [
    ("Waiting on you for mds#960 and pds#569.", True, "the 2026-12-04 incident is denied"),
    ("The Hammond thread is waiting on you.", True, "a bare 'waiting on you' is denied"),
    ("Both PRs are awaiting your review.", True, "'awaiting your' is denied"),
    ("It is waiting for you.", True, "'waiting for you' is denied"),
    ("Waiting on you: type `merge mds#960` in that PR's thread.", False, "a merge word passes"),
    ("This thread is waiting on you; tap the decision card.", False, "a card passes"),
    ("It is waiting on you to answer whether to split the page.", False, "answer passes"),
    ("The Hammond thread is not waiting on you.", False, "a negation passes"),
    ("Nothing is waiting on you.", False, "'nothing is waiting on you' passes"),
    ("No one is waiting on you.", False, "'no one is waiting on you' passes"),
    ("Waiting on you for mds#960 (see the card list).", True, "a bare 'card' is no action"),
    ("Waiting on you. Reply is pending on CI.", True, "a bare 'reply' is no action"),
    ("Waiting on you to review it.", True, "'review it' names no preview"),
    ("The thread is waiting on your input.", True, "'on your' is a waiting phrase"),
    ("This thread is waiting\non you.", True, "a single newline inside the phrase is allowed"),
    ("Waiting on you: look at https://example.com/preview.html and say whether it is right.",
     False, "a named page URL passes"),
    ("Notes:\n```\na\n\nWaiting on you.\n```\nDone.", False,
     "a fence holding a blank line is code throughout"),
    ("Both are waiting on you:\n- mds#960: type `merge mds#960` in its thread.\n"
     "- pds#569: tap the option on the decision card.", False,
     "a colon-ended lead-in is judged with its first item"),
    ("- mds#960: type `merge mds#960` in its thread.\n- pds#569: waiting on you.", True,
     "an action on one list item does not excuse another"),
    ("Waiting on you to review the preview at pr-preview/pr-12/x.html.", False,
     "a named preview passes"),
    ('Ezra wrote "waiting on you" earlier.', False, "quoted words pass"),
    ("The PR is waiting on CI.", False, "waiting on something else passes"),
    ("Done.\n\nIt is waiting on you.\n\nType `merge x#1` elsewhere.", True,
     "an action in another paragraph does not count"),
    # ai-config#6491
    ("Waiting on you to answer\nwhether to split the page.", False,
     "a line break inside the action passes"),
    ("Waiting on you to answer which model we should use.", False, "a 'which' question passes"),
    ("Waiting on you to answer: should we split this page?", False, "a question after a colon passes"),
    ("Waiting on you to answer: the split.", True, "'answer:' with no question is no action"),
    ("Waiting on you: check the Home page and say whether the layout is right.", False,
     "a page named by its title passes"),
    ("The thread is waiting on CI, not on you.", False, "a negation inside the phrase passes"),
    ("No threads are waiting on you.", False, "a negative subject passes"),
    ("Nothing in this project is waiting on you.", False, "a longer negative subject passes"),
    ("It is not waiting on CI, it is waiting on you.", True,
     "a negated wait does not excuse a second one"),
    ("The checks are not done, waiting on you.", True, "a negation in another clause does not count"),
    ("There is no preview yet, so it is waiting on you.", True, "'no' before a comma does not count"),
    ("There is no preview so it is waiting on you.", True, "'no' before 'so' does not count"),
    ("Waiting on you: type this here:\n```\nmerge mds#960\n```", False,
     "a fenced line after a typing request passes"),
    ("Waiting on you: type this here:\n\n~~~\nmerge mds#960\n~~~", False,
     "a blank line before the fence passes"),
    ("Waiting on you to type `merge mds#960`.", False, "an inline line to type passes"),
    ("Waiting on you.\n```\ntype this\n```", True, "a typing verb inside the fence is code"),
    ("Waiting on you; the decision card has not been created yet.", True,
     "a mention of a card is no action"),
    ("Waiting on your answer to the decision card.", False, "answering a card passes"),
    ("Both PRs are waiting on you:\n- mds#960: type the merge word in its thread.\n"
     "- pds#569: clean.", True, "each listed PR needs its own action"),
    ("Both PRs are waiting on you:\n- mds#960: type the merge word in its thread.\n"
     "- pds#569: tap the option on its card.", False, "a list with an action per PR passes"),
    ("This is waiting on you:\n- Type `merge mds#960` in its thread.\n- Press Enter.", False,
     "bullets that name no PR are steps of one action"),
    ("Waiting on you: type `merge mds#960`.\n\nAlso done:\n- pds#569: merged.\n- rme#12: merged.",
     False, "a later list under another lead-in passes"),
    ("Waiting on your merge word:\n- mds#960\n- pds#569", False,
     "an action in the lead-in covers every item"),
    ("Both are waiting on you to answer the decision card:\n- mds#960\n- pds#569", False,
     "a card in the lead-in covers every item"),
    ("CI is green with no findings. Waiting on you.", True, "'no' in another sentence does not count"),
    ("No blockers - waiting on you.", True, "'no' before a dash does not count"),
    ("There are no blockers other than waiting on you.", True, "'no ... other than' does not count"),
    ("**Nothing** is waiting on you.", False, "a negative subject in bold passes"),
    ("None of the follow-up PRs is waiting on you.", False, "a hyphen inside a word is no dash"),
    ("The return type is `str` now, waiting on you.", True, "the noun 'type' is no action"),
    ("Waiting on you: the **type** is `str`.", True, "the noun in bold is no action"),
    ("Waiting on you: **type** `merge mds#960`.", False, "the verb in bold is an action"),
    ("The PR is not merged and waiting on you.", True, "a negation ends at 'and'"),
    ("No PRs or issues are waiting on you.", False, "a negation reaches past 'or'"),
    ("Waiting on you to review the page.", True, "'the page' names no page"),
    ("Waiting on you: see the decision card above.", False, "'see the decision card' passes"),
]
RELAY_CASES = [
    ("I am waiting on you for the CI results.", False, "'you' in a relay is the other agent"),
    ("The PR is waiting on Ezra.", True, "a relay that names Ezra is denied"),
    ("The PR is awaiting Ezra's review.", True, "'awaiting Ezra's' in a relay is denied"),
    ("The PR is waiting on Ezra to answer the decision card.", False, "a relay with an action passes"),
    ("Ezra, the PR is waiting on you.", True, "a relay that speaks to Ezra is denied"),
    ("Ezra, please take a look.\n\nThe PR is waiting on you.", True,
     "a relay that opens by speaking to Ezra is denied in a later paragraph"),
    ("Ezra, 2026-12-04, asked for it. I am waiting on you for the CI results.", False,
     "a citation of Ezra does not speak to him"),
]


def run(text, tool=TOOL):
    out = subprocess.run([sys.executable, HOOK], input=json.dumps(
        {"tool_name": tool, "tool_input": {"text": text}}), capture_output=True, text=True)
    return "deny" in out.stdout


def main():
    bad = 0
    for text, want, label in CASES:
        if run(text) != want:
            bad += 1
            print(f"FAIL: {label} (wanted deny={want})")
    for relay in ("message_thread", "message_coordinator"):
        for text, want, label in RELAY_CASES:
            if run(text, tool=f"mcp__hearthbot__{relay}") != want:
                bad += 1
                print(f"FAIL: {relay}: {label} (wanted deny={want})")
    if run("Waiting on you.", tool="Bash"):
        bad += 1
        print("FAIL: a non-hearthbot tool passes")
    out = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True)
    if out.stdout.strip():
        bad += 1
        print("FAIL: bad input must fail open")
    print("ok" if not bad else f"{bad} failed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
