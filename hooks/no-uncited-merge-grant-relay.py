#!/usr/bin/env python3
"""PreToolUse deny: a relay says the user granted a merge and attaches none of his messages.

ai-config#5208. Coordinator, 2026-11-09: it told the runner that an Ezra
message naming no PRs (an instruction to fix the safety check) counted as an
mwc. The runner could not see the message, so it could not see the mistake.
A paraphrase is never a merge grant (skills/mwc/SKILL.md): the message itself
has to travel with the claim, copied by the server through the tool's
attachment list, so whoever merges reads the user's own words.

DENIES a message to another session (message_thread, message_coordinator,
start_thread) when both hold:
  - a sentence claims a merge grant, in one of two forms: the user ("Ezra",
    "the user") with a granting verb ("said", "approved", "gave", ...) and a
    merge word after it ("merge", "merging", "mwc", "mwr"), or "you may|can
    merge" and "you are cleared|authorized|free to merge";
  - no list in the call holds a message id ("cmsg_...").
A question, a sentence with a negation, quoted or code text, and git's own
uses of the word ("merge main", "merge conflict", "merge queue") are no claim.

Only those forms are matched; other wordings are left to the reviewer
(.claude/agents/adversarial-reviewer.md). The hook cannot read the attached
message, so an attachment that grants nothing passes here and is the
receiver's to refuse. It does not ask for PR numbers either: a typed `mwc` is
session-wide and names none. Fails open on input it cannot parse.
"""
import json
import os
import re
import sys

RELAY_TOOLS = re.compile(r"^mcp__hearthbot__(?:message_thread|message_coordinator|start_thread)$")
MESSAGE_ID = re.compile(r"^cmsg_\w+$")
MERGE_WORD = (
    r"\b(?:mwcs?\b|mwrs?\b|merg(?:e|es|ing)\b"
    r"(?!\s+(?:`?(?:origin/)?main\b|conflicts?\b|queue\b|gate\b|hook\b|guard\b|checker\b|order\b"
    r"|commits?\b|base\b|check\b|block\b|policy\b|rules?\b)))"
)
VERB = (
    r"\b(?:said|says|typed|wrote|gave|gives|granted|grants|approved|approves|authorized|authorizes"
    r"|okayed|ok'?d|cleared|confirmed|told|wants)\b"
)
CLAIM = re.compile(
    r"\b(?:ezra|the\s+user)\b[^\n]{0,60}?" + VERB + r"[^\n]{0,80}?" + MERGE_WORD
    + r"|\byou\s+(?:may|can)\s+(?:now\s+)?" + MERGE_WORD
    + r"|\byou(?:\s+are|'re)\s+(?:now\s+)?(?:cleared|authorized|free|allowed)\s+to\s+" + MERGE_WORD,
    re.I)
NEGATED = re.compile(r"\b(?:no|not|never|nothing|without|cannot)\b|n't\b", re.I)
CODE = re.compile(r"```.*?```|`[^`\n]*`|\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d", re.S)
SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")
REASON_FILE = os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "messages", "no-uncited-merge-grant-relay.md")


def keep_grant_words(match):
    """Quoted text becomes a placeholder, except a quoted grant word: Ezra said "mwc"."""
    inner = match.group(0).strip("`\"\u201c\u201d").strip()
    word = re.match(r"(?:mwcs?|mwrs?|merge)\b", inner, re.I)
    return word.group(0) if word and "\n" not in inner else "quoted"


def claimed_grant(text):
    """The first sentence of *text* that claims a merge grant, or None."""
    for sentence in SENTENCE_END.split(CODE.sub(keep_grant_words, text)):
        if sentence.rstrip().endswith("?") or NEGATED.search(sentence):
            continue
        if CLAIM.search(sentence):
            return sentence.strip()
    return None


def attaches_message(tool_input):
    """True when any list in the call holds a message id."""
    return any(
        isinstance(item, str) and MESSAGE_ID.match(item)
        for value in tool_input.values() if isinstance(value, list)
        for item in value)


def decide(payload):
    if not RELAY_TOOLS.match(payload.get("tool_name") or ""):
        return None
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict) or attaches_message(tool_input):
        return None
    text = "\n".join(v for v in tool_input.values() if isinstance(v, str))
    claim = claimed_grant(text)
    if claim is None:
        return None
    with open(REASON_FILE, encoding="utf-8") as fh:
        return fh.read().replace("{claim}", claim[:160])


def main():
    try:
        payload = json.load(sys.stdin)
        reason = decide(payload) if isinstance(payload, dict) else None
    except (ValueError, OSError, TypeError):
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
