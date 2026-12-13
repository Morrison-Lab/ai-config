#!/usr/bin/env python3
"""Count Skill tool calls in saved list_events pages (ai-config#6584).

A cloud or project-thread container keeps no ~/.claude/projects transcripts,
so skill-audit reads past sessions through mcp__claude-code-remote__list_events
instead. Each page that tool returns is saved to a file (bare JSON, a JSON list
holding one text block, or the text with an <other-session ...> wrapper). This
script reads those files and prints, per label, the time range covered, the
number of tool_use blocks, and the Skill calls by skill name, plus any slash
command a user typed (<command-name> in a user event).

Usage:
    count-skill-calls.py LABEL PAGE_FILE [PAGE_FILE ...]
    count-skill-calls.py --json LABEL PAGE_FILE [PAGE_FILE ...]
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter

COMMAND_NAME = re.compile(r"<command-name>/?([\w:-]+)</command-name>")
CCR_START = '{"ccr"'


def load_events(path: str) -> list[dict]:
    """Return the event list from one saved list_events page."""
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    if text.lstrip().startswith("["):
        text = json.loads(text)[0]["text"]
    start = text.find(CCR_START)
    if start < 0:
        raise ValueError(f"{path}: no list_events payload found")
    end = text.rindex("}") + 1
    return json.loads(text[start:end])["ccr"].get("data", [])


def tool_uses(event: dict) -> list[dict]:
    """Return the tool_use blocks of an assistant event."""
    assistant = event.get("assistant") or {}
    message = assistant.get("internal_anthropic_catchall", {}).get("message", {})
    content = message.get("content") or []
    return [block for block in content if block.get("type") == "tool_use"]


def count(paths: list[str]) -> dict:
    """Tally tool calls, Skill calls and slash commands over the pages."""
    skills: Counter = Counter()
    tools = 0
    stamps = []
    for path in paths:
        for event in load_events(path):
            if event.get("created_at"):
                stamps.append(event["created_at"])
            for block in tool_uses(event):
                tools += 1
                if block.get("name") == "Skill":
                    name = str(block.get("input", {}).get("skill"))
                    skills["Skill:" + name] += 1
            if "user" in event:
                for name in COMMAND_NAME.findall(json.dumps(event)):
                    skills["slash:" + name] += 1
    return {
        "first": min(stamps) if stamps else None,
        "last": max(stamps) if stamps else None,
        "tool_calls": tools,
        "skill_calls": sum(skills.values()),
        "skills": dict(skills),
    }


def main(argv: list[str]) -> int:
    as_json = argv[:1] == ["--json"]
    args = argv[1:] if as_json else argv
    if len(args) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    label, paths = args[0], args[1:]
    result = count(paths)
    if as_json:
        print(json.dumps({"label": label, **result}))
        return 0
    print(
        f"{label}\t{result['first']}..{result['last']}\t"
        f"tool_calls={result['tool_calls']}\tskill_calls={result['skill_calls']}\t"
        f"{result['skills']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
