#!/usr/bin/env python3
"""Whether the user has paused this session (ai-config#3911).

A session is paused while the user's most recent prompt is a pause command:
`pause` typed bare (optionally followed by a short note, such as
"pause, back after lunch"), or the `/pause` skill.
Any later prompt from the user ends the pause, so there is no marker file to
create or clean up, and a session in the cloud needs no Bash call to pause.

Stop hooks read this through `agent_notice.stop_notice`. The ones that block
directly are named in QUIET_WHILE_PAUSED, and `hooks/_live.py` skips them, or
they call `is_paused` themselves. While paused they stop
demanding work (push this commit, file that issue, write a stopping point),
since doing it would start the new work the pause was there to prevent.
Hooks that only refuse an action (the merge and push guards) do not read it:
a refusal never forces work, so a pause has no reason to switch it off.
Neither do the Stop hooks that check whether the reply is true or readable,
such as `no-misattributed-quote` and `no-stale-pr-status`: a paused session
still owes the user a correct reply.
"""
from __future__ import annotations

import json
import re

# A bare "pause" prompt, with at most a short note after it.
_BARE = re.compile(
    r"\A\s*(?P<slash>/)?(?:ai-config:)?pause\b(?P<sep>[\s,.:;!-]*)(?P<rest>.*)\Z", re.I | re.S
)
# The same command invoked as a skill, as Claude Code records a slash command.
_SLASH = re.compile(r"<command-name>\s*/?(?:ai-config:)?pause\s*</command-name>", re.I)
_ARGS = re.compile(r"<command-args>(?P<args>.*?)</command-args>", re.I | re.S)
MAX_NOTE = 80

# Stop hooks that block on their own and ask for more work: file it, push it,
# build a hook, start a watcher (ai-config#5901).
QUIET_WHILE_PAUSED = frozenset({
    "no-announced-start-without-starting.py",
    "no-empty-promise.py",
    "no-memory-only-learning.py",
    "no-offer-to-file.py",
    "no-redundant-push-pr-authorization.py",
    "no-report-unfixed-hook-test.py",
    "no-unfiled-finding.py",
    "no-unmonitored-pr.py",
    "no-unreviewed-pr.py",
    "no-user-correction-without-mechanism.py",
})


def is_pause_command(prompt: str) -> bool:
    """True for a prompt that pauses the session."""
    if _SLASH.search(prompt):
        # The skill form takes the same short note as a typed "/pause".
        args = _ARGS.search(prompt)
        return args is None or len(args.group("args").strip()) <= MAX_NOTE
    match = _BARE.match(prompt)
    if not match:
        return False
    rest = match.group("rest").strip()
    if not rest:
        return True
    if len(rest) > MAX_NOTE:
        return False
    # A bare word followed by more words is an ordinary request ("pause the
    # docker container"), so a note after a bare "pause" needs punctuation
    # between them ("pause, back in 10"). After "/pause" any short note counts.
    return bool(match.group("slash")) or bool(match.group("sep").strip())


def _prompt_text(entry: dict) -> str | None:
    """The text of a prompt the user typed, or None for any other entry."""
    if entry.get("type") != "user" or entry.get("isMeta") or entry.get("isSidechain"):
        return None
    if entry.get("isCompactSummary") or "toolUseResult" in entry:
        return None
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return None
    if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
        return None
    text = "\n".join(
        b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"
    )
    return text or None


def latest_prompt(transcript_path: str) -> str | None:
    """The most recent prompt the user typed in this transcript."""
    latest = None
    with open(transcript_path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if '"user"' not in line:
                continue  # most lines, and long ones: only a user entry is a prompt
            try:
                entry = json.loads(line)
            except (ValueError, RecursionError):
                continue  # an unreadable record is not a prompt
            if isinstance(entry, dict):
                text = _prompt_text(entry)
                if text is not None:
                    latest = text
    return latest


def skips(hook: str, raw_payload: bytes) -> bool:
    """True when HOOK is a work-demanding Stop hook and the session is paused."""
    if hook not in QUIET_WHILE_PAUSED:
        return False
    payload = json.loads(raw_payload)
    return (isinstance(payload, dict) and payload.get("hook_event_name") == "Stop"
            and is_paused(payload))


def is_paused(payload: dict | None) -> bool:
    """True while the user's most recent prompt in this session is a pause command."""
    path = (payload or {}).get("transcript_path") or (payload or {}).get("transcriptPath")
    if not isinstance(path, str) or not path.strip():
        return False
    try:
        prompt = latest_prompt(path.strip())
    except OSError:
        return False  # no transcript to read: hooks behave as unpaused
    return prompt is not None and is_pause_command(prompt)
