#!/usr/bin/env python3
"""PreToolUse: a project thread must not ask the user for a merge or `mwc`.

ai-config#5155. Ezra's rule (2026-11-09): owner threads never ask him for a
merge or an `mwc`. The coordinator puts a PR on his merge line once the agy
review and the fully-clean checker have passed, and a thread's job ends at
reporting the final head to the coordinator. On 2026-11-07 a thread told him it
would ask for `mwc` and was corrected twice (ai-config#5058).

Scope: a thread session's user-visible tools, `mcp__hearthbot__post_message`
and `request_decision` (also `reply`, `update_message`, `edit_message`). The
coordinator and every other session are never blocked, because the coordinator
is the one that asks. A thread session is recognized as in
no-self-thread-link.py: its transcript says "You are a Thread Session".

Blocks (deny) text, a question or an option that asks the user to merge, to
give `mwc`, or for permission to merge. Inline code is NOT ignored, since the
ask usually sits in a code span. A past-tense report ("the coordinator has it
on the merge line") is allowed. `ALLOW_MERGE_ASK=1` overrides. Fails open on
any parse trouble.

The fixed-form card asking to merge a PR whose merge the auto-mode classifier
refused in this session, with no release since, is allowed (ai-config#6263;
block-redo-denied-write-via-other-tool.py's `card_ref` gives the form). A
standing grant does not clear that denial, and that hook refuses the retry
until the user taps the card or names the PR, so the card is the one permitted
way forward. A message gets no such pass: it reports, and the card asks. The
check is that hook's `is_denied_merge_card`.
"""
import json
import os
import re
import sys

OVERRIDE = "ALLOW_MERGE_ASK"
TOOL = re.compile(
    r"^mcp__hearthbot__(?:reply|post_message|update_message|edit_message|request_decision)$")
THREAD_SESSION = "You are a Thread Session"

_VERB = (r"(?:say|type|write|reply|respond|send|post|give|grant|issue|need|needs|"
         r"needed|want|wants|require|requires|awaiting|await|waiting\s+(?:for|on)|"
         r"ask(?:ing)?(?:\s+\w+)?\s+for|request(?:ing)?)")
_WAITS = r"\b(?:awaiting|waiting\s+(?:for|on)|needs?)\s+(?:your|ezra'?s?)\s+"
_OK = r"(?:approval|ok|okay|go-ahead)\b"
_CLAUSE = r"(?:[^.;\n?!]|\.(?=\w))*"  # a dot inside a URL or a file name ends no clause
ASKS = [
    re.compile(rf"\b{_VERB}\b[^.\n?!]{{0,40}}?\bmwc\b", re.I),
    re.compile(r"\bmwc\b[^.\n]{0,20}\b(?:please|needed|required|from you|from ezra)\b", re.I),
    re.compile(r"\b(?:can|could|may|should|shall)\s+i\s+merge\b", re.I),
    re.compile(r"\b(?:want|would you like)\s+me\s+to\s+merge\b", re.I),
    re.compile(r"\b(?:ok|okay|fine|good)\s+to\s+merge\s*\?", re.I),
    re.compile(r"\b(?:permission|approval|go-ahead|ok|okay)\s+(?:to|for)\s+(?:the\s+)?merge\b", re.I),
    re.compile(r"\bplease\s+merge\b", re.I),
    re.compile(_WAITS + r"merge\b", re.I),
    # "Needs your OK" alone may ask for a push or another step (ai-config#5638), so
    # it needs a form of "merge" in the same clause, a PR earlier in it, or a numbered
    # or linked PR later in it ("OK to push, then open the PR" asks for no merge). The clause
    # ends at . ; ? ! or a line end. Nothing else about the wording is read, so a
    # clause that names one of them beside an OK for something else is denied too.
    re.compile(rf"(?:\bmerg(?:e[sd]?|ing)\b|\bPR\b|#\d+|/pull/\d+){_CLAUSE}{_WAITS}{_OK}", re.I),
    re.compile(rf"{_WAITS}{_OK}{_CLAUSE}(?:\bmerg(?:e[sd]?|ing)\b|\bPR\s+\d|#\d|/pull/\d)", re.I),
    re.compile(r"\b(?:waiting|awaiting)\s+(?:for\s+)?(?:you|ezra)\s+to\s+merge\b", re.I),
    # The line he types is a merge ask under another name, and so is the line
    # itself printed for him to paste (ai-config#6017). It needs a word that asks
    # for the line, since "I merged it on your merge line" is a report. "Send" and
    # the like count only as a command (after "please" or opening a sentence), since
    # "thanks for taking the time to send your merge line" is a report too. A plain
    # "typed line" may approve something else, so it must name the runner thread.
    re.compile(
        r"(?:\b(?:needs?|awaiting|waiting\s+(?:for|on)|(?:next|left)\s+is)"
        r"|(?:^[ \t*-]*|[.!?:]\s+|\bplease\s+)(?:send|type|paste|post))\s+(?:your|ezra's)\s+"
        r"(?:(?:typed\s+)?merge\s+line|typed\s+line\s+in\s+the\s+runner\s+thread)\b",
        re.I | re.M),
    re.compile(r"^[ \t]*`?mwc[ \t]+[\w./-]+[ \t#]+\d+(?:[ \t]+[0-9a-f]{7,40})?`?[ \t]*$", re.I | re.M),
]

# There is deliberately no negation check. A negated mention ("I am not asking for
# mwc") is denied too: the fix is one rewording, whereas every negation heuristic
# tried (a fixed window, a clause split) let a real ask through behind a hedge
# ("Not sure, but can I merge") or a connector ("... and please merge").

REASON = (
    '[hook: no-merge-ask-in-post-message] This post asks the user for a merge or `mwc` '
    '("{phrase}"). Owner threads never ask Ezra for either (ai-config#5155, 2026-11-09): '
    "the coordinator puts a PR on his merge line after the agy review and the fully-clean "
    "checker pass.\n"
    "Send the PR link and its final head SHA to the coordinator with message_coordinator "
    "instead, and tell the user in the past tense that the coordinator has it. "
    "Set ALLOW_MERGE_ASK=1 only when the user asked this thread to ask."
)


def is_thread_session(transcript_path) -> bool:
    try:
        with open(transcript_path, encoding="utf-8", errors="replace") as f:
            return THREAD_SESSION in f.read(200_000)
    except (OSError, TypeError, ValueError):
        return False


def user_text(tool_input: dict) -> str:
    parts = [tool_input.get("text"), tool_input.get("question")]
    for opt in tool_input.get("options") or []:
        if isinstance(opt, dict):
            parts += [opt.get("label"), opt.get("consequence")]
    return "\n".join(p for p in parts if isinstance(p, str))


def merge_ask(text: str):
    """The first phrase that asks for a merge or mwc, or None."""
    for pattern in ASKS:
        m = pattern.search(text)
        if m:
            return " ".join(m.group(0).split())
    return None


def denial(payload: dict):
    if os.environ.get(OVERRIDE):
        return None
    if not isinstance(payload, dict):
        return None
    if not TOOL.search(str(payload.get("tool_name") or "")):
        return None
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    text = user_text(tool_input)
    phrase = merge_ask(text)
    if not phrase or not is_thread_session(payload.get("transcript_path")):
        return None
    if is_denied_merge_card(tool_input, payload.get("transcript_path")):
        return None
    return REASON.format(phrase=phrase) + denied_merge_note(payload.get("transcript_path"), text)


def _redo():
    """The sibling classifier-denial guard, or None."""
    lib = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                       "scripts", "lib")
    if lib not in sys.path:
        sys.path.insert(0, lib)
    try:
        from sibling import load_sibling
        return load_sibling(__file__, "block-redo-denied-write-via-other-tool.py", "_sib_redo")
    except Exception:
        return None


def is_denied_merge_card(card, path) -> bool:
    """True when `card` is the fixed-form ask about a refused merge (ai-config#6263)."""
    redo = _redo()
    try:
        return bool(redo and redo.is_denied_merge_card(card, str(path or "")))
    except Exception:
        return False


def denied_merge_note(path, text) -> str:
    """The pointer to the fixed card for each refused PR *text* names (ai-config#6263)."""
    redo = _redo()
    try:
        return redo.denied_merge_note(str(path or ""), text) if redo else ""
    except Exception:
        return ""


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    reason = denial(payload)
    if reason:
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
