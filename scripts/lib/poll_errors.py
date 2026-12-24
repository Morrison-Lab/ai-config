"""The error fields a detached PR monitor keeps in its state file.

`hooks/monitor-open-prs.py` and the per-PR poller in
`hooks/no-unmonitored-pr.py` both write them, and
`hooks/inject-pr-monitor-status.py` reads them to report an error that keeps
repeating.
"""
from __future__ import annotations

from typing import Optional


def record_poll_error(state: dict, message: Optional[str]) -> None:
    """Store this poll's error in `state`, or clear it when `message` is None.

    `state` still holds the previous poll's error. The streak counts
    consecutive polls of the same error text, so a text change starts a
    fresh streak and earns its own persistent report.
    """
    if message is None:
        state.pop("error", None)
        state["error_streak"] = 0
        return
    if state.get("error") == message:
        state["error_streak"] = int(state.get("error_streak") or 0) + 1
    else:
        state["error_streak"] = 1
    state["error"] = message
