"""Wait out a short GitHub rate limit before giving up on a read (ai-config#7926).

GitHub also limits how fast an account may ask, apart from the hourly quota.
That limit answers 403 or 429 while the hourly quota still has room, and it
clears by itself. GitHub's guide says to follow `Retry-After`, or else to wait
a minute and then longer each time:
https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from typing import Any, List

REFUSAL = re.compile(r"(?:API|secondary) rate limit", re.IGNORECASE)
FIRST_WAIT = 60
# One process waits at most this long in all, however many reads are refused,
# so a caller never hangs on a limit that does not clear.
TOTAL_SECONDS = 180
_waits: List[int] = []


def is_refusal(text: str) -> bool:
    """Whether a failed read's error text is a rate-limit refusal."""
    return bool(REFUSAL.search(text or ""))


def wait_to_retry(retry_after: Any = None) -> bool:
    """Wait and return True, or return False when the total would pass the limit."""
    after = str(retry_after or "")
    delay = max(int(after), 1) if after.isascii() and after.isdigit() else FIRST_WAIT * 2 ** len(_waits)
    if sum(_waits) + delay > TOTAL_SECONDS:
        return False
    print(f"GitHub refused a read for its rate limit; trying again in {delay} s", file=sys.stderr)
    _waits.append(delay)
    time.sleep(delay)
    return True


def header_quota(headers: Any) -> str:
    """The hourly quota a REST refusal's headers report, or '' when they report none."""
    left, limit = (headers.get(f"X-RateLimit-{k}") for k in ("Remaining", "Limit"))
    return f" ({left} of {limit} hourly calls left)" if left and limit else ""


def core_budget(core: dict) -> str:
    """One quota from GET /rate_limit, in words."""
    reset = datetime.fromtimestamp(core["reset"], tz=timezone.utc)
    return f"has {core['remaining']} request(s) left until {reset.strftime('%H:%M UTC')}"


def _gh_quotas() -> tuple:
    """(whether an hourly quota is empty, both quotas in words); the read is free."""
    res = subprocess.run(["gh", "api", "rate_limit"], capture_output=True, encoding="utf-8", errors="replace")
    try:
        found = json.loads(res.stdout)["resources"]
        used = {"REST": found["core"], "GraphQL": found["graphql"]}
        words = "; ".join(f"the hourly {name} quota {core_budget(q)}" for name, q in used.items())
        return any(q["remaining"] == 0 for q in used.values()), words
    except (ValueError, KeyError, TypeError):
        return False, "the hourly quotas could not be read"


def run_gh(cmd: List[str], **kwargs: Any) -> subprocess.CompletedProcess:
    """`subprocess.run` for a `gh` read, tried again after a rate-limit refusal.

    An empty hourly quota gets no wait, since no short wait refills it. A read
    still refused at the end has both hourly quotas added to its error text.
    """
    while True:
        res = subprocess.run(cmd, capture_output=True, **kwargs)
        raw = isinstance(res.stderr, bytes)
        text = res.stderr.decode(errors="replace") if raw else res.stderr or ""
        if res.returncode == 0 or not is_refusal(text):
            return res
        empty, words = _gh_quotas()
        if empty or not wait_to_retry():
            text = f"{text.strip()} ({words})"
            res.stderr = text.encode() if raw else text
            return res
