#!/usr/bin/env python3
"""UserPromptSubmit reminder and PreToolUse deny: an answer says whether the agent should have asked it.

Ezra, 2026-12-28 (ai-config#7723): "Anytime I ask you a question, your response
should include whether you should have thought of that question yourself, and if
so, how you will ask yourself those kinds of questions in the future." The rule
is shared/workflow/ask-it-yourself-first.md.

On UserPromptSubmit, when the user's message asks a question, it prints the rule
and the form of the line, so the first reply can hold it.

On PreToolUse it DENIES an `mcp__hearthbot__post_message` when all of these hold:
- the user's latest message asks a question (a sentence ends with "?", or a line
  opens as one: "why ...", "where's ...", "did you ..."), and is not only a
  polite request ("can you push that?");
- no post since then carried a complete check;
- this post is not marked `update_type: progress`;
- this post carries no complete check: the words "Should I have asked myself
  this?", then Yes or No with a reason, and after a Yes a link to the rule,
  check or issue that will raise the question next time (no-empty-promises.md).

It also DENIES a post_message, progress posts included, that says the agent's own
attempt was refused or failed ("my first try was turned down") when no word in
the post introduces a cause. Ezra had to ask why three times that day. Only the
cause is checked: why it was not prevented, and what prevents it now, are prose
the reviewer reads.

A post that another hook refused, or that failed, does not count as sent.
A project thread has no transcript, so there it reads the thread's own record of
its calls (scripts/lib/call_ledger.py). A terminal reply is not a tool call, so
there only the reminder and the reviewer apply. Whether the Yes or No is honest
is the reviewer's to judge. ALLOW_NO_SELF_QUESTION_CHECK=1 overrides. Fails open
on parse trouble or a missing helper.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts", "lib"))

OVERRIDE = "ALLOW_NO_SELF_QUESTION_CHECK"
POST = "mcp__hearthbot__post_message"
MIN_WORDS = 4

ASKS = re.compile(
    r"^\s*(?:(?:so|and|but|ok|okay|wait|also)\b[\s,]*)?(?:"
    r"(?:why|where|who|how)(?:'?s|'?re|'?d)?\b"
    r"|what(?:'?s|'?re|'?d)?\b(?!\s+(?:i|we)\s+(?:want|need|mean|meant)\b)"
    r"|(?:did|didn't|do|does|doesn't|have|haven't|has|hasn't|is|isn't|are|aren't|was|wasn't"
    r"|were|weren't|should|shouldn't)\s+(?:you|we|i|it|this|that|they|there)\b)",
    re.I)
CHECK = re.compile(
    r"\bshould\s+I\s+have\s+(?:asked|thought\s+of)\s+(?:myself\s+)?(?:this|that|it|these|those)"
    r"(?:\s+questions?)?(?:\s+myself)?\s*\?[\s*_]*(?P<verdict>yes|no|partly)\b(?P<rest>.*)",
    re.I | re.S)
LINK = re.compile(r"https?://\S+")
OWN_FAILURE = re.compile(
    r"\b(?:my|our)\s+(?:own\s+)?(?:(?:first|second|last|earlier|previous|initial)\s+)?"
    r"(?:try|attempt|start|call|push|post|launch|request|message|command)\b[^.!?\n]{0,60}?"
    r"\b(?:(?:was|were|got|been)\s+(?:\w+\s+)?(?:refused|rejected|denied|turned\s+down|blocked)|failed)\b",
    re.I)
CAUSE = re.compile(
    r"\b(?:because|since|due\s+to|caused?|causes|reason|why|missing|lacked|without|needed|needs"
    r"|(?:had|did|was|were)(?:\s+not|n'?t)|forgot|skipped|left\s+out)\b", re.I)

FORM = (
    "`Should I have asked myself this? No: <reason>.` or "
    "`Should I have asked myself this? Yes: <the sign I missed>. Next time <when>, I ask "
    "<the general question>, in [<the rule, check or issue>](<link>).`"
)
REMINDER = (
    "Self-question reminder: the user asked a question. In the reply that answers it, after the "
    "answer, say whether you should have thought of the question yourself, and if so how you will "
    "ask yourself that kind of question from now on (Ezra, 2026-12-28). Write it as " + FORM +
    " A Yes needs the rule or check changed, or an issue filed, in this turn "
    "(shared/workflow/ask-it-yourself-first.md)."
)


def siblings():
    """The two sibling hooks whose readers of the user's words this hook shares."""
    from sibling import load_sibling
    return (load_sibling(__file__, "no-status-line-answer-to-question.py", required=True),
            load_sibling(__file__, "remind-encode-user-correction.py", required=True))


def asks_question(text, polite_request):
    """True when a sentence of the user's words asks something, not a polite request."""
    sentences = [s for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]
    return any((re.search(r"\?[\s\"')*_]*$", s) or ASKS.match(s)) and not polite_request.search(s)
               for s in sentences)


def check_problem(text):
    """What is missing from a post's check, or None when it is complete."""
    match = CHECK.search(text)
    if not match:
        return "it does not say whether you should have asked yourself the question"
    rest = match.group("rest")
    if len(re.findall(r"[A-Za-z0-9']+", LINK.sub(" ", rest))) < MIN_WORDS:
        return "its check gives no reason after the Yes or No"
    if match.group("verdict").lower() != "no" and not LINK.search(rest):
        return ("its check says Yes but links nothing that will raise the question next time; "
                "change the rule or check, or file the issue, and link it")
    return None


def user_text(record):
    """The text of a user record, or "" for a tool result."""
    content = (record.get("message") or {}).get("content")
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text") or "" for b in content or []
                     if isinstance(b, dict) and b.get("type") == "text")


def check_owed(lines, words_of, is_question):
    """True when the latest question from the user has had no post with a complete check."""
    owed = posted = False
    sent = {}
    for line in lines:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if not isinstance(record, dict) or record.get("isSidechain"):
            continue
        role = record.get("type") or record.get("role")
        content = (record.get("message") or {}).get("content")
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict):
                continue
            if role == "assistant" and block.get("type") == "tool_use" and block.get("name") == POST:
                sent[block.get("id")] = str((block.get("input") or {}).get("text") or "")
            elif block.get("type") == "tool_result" and block.get("tool_use_id") in sent:
                text = sent.pop(block["tool_use_id"])
                if not block.get("is_error"):
                    posted = True
                    owed = owed and check_problem(text) is not None
        if role == "user":
            words = words_of(user_text(record))
            if words.strip():
                if is_question(words):
                    owed, posted = True, False
                elif posted:
                    owed = False
    return owed


def deny(reason):
    """The PreToolUse output that refuses the post."""
    return json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny",
        "permissionDecisionReason": "[hook: require-self-question-check] " + reason}})


def decide(payload):
    """The text to print for this event, or None."""
    status, correction = siblings()

    def words_of(raw):
        return status.human_words(raw, correction.typed_text)

    def is_question(words):
        return asks_question(words, status.REQUEST)

    if payload.get("hook_event_name") == "UserPromptSubmit":
        return REMINDER if is_question(words_of(str(payload.get("prompt") or ""))) else None
    given = payload.get("tool_input") or {}
    if payload.get("tool_name") != POST:
        return None
    text = str(given.get("text") or "")
    prose = correction.typed_text(text)
    failure = OWN_FAILURE.search(prose)
    if failure and not CAUSE.search(prose):
        return deny(
            f"This post says \"{failure.group(0)}\" and gives no cause, so the user has to ask why. Say what caused "
            "it, why it was not prevented, and what prevents it now; if you do not know the cause yet, say that. See "
            f"shared/workflow/ask-it-yourself-first.md. {OVERRIDE}=1 overrides.")
    if given.get("update_type") == "progress":
        return None
    problem = check_problem(text)
    if problem is None:
        return None
    from call_ledger import evidence_path
    from tool_names import standard_lines
    path = evidence_path(payload)
    if not path:
        return None
    with open(path, encoding="utf-8", errors="ignore") as fh:
        if not check_owed(standard_lines(fh), words_of, is_question):
            return None
    return deny(
        f"The user asked a question, and {problem}. Ezra, 2026-12-28: \"Anytime I ask you a question, your "
        "response should include whether you should have thought of that question yourself, and if so, how you "
        "will ask yourself those kinds of questions in the future.\" After the answer, add " + FORM +
        " See shared/workflow/ask-it-yourself-first.md. A post that only reports work under way passes as "
        f"`update_type: progress`. {OVERRIDE}=1 overrides.")


def main():
    """Run the hook on the event given on stdin."""
    if os.environ.get(OVERRIDE):
        return 0
    try:
        out = decide(json.load(sys.stdin))
    except Exception as exc:
        print(f"require-self-question-check: {type(exc).__name__}: {exc}; not checked", file=sys.stderr)
        return 0
    if out:
        print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
