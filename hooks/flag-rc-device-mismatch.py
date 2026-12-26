#!/usr/bin/env python3
"""Catch a Remote Control session on the wrong computer, or on a cluster head.

Ezra, 2026-12-09: a brief said to run `claude plugin update` on his Mac, and
Remote Control folder picks kept landing on cf463-02, the Linux lab box,
because the Mac served no Remote Control folder and the server falls back to
the computer he approved last. The plugin update then runs on the wrong
machine and the Mac keeps its old pins, while the session reads "started"
as done.

Ezra, 2026-12-23: "don't compute on cluster login nodes", "get an interactive
session on a compute node", "or better, submit jobs to the queue". A Remote
Control session had started on csci-lab-head, a login node that shares its
`/home` paths with the lab desktops, and cloned repos there (ai-config#7110).

Checks on `mcp__hearthbot__start_remote_control`:

PreToolUse (deny): the brief (`instructions`) names exactly one computer
  family, and the `folder` belongs to another. A folder under `/Users/` is
  the Mac's; one under `/home/` is a Linux box (cf463-01, cf463-02). A
  brief naming the Mac with a `/home/...` folder, or a Linux box with a
  `/Users/...` folder, is denied: the session would start on the wrong
  computer. A call with no folder is not denied here, since the approval
  card can still pick the right one; the PostToolUse check covers it. A
  computer named only as an ssh destination ("ssh to cf463-02") is not one
  the session should start on, so it does not count (ai-config#7148).

PreToolUse (deny): the session could land on a cluster head (a `/home/...`
  folder, or no folder and a brief that names neither the Mac nor the XPS),
  and the brief does not say what to do on a head node.

PostToolUse (flag): the answer names one of the WWU cluster heads. The session is
  on a login node, so this adds the rule for one.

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

# A computer the session is to reach over ssh is not where it should start
# (ai-config#7148): "ssh to cf463-02", "ssh -t me@cf463-02", "reach cf463-02 over ssh".
_HOST = r"[`\"']?(?:\w+@)?(?:cf463-0[12]|(?:cse|csci|csci-lab)-head)\b[`\"']?"
SSH_DESTINATION = re.compile(
    rf"\bssh(?: -\w+)?(?: on)?(?: in)?(?: ?to)? {_HOST}|{_HOST} (?:over|via|through|by|with) ssh\b",
    re.IGNORECASE)

# The heads in memories/wwu-cs-it-instructions.md, not any `-head` word: a branch
# name such as `fix-over-head` is no computer.
HEAD_DEVICE = re.compile(r"\b(?:cse|csci|csci-lab)-head\b", re.IGNORECASE)
HEAD_WORD = re.compile(r"\b(head|login)[ -]?nodes?\b|\bcluster heads?\b|\b[\w-]+-head\b", re.IGNORECASE)
# A bare "submit" is not enough: "submit a PR" says nothing about the queue.
QUEUE_WORD = re.compile(
    r"\b(?:condor_submit|sbatch|salloc|srun --pty|(?<!merge )queued?|"
    r"submit\w*\s+(?:(?!PRs?\b)\S+\s+){0,4}jobs?|compute node)\b", re.IGNORECASE)
HEAD_SENTENCE = (
    "If this computer is a cluster head (login) node, such as csci-lab-head, run "
    "nothing on it but job submission: submit the work to the queue with "
    "condor_submit, or, if it has to be interactive, get a session on a compute "
    "node with condor_submit -interactive and work inside it. Downloads, clones "
    "and small scripts count as work.")

RULE = "shared/workflow/lab-operating-rules.md#remote-control"


def named(text: str) -> set[str]:
    return {name for name, pat in FAMILIES.items() if pat.search(text or "")}


def meant(instructions: str) -> set[str]:
    """The computers the brief means the session to start on."""
    return named(SSH_DESTINATION.sub(" ", instructions))


def folder_family(folder: str) -> set[str] | None:
    """The computers a folder path can be on, or None when the path says nothing."""
    if folder.startswith("/Users/"):
        return {"mac"}
    if folder.startswith("/home/"):
        return set(LINUX_BOXES)
    return None


def deny(reason: str) -> dict:
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                   "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def head_brief_denial(instructions: str, folder: str, brief: set[str]) -> dict | None:
    """Deny a brief that may land on a cluster head and says nothing about one."""
    may_be_head = folder.startswith("/home/") if folder else not brief & {"mac", "xps"}
    if not instructions or not may_be_head:
        return None
    if HEAD_WORD.search(instructions) and QUEUE_WORD.search(instructions):
        return None
    return deny(
        "[hook: flag-rc-device-mismatch] This session could start on a cluster head "
        "(login) node, and the brief does not say what to do there (Ezra, 2026-12-23: "
        "\"don't compute on cluster login nodes\", \"or better, submit jobs to the "
        f"queue\"). Add this to `instructions` and call again ({RULE}):\n\n    {HEAD_SENTENCE}")


def pre(payload: dict) -> dict | None:
    tool_input = payload.get("tool_input") or {}
    instructions = str(tool_input.get("instructions") or "")
    brief = meant(instructions)
    folder = str(tool_input.get("folder") or "")
    possible = folder_family(folder) if folder else None
    if not brief or possible is None or brief & possible:
        return head_brief_denial(instructions, folder, brief)
    return deny(
        f"[hook: flag-rc-device-mismatch] The brief names {', '.join(sorted(brief))}, "
        f"but the folder `{folder}` is on {', '.join(sorted(possible))}, so this "
        "Remote Control session would start on the wrong computer (Ezra, 2026-12-09: "
        "folder picks kept landing on cf463-02 when the Mac was meant). Pass a folder "
        "that `list_devices` lists for the named computer. If that computer serves "
        f"no folder, follow {RULE} (the computer-linked thread route) instead of "
        "starting here.")


def head_note(answer: str) -> str | None:
    """Context for a session whose answer names a cluster head, else None."""
    head = HEAD_DEVICE.search(answer)
    if not head:
        return None
    return (
        f"[hook: flag-rc-device-mismatch] This session's answer names {head.group(0)}, a "
        "cluster head (login) node. It may only submit jobs to the queue (preferred) or "
        "get an interactive session on a compute node; no downloads, clones or scripts "
        "on the node itself (Ezra, 2026-12-23). If the work belongs on another computer, "
        f"stop the session and start it there. Rule: {RULE}.")


def mismatch_note(brief: set[str], answer: str) -> str | None:
    """Context for a session that landed on a computer the brief did not name."""
    landed = named(answer) | {h.lower() for h in HEAD_DEVICE.findall(answer)}
    if not brief or not landed or landed & brief:
        return None
    return (
        f"[hook: flag-rc-device-mismatch] The brief named {', '.join(sorted(brief))}, "
        f"but this Remote Control session's answer names {', '.join(sorted(landed))}. "
        "Treat the work as NOT done on the named computer: say in your reply which "
        "computer it started on, stop that session if its work belongs on the other "
        f"computer, and reach the named one by the route in {RULE}.")


def post(payload: dict) -> dict | None:
    tool_input = payload.get("tool_input") or {}
    brief = meant(str(tool_input.get("instructions") or ""))
    answer = payload.get("tool_response")
    text = answer if isinstance(answer, str) else json.dumps(answer)
    # An answer that echoes the brief must not read as naming the brief's computers.
    instructions = str(tool_input.get("instructions") or "")
    for echo in filter(None, (instructions, json.dumps(instructions)[1:-1])):
        text = text.replace(echo, "")
    notes = [note for note in (head_note(text), mismatch_note(brief, text)) if note]
    if not notes:
        return None
    return {"hookSpecificOutput": {"hookEventName": "PostToolUse",
                                   "additionalContext": "\n\n".join(notes)}}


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
