#!/usr/bin/env python3
"""PreToolUse deny: a reply or forge comment says a numbered PR has no review,
and this turn never read that PR's conversation comments.

ai-config#1958, three occurrences. On ucdavis/bcs#709 "has never had a review
verdict" was two hours stale. On ucdavis/bcs#728 `pulls/728/comments` returned
0 and was read as "no review", but that endpoint holds only inline comments,
and the reviewer posts its verdict as a conversation comment. On 2026-09-17
five PRs were called unreviewed when two carried a not-clean verdict.

Denies when a sentence names a PR (`#N`, `PR N` or a pull URL) and says it has no
review or verdict, AND no tool call since the last user message read PR N's
conversation comments (`gh api .../issues/N/comments`, `gh pr view N --json comments`,
the GitHub MCP `get_comments`, or `check-pr-fully-clean.py N`). One read lets
the retry through, so a true claim costs one call.

`no-stale-pr-status.py` cannot carry this: it skips negated sentences, and
this claim is a negation.

Limits: a claim that names no PR number is not seen, and the number is matched
without its repository. Quoted and code text is a citation. Fails OPEN on
parse trouble.
"""
import json
import os
import re
import sys

try:
    sys.path.insert(0, os.path.join(
        os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
    from claim_text import CONDITIONAL, SENTENCE, own_words
    from sibling import load_sibling
    from transcript_meta import is_skill_load_meta
    bash_bodies = load_sibling(
        __file__, "no-unlinked-style-guide-citation.py", required=True).bash_bodies
except Exception:  # broken install; main() fails open
    own_words = None
try:
    from transcript import transcript_records  # ai-config#5307
except ImportError as _exc:  # broken install: as if the transcript could not be read
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/transcript.py ({_exc})", file=sys.stderr)

    def transcript_records(path):
        raise OSError("scripts/lib/transcript.py is missing")

REPLY = re.compile(
    r"^mcp__(?:hearthbot__(?:reply|post_message|update_message|edit_message)"
    r"|github__(?:add_issue_comment|update_issue_comment"
    r"|add_reply_to_pull_request_comment|add_comment_to_pending_review"
    r"|pull_request_review_write))$")

PR_REF = re.compile(r"(?:#|/pull/|\bPR\s+)(\d+)\b")
# "no review findings" or "no review threads" is a claim about something else.
_REVIEW = (r"(?:\w+\s+){0,2}(?:reviews?|verdicts?)\b"
           r"(?!\s+(?:comments?|findings?|threads?|requests?|items?|issues?)\b)")
NO_REVIEW = re.compile(
    r"\bnever\s+(?:been\s+)?reviewed\b"
    r"|\bnever\s+(?:had|got|received)\s+(?:an?|any)\s+" + _REVIEW
    + r"|\b(?:is|are|remains?|still)\s+unreviewed\b"
    r"|\b(?:has|have|had|got|with|there(?:['\u2019]s|\s+(?:is|are|was|were)))\s+"
    r"(?:still\s+)?no\s+" + _REVIEW
    + r"|\bno\s+(?:review|verdict)\s+(?:has|exists|ran|was|yet)\b"
    r"|\b(?:has|have|had)(?:n['\u2019]t|\s+not)\s+(?:yet\s+)?been\s+reviewed\b",
    re.I)
QUOTED = re.compile(r"\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d")

# Only `gh api` counts for the API path, up to the end of its own command: any
# other client can post to the same path in more ways than a list can hold
# (ai-config#7252). The input is JSON, so a newline in it is a literal `\n`.
_GH_API = r"\bgh\s+api\b(?:(?!\\n)[^;&]){0,1000}?\bissues/"
COMMENTS_READ = re.compile(
    _GH_API + r"[^/\s]+/comments\b|\bcheck-pr-fully-clean\.py\b"
    r"|\bgh\s+pr\s+view\b.*(?:--comments\b|--json[ =]\S*comments)"
    r"|\"method\": \"get_comments\"", re.S)
LITERAL_READ = re.compile(_GH_API + r"(\d+)/comments\b")
# `gh api .../issues/N/comments -F body=@f` posts a comment; it reads nothing.
COMMENT_WRITE = re.compile(r"\bbody=|--input\b|(?:-X|--method)[ =]?POST\b")

REASON = (
    "[hook: no-unreviewed-claim-without-comments-read] This message says "
    "PR {prs} has no review (\"{claim}\"), but this turn never read its "
    "conversation comments, where the reviewer posts its verdict. "
    "`pulls/N/comments` holds only inline comments, so 0 there proves "
    "nothing. Run `python3 scripts/check-pr-fully-clean.py {first} -R "
    "<owner>/<repo>` or `gh api repos/<owner>/<repo>/issues/{first}/comments`, "
    "then post what it shows. ai-config#1958."
)


def claimed_unreviewed(text):
    """The first sentence saying a PR has no review, and every PR so claimed."""
    first, found = None, set()
    for sentence in SENTENCE.findall(QUOTED.sub(" ", own_words(text))):
        claim = NO_REVIEW.search(sentence)
        if not claim or CONDITIONAL.search(sentence.strip()):
            continue
        # The subject comes first: "#5 has no review and closes #3" is about #5.
        prs = PR_REF.findall(sentence[:claim.start()]) or PR_REF.findall(sentence)
        if prs:
            first = first or sentence.strip()
            found.update(prs)
    return first, sorted(found, key=int)


def _content(entry):
    message = entry.get("message")
    raw = message.get("content") if isinstance(message, dict) else entry.get("content")
    if isinstance(raw, str):
        return [{"type": "text", "text": raw}]
    return [b for b in raw or [] if isinstance(b, dict)]


def _starts_turn(entry, blocks):
    kinds = {b.get("type") for b in blocks}
    return (entry.get("type") == "user" and "text" in kinds
            and "tool_result" not in kinds and not is_skill_load_meta(entry))


def comment_reads(path):
    """The inputs of this turn's calls that read a PR's conversation comments."""
    reads = []
    for entry in transcript_records(path):
        blocks = _content(entry)
        if _starts_turn(entry, blocks):
            reads = []
            continue
        for block in blocks:
            if block.get("type") != "tool_use" or REPLY.search(block.get("name") or ""):
                continue
            call = json.dumps(block.get("input") or {})
            if COMMENTS_READ.search(call) and not COMMENT_WRITE.search(call):
                reads.append(call)
    return reads


def reads_pr(call, number):
    """Whether this call read PR `number`'s comments, not only another PR's."""
    if number in LITERAL_READ.findall(call):
        return True
    # What is left names its PR away from the path: a loop variable, a script
    # argument, or an MCP field.
    rest = LITERAL_READ.sub(" ", call)
    return bool(COMMENTS_READ.search(rest) and re.search(rf"\b{number}\b", rest))


def message_text(payload):
    name = str(payload.get("tool_name") or "")
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return ""
    if REPLY.search(name):
        return str(tool_input.get("text") or tool_input.get("body") or "")
    if name != "Bash":
        return ""
    return "\n\n".join(bash_bodies(str(tool_input.get("command") or ""),
                                   str(payload.get("cwd") or os.getcwd())))


def main() -> int:
    if own_words is None:
        return 0
    try:
        payload = json.load(sys.stdin)
        claim, prs = claimed_unreviewed(message_text(payload))
        if not claim:
            return 0
        reads = comment_reads(payload["transcript_path"])
    except Exception:
        return 0
    unread = [n for n in prs if not any(reads_pr(call, n) for call in reads)]
    if unread:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": REASON.format(
                prs=", ".join("#" + n for n in unread), first=unread[0],
                claim=claim[:160]),
        }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
