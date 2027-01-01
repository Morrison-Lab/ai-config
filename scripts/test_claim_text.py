#!/usr/bin/env python3
"""Tests for scripts/lib/claim_text.py, the deconflict hook's text half (#6386).

The wording cases live here, called directly; the hook (a follow-up PR)
keeps one end-to-end case per kind in its own suite.
The negatives carry the weight: the hook DENIES on a claim, and a claim
comment is a routine step of `claim-pr`, `gi` and `st`.

Run: python3 scripts/test_claim_text.py [LIB_DIR]
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

LIB = sys.argv[1] if len(sys.argv) > 1 else str(
    Path(__file__).resolve().parent / "lib")
sys.path.insert(0, LIB)
from claim_text import (  # noqa: E402
    is_claim_text, is_opening_claim, is_person_claim, is_release, own_words)

passed = 0
failed = 0


def check(name: str, condition: bool) -> None:
    global passed, failed
    if condition:
        passed += 1
    else:
        failed += 1
        print(f"FAIL: {name}")


def holds(*bodies: str) -> bool:
    """Whether another developer's comments, in order, leave a live claim.

    The same order the hook's live_claim reads them in: a claim wins over a
    release in one comment.
    """
    claim = False
    for body in bodies:
        words = own_words(body)
        if is_person_claim(words):
            claim = True
        elif is_release(words):
            claim = False
    return claim


def own_claim(body: str) -> bool:
    """Whether the agent's own comment body claims the item."""
    return is_claim_text(own_words(body))


CLAIMED = "I will take this."

# Another developer's claim, first person.
for text in ("I'll take this one", "I'll take care of this", "I'm on it",
             "I'm picking this up.", "Assigning myself.",
             "I'll take this one today.",
             "Bob said it's all yours earlier. I'll take it.",
             "I'm working on it, don't merge anything yet",
             "I'm taking this; please don't push here",
             "I'm still working on this.", "I'm actively working on it.",
             "Once again, I'm on it."):
    check(f"person claim: {text}", holds(text))

# Another developer's agent claim, which names its session.
for text in ("Working on this --- please hold off. "
             "_Posted by Claude Code (AI agent)._",
             "Codex CLI (local session) is working on this --- please "
             "hold off until I'm done. _Posted by Alice (AI agent)._",
             "Claude Code CLI (local session) is still working on this "
             "--- please hold off. _(AI agent)_",
             "I'm still working on this --- please hold off. _(AI agent)_"):
    check(f"another dev's agent claim: {text[:40]}", holds(text))
check("another dev's agent relay is no claim",
      not holds("Bob is working on this --- please hold off. _(AI agent)_"))

# A person's comment that claims nothing.
for text in ("Is anyone working on this issue?", "Who is taking this up?",
             "We should hold off on this until the paper is out",
             "I'm not taking this one, sorry",
             "I'm not working on this issue anymore",
             "please hold off landing until CI is green",
             "I'll take a look at the logs tomorrow",
             "I'll take it to the meeting",
             "I'm working on the docs for the other PR",
             "no need to hold off on this",
             "I'll take this offline", "I'll take this as a yes",
             "I'll take it that nobody objects",
             "I'm taking this into account",
             "I'll take this up with Ezra",
             "Sorry, I can't take it. I'm taking it easy this week",
             "I'll handle this in review", "I'll own it if it breaks",
             "Can you take care of this?",
             "It was assigned to me by mistake.",
             "I assigned myself as reviewer.",
             "Ezra assigned it to me, but Claude can have it",
             "If you want, I can fix it.",
             "Let me know and I can take it.",
             "Happy to help, I can handle it.",
             "Found a typo in the README. I'll fix it.",
             "> I'll take this one\nWhy did you say that?",
             "```\nI'm on it\n```\nThat was the old template.",
             "If nobody else does, I'll take this.",
             "If Ezra says no, I'll take this."):
    check(f"person phrase is no claim: {text[:40]}", not holds(text))

# A later comment that releases the claim.
for text in ("I will drop this.", "I will unassign myself.",
             "Dropping this, sorry.", "I'm not working on this anymore.",
             "Sorry, I can't get to this.",
             "Releasing this, no longer working on it",
             "I'm no longer working on this issue.",
             "I'm no longer working on this one.",
             "I'm no longer working on this PR.",
             "I'm no longer working on it so feel free to grab it.",
             "I couldn't fix it.I'm releasing this.",
             "I'm releasing this issue.", "I'm dropping this one.",
             "Dropped this PR.", "Unclaiming this.", "It's all yours now.",
             "Hold-off released.", "Feel free to take this over.",
             "It's all yours!", "It is all yours.",
             "The PR is free to take.", "Feel free to grab it.",
             "Releasing my claim on this.",
             "I'm releasing my claim on this issue.",
             "Claude Code CLI (local session) is no longer working on "
             "this."):
    check(f"release: {text}", not holds(CLAIMED, text))
check("a quote of the claim after a release holds nothing",
      not holds(CLAIMED, "Releasing this, no longer working on it",
                "> I'll take this one\nNoted."))

# Wording near a release that releases nothing.
for text in ("Can't get to this today, will finish it tomorrow.",
             "I won't get to this before Friday, but I still plan to.",
             "I'm not working on it anymore today; resuming tomorrow.",
             "I'm no longer working on this alone; Bob and I are pairing.",
             "I'm no longer taking questions here, will update soon.",
             "I'll handle the release notes after",
             "Ready to release it.", "We can release it.",
             "Let's drop it.", "Bob, please unassign it.",
             "Releasing it tomorrow after review.",
             "Bob, feel free to take a look at my draft.",
             "To be clear, I'm not unclaiming this.",
             "The PR is free to merge once CI passes.",
             "Merged, so I'll release this one.", "I'll release this task.",
             "I will release this PR.", "Bob, drop this one.",
             "Bob, release this PR.", "Release it.",
             "It's all yours to review first.",
             "Releasing my claim on this branch's cache.",
             "Feel free to grab it from the cache.",
             "I'm releasing this branch's cache first."):
    check(f"not a release: {text[:40]}", holds(CLAIMED, text))

# The agent's own comment: the claim wording each emitting skill posts.
for text in ("Claude Code is working on this --- please hold off.",
             "Working on this --- please hold off; don't push here.",
             "Working on this (`hooks/x.py`) --- please hold off.",
             "Claude Code CLI (local session) is working on this \u2014 "
             "please hold off until I'm done.",
             "Claude Code CLI (local session) is working on this \u2014 "
             "please hold off on pushing to this branch until I'm done.",
             "Working on this \u2014 please hold off on pushing to this "
             "branch until I'm done.",
             "Driving this PR to clean --- please hold off until done.",
             "Claude Opus 5.5 (cloud session) is working on this --- "
             "please hold off until I'm done.",
             "Claude Code CLI (local session v2.1) is working on this. "
             "Please hold off.",
             "Paws off until I'm done."):
    check(f"own claim: {text[:40]}", own_claim(text))

# Missing text reads as no claim and no release, not an error.
check("None is no claim", not is_claim_text(None) and not is_person_claim(None))
check("None is no release", not is_release(None) and own_words(None) == "")

# The agent's own comment that coordinates or quotes rather than claims.
for text in ("Thanks, looks good.", "Can we hold off on this until v2?",
             "I'll hold off until you finish.",
             "Please hold off landing until CI is green.",
             "Taking this to the user for a decision.",
             "Nice work, grabbing this copy locally to test it.",
             "Working on this review now; please hold off merging "
             "until I post it.",
             "Driving this to the user. Please hold off.",
             "The claim string `Claude Code is working on this --- please "
             "hold off` should name the session.",
             "> Claude Code is working on this --- please hold off.\n\n"
             "Hold-off released; done here.",
             "The old template:\n\n```\nWorking on this --- please hold "
             "off.\n```\n\nIt should name the session.",
             "Thanks for working on this - please hold off merging "
             "until CI passes.",
             "Thanks for taking this --- please hold off merging until "
             "I review.",
             "@alice is taking this; please hold off.",
             "Alice is working on this --- please hold off.",
             "Since alice is working on this, please hold off.",
             "Paws off until done, I was told, so I am waiting.",
             "Alice, the author, is working on this --- please hold off "
             "landing it until she is done.",
             "Alice, who opened this, is working on it; please hold off.",
             "Bob and the agent are working on it. Please hold off for now.",
             "Thanks Alice! Copilot is working on this; please hold off "
             "until its review lands.",
             "I think Claude is working on it. please hold off.",
             "I'm not working on this --- please hold off.",
             "Claude Code confirms Alice is working on this, so please "
             "hold off merging.",
             "Claude Code sees that alice is working on it now. Please "
             "hold off merging until she is done.",
             "Claude Code CLI (local session) is reviewing this PR while "
             "Alice is working on it --- please hold off on merging "
             "until the review comment lands."):
    check(f"own coordination is no claim: {text[:40]}", not own_claim(text))

# How sessions open a claim with no hold-off request, copied from ai-config,
# gha and psw issues of 2026-12-30 and 2026-12-31 (ai-config#7949).
for text in ("Claimed: working on this now.",
             "Claimed. I am working on this now: stop at once.",
             "Claimed for the last group only, \"Callers that read `None`\".",
             "Claiming this issue; a pull request will follow.",
             "Claiming the next slice of this issue: correct a wrong value.",
             "Taking this one.",
             "Taking this for six of the eight packages: rpt, gdl.",
             "I am taking this, one pull request for each package.",
             "I'm working on this issue now, one pull request per package.",
             "Working on this in a Claude project thread.",
             "Working on step 1, the `qwt` pull request.",
             "Starting on this issue: a new rule.",
             "Claude Code is working on step 2 now, with a likely cause.",
             "**Claimed:** working on this now.",
             "**Claiming** this.",
             "Claiming the unclaimed part of this issue.",
             "Taking this one, unclaimed since Monday.",
             "Claimed in a project thread, one pull request to follow.",
             "Claimed on branch x.",
             "Claimed from a cloud session.",
             "Claiming a 2-part fix.",
             "Claimed\n\n_Posted by Claude Code (AI agent) --- not written by a human._",
             "Claimed this.\n\n_Posted by Claude Code (AI agent) --- not written by a human._",
             "Claimed\nPlan: one pull request.",
             "Taking this one\n\n_Posted by Claude Code (AI agent) --- not written by a human._",
             "Working on this\n\n_Posted by Claude Code (AI agent) --- not written by a human._",
             "Claimed: one pull request. Releasing my claim on step 2.",
             "Claimed: step 1. Step 2 is free, and releasing it is fine.",
             "Claimed - working on this now.",
             "Claimed by session 12; working on it.",
             "Intro line.\n\nPaws off until I'm done."):
    check(f"opens as a claim: {text[:40]}", is_opening_claim(text))

for text in (None, "", "Claimed by Alice on Tuesday.",
             "Claiming that the check passes would be wrong.",
             "Claiming  that the check passes would be wrong.",
             "Claiming this is fixed is premature: the test fails.",
             "Claiming credit for this fix would be wrong.",
             "Claimed: 40% faster. Measured: 5%.",
             "Claimed fix is not working on Windows.",
             "Claimed in error; releasing my claim.",
             "Claimed, now releasing my claim.",
             own_words("> Is this free?\n\nClaimed, now releasing my claim."),
             "Claimed in #7945 already, so nothing to do here.",
             "Claimed on 2026-12-31 by Alice, so I am leaving it alone.",
             "Claimed: nobody. This is free.",
             "Claiming a 40% speedup needs a benchmark.",
             "Claiming was refused by the hook, so I stopped.",
             "Claiming this issue is fixed would be wrong.",
             "Taking this together, the evidence points to the cache.",
             "Taking this for granted hid the bug.",
             "Taking this on would double the scope.",
             "Working on this showed a second bug.",
             "Working on this?",
             "Taking this to Ezra for a decision.",
             "Alice is working on this.",
             "Claude Code confirms Alice is working on this.",
             "Releasing my claim: the other pull request does the work.",
             "I release my claim on this issue.",
             "**Correction: I am not taking this part.**",
             "The fix is merged.\n\nWorking on this now is someone else."):
    check(f"does not open as a claim: {str(text)[:40]}", not is_opening_claim(text))

# Each input took quadratic time: 6 seconds or more for the readers that were slow on it (ai-config#7953).
for name, text in (("a long run of spaces", "claiming" + " " * 40000 + "x"),
                   ("a repeated claim", "Claude " + "Claiming It " * 5400)):
    for reader in (is_claim_text, is_release, is_person_claim, is_opening_claim):
        started = time.monotonic()
        reader(text)
        check(f"{reader.__name__} reads {name} quickly", time.monotonic() - started < 2)
check("a claim with extra spaces", is_claim_text("Working  on \t this;  please   hold  off."))
check("an opening claim with extra spaces", is_opening_claim("I will  claim this one."))

print(f"{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
