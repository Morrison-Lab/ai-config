#!/usr/bin/env python3
"""PreToolUse: subscribe only to a pull request number that this session has read.

ai-config#5458. On 2026-11-12 a thread sent `create_pull_request` and
`subscribe_pr_activity` in one parallel batch, with a predicted number (5455);
the create call returned 5457. On 2026-12-24 another did the same with 111,
and the pull request was 115. ai-config#4090 was the first case. Each call
succeeded, so nothing reported that the session was watching someone else's
pull request while its own went unwatched. CLAUDE.md already said to
subscribe only after the creation call returns, and that did not hold.

Denies `subscribe_pr_activity` when its `pullNumber` appears in no tool result
and in no user message of the transcript. A parallel batch fails this by
construction, because the creation result does not exist yet. The number
counts wherever it stands as a whole number, so output such as
`--jq .number` passes. The repository is not compared.

A claude.ai project thread keeps no transcript, so there the hook reads the
thread's own record of its calls (ai-config#6772). That record starts again at
each message, event or timer that opens a turn, so a number read before it has
to be read once more. With neither file, and for a subagent of such a thread,
whose reads are not recorded, the call passes with a notice (ai-config#6755).
Fails open on parse trouble. `ALLOW_GUESSED_PR_SUBSCRIPTION=1` in the
environment overrides.
"""
import json
import os
import re
import sys

_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                    "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

from call_ledger import evidence_path  # noqa: E402
try:
    from transcript import transcript_records  # ai-config#5307
except ImportError as _exc:  # broken install: as if the transcript could not be read
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/transcript.py ({_exc})", file=sys.stderr)

    def transcript_records(path):
        raise OSError("scripts/lib/transcript.py is missing")
from transcript_meta import missing_transcript_context  # noqa: E402

HOOK = "no-guessed-pr-subscription"
TOOL = re.compile(r"^mcp__claude[-_]code[-_]remote__subscribe_pr_activity$", re.I)
OVERRIDE = "ALLOW_GUESSED_PR_SUBSCRIPTION"

REASON = (
    "[hook: no-guessed-pr-subscription] No tool result or user message on record names pull "
    "request {number}, so the number may be a guess, and a subscription to the wrong pull request succeeds "
    "without an error. Wait for the creation call to return, then subscribe in a later step with the "
    "number it gives. For an existing pull request, read it first "
    "(`gh api repos/<owner>/<repo>/pulls/{number} --jq '.number,.title'`). ai-config#5458."
)


def _texts(entry):
    """The text a user-side transcript entry holds: tool results and typed messages."""
    if entry.get("type") != "user":
        return
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, str):
        yield content
        return
    for block in content if isinstance(content, list) else []:
        if not isinstance(block, dict):
            continue
        inner = block.get("content") if block.get("type") == "tool_result" else block.get("text")
        if isinstance(inner, str):
            yield inner
        elif isinstance(inner, list):
            for part in inner:
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    yield part["text"]


def was_read(path, number):
    """Whether `number` stands as a whole number in a tool result or a user message."""
    whole = re.compile(r"(?<![\w.])" + re.escape(number) + r"(?![\w]|\.\d)")
    for entry in transcript_records(path):
        if any(whole.search(text) for text in _texts(entry)):
            return True
    return False


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict) or not TOOL.match(str(payload.get("tool_name") or "")):
            return 0
        if os.environ.get(OVERRIDE) == "1":
            return 0
        tool_input = payload.get("tool_input")
        number = str(tool_input.get("pullNumber") or "") if isinstance(tool_input, dict) else ""
        if not number.isdigit():
            return 0
        path = evidence_path(payload)
        if payload.get("agent_id") and path != payload.get("transcript_path"):
            path = None
        if not path:
            print(missing_transcript_context(
                HOOK, "a read of the pull request's number",
                "subscribe only with a number that a tool result gave you.", payload.get("transcript_path")))
            return 0
        if was_read(path, number):
            return 0
    except Exception as exc:
        print(f"{HOOK}: {type(exc).__name__}: {exc}; not gating", file=sys.stderr)
        return 0
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": REASON.format(number=number),
    }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
