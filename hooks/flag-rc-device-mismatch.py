#!/usr/bin/env python3
"""Catch a Remote Control session aimed at, or landing on, the wrong computer.

Ezra, 2026-12-09: a brief said to run `claude plugin update` on his Mac, and
Remote Control folder picks kept landing on cf463-02, the Linux lab box,
because the Mac served no Remote Control folder and the server falls back to
the computer he approved last. The plugin update then runs on the wrong
machine and the Mac keeps its old pins, while the session reads "started"
as done.

Two checks on `mcp__hearthbot__start_remote_control`:

PreToolUse (deny): the brief (`instructions`) names exactly one computer
  family, and the `folder` belongs to another. A folder under `/Users/` is
  the Mac's; one under `/home/` is a Linux box (cf463-01, cf463-02). A
  brief naming the Mac with a `/home/...` folder, or a Linux box with a
  `/Users/...` folder, is denied: the session would start on the wrong
  computer. A call with no folder is not denied here, since the approval
  card can still pick the right one; the PostToolUse check covers it.

PostToolUse (flag): the brief names computers, and the tool's answer names
  only other ones (for example the brief says "Mac" and the answer names
  cf463-02). The session has already started, so this adds context telling
  the agent to say which computer it ran on, stop treating the work as done
  on the named one, and use the route in
  shared/workflow/lab-operating-rules.md#remote-control.

Fails open on any parse trouble.
"""
from __future__ import annotations

import json
import re
import sys

TOOL = "mcp__hearthbot__start_remote_control"

FAMILIES = {
    "mac": re.compile(r"\b(mac|macbook|mbp|dem mbp)\b|/Users/", re.IGNORECASE),
    "xps": re.compile(r"\bxps\b", re.IGNORECASE),
    "cf463-01": re.compile(r"\bcf463-01\b", re.IGNORECASE),
    "cf463-02": re.compile(r"\bcf463-02\b", re.IGNORECASE),
}
LINUX_BOXES = {"cf463-01", "cf463-02"}

RULE = "shared/workflow/lab-operating-rules.md#remote-control"


def named(text: str) -> set[str]:
    return {name for name, pat in FAMILIES.items() if pat.search(text or "")}


def folder_family(folder: str) -> set[str] | None:
    """The computers a folder path can be on, or None when the path says nothing."""
    if folder.startswith("/Users/"):
        return {"mac"}
    if folder.startswith("/home/"):
        return set(LINUX_BOXES)
    return None


def pre(payload: dict) -> dict | None:
    tool_input = payload.get("tool_input") or {}
    brief = named(str(tool_input.get("instructions") or ""))
    folder = str(tool_input.get("folder") or "")
    possible = folder_family(folder) if folder else None
    if not brief or possible is None or brief & possible:
        return None
    reason = (
        f"[hook: flag-rc-device-mismatch] The brief names {', '.join(sorted(brief))}, "
        f"but the folder `{folder}` is on {', '.join(sorted(possible))}, so this "
        "Remote Control session would start on the wrong computer (Ezra, 2026-12-09: "
        "folder picks kept landing on cf463-02 when the Mac was meant). Pass a folder "
        "that `list_devices` lists for the named computer. If that computer serves "
        f"no folder, follow {RULE} (the computer-linked thread route) instead of "
        "starting here.")
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                   "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def post(payload: dict) -> dict | None:
    tool_input = payload.get("tool_input") or {}
    brief = named(str(tool_input.get("instructions") or ""))
    if not brief:
        return None
    answer = payload.get("tool_response")
    text = answer if isinstance(answer, str) else json.dumps(answer)
    landed = named(text)
    if not landed or landed & brief:
        return None
    note = (
        f"[hook: flag-rc-device-mismatch] The brief named {', '.join(sorted(brief))}, "
        f"but this Remote Control session's answer names {', '.join(sorted(landed))}. "
        "Treat the work as NOT done on the named computer: say in your reply which "
        "computer it started on, stop that session if its work belongs on the other "
        f"computer, and reach the named one by the route in {RULE}.")
    return {"hookSpecificOutput": {"hookEventName": "PostToolUse",
                                   "additionalContext": note}}


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    if not isinstance(payload, dict) or payload.get("tool_name") != TOOL:
        return 0
    event = payload.get("hook_event_name")
    try:
        out = pre(payload) if event == "PreToolUse" else post(payload) if event == "PostToolUse" else None
    except (TypeError, AttributeError):
        return 0
    if out:
        print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
