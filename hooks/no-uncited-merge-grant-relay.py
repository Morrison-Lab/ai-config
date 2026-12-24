#!/usr/bin/env python3
"""PreToolUse deny: a relay says the user granted a merge and attaches none of his messages.

ai-config#5208. Coordinator, 2026-11-09: it told the runner that an Ezra
message naming no PRs (an instruction to fix the safety check) counted as an
mwc. The runner could not see the message, so it could not see the mistake.
A paraphrase is never a merge grant (skills/mwc/SKILL.md): the message itself
has to travel with the claim, copied by the server through the tool's
attachment list, so whoever merges reads the user's own words.

DENIES a message to another session (message_thread, message_coordinator,
start_thread) when no list in the call holds a message id ("cmsg_...") and a
sentence has one of these forms, where USER is "Ezra" or "the user" and PR
is a reference such as "lds#12", a pull request link, or "it", "them",
"both" or "the PR" at the end of its clause (a comma ends one only before
"so", since it may open a list of verbs):
  - USER said, typed, wrote, gave or granted mwc or mwr, ending the clause or
    followed by a colon, "for", "on" or "all";
  - USER approved, authorized, okayed or cleared the merge, the merge of PR,
    or merging PR;
  - USER said to, or told, cleared or authorized you to merge, or USER said
    "merge", with or without PR;
  - "You may|can merge", or "You are cleared|authorized|free|allowed to merge",
    with or without PR, at the start of a sentence.
The list is a summary, and the patterns below are the definition: they also
match variants of these words, such as "says", "mwcs", "these PRs", and "me" or
"us" for "you", and small optional words, such as "just", "now" and "an".
A question passes, and so does a sentence with a negation or a condition
("only after", "once", "if", "whether"). Quoted text is dropped
unless it opens with a grant word (Ezra said "mwc"), and then it reads as if
it had no quotes.

Every other wording is left to the reviewer
(.claude/agents/adversarial-reviewer.md): "merge" is also a git and an editing
word, and wider patterns denied ordinary messages. The hook cannot read the
attached message, so an attachment that grants nothing passes here and is the
receiver's to refuse. It does not ask for PR numbers either: a typed `mwc` is
session-wide and names none. Fails open on input it cannot parse.
"""
import json
import os
import re
import sys

RELAY_TOOLS = re.compile(r"^mcp__hearthbot__(?:message_thread|message_coordinator|start_thread)$")
MESSAGE_ID = re.compile(r"^cmsg_\w+$")
USER = r"\b(?:ezra|the\s+user)\s+(?:has\s+|just\s+|already\s+)*"
# A comma may open a list of verbs, so it ends the clause only before "so".
END = r"(?:\s+now)?\s*(?:\.(?!\w)|[;!)]|,\s+so\b|$)"
# A pull request named by number or link, or a bare word for one that ends its clause.
PR = (
    r"(?:(?:the\s+|both\s+)?(?:PR\s+)?(?:[\w./-]*#\d+|https?://\S+/pull/\d+)(?![\w'])"
    r"|(?:it|them(?:\s+all)?|both|(?:the|this|that|these|both|all)\s+PRs?)" + END + ")"
)
MWC = r"(?:an?\s+|the\s+|his\s+)?(?:mwc|mwr)s?(?:\s+(?:for|on|all)\b|:|" + END + ")"
CLAIM = re.compile(
    USER + r"(?:said|says|typed|wrote|gave|granted)(?:\s+(?:you|me|us))?:?\s+" + MWC
    + "|" + USER + r"(?:approved|authorized|okayed|cleared)\s+"
    r"(?:the\s+merge(?:" + END + r"|\s+of\s+" + PR + r")|merging\s+" + PR + ")"
    + "|" + USER + r"(?:(?:said|says)(?:\s+to|:)?|(?:told|cleared|authorized)\s+(?:you|me|us)\s+to)\s+"
    r"merge(?:" + END + r"|\s+" + PR + ")"
    + r"|^\W*you\s+(?:(?:may|can)|are\s+(?:cleared|authorized|free|allowed)\s+to)\s+(?:now\s+)?"
    r"merge(?:" + END + r"|\s+" + PR + ")",
    re.I)
EXEMPT = re.compile(
    r"\b(?:no|not|never|nothing|without|cannot|if|unless|until|once|when|whether|after|before)\b|n't\b", re.I)
LINK = re.compile(r"\[[^\[\]\n]*\]\((https?://[^()\s]+)\)")
CODE = re.compile(r"```.*?```|`[^`\n]*`|\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d", re.S)
SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")
REASON_FILE = os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "messages", "no-uncited-merge-grant-relay.md")


def keep_grant_words(match):
    """A quote that opens with a grant word (Ezra said "mwc") keeps its words; others go."""
    inner = match.group(0).strip("`\"\u201c\u201d").strip()
    return inner if re.match(r"(?:mwcs?|mwrs?|merge)\b", inner, re.I) else "quoted"


def claimed_grant(text):
    """The first sentence of *text* that claims a merge grant, or None."""
    for sentence in SENTENCE_END.split(CODE.sub(keep_grant_words, LINK.sub(r"\1", text).replace("**", ""))):
        if sentence.rstrip(" )*_").endswith("?") or EXEMPT.search(sentence):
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
