#!/usr/bin/env python3
"""Test the no-unplaced-rule-claim-in-chat guard.

Run: python3 hooks/test-no-unplaced-rule-claim-in-chat.py hooks/no-unplaced-rule-claim-in-chat.py
"""
import json
import os
import subprocess
import sys

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-unplaced-rule-claim-in-chat.py")
POST = "mcp__hearthbot__post_message"

CASES = [
    (POST, "Added a standing rule: always say where.", True, "the 2026-12-07 no-where miss is denied"),
    (POST, "Saved the rule to project memory.", True, "a rule kept only in project memory is denied"),
    (POST, "I recorded this as a standing rule in this project's memory.", True,
     "this project's memory is project memory"),
    ("mcp__hearthbot__message_coordinator", "Noted the lesson for next time.", True,
     "a message to the project chat is judged"),
    ("mcp__hearthbot__message_thread", "Saved the rule to project memory.", True,
     "a message to another thread is judged"),
    (POST, "Added the rule in ai-config#6554 (shared/workflow/global-by-default.md).", False,
     "a PR and file pass"),
    (POST, "Saved the rule to project memory and to ai-config#6554.", False,
     "project memory plus an ai-config home passes"),
    (POST, "Added the fix:\n\n- `hooks/x.py` denies it", True,
     "the place must be in the claim's own paragraph"),
    (POST, "Added the fix, in `hooks/x.py`:\n- denies it", False, "a path in inline code passes"),
    (POST, "Added the note to [the guide](https://example.org/g).", False, "a link passes"),
    (POST, "Merged lds#3700 and opened the preview.", False, "no recording claim passes"),
    # Ezra, 2026-12-15: "insufficient" to a vague memory home.
    (POST, "The earlier rule went into this project's memory index.", True,
     "the 2026-12-15 miss: a memory index is not a place, and the rule needs a global home"),
    (POST, "I've saved the rule. It is in project memory.", True,
     "project memory is not a place, sentence by sentence"),
    (POST, "I saved the note to the memory index.", True, "a memory index is not a place"),
    (POST, "I saved the rule (see ai-config) to project memory.", True,
     "the bare word ai-config is not a global home"),
    (POST, "Saved the note to `/channel_private/pr-driving-notes.md`.", False,
     "a memory note named by its path passes"),
    (POST, "Remembered: always use copy boxes.", True, "a bare Remembered is a save claim"),
    (POST, "I'll remember that from now on.", True, "a first-person remember is a save claim"),
    (POST, "Remember to rebase first.", False, "an imperative remember is not a save claim"),
    (POST, "I'll remember to check the preview.", False, "remember to is not a save claim"),
    (POST, "I remember the rule was strict.", False, "a present-tense recollection is not a save claim"),
    (POST, "I kept the rule as is.", False, "kept is not a save verb"),
    (POST, "I've made a note of it.", True, "made a note is a save claim"),
    (POST, "I'll keep that in mind.", True, "keep that in mind is a save claim"),
    (POST, "I updated the memory.", True, "updated memory is a save claim"),
    (POST, "Logged it in project memory.", True, "logged into memory is a save claim"),
    (POST, "I updated the hook and pushed.", False, "updating a hook reports work, not a save"),
    (POST, "Updated the hook to skip drafts.", False, "updating a hook reports work, not a save"),
    (POST, "I updated the instructions for the agent.", False, "updating instructions reports an edit"),
    (POST, "I filed the note about the fix.", False, "filed alone is not a save verb"),
    (POST, "I updated the memory limit in the workflow.", False, "a memory limit is not the memory store"),
    (POST, "I filed memory leak issue.", False, "a memory leak is not the memory store"),
    (POST, "I updated the memory hook and pushed.", False, "a memory hook is code, not the store"),
    (POST, "The site keeps its own naming convention.\nThe tests pass.", False,
     "a convention named with no save claim passes"),
    (POST, "I'll remember that, via [ai-config#7000](https://github.com/Morrison-Lab/ai-config/pull/7000).",
     False, "a remember claim with a PR link passes"),
    # Ezra, 2026-12-26: "cai: when you say you'll record something, you must say where".
    (POST, "I'll also record the miss so it doesn't recur.", True,
     "the 2026-12-26 miss: a promise to record names no place"),
    (POST, "We will note it for next time.", True, "a we-will promise to note is judged"),
    (POST, "I'm going to save that lesson.", True, "going to save is a promise"),
    (POST, "I'll write it up later.", True, "write it up is a promise to record"),
    (POST, "I'll record it in `shared/workflow/global-by-default.md`.", False,
     "a promise naming a file passes"),
    (POST, "I'll record it in [ai-config#7600](https://github.com/Morrison-Lab/ai-config/issues/7600).",
     False, "a promise linking an issue passes"),
    (POST, "I'll save the file and rerun the checks.", False, "saving a file is not a record promise"),
    (POST, "I'll record a screenshot of the page.", False, "recording a screenshot is not a record promise"),
    (POST, "Did you record it?", False, "a question to the reader is not a first-person promise"),
    (POST, "I'll write up the miss.", True, "write up without a pronoun is a promise to record"),
    (POST, "I'll record that.", True, "a bare that ending the clause is a record object"),
    (POST, "We will note it for next time.", True, "it followed by why is a record object"),
    (POST, "I'll capture the lesson after the merge.", True, "capture with a lesson noun is a promise"),
    # The ordinary senses of these verbs (Claude and OpenCode reviews of ai-config#7599).
    (POST, "I'll note that the test fails.", False, "note that as a verb of saying is not a record promise"),
    (POST, "I'll log in to the server.", False, "log in is not a record promise"),
    (POST, "I'll capture the output and check.", False, "capturing output is not a record promise"),
    (POST, "I'll save time by batching.", False, "saving time is not a record promise"),
    (POST, "I'll write up the summary.", False, "a summary is a deliverable, not a record of a lesson"),
    (POST, "I will record the results in the table.", False, "results are data, not a lesson"),
    (POST, "I'll note the failing check in the PR body.", False, "a failing check is not a lesson noun"),
    (POST, "I'll persist the cache between runs.", False, "persisting a cache is not a record promise"),
    (POST, '> Added a rule, Ezra wrote.\n\nThanks.', False, "a blockquote is someone else's words"),
    (POST, 'You asked "add a rule for this?" Yes.', False, "a quotation is skipped"),
    ("mcp__hearthbot__react", "Added a rule.", False, "a reaction is not judged"),
]


def run(tool, text, env=None):
    # message_coordinator and message_thread carry their body in `message`.
    key = "message" if tool.startswith("mcp__hearthbot__message_") else "text"
    out = subprocess.run([sys.executable, HOOK], input=json.dumps(
        {"tool_name": tool, "tool_input": {key: text}}), capture_output=True, text=True,
        env={**os.environ, **(env or {})})
    return "deny" in out.stdout


def main():
    bad = 0
    for tool, text, want, label in CASES:
        if run(tool, text) != want:
            bad += 1
            print(f"FAIL: {label} (wanted deny={want})")
    if run(POST, CASES[0][1], {"ALLOW_UNPLACED_RULE_CLAIM": "1"}):
        bad += 1
        print("FAIL: the override must pass")
    out = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True)
    if out.stdout.strip():
        bad += 1
        print("FAIL: bad input must fail open")
    print("ok" if not bad else f"{bad} failed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
