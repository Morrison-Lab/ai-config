#!/usr/bin/env python3
"""Predicates for classifying harness-generated transcript metadata.

Claude Code injects several different kinds of harness-generated content as
a `type: "user"` transcript entry with `isMeta: true`: loaded skill bodies,
scheduled continuations, and harness/hook feedback. Morrison-Lab/ai-config#3860
identified that treating every `isMeta` entry as "not a real user turn" is too
broad: a SCHEDULED CHECK-IN CONTINUATION (from a `ScheduleWakeup`/cron fire,
delivered through a queue enqueue/dequeue pair) also arrives as `isMeta: true`,
and it IS a genuine new turn carrying real elapsed time -- collapsing it into
the skill-load carve-out silently expired a clock reading (or any other
turn-scoped state) across a real gap.

Conversely, Morrison-Lab/ai-config#3914 identified that harness-injected hook
feedback and system notifications (which also arrive as `type: "user"`) were
being read by issue-freshness guards as genuine user prose, retargeting guards
to incident examples cited inside hook messages.

THE THREE SHAPES
----------------
Verified against 1,072 real `isMeta: true` entries across 896 local transcripts
under `~/.claude/projects` (measured 2026-09-22):

  * `sourceToolUseID` present (108 entries): 103 begin
    "Base directory for this skill: ..."; the other 5 are a skill
    re-invocation notice ("(Re-invocation of /post-merge -- the skill
    instructions were previously loaded...") or a skill's own rendered body
    ("# Update Config Skill\n..."). All 108 are skill-load content
    (classified by `is_skill_load_meta`).
  * `sourceToolUseID` absent, `promptSource: "sdk"` (270 entries): a
    dispatched/scheduled task continuation ("Check CI/review status on
    Morrison-Lab/ai-config PR #2070...", "Quota-sprint orchestrator
    tick..."). A genuine new turn with real elapsed time.
  * `sourceToolUseID` absent, no `promptSource` (694 entries): harness
    "Stop hook feedback" and "[SYSTEM NOTIFICATION - NOT USER INPUT]"
    injections. Machine output, classified by `is_harness_meta` and
    `is_hook_feedback`.

No `(sourceToolUseID present, promptSource: "sdk")` combination occurred in
the sample, so the two are mutually exclusive in practice.
"""
from __future__ import annotations

import json
import os
import re

# Recognizable hook/harness output preambles injected into the transcript.
# Used to distinguish machine/hook feedback from user prose (ai-config#3914).
RX_HOOK_PREAMBLE = re.compile(
    r"""(?xi)
    ^\s*(?:
        # Stop hook feedback (Claude Code)
        Stop\ hook\ feedback:
        # PreToolUse / PostToolUse / UserPromptSubmit / Stop hook context
        | (?:[A-Za-z0-9_.:<>-]+\s+)?hook\s+additional\s+context:
        # [hook: <name>]
        | \[\s*hook:\s*[A-Za-z0-9_.-]+\s*\]
        # <name> hook <status>: (e.g. no-mistake-without-a-hook hook success:)
        | [A-Za-z0-9_.-]+\s+hook\s+(?:success|warning|warn|error|failed|failure|blocked|block|info|feedback):
        # Harness system notification
        | \[\s*SYSTEM\s+NOTIFICATION\b[^\]]*\]
    )
    """
)


def is_skill_load_meta(entry: dict) -> bool:
    """True when `entry` is a loaded skill's body, not a real user turn.

    A skill-load `isMeta` entry always carries `sourceToolUseID` (the
    `Skill` tool_use it was injected for); nothing else observed carrying
    `isMeta: true` does -- see the module docstring for the transcript
    survey this is derived from. A scheduled check-in continuation
    (`isMeta: true`, `sourceToolUseID` absent, often `promptSource: "sdk"`)
    is a genuine new turn and must NOT match this predicate.
    """
    if not isinstance(entry, dict):
        return False
    return bool(entry.get("isMeta")) and bool(entry.get("sourceToolUseID"))


def is_harness_meta(entry: dict) -> bool:
    """True when `entry` is harness-injected metadata (e.g. hook feedback, system notification),
    not a real user turn or scheduled continuation.

    In Claude Code transcripts, harness injections carry `isMeta: true`,
    no `sourceToolUseID` (unlike skill loads), and no `promptSource`
    (unlike scheduled continuations, which have `promptSource: "sdk"`).
    """
    if not isinstance(entry, dict):
        return False
    if not bool(entry.get("isMeta")):
        return False
    if bool(entry.get("sourceToolUseID")):
        return False
    if entry.get("promptSource") == "sdk":
        return False
    return True


def is_hook_feedback_text(text: str) -> bool:
    """True when `text` begins with a recognized hook or harness preamble."""
    if not isinstance(text, str):
        return False
    return bool(RX_HOOK_PREAMBLE.search(text))


def is_hook_feedback(entry: dict) -> bool:
    """True when `entry` is hook feedback or harness notification, either via
    isMeta structure (is_harness_meta) or recognized hook preamble in its text content."""
    if not isinstance(entry, dict):
        return False
    if is_harness_meta(entry):
        return True
    msg = entry.get("message")
    content = msg.get("content") if isinstance(msg, dict) else entry.get("content")
    if isinstance(content, str):
        if is_hook_feedback_text(content):
            return True
    elif isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                if is_hook_feedback_text(block.get("text", "")):
                    return True
            elif isinstance(block, str):
                if is_hook_feedback_text(block):
                    return True
    return False


# A user record's text that the harness injected, not the person typed: a
# leading <system-reminder> / <task-notification> / <command-name> /
# <local-command-stdout> element, or an interruption notice.
_INJECTED_TAGS = "system-reminder|task-notification|command-name|local-command-stdout"
_RX_INJECTED_ELEMENT = re.compile(
    rf"^\s*<(?:{_INJECTED_TAGS})\b[^>]*>.*?(?:</(?:{_INJECTED_TAGS})>|\Z)",
    re.S | re.I,
)
# A message from another session, a subagent's hand-back included, as the harness
# writes it: the element, under a lead-in line, a <system-reminder> wrapper, both,
# or neither, then the harness's note about it (ai-config#6704). The harness
# indents each line of the agent's text, so only a closing tag at the start of a
# line ends the element, and a closing tag the agent quotes does not.
_PEER_LEAD = r"Another Claude session sent a message[^\n]*"
_RX_PEER_MESSAGE = re.compile(
    rf"^\s*(?:<system-reminder\b[^>]*>\s*)?(?:{_PEER_LEAD}\n\s*)?"
    r"<(agent-message|cross-session-message)\b.*?(?:\n</\1>|\Z)"
    r"(?:\s*That \"other Claude session\"[^\n]*)?(?:\s*</system-reminder\b[^>]*>)?"
    rf"|^\s*{_PEER_LEAD}(?:\n\s*)?\Z",
    re.S | re.I)
_RX_INTERRUPT = re.compile(r"^\s*\[Request interrupted[^\]]*\]?", re.I)


# A background task's notice, with the harness's lead-in, or a system reminder.
# Unlike `_RX_INJECTED_ELEMENT` this leaves out `<command-name>`, which records a
# slash command the person ran.
_RX_NOTICE = re.compile(
    r"^\s*(?:\[SYSTEM NOTIFICATION\b[^\]\n]*\][^<]*)?"
    r"<(system-reminder|task-notification)\b[^>]*>.*?(?:</\1>|\Z)",
    re.S | re.I)


def has_only_agent_text(text: str) -> bool:
    """True when `text` holds only other agents' messages and harness notices.

    A subagent's hand-back is such a message. False for an empty text, and for
    one where anything the person typed or ran remains.
    """
    if not isinstance(text, str) or not text.strip():
        return False
    rest = text
    while True:
        stripped = _RX_NOTICE.sub("", _RX_PEER_MESSAGE.sub("", rest, count=1), count=1)
        if stripped == rest:
            return not rest.strip()
        rest = stripped


def strip_injected_text(text: str) -> str:
    """`text` with its leading harness-injected elements removed.

    A record can be wholly injected (nothing remains), or an injected prefix
    followed by what the person typed (the typed text remains). An unclosed
    injected element runs to the end of the text.
    """
    if not isinstance(text, str):
        return ""
    while True:
        stripped = _RX_PEER_MESSAGE.sub("", text, count=1)
        stripped = _RX_INJECTED_ELEMENT.sub("", stripped, count=1)
        stripped = _RX_INTERRUPT.sub("", stripped, count=1)
        if stripped == text:
            return text.strip()
        text = stripped


_RX_REMINDER = re.compile(r"<system-reminder\b[^>]*>.*?</system-reminder>", re.S | re.I)
_RX_AGENT_MESSAGE = re.compile(r"<(?:agent|cross-session)-message\b", re.I)


def is_reminder_only(entry: dict) -> bool:
    """True when a user record holds system reminders and nothing else.

    A reminder lands inside a turn and never starts one. One that wraps another
    agent's message is that message, so it is not counted here.
    """
    msg = entry.get("message") if isinstance(entry, dict) else None
    content = msg.get("content") if isinstance(msg, dict) else (entry or {}).get("content")
    if isinstance(content, str):
        texts = [content]
    elif isinstance(content, list) and content and all(
            isinstance(b, dict) and b.get("type") == "text" for b in content):
        texts = [b.get("text") or "" for b in content]
    else:
        return False
    text = "\n".join(texts)
    return bool(_RX_REMINDER.search(text)) and not _RX_AGENT_MESSAGE.search(text) \
        and not _RX_REMINDER.sub("", text).strip()


def opens_stop_turn(entry: dict) -> bool:
    """True when `entry` starts a new stretch of agent work, whoever sent it.

    Wider than `is_real_user_turn`: a project wake, a background task's notice
    and another agent's message each start one, since the agent runs again and
    stops again. A Stop hook that reads "this turn's" replies needs this one.
    It counts the same records as `turn_id.extract_turn_id`, which keys the
    once-per-turn block: a hook that looked back past a record that function
    counts would block the same old reply again at every wake (ai-config#5421).
    Known limit: a notice recorded in the middle of a turn also counts.
    """
    if not isinstance(entry, dict) or (entry.get("type") or entry.get("role")) != "user":
        return False
    if (entry.get("isSidechain") or is_skill_load_meta(entry) or is_harness_meta(entry)
            or is_reminder_only(entry)):
        return False
    msg = entry.get("message")
    content = msg.get("content") if isinstance(msg, dict) else entry.get("content")
    if isinstance(content, list):
        return not any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content)
    return isinstance(content, str)


def is_real_user_turn(entry: dict) -> bool:
    """True when `entry` is a turn the person typed, which opens a new turn.

    False for: a non-user record, a sidechain record, a tool_result carrier,
    a skill body, hook feedback, a record the harness marks as a peer's, and a
    record whose every text is harness-injected, another agent's message included. A record mixing an injected prefix with typed text is
    a real turn.
    """
    if not isinstance(entry, dict):
        return False
    if (entry.get("type") or entry.get("role")) != "user":
        return False
    if entry.get("isSidechain") or is_skill_load_meta(entry) or is_hook_feedback(entry):
        return False
    origin = entry.get("origin")
    if isinstance(origin, dict) and origin.get("kind") == "peer":
        return False
    msg = entry.get("message")
    content = msg.get("content") if isinstance(msg, dict) else entry.get("content")
    if isinstance(content, str):
        return bool(strip_injected_text(content))
    if not isinstance(content, list):
        return False
    if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
        return False
    texts = [b.get("text") or "" for b in content
             if isinstance(b, dict) and b.get("type") == "text"]
    return any(strip_injected_text(t) for t in texts)



# --- ai-config#6755: a session with no transcript on disk ---
#
# A claude.ai project thread (CLAUDE_CODE_PROJECTS_SESSION=1) keeps no
# transcript under ~/.claude/projects: the directory is absent, so the
# `transcript_path` a hook receives names no file (measured 2026-12-15 and
# 2026-12-16). A hook that demands evidence from the current turn then reads
# an empty turn and refuses every attempt, however often the check is run:
# a deadlock, reported as "the check did not run" when the truth is that the
# hook cannot see.


def is_project_session() -> bool:
    """True in a claude.ai project thread, the one place measured to keep no transcript."""
    return (os.environ.get("CLAUDE_CODE_PROJECTS_SESSION") == "1"
            or os.environ.get("CLAUDE_CODE_ENTRYPOINT") == "remote_projects")


def _holds_a_turn(line: bytes) -> bool:
    """True when a transcript line is a user or assistant record."""
    try:
        entry = json.loads(line)
    except ValueError:
        return False
    return isinstance(entry, dict) and entry.get("type") in ("user", "assistant")


def transcript_readable(path) -> bool:
    """False only in a project thread whose `path` names no transcript with a turn in it.

    The file can be absent, or present and holding only bookkeeping records:
    a cloud project thread's file held nothing but `pr-link` records
    (2026-12-16 and 2026-12-22, ai-config#6770), and a gate that read it saw
    no tool call, as if the turn had made none.

    Anywhere else a missing transcript is a fault, not the known gap, so a
    gate there stays as strict as before.
    """
    if not is_project_session():
        return True
    if not isinstance(path, str) or not path:
        return False
    try:
        with open(path, "rb") as fh:
            return any(_holds_a_turn(line) for line in fh)
    except OSError:
        return False


MISSING_TRANSCRIPT_NOTE = (
    "[hook: {hook}] No session transcript is readable here (transcript_path {shown}), "
    "so this hook cannot see whether {check} ran this turn, and it did not gate this call. "
    "Hold yourself to the rule it enforces: {rule} ai-config#6755."
)


def missing_transcript_context(hook: str, check: str, rule: str, path="") -> str:
    """The PreToolUse output that lets a call through, with a notice saying why.

    The fallback is explicit and observable (shared/principles/fail-fast.md):
    the agent reads that the gate is blind, and what it would have demanded.
    """
    shown = repr(path) if path else "empty"
    note = MISSING_TRANSCRIPT_NOTE.format(hook=hook, shown=shown, check=check, rule=rule)
    return json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "additionalContext": note,
    }})
