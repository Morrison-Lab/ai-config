#!/usr/bin/env python3
"""PreToolUse warn: a post gives an excuse where a fix or a named blocker belongs.

Ezra asked "what other lame excuses should we block?" (ai-config#6971, which
also holds #6968 and #6970), and later of a follow-up pull request put off until
others merge (#6969). `EXCUSES` lists one pattern for each. A pattern
warns when neither its sentence nor the sentence on either side says what was
done about it (`settled`), or that the gap is "by design". A count of none,
such as "no new non-blocking issues", is no excuse (`NONE_FOUND`). The put-off pull
request passes only with a reason to wait or a stack (`answered`).

Why not deny: ai-config#6971 asks for a warning first, and a deny for each
phrase once its false-positive rate is measured. Whether a fix was possible,
or a blocker real, is not in the words.

NOT READ, by choice: quoted text, code spans, replies that are not posted
through a project tool, and the same excuse in other words. The rule is
shared/workflow/report-mistakes-proactively.md. Fails open.
"""
from __future__ import annotations

import json
import os
import re
import sys

try:
    _LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                        "scripts", "lib")
    if _LIB not in sys.path:
        sys.path.insert(0, _LIB)
    from agent_notice import context_notice
    from quoted_words import QUOTED_RX
except Exception as _exc:  # broken install: say so, then allow
    print(f"warn-excuse-instead-of-fix: cannot load scripts/lib ({_exc}); "
          "not evaluating", file=sys.stderr)
    context_notice = None

TOOL = re.compile(r"^mcp__hearthbot__(?:reply|post_message|update_message"
                  r"|edit_message|request_decision|message_coordinator"
                  r"|message_thread)$")

NOT = r"(?:not|never|n't)"
CANNOT = r"(?:cannot|can't|can not|could not|couldn't)"
FINDING = (r"(?:finding|issue|bug|defect|failure|error|warning|nit|problem|typo"
           r"|item|comment|point|suggestion|remark)s?")
CHECK = r"(?:check|checker|hook|linter|guard|test|rule|gate)"
MINOR = r"(?:non-?blocking|pre-?existing)"
# "follow-up" alone is a pull request, but "a follow-up issue" is not one.
PR = (r"(?:PRs?|pull\s+requests?"
      r"|follow-?ups?(?!\s+(?!(?:after|once|when|until|for|on|to|that|which|and|will)\b)\w))")

DEFERRED_PR = "a pull request put off until another one merges"

# (name, patterns one sentence must all match, what the post should say instead)
EXCUSES = (
    ("a fix held back to keep the checks from restarting", (
        re.compile(
            r"\b(?:not|never|left|leav(?:e|ing)|held|hold(?:ing)?|skip(?:ped|ping)?"
            r"|defer(?:red|ring)?|avoid(?:s|ing)?|without)\b|n't\b", re.I),
        re.compile(
            r"\b(?:would|will|to|avoids?|without)\s+(?:only\s+|just\s+)?"
            r"(?:re-?start(?:ing)?|re-?trigger(?:ing)?|re-?set(?:ting)?|chang(?:e|ing)|mov(?:e|ing))"
            r"\s+(?:all\s+)?(?:(?:the|its|every)\s+)?(?:PR's\s+)?(?:checks?|CI|reviews?|head)\b"
            r"|\b(?:checks?|CI|reviews?|head)\s+(?:would|will)\s+"
            r"(?:re-?start|re-?run|re-?set|change|move)\b", re.I)),
     "Make the fix and push it."),
    ("a fixable finding called non-blocking or pre-existing", (re.compile(
        r"\b" + MINOR + r"\s+(?:\w+\s+)?" + FINDING + r"\b"
        r"|\b(?:" + FINDING + r"\b[^.;]{0,60}?|it|this|that|they|these|those|both|one)\s+"
        r"(?:is|are|was|were)\s+(?:all\s+|both\s+|only\s+)?" + MINOR + r"\b", re.I),),
     "Fix it, or link the issue that tracks it."),
    ("something said to be impossible to check from here", (re.compile(
        r"\b(?:" + CANNOT + r"\s+(?:be\s+)?|not\s+(?:be\s+)?)"
        r"(?:verif(?:y|ied|iable)|check(?:ed)?|test(?:ed)?|confirm(?:ed)?)\b[^.;]{0,60}?"
        r"\bfrom\s+(?:here|(?:the|a|this)\s+(?:cloud|session|thread|container|sandbox))\b", re.I),),
     "Say which other routes you tried, and who will check it."),
    ("a check said to miss the case", (re.compile(
        r"\b" + CHECK + r"\s+(?:(?:does|did|do)\s*" + NOT + r"|never)\s+"
        r"(?:match|catch|see|cover|flag|read|fire on)(?:e?s)?\s+"
        r"(?:this|that|these|those|it|them|such|the case)\b", re.I),),
     "Widen the check, or link the issue that tracks the gap."),
    ("an answer withheld because the source was not read", (re.compile(
        r"\b(?:did\s*|have\s*|had\s*)" + NOT + r"\s+(?:yet\s+)?"
        r"(?:read|check(?:ed)?|open(?:ed)?|look(?:ed)?\s+at|verif(?:y|ied))\b[^.;]{0,80}?"
        r"\b(?:so|and)\s+(?:I\s+)?" + CANNOT + r"\s+(?:say|tell|confirm|know)\b", re.I),),
     "Read it now, or say why it is out of reach and who will read it."),
    ("no good reason, with no cause", (re.compile(
        r"\b(?:no|without\s+(?:a|any))\s+good\s+reason\b(?!\s+(?:to|for|why)\b)"
        r"|\b(?:had|was)\s+no\s+good\s+reason\b", re.I),),
     "Name the cause: what you did, and what let it happen."),
    (DEFERRED_PR, (
        re.compile(r"\b(?:after|once|when|until)\b[^;]{0,80}?\bmerge(?:s|d)?\b", re.I),
        re.compile(
            r"\b(?:I|we)(?:'ll|\s+(?:will|can|plan\s+to|am\s+going\s+to))\s+(?:then\s+)?"
            r"(?:open|create|put\s+up)\s+"
            r"(?:(?:(?!issue|preview|page)[\w-]+\s+){0,4}?" + PR + r"\b(?!\s+work)"
            r"|(?:it|them)\b(?=\s*(?:[.,!]|$)|\s+(?:after|once|when)\b))"
            r"|\b" + PR + r"\s+will\s+(?:then\s+)?"
            r"(?:be\s+(?:opened|created)|follow|come\s+(?:after|once|when|later|next))\b", re.I)),
     "Open it now, from main or stacked on the one it depends on "
     "(skills/stack-prs/SKILL.md), or give the reason it must wait."),
)

# A review that found none: only these exact words, so an excuse that merely
# opens with "no" still warns.
NONE_FOUND = re.compile(
    r"\b(?:no|zero|0)\s+(?:(?:new|other|remaining|open|blocking|or)\s+){0,3}" + MINOR + r"\b"
    r"|\b(?:none\s+of\s+(?:these|those|them)|(?:no|zero|0)\s+" + FINDING + r")"
    r"\s+(?:is|are|was|were)\s+" + MINOR + r"\b", re.I)
ISSUE_LINK = " (issue link) "
# What was done. NEGATED, in the same clause before it, cancels it.
DONE = re.compile(
    r"\b(?:fixed|folded|pushed|corrected|repaired|widened|addressed|resolved|filed|tracked"
    r"|(?:re)?opened\s+(?:an?\s+)?(?:issue|PR))\b", re.I)
NEGATED = re.compile(r"\b(?:no|not|never|nothing|none|be|until|once)\b|n't\b", re.I)
CLAUSE_END = re.compile(r"[.!?;:,]|\b(?:and|but|so)\b", re.I)
# Where it is tracked, what stands in the way, or that the gap is meant.
NAMED = re.compile(
    re.escape(ISSUE_LINK.strip()) + r"|\b(?:issue|see|in|by)\s+[\w./-]*#\d+"
    r"|\([\w./-]*#\d+\)|#\d+\s+tracks\b"
    r"|\b(?:by\s+design|which\s+is\s+correct)\b"
    r"|\b(?:the|root)\s+(?:root\s+)?(?:cause|blocker)\s+(?:is|was)\b"
    r"|\b(?:refused|denied|returned\s+(?:an?\s+)?(?:error|[45]\d\d)|blocked\s+by)\b"
    r"|\b(?:waits?|waiting)\s+(?:on|for)\b(?!\s+your\s+(?:reply|answer|word))", re.I)


def settled(text: str) -> bool:
    """Whether text names a fix, an issue, a cause or a blocker."""
    if NAMED.search(text):
        return True
    for done in DONE.finditer(text):
        clause = CLAUSE_END.split(text[max(0, done.start() - 80):done.start()])[-1]
        if not NEGATED.search(clause):
            return True
    return False


# What answers DEFERRED_PR. The awaited merge is its excuse, and a fix or an issue
# beside it is about something else, so `settled` does not apply.
REASON_TO_WAIT = re.compile(r"\b(?:because|since)\b|\b(?:refused|denied)\b", re.I)
# Any form of the word counts, rather than a list of the phrases around it.
STACKED = re.compile(r"\bstack(?:s|ed|ing)?\b", re.I)
# Narrower than NEGATED: "will be stacked on" is a plan, not a denial.
NOT_STACKED = re.compile(r"\b(?:no|not|never|nothing|none|cannot)\b|n't\b", re.I)


def answered(name: str, near: str) -> bool:
    """Whether the sentences near an excuse say what was done about it."""
    if name != DEFERRED_PR:
        return settled(near)
    return bool(REASON_TO_WAIT.search(near)) or any(
        not NOT_STACKED.search(CLAUSE_END.split(near[max(0, m.start() - 80):m.start()])[-1])
        for m in STACKED.finditer(near))


def message_text(tool_input: dict) -> str:
    """The words a post or a decision card shows."""
    parts = [v for k, v in tool_input.items() if not k.endswith("_id")]
    for option in tool_input.get("options") or []:
        if isinstance(option, dict):
            parts += [option.get("label"), option.get("consequence")]
    return "\n".join(p for p in parts if isinstance(p, str))


def sentences(text: str) -> list[str]:
    """The post's sentences, with quotes, code spans and link targets removed."""
    text = text.replace("\u2019", "'")
    text = re.sub(r"```.*?```|`[^`\n]*`", " ", text, flags=re.S)
    text = re.sub(r"\]\([^()\s]*/issues/\d+[^()\s]*\)", "]" + ISSUE_LINK, text)
    text = re.sub(r"\]\([^()\s]*\)", "]", text)
    text = re.sub(r"https?://[\w.-]{1,100}/[\w./-]{0,200}?issues/\d+", ISSUE_LINK, text)
    text = NONE_FOUND.sub(" ", QUOTED_RX.sub(" ", text).replace("*", ""))
    return [s for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


def excuses(text: str) -> list[tuple[str, str, str]]:
    """Each unanswered excuse: its name, its sentence and the remedy."""
    lines = sentences(text)
    found = []
    for name, patterns, remedy in EXCUSES:
        for i, line in enumerate(lines):
            near = " ".join(lines[max(0, i - 1):i + 2])
            if all(p.search(line) for p in patterns) and not answered(name, near):
                found.append((name, " ".join(line.split())[:160], remedy))
                break
    return found


def main() -> int:
    if context_notice is None:
        return 0
    try:
        payload = json.load(sys.stdin)
        if not TOOL.search(str(payload.get("tool_name") or "")):
            return 0
        found = excuses(message_text(payload.get("tool_input") or {}))
    except Exception as exc:  # a warning must never stop a post
        print(f"warn-excuse-instead-of-fix: {type(exc).__name__}: {exc}; "
              "not evaluating", file=sys.stderr)
        return 0
    if found:
        listed = " ".join(f'"{line}" reads as {name}. {remedy}'
                          for name, line, remedy in found)
        print(context_notice(
            f"{listed} If this post already went out, do the fix now and edit the post. "
            "See shared/workflow/report-mistakes-proactively.md (ai-config#6971)."))
    return 0


if __name__ == "__main__":
    sys.exit(main())
