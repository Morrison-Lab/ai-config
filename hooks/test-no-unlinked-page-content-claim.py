#!/usr/bin/env python3
"""Self-test for no-unlinked-page-content-claim.py: each case pins one guard."""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HOOK = os.path.realpath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-unlinked-page-content-claim.py")
POST = "mcp__hearthbot__post_message"
URL = "https://morrison-lab.github.io/lds/chapters/midterm2-note-sheet.html"

DENY = [
    "Midterm 2's sheet already has an exp/log table.",
    "Midterm 2\u2019s sheet already has an exp/log table.",
    "The note sheet lists the log rules.",
    "Your syllabus says homework is due on Fridays.",
    "The README doesn't mention the new input.",
    "That chapter no longer matters: the page now lacks a proof.",
    "The slides have three examples.",
    "The answer key is missing part (b).",
    "Merged.\n\n- The handout covers recursion.\n- See [the PR](https://example.org/1).",
    # A project message is a relay of the claim, not the page.
    "The note sheet has a table, per [the thread](#cmsg_abc/cmsg_def).",
    "The note sheet has a table, per [the thread](https://claude.ai/code/project/chan_X?thread=cmsg_a).",
    "The note sheet has a table: https://claude.ai/code/project/chan_X?thread=cmsg_a",
    "Is it done? The page has two proofs.",
    "The note sheet has a table\nIs that right?",
    "(Is it done?) The page has two proofs.",
    "The `README.md` doesn't mention the new input.",
    "The `lds` note sheet has a table.",
    # Code is not a link, a condition, a question or a note that it is unverified.
    "The note sheet has a table: `https://example.org/sheet`.",
    "The `unverified` page has a table.",
    "In `if` form, the page has a table.",
    "The page has a table for `?`",
    "The **note sheet** has a table.",
    "The v1.2 note sheet is ready. The page has no table.",
]
ALLOW = [
    f"The [note sheet]({URL}) already has an exp/log table.",
    f"Midterm 2's sheet already has an exp/log table: {URL}",
    "The note sheet has a table: [sheet](/mnt/project-files/sheet.pdf).",
    'The note sheet has a table: [sheet](/mnt/project-files/sheet.pdf "Midterm 2").',
    # Known misses, named in the hook and in the adversarial-reviewer section.
    "When I checked, the page has a table.",
    "README says the input is required.",
    "The page has been updated.",
    "The page has to be rebuilt.",
    "The slides have changed.",
    "Does the page have a table? I am checking.",
    "The page has a table?",
    "(Does the page have a table? The page has a table?)",
    'Ezra asked "the page has a table?"',
    "The note sheet has a table (unverified).",
    "I have not verified this: the note sheet has a table.",
    "If the page has a table, I will link it.",
    "I will check whether the syllabus says so.",
    "```\nThe page has a table.\n```",
    "`the page has a table` is the phrase it reads.",
    "I merged the page into main.",
    "A page has a title.",
    "The function has a default.",
    "The page is live.",
]


def run(text, tool=POST, env=None, hook=HOOK, **extra):
    """Whether the hook denies a post of `text`."""
    payload = json.dumps({"tool_name": tool, "tool_input": {"message" if "__message_" in tool else "text": text, **extra}})
    base = {k: v for k, v in os.environ.items() if k != "ALLOW_UNLINKED_PAGE_CLAIM"}
    out = subprocess.run([sys.executable, hook], input=payload, text=True, encoding="utf-8",
                         capture_output=True, env={**base, **(env or {})}, check=True).stdout
    if not out:
        return False
    decision = json.loads(out)["hookSpecificOutput"]
    return (decision["permissionDecision"] == "deny"
            and "no-unlinked-page-content-claim" in decision["permissionDecisionReason"])


def denies_without_message_file():
    """Whether a copy of the hook with no messages directory still denies."""
    with tempfile.TemporaryDirectory() as folder:
        return run(CLAIM, hook=shutil.copy(HOOK, folder))


CLAIM = DENY[0]
CHECKS = [(text, run(text), True) for text in DENY]
CHECKS += [(text, run(text), False) for text in ALLOW]
CHECKS += [
    ("relay to the coordinator", run(CLAIM, "mcp__hearthbot__message_coordinator"), True),
    ("relay to a thread", run(CLAIM, "mcp__hearthbot__message_thread"), True),
    ("another tool", run(CLAIM, "mcp__hearthbot__request_decision"), False),
    ("attached file", run(CLAIM, attached_outputs=[{"kind": "file", "ref": "/x"}]), False),
    ("override", run(CLAIM, env={"ALLOW_UNLINKED_PAGE_CLAIM": "1"}), False),
    ("message file missing", denies_without_message_file(), True),
    ("text is not a string", run(["x"]), False),
]
failed = [name for name, got, want in CHECKS if got != want]
for name in failed:
    print(f"FAIL: {name!r}")
print(f"{len(CHECKS) - len(failed)}/{len(CHECKS)} passed")
sys.exit(1 if failed else 0)
