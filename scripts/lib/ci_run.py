"""Which hooks stay quiet in a GitHub Actions run (ai-config#7907) or a review job (ai-config#7913).

An Actions job that runs Claude, such as gha's review or the `@claude` bot,
posts the reply on a pull request or issue. No user reads the turns, and the
prompt is the workflow's own template. A hook that asks the agent to report on
its own conduct then does two wrong things: it reads the template as the user's
words, and its answer ("Should I have asked myself this? No: ...") is posted.

`hooks/_live.py` skips the hooks in QUIET_IN_CI there, on the events listed.
Name a hook here only when all it asks for on that event is a remark about the
agent's own mistakes or learnings.

QUIET_IN_REVIEW adds the hooks to skip in gha's review job alone. The `@claude`
bot keeps them, since it can carry a person's request and do more work. gha's
`run-claude-review-attempt` action sets AI_CONFIG_REVIEW_RUN to mark that job.
Name a hook there when its request does not fit a review, or when it reads the
prompt as the user's own words: that prompt is only a template.

Leave out of both lists a hook that checks whether the reply is true, or that
refuses a push, a merge or another command: a posted reply still owes readers
the truth.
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

QUIET_IN_REVIEW = {
    # Asks for an install, on a runner that other jobs may share, and for a word
    # to Ezra about the cloud startup script.
    "flag-tool-gap-handling.py": {"Stop"},
    # Asks for the merge state, which the review job may not read.
    "remind-mergeability-on-status.py": {"Stop"},
    # These four read the template as the user's hedges, questions, lists and rules.
    "remind-extend-open-list.py": {"UserPromptSubmit"},
    "remind-record-standing-guidance.py": {"UserPromptSubmit"},
    "remind-start-or-file-on-question.py": {"UserPromptSubmit"},
    "remind-treat-wording-as-draft.py": {"UserPromptSubmit"},
}


def in_ci() -> bool:
    """True on a GitHub Actions runner, where a harness posts the final message.

    Keyed on GITHUB_ACTIONS alone: a bare CI=true is also set by devcontainers
    and some Docker images used interactively, which would lose the checks.
    """
    return (os.environ.get("GITHUB_ACTIONS") or "").strip().lower() == "true"


def skips(hook: str, raw_payload: bytes) -> bool:
    """True when a list that applies to this run names HOOK for this event."""
    if not in_ci():
        return False
    events = QUIET_IN_CI.get(hook, set())
    if os.environ.get("AI_CONFIG_REVIEW_RUN") == "true":
        events = events | QUIET_IN_REVIEW.get(hook, set())
    if not events:
        return False
    payload = json.loads(raw_payload)
    return isinstance(payload, dict) and payload.get("hook_event_name") in events
