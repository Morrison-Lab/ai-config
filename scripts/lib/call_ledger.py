# check-one-function-per-file: allow-multiple
"""A project thread's own record of its calls, for hooks that find no transcript.

A claude.ai project thread keeps no transcript on disk (ai-config#6755), so a
hook that asks what the turn already did had nothing to read there.
`hooks/record-project-calls.py` writes each prompt and each finished tool call
here, one JSON line each, in the shape of a transcript record, and a hook passes
the file that `evidence_path` names to its usual reader (ai-config#6772).

This is a record that the session itself can write, so it may support a claim
about what was read. Never read a merge grant or any other permission from it.
One reader looks for the user's waiver here, `hooks/no-ready-before-preview.py`:
it lifts only that hook's own refusal of a message, and no merge.
"""
from __future__ import annotations

import json
import os
import re
import uuid

from transcript_meta import is_project_session, is_real_user_turn, transcript_readable

# A read's result is only searched for PR numbers, exit codes and conflicts.
MAX_TEXT = 8_000
MAX_INPUT = 20_000
# Kept from the middle of a clipped result, each different one once.
MERGE_STATE_RX = re.compile(
    r"[\"']?merge(?:able|_?state)\w*[\"']?\s*[:=]\s*[\"']?\w+|Maintainer feedback no agent reply has answered"
    # The two lines scripts/lib/refused_prs.py reads a refusal from.
    r"|Checking ARDI / fully-clean status for \S+|PR is NOT fully clean:", re.I)
MAX_KEPT = 20
# One prompt can start a night of work: past this, the older half is dropped.
MAX_BYTES = 4_000_000


def ledger_path(payload: dict) -> str:
    """The file for the payload's session, or "" when it names none."""
    session = re.sub(r"[^\w-]", "", str(payload.get("session_id") or ""))
    base = os.environ.get("AI_CONFIG_LEDGER_DIR") or os.path.expanduser("~/.claude/ai-config-ledger")
    return os.path.join(base, session + ".jsonl") if session else ""


def clipped(text: str, limit: int) -> str:
    """`text`, or its two ends when it is longer than `limit`.

    What it says about whether a pull request can merge is kept wherever it
    stands, cut in two by an end included: a reader that missed it would take
    a conflicted one for clean.
    """
    if len(text) <= limit:
        return text
    half = limit // 2
    lost = [match.group(0) for match in MERGE_STATE_RX.finditer(text)
            if match.end() > half and match.start() < len(text) - half]
    return "\n".join([text[:half], "[...]", *list(dict.fromkeys(lost))[:MAX_KEPT], text[-half:]])


def response_text(response) -> str:
    """The text of a tool's answer: a string, a list of parts, or Bash's fields."""
    if isinstance(response, str):
        return response
    if isinstance(response, list):
        return "\n".join(response_text(part) for part in response)
    if not isinstance(response, dict):
        return ""
    for key in ("text", "content"):
        if key in response:
            return response_text(response[key])
    if "stdout" in response:
        return f"{response['stdout']}\n{response.get('stderr') or ''}"
    return json.dumps(response)


def records_for(payload: dict) -> list:
    """The transcript-shaped records for one hook event; none for a subagent's call."""
    event = payload.get("hook_event_name")
    if payload.get("agent_id"):
        return []
    if event == "UserPromptSubmit":
        prompt = clipped(str(payload.get("prompt") or ""), MAX_INPUT)
        # The file starts afresh each turn, so a line number cannot tell two turns apart.
        return [{"type": "user", "uuid": str(uuid.uuid4()), "message": {"role": "user", "content": prompt}}]
    if event not in ("PostToolUse", "PostToolUseFailure"):
        return []
    use_id = str(payload.get("tool_use_id") or "")
    given = payload.get("tool_input")
    given = {key: clipped(value, MAX_INPUT) if isinstance(value, str) else value
             for key, value in given.items()} if isinstance(given, dict) else {}
    failed = event == "PostToolUseFailure"
    answer = payload.get("error") if failed else payload.get("tool_response")
    use = {"type": "tool_use", "id": use_id, "name": payload.get("tool_name"), "input": given}
    result = {"type": "tool_result", "tool_use_id": use_id, "is_error": failed,
              "content": clipped(response_text(answer), MAX_TEXT)}
    return [{"type": "assistant", "message": {"role": "assistant", "content": [use]}},
            {"type": "user", "message": {"role": "user", "content": [result]}}]


def drop_older_half(path: str) -> None:
    """Keep the first record, which opens the turn, and the newer half of the rest."""
    with open(path, encoding="utf-8") as fh:
        first, *rest = fh.readlines()
    kept = path + ".new"
    with open(kept, "w", encoding="utf-8", opener=private_opener) as fh:
        fh.writelines([first] + rest[len(rest) // 2:])
    os.replace(kept, path)


def private_opener(path: str, flags: int) -> int:
    """Open a file that only this account can read, since it holds command output."""
    return os.open(path, flags, 0o600)


def record(payload: dict) -> None:
    """Add the event to the session's file; a message from the person starts it afresh.

    A file that does not start with a prompt would be a turn seen in part, so a
    call before the first prompt is not kept.
    """
    path = ledger_path(payload)
    if not path or not is_project_session():
        return
    records = records_for(payload)
    is_prompt = payload.get("hook_event_name") == "UserPromptSubmit"
    if not records or not (is_prompt or os.path.exists(path)):
        return
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    fresh = is_prompt and is_real_user_turn(records[0])
    with open(path, "w" if fresh else "a", encoding="utf-8", opener=private_opener) as fh:
        fh.write("".join(json.dumps(entry) + "\n" for entry in records))
    if os.path.getsize(path) > MAX_BYTES:
        drop_older_half(path)


def forget_turn(payload: dict) -> None:
    """After an unrecorded prompt from the person, remove the file, which holds an older turn.

    A harness notice does not end the turn, so losing one leaves the file good.
    """
    path = ledger_path(payload)
    if payload.get("hook_event_name") != "UserPromptSubmit" or not is_real_user_turn(records_for(payload)[0]):
        return
    if path and os.path.exists(path):
        os.remove(path)


def evidence_path(payload: dict) -> str | None:
    """The transcript, or in a project thread without one the ledger; None when neither can be read.

    Outside a project thread this is always the transcript, missing or not, so
    a gate there stays as strict as before.
    """
    path = str(payload.get("transcript_path") or "")
    if transcript_readable(path):
        return path
    ledger = ledger_path(payload)
    return ledger if ledger and os.path.exists(ledger) else None
