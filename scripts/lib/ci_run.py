"""Whether this is a GitHub Actions run, and which hooks stay quiet in one (ai-config#7907).

An Actions job that runs Claude, such as gha's review or the `@claude` bot,
posts the reply on a pull request or issue. No user reads the turns, and the
prompt is the workflow's own template. A hook that asks the agent to report on
its own conduct then does two wrong things: it reads the template as the user's
words, and its answer ("Should I have asked myself this? No: ...") is posted.

`hooks/_live.py` skips the hooks in QUIET_IN_CI there, on the events listed.
Name a hook here only when all it asks for on that event is a remark about the
agent's own mistakes or learnings. Leave out a hook that checks whether the
reply is true, or that refuses a push, a merge or another command: a posted
reply still owes readers the truth.
"""
from __future__ import annotations

import json
import os

QUIET_IN_CI = {
    "no-mistake-without-a-hook.py": {"Stop", "UserPromptSubmit"},
    "remind-learn-from-review.py": {"UserPromptSubmit"},
    "remind-ums-after-error.py": {"Stop", "UserPromptSubmit"},
    "remind-ums-on-scrutiny.py": {"UserPromptSubmit"},
    "remind-ums-on-trigger-events.py": {"PreToolUse", "SessionStart", "UserPromptSubmit"},
    # Its PreToolUse and PostToolUse entries read project-thread posts, so they stay.
    "require-self-question-check.py": {"UserPromptSubmit"},
}


def in_ci() -> bool:
    """True on a GitHub Actions runner, where a harness posts the final message.

    Keyed on GITHUB_ACTIONS alone: a bare CI=true is also set by devcontainers
    and some Docker images used interactively, which would lose the checks.
    """
    return (os.environ.get("GITHUB_ACTIONS") or "").strip().lower() == "true"


def skips(hook: str, raw_payload: bytes) -> bool:
    """True when this is an Actions run and QUIET_IN_CI lists HOOK for this event."""
    if hook not in QUIET_IN_CI or not in_ci():
        return False
    payload = json.loads(raw_payload)
    return isinstance(payload, dict) and payload.get("hook_event_name") in QUIET_IN_CI[hook]
