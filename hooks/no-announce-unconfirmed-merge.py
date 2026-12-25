#!/usr/bin/env python3
"""Stop-hook guard: catch a reply announcing a future merge nobody has confirmed.

A coordinator post that says "each thread merges as soon as it is clean" reads
as a status report, but it is a promise about an action that has not happened
and, under the strict merge policy, may not be allowed to. The reader acts on
it: they stop watching the PR. Observed 2026-10-16 in a project thread: the
announcement went out, no merge ever ran, and the PRs sat open.

Modelled on no-offer-to-file.py and reusing its transcript reader, so a
project-thread reply (`reply` / `post_message` / `update_message` tool call) is
read the same way. It fires only when ALL hold:
  1. the reply announces a future merge ("merges as soon as", "I'll merge",
     "will merge", "each thread merges automatically") in prose, outside code
     spans;
  2. the same sentence is not a question, does not make the merge conditional
     on the user's own say-so, does not only say what "whichever PRs merge"
     later will need, and the merger is not the user; and
  3. since the last user turn, no result of a MERGE call (the merge tool, or a
     `gh pr merge` / `glab mr merge` / `.../merge` command) reports a merge.
     A subagent's report that names a PR it merged counts too (ai-config#4546).
     Results of other calls never count: reading a merged PR's state or a
     file that quotes "successfully merged" is not a merge.

Fires once per distinct message (sentinel keyed by content hash) so a block
cannot loop. Fails OPEN: a guard that wedges the session costs more than the
lapse it prevents, including when the sibling module it reuses cannot load.
"""
import hashlib
import json
import os
import re
import sys
import tempfile

_LIB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"
)
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

try:
    from transcript_meta import is_real_user_turn as _is_user_turn  # ai-config#4983
    from sibling import load_sibling

    _offer = load_sibling(__file__, "no-offer-to-file.py", "no_offer_to_file", required=True)
    last_assistant_text = _offer.last_assistant_text
    sentence_around = _offer.sentence_around
    strip_code = _offer.strip_code
except Exception:
    sys.exit(0)

ANNOUNCE_RX = re.compile(
    # first person, any future frame
    r"\b(i|we)('ll| will| am going to| plan to| intend to)\b[^.!?\n]{0,20}?\bmerg(e|ing)\b"
    r"|\b(i|we)'ll be merging\b"
    # a subject followed by a merge verb and an auto/timing frame
    r"|\b(it|they|each|every|all|both|threads?|prs?|pr \S+|#\d+)\b[^.!?\n]{0,40}?"
    r"\bmerges?\b[^.!?\n]{0,10}?\b(as soon as|once|when|after|on green|automatically|shortly)\b"
    r"|\bmerges? (automatically|on green)\b"
    # "this" and "the queue" also describe how a repo works, so the timing word
    # must come right after the verb, and "once you run it" is the user's own
    # act (ai-config#4586)
    r"|\b(this|queue) merges (as soon as|once)\b(?! (?:you|ezra)\b)"
    r"|\bwill (begin|start) merging\b"
    # passive or modal future
    r"|\bwill (be |auto-?|then )?merged?\b"
    r"|\b(is|are|am|i'm|we're) (going|set|about) to (be )?merged?\b"
    r"|\b(i'm|we're) going to merge\b"
    r"|\bgets? merged\b"
    r"|\bplans? to merge\b"
    r"|\b(to be merged|queued for merge)\b[^.!?\n]{0,10}?\b(as soon as|once|when|after)\b",
    re.I,
)

# The merge waits on the user's own words (a condition on CI or on conflicts
# is not one), or the user is the one who merges.
USER_SUBJECT = r"(you|ezra|the user|d-morrison)"
APPROVAL_VERB = (r"(say|says|said|confirm(?:s|ed)?|approve[sd]?|tell|tells|give|gives"
                 r"|grant(?:s|ed)?|ask|asks|authori[sz]e[sd]?|okay|ok)")
CONDITIONAL_RX = re.compile(
    r"\b(only|unless|until|if|after|once|when)\b[^.!?\n]{0,25}?\b" + USER_SUBJECT + r"\b"
    r"[^.!?\n]{0,30}?\b" + APPROVAL_VERB + r"\b"
    # these openers count only when his words are the condition itself, so the
    # subject follows at once and no comma, semicolon or second subject comes
    # between. Other wordings are blocked: rewording costs less than a miss
    r"|\b(as soon as|the moment|the second) " + USER_SUBJECT + r"\b(?:(?!\band (?!(?:you|ezra)\b))[^.!?\n;,]){0,20}?"
    r"\b" + APPROVAL_VERB + r"\b"
    r"|\bexplicit(ly)? (merge|go|word|approval|permission|grant)"
    r"|\b" + USER_SUBJECT + r"\b[^.!?\n]{0,10}?\bwill (merge|do the merge)"
    # first-person refusal or deferral: the stance the block asks for
    r"|\b(will not|won't|never|cannot|can't|nothing)\b[^.!?\n]{0,30}?\bmerg"
    r"|\bmerg[^.!?\n]{0,20}?\b(without|nothing)\b"
    # "whichever PRs merge after the first will need main": no merge is promised
    r"|\b(whichever|whatever|any)\b[^.!?\n,;]{0,30}?\bmerges?\b"
    r"|\b(wait for|ask|before)\b[^.!?\n]{0,15}?\b" + USER_SUBJECT + r"\b|\bbefore i merge\b",
    re.I,
)

# What a merge call reads as when it ran.
CONFIRMED_RX = re.compile(
    r"successfully merged|merged pull request|(squashed|rebased) and merged"
    # `glab mr merge` (gitlab-org/cli, mr_merge.go, read 2026-12-25)
    r"|\bmerged!"
    r"|\"merged\"\s*:\s*true",
    re.I,
)
MERGE_CALL_RX = re.compile(
    r"(^|__)merge_pull_request$|\b(gh pr|glab mr) merge\b|/pulls/\S+/merge\b|/merge_requests/\S+/merge\b",
    re.I,
)


AGENT_TOOLS = {"Agent", "Task", "Workflow"}
_PR = r"(?:#\d+|/pull/\d+|/merge_requests/\d+)"
AGENT_MERGED_RX = re.compile(rf"\bmerged\b[^.\n]{{0,40}}{_PR}|{_PR}\b[^.\n]{{0,40}}\bmerged\b", re.I)
# "to be merged", "can be merged" and "has not yet been merged" report no merge.
NOT_MERGED_RX = re.compile(r"(?:\b(?:not|never|yet|be|once|until)|n't)(?: \w+){0,2} merged\b", re.I)


def _is_question(prose, end):
    """True when the sentence holding position `end` closes with a question mark."""
    stop = re.compile(r"[.!?](?=\s|$)|\n").search(prose, end)
    return bool(stop) and stop.group() == "?"


def find_announcement(prose):
    """The first unconditional future-merge announcement in `prose`, or None."""
    for m in ANNOUNCE_RX.finditer(prose):
        if (not CONDITIONAL_RX.search(sentence_around(prose, m.start(), m.end()))
                and not _is_question(prose, m.end())):
            return m
    return None


def _blocks(m):
    blocks = (m.get("message") or {}).get("content") or m.get("content")
    return blocks if isinstance(blocks, list) else []


def _is_merge_call(block):
    inp = block.get("input")
    inp = inp if isinstance(inp, dict) else {}
    return any(
        MERGE_CALL_RX.search(str(part or ""))
        for part in (block.get("name"), inp.get("command"))
    )


def _result_text(block):
    content = block.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(b.get("text", "") for b in content if isinstance(b, dict))
    return ""


def _reports_merge(text, from_agent):
    """True when a merge call's (or a subagent's) result says a merge happened."""
    if from_agent:
        return bool(AGENT_MERGED_RX.search(NOT_MERGED_RX.sub("", text)))
    # `gh api -X PUT .../merge --jq .merged` prints only this word.
    return text.strip() == "true" or bool(CONFIRMED_RX.search(text))


def merge_confirmed(path):
    """True when, since the last user turn, a merge call or a subagent reported a merge."""
    merge_ids, agent_ids = set(), set()
    confirmed = False
    try:
        with open(path, encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                try:
                    m = json.loads(line)
                except Exception:
                    continue
                if _is_user_turn(m):
                    merge_ids, agent_ids, confirmed = set(), set(), False
                for b in _blocks(m):
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use" and _is_merge_call(b):
                        merge_ids.add(b.get("id"))
                    elif b.get("type") == "tool_use" and b.get("name") in AGENT_TOOLS:
                        agent_ids.add(b.get("id"))
                    elif (
                        b.get("type") == "tool_result"
                        and b.get("tool_use_id") in merge_ids | agent_ids
                        and not b.get("is_error")
                        and _reports_merge(_result_text(b), b.get("tool_use_id") in agent_ids)
                    ):
                        confirmed = True
    except Exception:
        return False
    return confirmed


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0

    path = payload.get("transcript_path") or ""
    text = last_assistant_text(path)
    if not text:
        return 0

    hit = find_announcement(strip_code(text))
    if not hit or merge_confirmed(path):
        return 0

    key = hashlib.sha256(text.encode()).hexdigest()[:16]
    sentinel = os.path.join(tempfile.gettempdir(), f".claude-merge-announce-guard-{key}")
    if os.path.exists(sentinel):
        return 0
    try:
        open(sentinel, "w", encoding="utf-8").close()
    except Exception:
        pass

    print(json.dumps({
        "decision": "block",
        "reason": (
            "Your message announces a future merge that no merge call since "
            f"the last user turn confirms: \"{hit.group(0).strip()}\".\n\n"
            "A reader takes \"merges as soon as it is clean\" as a plan that is "
            "running, and stops watching. Either the merge is authorized and "
            "you do it now and report it in the past tense, or it waits on the "
            "user's explicit merge words and the message should say exactly "
            "that. Rewrite the sentence to state the current state of each PR "
            "(open, clean, waiting on the user's merge words) instead of "
            "predicting a merge."
        ),
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
