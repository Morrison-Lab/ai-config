#!/usr/bin/env python3
"""UserPromptSubmit reminder and PreToolUse deny: an answer says whether the agent should have asked it.

Ezra, 2026-12-28 (ai-config#7723): "Anytime I ask you a question, your response
should include whether you should have thought of that question yourself, and if
so, how you will ask yourself those kinds of questions in the future." The rule
is shared/workflow/ask-it-yourself-first.md.

On UserPromptSubmit, when the user's own words ask a question, it prints the rule
and the form of the line, and records in a small file for the session that a
check is owed. Outside a project thread it only prints. A wake with no message
from the user, another agent's message and a harness notice hold none of the
user's words, and neither do the earlier messages that a wake repeats as history.
In a project thread the user's words come inside the wake's triggering <message>
tag (principal_wake_bodies reads it), so bare text there is the harness's, and a
tap on a decision card holds the agent's words. A question that the coordinator
passes on is not recorded either: the coordinator owes the user that answer. The
file is the hook's own: a project thread has no transcript, and the record of its
calls starts afresh at each turn, so a question would drop out of it before the
answer.

On PreToolUse it DENIES an `mcp__hearthbot__` post_message, reply or update_message
while a check is owed, unless the post
- holds a complete check: "Should I have asked myself this?", then Yes or No with
  a reason, and after a Yes, in the same paragraph, a link to the rule, check or
  issue that will raise the question next time (no-empty-promises.md); or
- is marked `update_type: progress`; or
- is marked `update_type: needs_you` and asks the user something back.
Only the complete check settles what is owed, and it does so on PostToolUse, once
the post has gone out, so a post that another hook refuses settles nothing.

It also DENIES a post, progress posts and edits of a message included, that says
the agent's own attempt was refused or failed ("my first try was turned down")
when nothing in the post introduces a cause (a word such as "because", or a
colon, "with" or "as" right after the failure) and the failure is not under an
"if". Ezra had to ask why three times that day. Only the cause is checked: why it
was not prevented, and what prevents it now, are prose the reviewer reads.

A terminal reply is not a tool call, so there only the reminder and the reviewer
apply. Whether the Yes or No is honest is the reviewer's to judge.
ALLOW_NO_SELF_QUESTION_CHECK=1 overrides. Fails open on a missing helper or an
unreadable record, and says so on stderr.
"""
import html
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts", "lib"))

OVERRIDE = "ALLOW_NO_SELF_QUESTION_CHECK"
POST = re.compile(r"^mcp__hearthbot__(?:post_message|reply|update_message)$")
# An edit corrects an earlier message, so it owes no check of its own, though one in it settles what is owed.
EDIT = re.compile(r"^mcp__hearthbot__edit_message$")

# A question with no question mark: its first words must have a question's order.
_SUBJECT = r"(?:you|we|i|it|this|that|these|those|they|there|the|my|your|our)\b"
# "What changed is the config" and "What I want is this file" state something.
_STATEMENT = (r"(?!what\s+(?:" + _SUBJECT + r"|(?:happened|broke|failed|changed|matters|happens|follows)"
              r"\s+(?:is|are|was|were)\b))")
ASKS = re.compile(
    r"^\s*(?:(?:so|and|but|ok|okay|wait|also)\b[\s,]*){0,2}" + _STATEMENT + r"(?:"
    r"why\b(?!\s+not\W*$)|how\s+come\b"
    r"|what\s+(?:happened|broke|failed|changed|else|about)\b"
    r"|who\s+\w+\s+" + _SUBJECT +
    r"|(?:what|where|when|who|how|which)(?:'s|'re|'d)\b"
    r"|(?:what|where|when|who|how|which)(?:\s+\w+){0,2}?\s+(?:is|are|was|were|do|does|did|should|will"
    r"|would|can|could|has|have|am)(?:n't)?\s+" + _SUBJECT +
    r"|(?:is|are|was|were|did|does|has)(?:n't)?\s+(?!(?:fine|good|ok|okay|great|done)\b)\w+\s+\w"
    r"|should(?:n't)?\s+" + _SUBJECT +
    r"|(?:do|have)(?:n't)?\s+(?:you|we|they|i)\b)",
    re.I)
POLITE = re.compile(r"\b(?:do|would)\s+you\s+mind\b|^\s*how\s+about\s+you\b", re.I)
# A request for an answer is a question however politely it is put; "ok?" asks for none.
INFORM = re.compile(r"\btell\s+me\b|\b(?:why|explain)\b(?!\.\w)[^?]*\?", re.I)
OK_TAG = re.compile(r"(?:^|[,;])\s*ok(?:ay)?\s*\?\W*$", re.I)
REMINDER_BLOCK = re.compile(r"<system-reminder\b[^>]*>.*?</system-reminder>", re.S)
# A tap on a decision card: the agent wrote the label and the question. The same
# shape as RX_TAP_BODY in block-merge-without-clean-checker.py.
TAP = re.compile(r'\A\s*Chose ".*?" on the decision card asking ".*"\s*\Z', re.S)
HARNESS_TAG = re.compile(r"^\s*<(?:wake|[a-z]+(?:-[a-z]+)+)\b", re.I)

CHECK = re.compile(
    r"\bshould\s+I\s+have\s+(?:asked|thought\s+of)\s+(?:myself\s+)?(?:this|that|it|these|those)"
    r"(?:\s+questions?)?(?:\s+myself)?\s*\?[\s*_]*(?P<verdict>yes|no|partly)\b"
    r"(?P<rest>.*?)(?=\n[ \t]*\n|\Z)",
    re.I | re.S)
CODE = re.compile(r"^ {0,3}(```|~~~).*?^ {0,3}\1[^\n]*$|`[^`\n]*`|^ {0,3}>[^\n]*$"
                  r"|^(?: {4}|\t)[^\n]*$|\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d", re.M | re.S)
# A blank of the form left as it was, such as "<reason>"; "<https://...>" is a link.
BLANK = re.compile(r"<(?!https?:)[^<>\n]*>")
LINK = re.compile(r"https?://\S+|\]\([^)\s]+\)")

OWN_FAILURE = re.compile(
    r"\b(?:(?:my|our)\s+(?:own\s+)?(?:(?:first|second|last|earlier|previous|initial)\s+)?"
    r"(?:thread\s+)?(?:try|attempt|start|call|push|post|launch|request|command)"
    r"|the\s+first\s+(?:thread\s+)?(?:try|attempt|start))"
    r"(?:\s+(?:to|at)\b[^.!?\n]{0,40}?)?\s+"
    r"(?:(?:was|were|got|ha[sd]\s+been)\s+(?:\w+\s+)?(?:refused|rejected|denied|turned\s+down|blocked)|(?:ha[sd]\s+)?failed)\b"
    r"|\bI\s+(?:was|got)\s+(?:refused|denied|turned\s+down)\b",
    re.I)
CAUSE = re.compile(
    r"\b(?:because|since|due\s+to|caused?|causes|reason|unknown|missing|lacked|without"
    r"|why\b(?![^.!?\n]*\?)"  # "that is why", "no idea why yet"; not "Why did it fail?"
    r"|(?:had|did|was|were)(?:\s+not|n't)|forgot|skipped|left\s+out"
    r"|(?:do\s+not|don't)\s+(?:yet\s+)?know|not\s+(?:yet\s+)?(?:known|sure))\b", re.I)

# "failed: <error>", "failed with a 403", "failed (HTTP 403)", "refused as main moved".
CAUSE_NEXT = re.compile(r"\s*(?::|\((?:HTTP\s+)?\d{3}\b|\(?(?:with|by|as|after)\b)", re.I)
HYPOTHETICAL = re.compile(r"\b(?:if|whether|unless)\b[^.!?\n]*\Z", re.I)

# One sentence to a line, as no-packed-sentences-in-chat.py requires of a post.
NO_FORM = "Should I have asked myself this?\nNo: <reason>."
YES_FORM = ("Should I have asked myself this?\nYes: <the sign I missed>.\nNext time <when>, I ask "
            "<the general question>, in [<the rule, check or issue>](<link>).")
FORM = f"\n\n{NO_FORM}\n\nor, with Partly in place of Yes where it fits,\n\n{YES_FORM}\n\n"
REMINDER = (
    "Self-question reminder: the user asked a question. In the reply that answers it, after the "
    "answer, say whether you should have thought of the question yourself, and if so how you will "
    "ask yourself that kind of question from now on (Ezra, 2026-12-28). Write it on its own lines, as" + FORM +
    "A Yes needs the rule or check changed, or an issue filed, in this turn "
    "(shared/workflow/ask-it-yourself-first.md)."
)


def asked(text, polite_request):
    """The first sentence of the user's words that asks something, or None."""
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text.replace(chr(0x2019), "'")):
        polite = POLITE.search(sentence) or (polite_request.search(sentence) and not ASKS.match(sentence))
        if (polite and not INFORM.search(sentence)) or OK_TAG.search(sentence):
            continue
        if polite:
            return sentence.strip()
        if re.search(r"\?[\s\"')*_]*$", sentence) or ASKS.match(sentence):
            return sentence.strip()
    return None


def causeless_failure(prose):
    """The words that report the agent's own failure in a post that gives no cause, or None."""
    # A check may hold the cause, but its "only you know why" is none.
    prose = CHECK.sub(lambda check: re.sub(r"\bwhy\b", " ", check.group(0), flags=re.I), prose)
    for match in OWN_FAILURE.finditer(prose):
        if not (CAUSE.search(prose) or CAUSE_NEXT.match(prose, match.end())
                or HYPOTHETICAL.search(prose[:match.start()])):
            return match.group(0)
    return None


def users_words(prompt, typed_text):
    """What the user typed in this prompt; "" when it holds only agents' or harness text."""
    from push_delete_approval import principal_wake_bodies
    from transcript_meta import is_project_session, strip_injected_text
    if is_project_session():
        bodies = map(html.unescape, principal_wake_bodies(REMINDER_BLOCK.sub("", prompt)))
        return typed_text("\n".join(body for body in bodies if not TAP.match(body)))
    rest = strip_injected_text(prompt)
    return "" if HARNESS_TAG.match(rest) else typed_text(rest)


def find_check(text):
    """The post's check, or None; one that starts in code or in quotes is an example."""
    examples = [match.span() for match in CODE.finditer(text)]
    match = CHECK.search(text)
    while match and any(start <= match.start() < end for start, end in examples):
        match = CHECK.search(text, match.start() + 1)
    return match


def check_problem(text):
    """What is missing from a post's check, or None when it is complete."""
    match = find_check(text)
    if not match:
        return "it does not say whether you should have asked yourself the question"
    rest = BLANK.sub("", match.group("rest"))
    if not re.search(r"\w", LINK.sub(" ", rest)):
        return "its check gives no reason after the Yes or No"
    if match.group("verdict").lower() != "no" and not LINK.search(CODE.sub(" ", rest)):
        return ("its check says Yes or Partly but, in that paragraph, links nothing that will raise the question next "
                "time; change the rule or check, or file the issue, and link it")
    return None


def owed_path(payload):
    """The file that says which question still needs its check, or "" with no session id."""
    from call_ledger import ledger_path
    path = ledger_path(payload)
    return path[:-len(".jsonl")] + ".question" if path else ""


def deny(reason):
    """The PreToolUse output that refuses the post."""
    return json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny",
        "permissionDecisionReason": "[hook: require-self-question-check] " + reason}})


def on_prompt(payload, status, correction):
    """Record a question and return the reminder, or None."""
    words = users_words(str(payload.get("prompt") or ""), correction.typed_text)
    question = asked(words, status.REQUEST)
    if not question:
        return None
    from transcript_meta import is_project_session
    path = owed_path(payload) if is_project_session() else ""
    if path:
        from call_ledger import private_opener
        try:
            os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
            with open(path, "w", encoding="utf-8", opener=private_opener) as fh:
                fh.write(question[:200])
        except OSError as exc:
            print(f"require-self-question-check: {exc}; only reminding", file=sys.stderr)
    return REMINDER


def on_post(payload, correction):
    """The denial of this post, or None."""
    given = payload.get("tool_input") or {}
    text = str(given.get("text") or "")
    prose = correction.typed_text(text)
    failure = causeless_failure(prose)
    if failure:
        return deny(
            f"This post says \"{failure}\" and gives no cause, so the user has to ask why. Say what caused "
            "it, why it was not prevented, and what prevents it now; if you do not know why yet, say that. See "
            f"shared/workflow/ask-it-yourself-first.md. {OVERRIDE}=1 overrides.")
    path = owed_path(payload)
    if not path or not os.path.exists(path):
        return None
    problem = check_problem(text)
    if problem is None or EDIT.match(payload["tool_name"]):
        return None
    kind = given.get("update_type")
    if kind == "progress" or (kind == "needs_you" and re.search(r"\?(?=[\s*_)]|$)", CHECK.sub(" ", prose))):
        return None
    with open(path, encoding="utf-8") as fh:
        question = fh.read()
    return deny(
        f"The user asked \"{question}\", and no reply has settled the check on it: {problem}. Ezra, 2026-12-28: "
        "\"Anytime I ask you a question, your response should include whether you should have thought of that "
        "question yourself, and if so, how you will ask yourself those kinds of questions in the future.\" After "
        "the answer, add" + FORM + "See shared/workflow/ask-it-yourself-first.md. A post that only reports work "
        f"under way passes as `update_type: progress`. {OVERRIDE}=1 overrides.")


def after_post(payload):
    """Settle what is owed once a post with a complete check has gone out."""
    path = owed_path(payload)
    if path and os.path.exists(path) and check_problem(str((payload.get("tool_input") or {}).get("text") or "")) is None:
        os.remove(path)


def main():
    """Run the hook on the event given on stdin."""
    if os.environ.get(OVERRIDE):
        return 0
    try:
        payload = json.load(sys.stdin)
        from sibling import load_sibling
        correction = load_sibling(__file__, "remind-encode-user-correction.py", required=True)
        out = None
        if payload.get("hook_event_name") == "UserPromptSubmit":
            status = load_sibling(__file__, "no-status-line-answer-to-question.py", required=True)
            out = on_prompt(payload, status, correction)
        elif any(rx.match(str(payload.get("tool_name") or "")) for rx in (POST, EDIT)):
            if payload.get("hook_event_name") == "PostToolUse":
                after_post(payload)
            else:
                out = on_post(payload, correction)
    except Exception as exc:
        print(f"require-self-question-check: {type(exc).__name__}: {exc}; not checked", file=sys.stderr)
        return 0
    if out:
        print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
