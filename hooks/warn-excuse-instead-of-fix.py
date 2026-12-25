#!/usr/bin/env python3
"""PreToolUse warn: a post gives an excuse where a fix or a named blocker belongs.

Ezra asked "what other lame excuses should we block?" (ai-config#6971, which
also holds #6968 and #6970). `EXCUSES` lists one pattern for each. A pattern
warns when neither its sentence nor the sentence on either side says what was
done about it (`SETTLED`).

Why not deny: whether a fix was possible, or a blocker real, is not in the
words. ai-config#6971 asks for a warning first, and a deny for each phrase
once its false-positive rate is measured.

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
FINDING = r"(?:finding|issue|bug|defect|failure|error|warning|nit|problem|typo)s?"
CHECK = r"(?:check|checker|hook|linter|guard|test|rule|gate)"

# (name, pattern, what the post should say instead)
EXCUSES = (
    ("a fix held back to keep the checks from restarting", re.compile(
        r"\b(?:(?:would|will|to avoid|avoids?|without)\s+(?:only\s+|just\s+)?"
        r"(?:re-?start(?:ing)?|re-?trigger(?:ing)?|re-?set(?:ting)?|chang(?:e|ing)|mov(?:e|ing))"
        r"\s+(?:(?:the|all|its|every)\s+)*(?:PR's\s+)?(?:checks?|CI|reviews?|head)\b)", re.I),
     "Make the fix and push it."),
    ("a fixable finding called non-blocking or pre-existing", re.compile(
        r"\b(?:non-?blocking|pre-?existing)\s+(?:\w+\s+)?" + FINDING + r"\b"
        r"|\b" + FINDING + r"\b[^.;]{0,60}?\b(?:is|are|was|were)\s+"
        r"(?:all\s+|both\s+|only\s+)?(?:non-?blocking|pre-?existing)\b", re.I),
     "Fix it, or link the issue that tracks it."),
    ("something said to be impossible to check from here", re.compile(
        r"\b(?:" + CANNOT + r"\s+(?:be\s+)?|not\s+(?:be\s+)?)"
        r"(?:verif(?:y|ied|iable)|check(?:ed)?|test(?:ed)?|confirm(?:ed)?)\b[^.;]{0,60}?"
        r"\bfrom\s+(?:here|(?:the|a|this)\s+(?:cloud|session|thread|container|sandbox))\b", re.I),
     "Say which other routes you tried, and who will check it."),
    ("a check said to miss the case", re.compile(
        r"\b" + CHECK + r"\s+(?:(?:does|did|do)\s*" + NOT + r"|never)\s+"
        r"(?:match|catch|see|cover|flag|read|fire on)(?:e?s)?\b", re.I),
     "Widen the check, or link the issue that tracks the gap."),
    ("an answer withheld because the source was not read", re.compile(
        r"\b(?:did\s*|have\s*|had\s*)" + NOT + r"\s+(?:yet\s+)?"
        r"(?:read|check(?:ed)?|open(?:ed)?|look(?:ed)?\s+at|verif(?:y|ied))\b[^.;]{0,80}?"
        r"\b(?:so|and)\s+(?:I\s+)?" + CANNOT + r"\s+(?:say|tell|confirm|know)\b", re.I),
     "Read it now, or say why it is out of reach and who will read it."),
    ("no good reason, with no cause", re.compile(
        r"\b(?:no|without\s+(?:a|any))\s+good\s+reason\b", re.I),
     "Name the cause: what you did, and what let it happen."),
)

# What was done, or what stands in the way. "will fix" and "not fixed" are neither.
SETTLED = re.compile(
    r"(?<!not )(?<!n't )(?<!never )(?<!be )(?<!un)"
    r"\b(?:fixed|folded|pushed|corrected|repaired|widened|filed|tracked|merged|opened|reopened)\b"
    r"|\b(?:the|root)\s+(?:root\s+)?(?:cause|blocker)\s+(?:is|was)\b"
    r"|\b(?:refused|denied|returned\s+(?:an?\s+)?(?:error|[45]\d\d)|blocked\s+by)\b"
    r"|\b(?:waits?|waiting)\s+(?:on|for)\b", re.I)


def message_text(tool_input: dict) -> str:
    """The words a post or a decision card shows."""
    parts = [tool_input.get(k) for k in ("text", "message", "question", "reason")]
    for option in tool_input.get("options") or []:
        if isinstance(option, dict):
            parts += [option.get("label"), option.get("consequence")]
    return "\n".join(p for p in parts if isinstance(p, str))


def sentences(text: str) -> list[str]:
    """The post's sentences, with quotes, code spans and link targets removed."""
    text = text.replace("\u2019", "'")
    text = re.sub(r"```.*?```|`[^`\n]*`", " ", text, flags=re.S)
    text = re.sub(r"\]\([^)\s]*\)", "]", text)
    text = QUOTED_RX.sub(" ", text).replace("*", "")
    return [s for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


def excuses(text: str) -> list[tuple[str, str, str]]:
    """Each unanswered excuse: its name, its sentence and the remedy."""
    lines = sentences(text)
    found = []
    for name, pattern, remedy in EXCUSES:
        for i, line in enumerate(lines):
            near = " ".join(lines[max(0, i - 1):i + 2])
            if pattern.search(line) and not SETTLED.search(near):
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
