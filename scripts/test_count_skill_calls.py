#!/usr/bin/env python3
"""Tests for scripts/count-skill-calls.py (ai-config#6584).

Pins that every saved-page shape list_events produces is read, that Skill
calls are counted by name apart from other tool calls, and that a page with no
payload fails loudly instead of counting as zero.
"""
from __future__ import annotations

import importlib.util
import json
import os
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
SPEC = importlib.util.spec_from_file_location(
    "count_skill_calls", os.path.join(HERE, "count-skill-calls.py")
)
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)

passes = 0
failures = 0


def check(name, got, want):
    global passes, failures
    if got == want:
        passes += 1
    else:
        failures += 1
        print(f"FAIL {name}: got {got!r}, want {want!r}")


def assistant(*blocks, at="2026-12-01T00:00:00Z"):
    return {"created_at": at, "assistant": {"internal_anthropic_catchall": {"message": {"content": list(blocks)}}}}


def tool(name, **inp):
    return {"type": "tool_use", "name": name, "input": inp}


PAYLOAD = {
    "ccr": {
        "data": [
            assistant(tool("Bash", command="ls"), tool("Skill", skill="ums"), at="2026-12-01T00:00:00Z"),
            assistant(tool("Skill", skill="ums"), tool("Skill", skill="merge-it"), at="2026-12-02T00:00:00Z"),
            assistant({"type": "text", "text": "no tool here"}),
            {"created_at": "2026-12-03T00:00:00Z", "user": {"text": "<command-name>/ardi</command-name>"}},
        ],
        "has_more": False,
    }
}
WANT_SKILLS = {"Skill:ums": 2, "Skill:merge-it": 1, "slash:ardi": 1}

tmp = tempfile.mkdtemp()
raw = json.dumps(PAYLOAD)
shapes = {
    "bare": raw,
    "list": json.dumps([{"type": "text", "text": raw}]),
    "wrapped": '<other-session nonce="x" untrusted="true">\nnote:\n    ' + raw + '\n</other-session nonce="x">',
}
for shape, text in shapes.items():
    path = os.path.join(tmp, shape + ".txt")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    result = mod.count([path])
    check(f"{shape}: tool_calls", result["tool_calls"], 4)
    check(f"{shape}: skills", result["skills"], WANT_SKILLS)
    check(f"{shape}: skill_calls", result["skill_calls"], 4)
    check(f"{shape}: range", (result["first"], result["last"]), ("2026-12-01T00:00:00Z", "2026-12-03T00:00:00Z"))

empty = os.path.join(tmp, "empty.txt")
with open(empty, "w", encoding="utf-8") as handle:
    handle.write("failed to list events: the requested resource was not found")
try:
    mod.count([empty])
    check("no payload raises", "no error", "ValueError")
except ValueError:
    check("no payload raises", "ValueError", "ValueError")

print(f"{passes} passed, {failures} failed")
raise SystemExit(1 if failures else 0)
