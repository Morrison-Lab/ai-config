#!/usr/bin/env python3
"""PreToolUse (post_message) and UserPromptSubmit: notice a reply that repeats itself.

ai-config#3883: a thread asked a question, the user went away, and the thread posted
the same unanswered question four times in 78 minutes in slightly different words.
The rule says that after two replies with nothing needed from the user, progress goes
on the status checklist. It was read and still broken, once per turn, because a stop
hook asked for output and a reply felt like the way to give it.

Two conditions, both needed:

1. At least two replies went out since the user last wrote.
2. At least REPEAT_SHARE of this reply's four-word runs already stood in ONE of them.

The first alone would fire on every third reply, the result the user is waiting for
included; the second alone would fire on a new reply that quotes the last one.

The hook keeps its own record of the replies, one file per session in the temporary
directory, because a cloud thread's transcript holds no replies to read (#6772).
A UserPromptSubmit whose text holds a person's own message clears it. A post that
another hook then denies is recorded too, so its corrected resend is compared as well:
the record drops an entry that the resend matches almost whole (RESEND_SHARE).

The run length and share were set from the issue's own example and from a thread's real
replies (test-remind-repeated-reply.py). A question asked again in wholly new words is
not caught.

Why not deny: ai-config#3883 asks for a warning, because whether a reply is needed (a
result, a blocker, a decision only the user can make) is not lexically decidable, and
denying such a reply costs more than the repeat does. AI_CONFIG_NO_REPEATED_REPLY_REMINDER=1 disables.
Writer and reviewer layers: shared/workflow/present-decisions-one-at-a-time.md and
.claude/agents/adversarial-reviewer.md. Fails open, reporting on stderr.
"""
import hashlib
import json
import os
import re
import sys
import tempfile

NAME = "remind-repeated-reply"
RUN = 4
REPEAT_SHARE = 0.3
RESEND_SHARE = 0.9
MIN_RUNS = 6  # a reply of a few words shares runs by chance
MIN_EARLIER = 2
KEEP = 20

URL = re.compile(r"\]\([^)\s]*\)|https?://\S+")
WORD = re.compile(r"[a-z0-9#']+")
PERSON = re.compile(r"<message\b[^>]*\bfrom=\"human\"[^>]*\btrust=\"principal\"|<cited author=\"user\">")

MESSAGE = (
    "This reply repeats one you already sent, and the user has not written since "
    "({count} replies). ai-config#3883: do not post it again. Refresh the checklist with "
    "`update_progress_checklist` and end the turn with `no_reply_needed`. "
    "If a stop hook is what asks for output, that call answers it. "
    "Post only a new result, a blocker, or a decision only the user can make, and then "
    "say just what is new."
)


def runs(text):
    """The set of four-word runs in `text`, links and punctuation dropped."""
    words = WORD.findall(URL.sub(" ", text.lower()))
    return {tuple(words[i:i + RUN]) for i in range(len(words) - RUN + 1)}


def share(new, old):
    """The fraction of the new reply's runs that the old one holds."""
    fresh = runs(new)
    return len(fresh & runs(old)) / len(fresh) if len(fresh) >= MIN_RUNS else 0.0


def _record_path(session):
    key = hashlib.sha256(session.encode()).hexdigest()[:16]
    return os.path.join(tempfile.gettempdir(), f".claude-replies-{key}.json")


def _load(session):
    try:
        with open(_record_path(session), encoding="utf-8") as fh:
            kept = json.load(fh)
    except (FileNotFoundError, ValueError):
        return []
    return [r for r in kept if isinstance(r, str)] if isinstance(kept, list) else []


def _save(session, replies):
    with open(_record_path(session), "w", encoding="utf-8") as fh:
        json.dump(replies[-KEEP:], fh)


def check(session, text):
    """Record the reply `text`; the reminder to add, or None."""
    earlier = _load(session)
    if earlier and share(text, earlier[-1]) >= RESEND_SHARE:
        earlier.pop()  # the same reply sent again after a denial replaces its first try
    _save(session, earlier + [text])
    if len(earlier) < MIN_EARLIER:
        return None
    if max(share(text, old) for old in earlier) < REPEAT_SHARE:
        return None
    return MESSAGE.format(count=len(earlier))


def main():
    if os.environ.get("AI_CONFIG_NO_REPEATED_REPLY_REMINDER") == "1":
        return 0
    try:
        payload = json.load(sys.stdin)
        session = str(payload.get("session_id") or "")
        if not session:
            return 0
        if payload.get("hook_event_name") == "UserPromptSubmit":
            if PERSON.search(str(payload.get("prompt") or "")):
                _save(session, [])
            return 0
        text = (payload.get("tool_input") or {}).get("text")
        note = check(session, text) if isinstance(text, str) else None
    except (OSError, ValueError, AttributeError) as exc:
        print(f"{NAME}: {exc}; not checking", file=sys.stderr)
        return 0
    if note:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "additionalContext": f"{NAME}: {note}"}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
