#!/usr/bin/env python3
"""PreToolUse deny: a message that waits on stalled CI needs a local check run first.

Ezra, 2026-12-02, Machine Learning course project: "cai: when CI is offline or
backlogged, run the checks yourself to continue making progress" (ai-config#6397).
That day pull_request CI in lds and pds stalled for hours, and threads sat
waiting, or reported the missing CI as a blocker, while every check the runs
would have made could run in their own containers.

The miss is visible in two places a hook can read: the message says the work
waits on CI that is stalled, queued, backlogged, offline or never started, and
the transcript shows no local check run since the session's last `git push`
(or since it began, when it never pushed). A local check run is a Bash call
whose command runs a repository's local check runner, a check or test script,
a render, a test suite, a linter or the spell checker, and that a hook did not
refuse. A command that only reads CI or the forge (gh api, gh run,
check-pr-fully-clean) is not one.

DENIES an mcp__hearthbot__ post_message, reply, update_message, edit_message,
message_coordinator or message_thread whose text matches the stalled-CI
phrasing while no such run exists. Fenced and inline code and blockquotes are
not read. The deny is fixed by running the checks, so it is not capped.

A thread with nothing to check locally (no repository, or a check that needs a
CI-only secret or runner) says why in the message, in a line
`<!-- no-local-checks: <reason of four or more words> -->`, which the app does
not show. Fails open on parse trouble or a missing transcript.

The deny does not make local results a merge gate: they unblock iteration
only, and never stand in for CI in the fully-clean gate
(shared/workflow/run-checks-when-ci-stalls.md).
"""
import json
import os
import re
import sys

TOOL_RX = re.compile(
    r"^mcp__hearthbot__(reply|post_message|update_message|edit_message"
    r"|message_coordinator|message_thread)$")

CI = (r"(?:CI|checks?|runners?|workflows?|workflow runs?|GitHub Actions|Actions"
      r"|builds?|pipelines?)")
STALLED = (
    r"(?:backlogged|backed up|stalled|offline|down|queued|jammed|saturated|stuck"
    r"|(?:has|have)(?:n't| not) (?:started|run)|never (?:started|ran)"
    r"|not (?:yet )?started|did(?:n't| not) (?:start|run|trigger|fire))"
)
WAIT_RX = re.compile(
    r"\b(?:waiting|wait|waits|blocked|stuck|holding|held|parked)\s+(?:on|for)\s+"
    r"(?:the\s+|its\s+|their\s+|a\s+)?(?:pending\s+|stalled\s+|queued\s+)?"
    + CI + r"\b",
    re.IGNORECASE)
STALL_RX = re.compile(r"\b" + CI + r"\b[^.\n]{0,60}?\b" + STALLED + r"\b", re.IGNORECASE)
PRAGMA_RX = re.compile(r"<!--\s*no-local-checks:\s*(?:\S+\s+){3,}\S+\s*-->", re.IGNORECASE)

LOCAL_CHECK_RX = re.compile(
    r"run_local_checks|run-local-validation|run-check\.sh|tools/tests/|hooks/test-"
    r"|check[-_][\w-]+\.(?:py|sh|R)\b|test[-_][\w-]+\.py\b"
    r"|\bquarto\s+(?:render|check)\b|\bpytest\b|\bR\s+CMD\s+check\b"
    r"|devtools::(?:check|test)|testthat::|lintr::lint|\btypos\b"
    r"|\bnpm\s+(?:test|run)\b|\bmake\s+(?:check|test)\b"
)
# A command that only reads CI or the forge does not run a check.
NOT_LOCAL_RX = re.compile(r"check-pr-fully-clean|\bgh\s+(?:api|run|pr)\b")
PUSH_RX = re.compile(r"\bgit\b[^\n;&|]*\bpush\b")

FENCE_RX = re.compile(r"```.*?(?:```|\Z)", re.DOTALL)
CODE_RX = re.compile(r"`[^`\n]*`")
QUOTE_LINE_RX = re.compile(r"^\s*>.*$", re.MULTILINE)

REASON = (
    "[hook: no-idle-wait-on-stalled-ci] This message says the work waits on CI that is "
    "stalled, queued or not running (\"{phrase}\"), and this session has run no local "
    "check since {since}. Ezra, 2026-12-02: \"when CI is offline or backlogged, run the "
    "checks yourself to continue making progress\". Run the same checks locally now "
    "(the repo's local runner, such as tools/run_local_checks.py or "
    "scripts/run-local-validation.py, the gha check scripts, a render, the tests), fix "
    "what they find, push, and keep working; report the local results. Local results "
    "unblock iteration only and never stand in for CI at merge time. If nothing can run "
    "locally, say why in the message with <!-- no-local-checks: <reason> -->. "
    "shared/workflow/run-checks-when-ci-stalls.md; ai-config#6397."
)


def prose(text):
    """The text with fenced code, blockquote lines and code spans blanked."""
    text = FENCE_RX.sub(" ", text)
    text = QUOTE_LINE_RX.sub(" ", text)
    return CODE_RX.sub(" ", text)


def stalled_phrase(text):
    """The first stalled-CI phrase in the message's prose, or None."""
    body = prose(text)
    for rx in (WAIT_RX, STALL_RX):
        match = rx.search(body)
        if match:
            return match.group(0)
    return None


def result_text(block):
    content = block.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(c.get("text", "") for c in content if isinstance(c, dict))
    return ""


def refused(block):
    """True when a tool_result is a hook or permission refusal, not a run."""
    if not block.get("is_error"):
        return False
    text = result_text(block).lower()
    return "hook error" in text or "denied" in text or "permission" in text


def classify(command):
    """'push', 'check', 'both' or None for one Bash command."""
    push = bool(PUSH_RX.search(command))
    check = bool(LOCAL_CHECK_RX.search(command)) and not NOT_LOCAL_RX.search(command)
    if push and check:
        return "both"
    if push:
        return "push"
    if check:
        return "check"
    return None


def transcript_events(path):
    """[[kind, ran]] for each push or check Bash call, in order."""
    pending = {}
    events = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            msg = entry.get("message")
            blocks = msg.get("content") if isinstance(msg, dict) else None
            for block in blocks if isinstance(blocks, list) else []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_use" and block.get("name") == "Bash":
                    kind = classify(str((block.get("input") or {}).get("command") or ""))
                    if kind:
                        pending[block.get("id")] = len(events)
                        events.append([kind, True])
                elif block.get("type") == "tool_result":
                    idx = pending.pop(block.get("tool_use_id"), None)
                    if idx is not None and refused(block):
                        events[idx][1] = False
    return events


def checked_since_push(events):
    """(checked, pushed): a local check ran after the last push; any push ran."""
    checked = pushed = False
    for kind, ran in events:
        if not ran:
            continue
        if kind in ("push", "both"):
            pushed = True
            checked = kind == "both"
        else:
            checked = True
    return checked, pushed


def denial(payload):
    if not isinstance(payload, dict):
        return None
    if not TOOL_RX.match(str(payload.get("tool_name") or "")):
        return None
    inp = payload.get("tool_input")
    text = (inp.get("text") or inp.get("message")) if isinstance(inp, dict) else None
    if not isinstance(text, str) or not text.strip() or PRAGMA_RX.search(text):
        return None
    phrase = stalled_phrase(text)
    path = payload.get("transcript_path")
    if not phrase or not path or not os.path.isfile(path):
        return None
    checked, pushed = checked_since_push(transcript_events(path))
    if checked:
        return None
    since = "your last git push" if pushed else "the session began"
    return REASON.replace("{phrase}", phrase.strip()).replace("{since}", since)


def main():
    try:
        payload = json.load(sys.stdin)
        reason = denial(payload)
    except Exception:
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
