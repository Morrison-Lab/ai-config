"""Find the open PRs that a Claude project thread owns, by a live GitHub read.

ai-config#6224. A project thread owns a PR when the PR body carries the
attribution block the project harness requires at the top of every PR it opens:

    <!-- claude-projects-attribution: {...} -->
    _Requested by ... [project thread](https://claude.ai/code/project/chan_X?thread=cmsg_Y)_

GitHub search does not index the long `cmsg_` id as a token (measured
2026-11-29: a query for the full id of the thread that owns mlg#336 returned 0
hits, while that PR's body holds it), so a per-thread query cannot work.
Instead this module lists every OPEN pull request whose body carries the
attribution marker, which search does index, and reads the thread id out of
each body. The search results include the body, so one request per 100 open
PRs answers every thread at once.

Every failure raises `ThreadPrsUnknown`. A caller that gates on the answer must
treat that as "unknown", never as "no open PR" (fail closed).
"""

import json
import os
import re
import subprocess
import time
from typing import Callable, Dict, List, Tuple

SEARCH_QUERY = '"claude-projects-attribution" is:pull-request is:open'
# Without an owner qualifier the query matches every public repository on
# GitHub (55,223 hits on 2026-11-29), past search's 1,000-result cap. Several
# org:/user: qualifiers are ORed (48 hits for these three, 2026-11-29).
DEFAULT_OWNERS = ("org:Morrison-Lab", "user:d-morrison", "org:UCD-SERG")


def owner_qualifiers() -> str:
    raw = os.environ.get("THREAD_PRS_OWNERS", "").split()
    return " ".join(raw or DEFAULT_OWNERS)


PR_URL = re.compile(r"github\.com/([^/]+)/([^/]+)/pull/(\d+)")
THREAD_IN_BODY = re.compile(r"[?&]thread=(cmsg_[A-Za-z0-9]+)")
PER_PAGE = 100
MAX_PAGES = 10


class ThreadPrsUnknown(Exception):
    """The open-PR set could not be read completely."""


def gh_fetcher(timeout: float, budget: float = 0) -> Callable[[List[str]], str]:
    """Run `gh` with a per-call timeout and, when `budget` > 0, a total budget.

    A hook killed by its own timeout is a non-blocking error, so the tool call
    goes through; the total budget makes the read raise first (ai-config#6224).
    """
    deadline = time.monotonic() + budget if budget > 0 else None

    def fetch(args: List[str]) -> str:
        call_timeout = timeout
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ThreadPrsUnknown(f"time budget of {budget:g} s spent")
            call_timeout = min(timeout, remaining)
        try:
            proc = subprocess.run(
                ["gh", *args], capture_output=True, encoding="utf-8",
                errors="replace", timeout=call_timeout, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ThreadPrsUnknown(f"gh {' '.join(args[:2])}: {exc}") from exc
        if proc.returncode != 0:
            raise ThreadPrsUnknown(
                f"gh {' '.join(args[:2])} exited {proc.returncode}: {proc.stderr.strip()[:200]}"
            )
        return proc.stdout
    return fetch


def _search_page(fetch, page: int) -> Dict:
    out = fetch([
        "api", "-X", "GET", "search/issues",
        "-f", f"q={SEARCH_QUERY} {owner_qualifiers()}",
        "-f", f"per_page={PER_PAGE}",
        "-f", f"page={page}",
    ])
    try:
        data = json.loads(out)
    except ValueError as exc:
        raise ThreadPrsUnknown(f"search page {page} is not JSON") from exc
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ThreadPrsUnknown(f"search page {page} has no items list")
    if data.get("incomplete_results"):
        raise ThreadPrsUnknown("GitHub search reported incomplete_results")
    return data


def open_attributed_prs(fetch) -> List[Tuple[str, str]]:
    """(URL, body) of every open PR whose body carries the attribution marker."""
    found: List[Tuple[str, str]] = []
    seen = 0
    total = None
    for page in range(1, MAX_PAGES + 1):
        data = _search_page(fetch, page)
        if total is None:
            try:
                total = int(data.get("total_count") or 0)
            except (TypeError, ValueError) as exc:
                raise ThreadPrsUnknown("search total_count is not a number") from exc
        items = data["items"]
        for item in items:
            if not isinstance(item, dict):
                continue
            seen += 1
            found.append((str(item.get("html_url") or ""), str(item.get("body") or "")))
        if seen >= total or len(items) < PER_PAGE:
            break
    if total is None or seen < total:
        raise ThreadPrsUnknown(f"read {seen} of {total} open attributed PRs")
    return found


def open_prs_by_thread(fetch) -> Dict[str, List[str]]:
    """Map each thread id to the URLs of the open PRs whose body names it."""
    owned: Dict[str, List[str]] = {}
    for url, body in open_attributed_prs(fetch):
        for tid in set(THREAD_IN_BODY.findall(body)):
            owned.setdefault(tid, []).append(url)
    return owned


def merge_state(fetch, url: str, wait: float = 3) -> str:
    """GitHub's `mergeable_state` for one open PR: 'dirty' means a merge conflict.

    GitHub answers 'unknown' while it computes the merge, so ask again after `wait` seconds.
    """
    match = PR_URL.search(url)
    if not match:
        raise ThreadPrsUnknown(f"not a pull request URL: {url}")
    state = "unknown"
    for attempt in range(2):
        if attempt:
            time.sleep(wait)
        out = fetch(["api", "repos/{}/{}/pulls/{}".format(*match.groups())])
        try:
            state = str(json.loads(out).get("mergeable_state") or "unknown")
        except (ValueError, AttributeError) as exc:
            raise ThreadPrsUnknown(f"{url} read is not a JSON object") from exc
        if state != "unknown":
            break
    return state


def pr_state(fetch, owner: str, repo: str, number: int) -> str:
    """Return 'open', 'merged' or 'closed' for one PR, by a live read."""
    return pr_state_and_body(fetch, owner, repo, number)[0]


def pr_state_and_body(fetch, owner: str, repo: str, number: int) -> Tuple[str, str]:
    """Return ('open', 'merged' or 'closed', body) for one PR, by a live read."""
    out = fetch(["api", f"repos/{owner}/{repo}/pulls/{number}"])
    try:
        data = json.loads(out)
    except ValueError as exc:
        raise ThreadPrsUnknown(f"{owner}/{repo}#{number} read is not JSON") from exc
    if not isinstance(data, dict):
        raise ThreadPrsUnknown(f"{owner}/{repo}#{number} read is not an object")
    state, body = str(data.get("state") or ""), str(data.get("body") or "")
    if state == "open":
        return "open", body
    if state == "closed":
        return ("merged" if data.get("merged") or data.get("merged_at") else "closed"), body
    raise ThreadPrsUnknown(f"{owner}/{repo}#{number} has no state")
