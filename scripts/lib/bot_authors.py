"""Tell an app's comment or review from a person's, whichever API returned it."""
from typing import Optional


def is_bot_author(login: Optional[str]) -> bool:
    """Return True if *login* belongs to an automated review bot."""
    login_str = str(login or "").lower()
    if not login_str:
        return False
    return (
        login_str
        in (
            "github-actions",
            "github-actions[bot]",
            "claude[bot]",
            "claude",
            "cursor",
            # `gh pr view --json reviews` returns Copilot's login WITHOUT the
            # `[bot]` suffix the REST endpoint carries (memories/gh-cli.md,
            # measured 2026-09-01), so the suffix test below misses it and a
            # real Copilot review was never admitted from that surface.
            "copilot",
            "copilot-pull-request-reviewer",
        )
        or login_str.endswith("[bot]")
    )
