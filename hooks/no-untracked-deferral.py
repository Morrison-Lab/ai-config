#!/usr/bin/env python3
"""PreToolUse: a forge comment that defers a review finding links the issue it filed.

ai-config#6966. On Morrison-Lab/mcs#447 an agent answered an optional review
suggestion by saying it was skipping it, linked only the issue that blocked
the change, and filed nothing. The rule was already written in
`skills/ard/SKILL.md` ("Deferrals must be tracked"), so Ezra asked whether a
warning is enough, and this denies.

Denies a review reply, review comment or PR/issue comment when one of its
paragraphs, list items or table rows:

  1. puts a finding off, in one of the wordings in DEFERRAL, and
  2. does not say where it is tracked.

"Says where it is tracked" means an issue reference (an `/issues/<n>` link,
`repo#<n>` or `#<n>`) in the same block as a tracking word (TRACKED: "filed",
"tracked in", "deferred to #<n>", ...). A reference alone is not enough, because the
comment on mcs#447 had one: it named the blocker, not a new issue. In a table
row a reference alone is enough, since the ARD summary table has a column for
it.

Only a comment that talks about a review is judged (REVIEW), so an ordinary
note that some work is out of scope passes. Quoted lines, code and HTML
comments are ignored, and so is a denial of deferral ("nothing deferred").

DEFERRAL is a closed list of the wordings that state the decision. It does not
try to catch every way to say "later": a deferral worded another way is the
reviewer's to find (.claude/agents/adversarial-reviewer.md#deferred-findings-with-no-issue).
The hook cannot tell whether the linked issue covers the finding either.

Which calls post a comment, and their bodies, come from
`no-unlinked-style-guide-citation.py`; a body it cannot read passes.

Writer rule: skills/ard/SKILL.md.
`ALLOW_UNTRACKED_DEFERRAL='<reason>'` in front of the command overrides; the
value must be a reason of three words or more, which the transcript keeps.
Fails open on any parse trouble.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts", "lib"))

OVERRIDE = "ALLOW_UNTRACKED_DEFERRAL"
OVERRIDE_CALL = re.compile(OVERRIDE + r"=(?:'([^']*)'|\"([^\"]*)\")")
MIN_REASON_WORDS = 3

REVIEW = re.compile(
    r"\b(?:findings?|reviews?|reviewers?|reviewed|suggest(?:s|ed|ions?)|nits?|optional"
    r"|non-block(?:ing|ers?))\b", re.I)

LATER_CHANGE = r"(?:separate|later|future|follow-?up|different|another)"
CHANGE = r"(?:PR|MR|pull request|merge request|change|round|pass)"
DEFERRAL = re.compile(
    r"\bdefer(?:red|ring|s)?\b"
    r"|\b(?:leave|leaving|left|save|saving|saved)\b[^.]{0,60}\bfor (?:later|(?:a |an )?"
    + LATER_CHANGE + r"\b)"
    r"|\bskipp(?:ing|ed) (?:this|that|the|it)\b"
    r"|\bout of scope\b"
    r"|\b(?:in|to) (?:a |an )?" + LATER_CHANGE + r" " + CHANGE + r"\b"
    r"|\bnot (?:addressed|addressing|fixed|fixing|changed|changing|done|doing)"
    r" (?:it |this |that )?(?:here|in this " + CHANGE + r")\b", re.I)
NEGATED = re.compile(
    r"\b(?:no|not|none|nothing|never|neither|without|zero|0|didn't|don't|isn't|wasn't)"
    r"(?:\s+\S+){0,2}\s*$", re.I)
NONE_AFTER = re.compile(r"^\W*(?:items?|findings?)?\W*(?:none|nothing|0)\b", re.I)

ISSUE_REF = re.compile(r"/(?:issues|work_items)/\d+|(?<![\w&])(?:[\w./-]+)?#\d+\b", re.I)
TRACKED = re.compile(
    r"\bdefer(?:red|ring)? (?:to|in) \[?(?:https?://\S+/|[\w./-]*#)\d"
    r"|\b(?:filed|filing|tracks?|tracked|tracking|opened|recorded|covered (?:by|in)"
    r"|follow-?up issue|(?:is|now|new|own|as|to) (?:an? )?issue)\b", re.I)

QUOTE_OR_COMMENT = re.compile(r"<!--.*?-->|^[ \t]*>[^\n]*$", re.S | re.M)
BLOCK_START = re.compile(r"\n[ \t]*\n|\n(?=[ \t]*(?:[-*+]|\d+[.)])[ \t]|[ \t]*\|)")

# The refusal text lives in hooks/messages/ (shared/coding/prose-in-files.md).
DENY_MESSAGE = os.path.join(HERE, "messages", "no-untracked-deferral.md")
DENY_FALLBACK = ("[hook: no-untracked-deferral] This comment puts a finding off (\"{words}\") "
                 "without saying which issue tracks it. File one and link it (ai-config#6966).")


def deny_text(words):
    """The refusal, read from DENY_MESSAGE; DENY_FALLBACK if it is missing."""
    try:
        with open(DENY_MESSAGE, encoding="utf-8") as fh:
            return fh.read().strip().format(words=words)
    except (OSError, KeyError, ValueError, IndexError) as exc:
        print(f"no-untracked-deferral: cannot read {DENY_MESSAGE} ({exc}); "
              "using the short refusal", file=sys.stderr)
        return DENY_FALLBACK.format(words=words)


def deferral_in(block):
    """The first wording in `block` that puts something off, or None."""
    for match in DEFERRAL.finditer(block):
        if NEGATED.search(block[:match.start()]) or NONE_AFTER.match(block[match.end():]):
            continue
        return match.group(0)
    return None


def is_tracked(block):
    """True when `block` names the issue that tracks what it puts off."""
    if not ISSUE_REF.search(block):
        return False
    return block.startswith("|") or bool(TRACKED.search(block))


def untracked_deferral(body, code):
    """The wording of the first untracked deferral in a comment body, or None."""
    prose = code.sub(" ", QUOTE_OR_COMMENT.sub(" ", body))
    if not REVIEW.search(prose):
        return None
    for block in (" ".join(b.split()) for b in BLOCK_START.split(prose)):
        words = deferral_in(block)
        if words and not is_tracked(block):
            return words
    return None


def is_overridden(command):
    """True when the call, or the environment, gives a reason for the override."""
    given = [a or b for a, b in OVERRIDE_CALL.findall(command)]
    given.append(os.environ.get(OVERRIDE, ""))
    return any(len(reason.split()) >= MIN_REASON_WORDS for reason in given)


def denial(payload):
    from sibling import load_sibling
    posts = load_sibling(__file__, "no-unlinked-style-guide-citation.py")
    tool_input = payload.get("tool_input")
    if posts is None or not isinstance(tool_input, dict):
        return None
    tool = str(payload.get("tool_name") or "")
    command = ""
    if tool.lower() in posts.BASH_TOOLS:
        command = str(tool_input.get("command") or "")
        bodies = posts.bash_bodies(command, str(payload.get("cwd") or os.getcwd()))
    elif posts.MCP_TOOL.search(tool):
        bodies = list(posts.strings(tool_input))
    else:
        return None
    found = [words for words in (untracked_deferral(b, posts.CODE) for b in bodies) if words]
    if not found or is_overridden(command):
        return None
    return deny_text("\", \"".join(dict.fromkeys(found)))


def main() -> int:
    try:
        reason = denial(json.load(sys.stdin))
    except Exception as exc:
        print(f"no-untracked-deferral: passed unchecked ({exc!r})", file=sys.stderr)
        return 0
    if reason:
        json.dump({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason}}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
