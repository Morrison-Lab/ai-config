#!/usr/bin/env python3
"""PreToolUse (post_message), UserPromptSubmit and Stop: notice a reply that repeats itself.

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

ai-config#4445 is the same mistake outside a project thread: a session answered about
25 notices that a background agent was still running, each with the full status recap.
There the reply is the turn's last text, so the `Stop` event records it, in a record of
its own. When a background notice arrives as the prompt and the last two final replies
repeat each other, the hook asks for one line. The reminder comes before the third reply
is written, since a warning at `Stop` comes after the user has read it. Any other prompt
clears that record. A reply under MIN_RECAP words is not recorded, so a later recap is
compared with the recaps before it. A reply rewritten for a stop hook is not recorded
either. The hook does not judge whether the notice brings news, so the reminder says to
report news if there is any. It covers Claude Code, whose `Stop` event carries the reply
in `last_assistant_message`; from a harness that does not send that field, no final
reply is recorded and no reminder comes.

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

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from transcript_meta import has_only_agent_text  # noqa: E402

NAME = "remind-repeated-reply"
RUN = 4
REPEAT_SHARE = 0.3
RESEND_SHARE = 0.9
MIN_RUNS = 6  # a reply of a few words shares runs by chance
MIN_EARLIER = 2
KEEP = 20
MIN_RECAP = 25  # words; a shorter final reply is the one line the rule asks for

URL = re.compile(r"\]\([^)\s]*\)|https?://\S+")
# A line that the rules ask for in every report, so two reports share it by design.
REQUIRED = re.compile(r"^[ \t>*#-]*stopping point\b.*$", re.M)
WORD = re.compile(r"[a-z0-9#']+")
PERSON = re.compile(r"<message\b[^>]*\bfrom=\"human\"[^>]*\btrust=\"principal\"|<cited author=\"user\">")

NOTICE = "<task-notification"  # what a background task's notice holds
FINAL = "-final"  # added to the session's name for the record of final replies

NOTICE_MESSAGE = (
    "Your last two replies repeat each other, and this prompt is a background notice, not "
    "the user (ai-config#4445). If the notice brings a result, a failure or a decision, say "
    "just that. If nothing changed, answer in one line, with no status table, no question "
    "asked again and no list of what is still open; in a project thread, call `no_reply_needed` instead."
)

MESSAGE = (
    "This reply repeats one you already sent, and the user has not written since "
    "({count} replies). ai-config#3883: do not post it again. Refresh the checklist with "
    "`update_progress_checklist` and end the turn with `no_reply_needed`. "
    "If a stop hook is what asks for output, that call answers it. "
    "Post only a new result, a blocker, or a decision only the user can make, and then "
    "say just what is new."
)


def words(text):
    """The words of `text` in lower case, less link addresses, punctuation and required lines."""
    return WORD.findall(URL.sub(" ", REQUIRED.sub(" ", text.lower())))


def runs(text):
    """The set of four-word runs in `text`."""
    found = words(text)
    return {tuple(found[i:i + RUN]) for i in range(len(found) - RUN + 1)}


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


def on_prompt(session, prompt):
    """Clear the records that this prompt ends; the reminder to add, or None."""
    if PERSON.search(prompt):
        _save(session, [])
    if NOTICE not in prompt or not has_only_agent_text(prompt):
        _save(session + FINAL, [])
        return None
    last = _load(session + FINAL)[-2:]
    return NOTICE_MESSAGE if len(last) == 2 and share(*reversed(last)) >= REPEAT_SHARE else None


def respond(payload):
    """Act on one event; the reminder to add, or None."""
    session, event = str(payload.get("session_id") or ""), payload.get("hook_event_name")
    if not session:
        return None
    if event == "UserPromptSubmit":
        return on_prompt(session, str(payload.get("prompt") or ""))
    if event == "Stop":
        text = payload.get("last_assistant_message")
        if isinstance(text, str) and len(words(text)) >= MIN_RECAP and not payload.get("stop_hook_active"):
            _save(session + FINAL, _load(session + FINAL) + [text])
        return None
    text = (payload.get("tool_input") or {}).get("text")
    return check(session, text) if isinstance(text, str) else None


def main():
    if os.environ.get("AI_CONFIG_NO_REPEATED_REPLY_REMINDER") == "1":
        return 0
    try:
        payload = json.load(sys.stdin)
        note = respond(payload)
    except (OSError, ValueError, AttributeError) as exc:
        print(f"{NAME}: {exc}; not checking", file=sys.stderr)
        return 0
    if note:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": payload.get("hook_event_name") or "PreToolUse",
            "additionalContext": f"{NAME}: {note}"}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
