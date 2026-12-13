#!/usr/bin/env python3
"""PreToolUse: name the skill whose procedure applies when its trigger fires.

ai-config#6586. A sample of 35 transcripts (2026-12-09) found agents invoked
almost no skill except `ums`, the one a hook names by keyword at the moment it
applies; ardi, merge-it and the issue skills never appeared, although those
agents opened, drove and merged PRs and filed issues by hand. So a skill gets
used when something names it at its trigger, and this hook does that.

The triggers live in hooks/skill-triggers.json. When a tool call matches one,
and the transcript shows no Skill call for that skill, the hook adds a note
naming the skill. It never blocks, fires once per skill per session, and fails
open on any parse or read trouble.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
TRIGGERS = os.path.join(HERE, "skill-triggers.json")
TAIL_BYTES = 2_000_000


def load_triggers(path: str = TRIGGERS) -> list[dict]:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)["triggers"]


def matching(triggers: list[dict], tool: str, tool_input) -> list[dict]:
    if isinstance(tool_input, dict) and isinstance(tool_input.get("command"), str):
        text = tool_input["command"]
    else:
        text = json.dumps(tool_input)
    hits = []
    for row in triggers:
        if not re.search(row["tool"], tool):
            continue
        if row.get("input") and not re.search(row["input"], text):
            continue
        hits.append(row)
    return hits


def invoked(transcript: str, skill: str) -> bool:
    """True when the transcript tail holds a Skill call for this skill."""
    try:
        size = os.path.getsize(transcript)
        with open(transcript, "rb") as handle:
            handle.seek(max(0, size - TAIL_BYTES))
            tail = handle.read().decode("utf-8", "replace")
    except OSError:
        return False
    pattern = r'"name":\s*"Skill".{0,400}?"skill":\s*"(?:[\w-]+:)?' + re.escape(skill) + '"'
    return re.search(pattern, tail, re.S) is not None


def first_time(session: str, skill: str) -> bool:
    safe = re.sub(r"[^\w-]", "_", f"{session}-{skill}")
    marker = os.path.join(tempfile.gettempdir(), f"suggest-skill-{safe}")
    if os.path.exists(marker):
        return False
    try:
        open(marker, "w", encoding="utf-8").close()
    except OSError:
        pass
    return True


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    if not isinstance(payload, dict):
        return 0
    tool = payload.get("tool_name")
    if not isinstance(tool, str):
        return 0
    try:
        hits = matching(load_triggers(), tool, payload.get("tool_input"))
    except (OSError, ValueError, KeyError, re.error):
        return 0
    transcript = payload.get("transcript_path")
    session = str(payload.get("session_id") or transcript or "")
    notes = []
    seen = set()
    for row in hits:
        skill = row["skill"]
        if skill in seen:
            continue
        seen.add(skill)
        if isinstance(transcript, str) and invoked(transcript, skill):
            continue
        if not first_time(session, skill):
            continue
        notes.append(
            f"[hook: suggest-skill-on-trigger] This call is the trigger for the `{skill}` skill: "
            f"{row['why']}. Invoke it with the Skill tool (`{skill}`) and follow its procedure "
            "rather than doing the steps from memory (ai-config#6586). "
            "This note fires once per skill per session."
        )
    if notes:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "additionalContext": "\n\n".join(notes),
        }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
