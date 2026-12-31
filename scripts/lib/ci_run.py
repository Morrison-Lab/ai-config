"""Whether this is a GitHub Actions run, and which hooks stay quiet in one (ai-config#7907).

An Actions job that runs Claude, such as gha's review or the `@claude` bot,
posts the reply on a pull request or issue. No user reads the turns, and the
prompt is the workflow's own template. A hook that asks the agent to report on
its own conduct then does two wrong things: it reads the template as the user's
words, and its answer ("Should I have asked myself this? No: ...") is posted.

`hooks/_live.py` skips the hooks in QUIET_IN_CI there. Name a hook here only
when all it asks for is a remark about the agent's own mistakes or learnings.
Leave out a hook that checks whether the reply is true, or that refuses a push,
a merge or another command: a posted reply still owes readers the truth.
"""
from __future__ import annotations

import os

QUIET_IN_CI = frozenset({
    "no-mistake-without-a-hook.py",
    "remind-learn-from-review.py",
    "remind-ums-after-error.py",
    "remind-ums-on-scrutiny.py",
    "remind-ums-on-trigger-events.py",
    "require-self-question-check.py",
})


def in_ci() -> bool:
    """True on a GitHub Actions runner, where a harness posts the final message.

    Keyed on GITHUB_ACTIONS alone: a bare CI=true is also set by devcontainers
    and some Docker images used interactively, which would lose the checks.
    """
    return (os.environ.get("GITHUB_ACTIONS") or "").strip().lower() == "true"


def skips(hook: str) -> bool:
    """True when HOOK only asks for a remark about the agent, and this is an Actions run."""
    return hook in QUIET_IN_CI and in_ci()
