#!/usr/bin/env python3
"""Report one pull request's status row and next step, over REST only.

Morrison-Lab/ai-config#6694 (part of #6693).

`skills/pr-status/SKILL.md` describes its Next Step column as computed
deterministically from a state matrix, but kept the computation as prose and
fed it with `gh pr view --json` and `gh api graphql`. A Claude Code cloud
session refuses both: its proxy answers every GraphQL call with HTTP 403, and
`gh pr view` reads through GraphQL (ai-config#4304). This script gathers the
same facts from REST routes and applies the skill's matrix in the skill's
order, so every session gets the same answer from the same state.

What it does NOT decide: whether a review body carries findings. That is the
verdict `scripts/check-pr-fully-clean.py` owns, with its suppression-block,
relay and quorum rules. When no mechanical blocker remains, the next step this
script prints is to read the listed review bodies and run that checker; it
never prints "ready" on its own authority.

Usage:
    python3 scripts/pr-status.py N [-R OWNER/REPO] [--json] [--maintainer LOGIN]

Exit codes:
    0  the status was gathered and printed (whatever the PR's state)
    2  called wrong, or a REST read failed (shared/principles/fail-fast.md)
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
from typing import Any, Callable, Dict, List, Optional

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from pr_view import repo_from_remote_url  # noqa: E402

Api = Callable[[str], Any]

FAILING_CONCLUSIONS = {"failure", "timed_out", "action_required", "startup_failure", "stale"}
FAILING_STATUS_STATES = {"failure", "error"}
DECISIVE_STATES = {"APPROVED", "CHANGES_REQUESTED", "DISMISSED"}
# A pending check run whose name says "review" is an automated review in flight
# (gha's claude-code-review job, Copilot's review run). Matching the name is a
# heuristic; it only moves the next step to "wait", never to "ready".
# The word boundary keeps a "preview" deploy out.
REVIEW_RUN_RE = re.compile(r"\breview", re.IGNORECASE)
# A hex letter is required, so an all-digit Actions run id is not read as a SHA.
# The cost is that an all-digit SHA prefix (rare) reads as `unverified`, which
# only asks for a manual check; the run id misread as `current` would not.
SHA_RE = re.compile(r"\b(?=[0-9]*[a-f])[0-9a-f]{7,40}\b")

THREADS_QUERY = (
    "query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name)"
    "{pullRequest(number:$number){reviewThreads(first:100){totalCount "
    "nodes{isResolved isOutdated}}}}}"
)


class StatusError(Exception):
    """A read failed; the message says which and why."""


def gh_api(path: str, extra: Optional[List[str]] = None) -> Any:
    """Parsed JSON of one `gh api` call; raises StatusError on any failure."""
    argv = ["gh", "api", path] + (extra or [])
    try:
        result = subprocess.run(argv, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        raise StatusError(f"gh api {path} failed to run: {exc}") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip() or f"exit {result.returncode}"
        raise StatusError(f"gh api {path} failed: {detail}")
    try:
        return json.loads(result.stdout or "null")
    except ValueError as exc:
        raise StatusError(f"gh api {path} answered unparseable JSON: {exc}") from exc


def paged(api: Api, path: str, key: Optional[str] = None) -> List[dict]:
    """Every item of a list route, reading `per_page=100&page=N` until a short page.

    `--paginate` can stop after the first page in a cloud session, so pages
    are requested explicitly. `key` names the list inside an object answer
    (the check-runs route wraps its list in `check_runs`).
    """
    items: List[dict] = []
    sep = "&" if "?" in path else "?"
    page = 1
    while True:
        answer = api(f"{path}{sep}per_page=100&page={page}")
        batch = answer.get(key) if key and isinstance(answer, dict) else answer
        if not isinstance(batch, list):
            raise StatusError(f"{path} answered something other than a list")
        items.extend(batch)
        if len(batch) < 100:
            return items
        page += 1


def first_line(body: Optional[str]) -> str:
    """The first non-empty line of a body, or `(empty body)`."""
    for line in (body or "").splitlines():
        if line.strip():
            return line.strip()[:160]
    return "(empty body)"


def _load_checker():
    """scripts/check-pr-fully-clean.py as a module, for its reviewer predicates.

    Reusing its bot-login and review-marker tables keeps one definition of
    "an automated review comment". A login prefix alone missed this repo's
    own reviews, which gha posts as github-actions[bot].
    """
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, here)
    spec = importlib.util.spec_from_file_location(
        "check_pr_fully_clean", os.path.join(here, "check-pr-fully-clean.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CHECKER = _load_checker()


def latest_bot_review(comments: List[dict]) -> Optional[dict]:
    """The newest issue comment a review bot posted with a known review marker."""
    matches = [
        c for c in comments
        if CHECKER._is_bot_author((c.get("user") or {}).get("login"))
        and CHECKER._detect_review_agent(c.get("body") or "")
    ]
    if not matches:
        return None
    return max(matches, key=lambda c: c.get("created_at") or "")


def review_currency(review: Optional[dict], head_sha: str, head_date: str) -> str:
    """`none`, `stale`, `current` or `unverified`, per the skill's currency rule.

    `stale`: posted before the head commit's committer date.
    `current`: not stale, and the body names a SHA that prefixes the head.
    `unverified`: not stale, but no named SHA matches the head. A committer
    date is not a push time, so timing alone never earns `current`.
    """
    if review is None:
        return "none"
    created = review.get("created_at") or ""
    if head_date and created < head_date:
        return "stale"
    for sha in SHA_RE.findall(review.get("body") or ""):
        if head_sha.startswith(sha):
            return "current"
    return "unverified"


def human_reviews_at_head(reviews: List[dict], head_sha: str) -> List[dict]:
    """Each human reviewer's latest non-dismissed review on the head commit.

    Humans are `user.type == "User"`; a bot's user object says `Bot`.
    DISMISSED is dropped first, since a dismissal flips the state in place and
    leaves the body. The reduction is per reviewer, so one reviewer's later
    LGTM cannot hide another's findings.
    """
    latest: Dict[str, dict] = {}
    for r in reviews:
        user = r.get("user") or {}
        if user.get("type") != "User" or r.get("commit_id") != head_sha:
            continue
        if r.get("state") == "DISMISSED":
            continue
        login = user.get("login") or ""
        if login not in latest or (r.get("submitted_at") or "") >= (latest[login].get("submitted_at") or ""):
            latest[login] = r
    return [
        {
            "login": login,
            "state": r.get("state") or "",
            "submitted_at": r.get("submitted_at") or "",
            "url": r.get("html_url") or "",
            "first_line": first_line(r.get("body")),
        }
        for login, r in sorted(latest.items())
    ]


def blocking_reviewers(reviews: List[dict]) -> List[str]:
    """Logins whose latest decisive review is CHANGES_REQUESTED.

    Filter to APPROVED, CHANGES_REQUESTED and DISMISSED before reducing to
    each reviewer's latest: a later COMMENTED review does not clear a
    CHANGES_REQUESTED, and a later DISMISSED does.
    """
    latest: Dict[str, dict] = {}
    for r in reviews:
        login = (r.get("user") or {}).get("login")
        if not login or r.get("state") not in DECISIVE_STATES:
            continue
        if login not in latest or (r.get("submitted_at") or "") >= (latest[login].get("submitted_at") or ""):
            latest[login] = r
    return sorted(login for login, r in latest.items() if r.get("state") == "CHANGES_REQUESTED")


def ci_summary(check_runs: List[dict], statuses: List[dict]) -> Dict[str, List[str]]:
    """Failing, pending and in-flight-review names across check runs and statuses.

    A `cancelled` run counts as failing unless a run of the same name on the
    head succeeded, which is the cancel-in-progress leftover shape.
    """
    succeeded = {c.get("name") for c in check_runs if c.get("conclusion") == "success"}
    failing: List[str] = []
    pending: List[str] = []
    for c in check_runs:
        name = c.get("name") or "(unnamed check)"
        if c.get("status") != "completed":
            pending.append(name)
        elif c.get("conclusion") in FAILING_CONCLUSIONS:
            failing.append(name)
        elif c.get("conclusion") == "cancelled" and name not in succeeded:
            failing.append(name)
    for s in statuses:
        name = s.get("context") or "(unnamed status)"
        if s.get("state") == "pending":
            pending.append(name)
        elif s.get("state") in FAILING_STATUS_STATES:
            failing.append(name)
    reviewing = [n for n in pending if REVIEW_RUN_RE.search(n)]
    return {
        "failing": sorted(set(failing)),
        "pending": sorted(set(pending)),
        "reviewing": sorted(set(reviewing)),
    }


def thread_counts(api: Api, graphql: Callable[[str, int], Any], repo: str, number: int) -> Dict[str, Any]:
    """Unresolved review threads, from the CCR route or, outside cloud, GraphQL.

    Returns `open` (unresolved and current), `outdated` (unresolved but
    outdated, reported and not blocking, as check-pr-fully-clean.py does),
    `capped` (GraphQL's 100-thread page was full) and `error`.
    """
    ccr_error = "the CCR route answered something other than a list"
    try:
        threads = api(f"repos/{repo}/pulls/{number}/ccr/review_threads")
        if isinstance(threads, list):
            unresolved = [t for t in threads if not t.get("resolved")]
            return {
                "open": sum(1 for t in unresolved if not t.get("outdated")),
                "outdated": sum(1 for t in unresolved if t.get("outdated")),
                "capped": False,
                "error": None,
            }
    except StatusError as exc:
        # Expected outside a cloud session: the CCR route exists only behind
        # its proxy. Kept for the error message if GraphQL fails too.
        ccr_error = str(exc)
    try:
        data = graphql(repo, number)
        rt = data["data"]["repository"]["pullRequest"]["reviewThreads"]
    except (StatusError, KeyError, TypeError) as exc:
        return {"open": None, "outdated": None, "capped": False,
                "error": f"review threads unreadable; CCR: {ccr_error}; GraphQL: {exc}"}
    nodes = rt.get("nodes") or []
    unresolved = [t for t in nodes if not t.get("isResolved")]
    return {
        "open": sum(1 for t in unresolved if not t.get("isOutdated")),
        "outdated": sum(1 for t in unresolved if t.get("isOutdated")),
        "capped": (rt.get("totalCount") or 0) > len(nodes),
        "error": None,
    }


def gh_graphql_threads(repo: str, number: int) -> Any:
    """The review-thread page over `gh api graphql`."""
    owner, name = repo.split("/", 1)
    return gh_api("graphql", ["-f", f"query={THREADS_QUERY}", "-F", f"owner={owner}",
                              "-F", f"name={name}", "-F", f"number={number}"])


def next_step(s: Dict[str, Any]) -> str:
    """The skill's Next Step, first matching row wins, in the skill's order."""
    if s["state"] == "MERGED":
        return "Merged: run post-merge"
    if s["state"] != "OPEN":
        return f"{s['state'].capitalize()}: report the state; nothing to drive"
    if s["draft"]:
        return "Draft (Work in progress)"
    if s["blocking"]:
        return f"Blocked on human changes ({', '.join(s['blocking'])})"
    if s["behind_by"]:
        return f"Resolve conflicts / Sync main ({s['behind_by']} commits behind)"
    if s["ci"]["failing"]:
        return f"Fix CI ({', '.join(s['ci']['failing'])})"
    threads = s["threads"]
    if threads["error"]:
        return "Confirm thread state (review threads could not be read)"
    if threads["open"] or threads["capped"]:
        more = "+" if threads["capped"] else ""
        return f"Resolve inline threads ({threads['open']}{more} open)"
    if s["ci"]["reviewing"]:
        return f"In-flight AI review ({', '.join(s['ci']['reviewing'])})"
    if s["ci"]["pending"]:
        return f"Wait for CI ({', '.join(s['ci']['pending'])})"
    if s["ai_review"]["currency"] != "current" and not s["human_reviews"]:
        return "Confirm review (no verified verdict at head)"
    return (f"Read every listed review body for findings, then run "
            f"scripts/check-pr-fully-clean.py {s['number']} -R {s['repo']}")


def if_clean(s: Dict[str, Any], maintainers: List[str]) -> str:
    """What follows once check-pr-fully-clean.py prints FULLY CLEAN."""
    if s["author"] in maintainers:
        return "Ready for self-merge"
    if s["requested_reviewers"]:
        return "Ready for human review"
    return "Request human review"


def gather(api: Api, graphql: Callable[[str, int], Any], repo: str, number: int) -> Dict[str, Any]:
    """Every fact the status row needs, read over REST."""
    pr = api(f"repos/{repo}/pulls/{number}")
    head_sha = (pr.get("head") or {}).get("sha") or ""
    state = "MERGED" if pr.get("merged_at") else str(pr.get("state") or "").upper()
    status: Dict[str, Any] = {
        "repo": repo,
        "number": number,
        "url": pr.get("html_url") or "",
        "title": pr.get("title") or "",
        "state": state,
        "draft": bool(pr.get("draft")),
        "author": (pr.get("user") or {}).get("login") or "",
        "head_sha": head_sha,
        "head_ref": (pr.get("head") or {}).get("ref") or "",
        "base_ref": (pr.get("base") or {}).get("ref") or "",
        "requested_reviewers": sorted(
            [u.get("login") for u in pr.get("requested_reviewers") or [] if u.get("login")]
            + [t.get("slug") for t in pr.get("requested_teams") or [] if t.get("slug")]
        ),
    }
    if state != "OPEN":
        return status
    head_date = ((api(f"repos/{repo}/commits/{head_sha}").get("commit") or {})
                 .get("committer") or {}).get("date") or ""
    comments = paged(api, f"repos/{repo}/issues/{number}/comments")
    reviews = paged(api, f"repos/{repo}/pulls/{number}/reviews")
    bot = latest_bot_review(comments)
    status["ai_review"] = {
        "currency": review_currency(bot, head_sha, head_date),
        "login": ((bot or {}).get("user") or {}).get("login") or "",
        "url": (bot or {}).get("html_url") or "",
        "created_at": (bot or {}).get("created_at") or "",
        "first_line": first_line((bot or {}).get("body")) if bot else "",
    }
    status["head_committed_at"] = head_date
    status["human_reviews"] = human_reviews_at_head(reviews, head_sha)
    status["blocking"] = blocking_reviewers(reviews)
    status["all_reviews"] = [
        {"login": (r.get("user") or {}).get("login") or "", "state": r.get("state") or "",
         "submitted_at": r.get("submitted_at") or "", "url": r.get("html_url") or "",
         "first_line": first_line(r.get("body"))}
        for r in reviews
    ]
    runs = paged(api, f"repos/{repo}/commits/{head_sha}/check-runs", key="check_runs")
    combined = api(f"repos/{repo}/commits/{head_sha}/status")
    status["ci"] = ci_summary(runs, (combined or {}).get("statuses") or [])
    status["threads"] = thread_counts(api, graphql, repo, number)
    compare = api(f"repos/{repo}/compare/{status['base_ref']}...{head_sha}")
    status["behind_by"] = int((compare or {}).get("behind_by") or 0)
    return status


def ci_cell(ci: Dict[str, List[str]]) -> str:
    """The CI State column."""
    if ci["failing"]:
        return f"Failing ({', '.join(ci['failing'])})"
    if ci["pending"]:
        return f"Pending ({', '.join(ci['pending'])})"
    return "All green"


def render(s: Dict[str, Any]) -> str:
    """The skill's Review Summary Table row, then the facts behind it."""
    link = f"[#{s['number']}]({s['url']})"
    lines = [f"{link} {s['title']}", f"State: {s['state']}  draft: {s['draft']}  branch: {s['head_ref']}"]
    if s["state"] != "OPEN":
        lines.append(f"Next step: {s['next_step']}")
        return "\n".join(lines)
    ai = s["ai_review"]
    verdict = {"current": "Current (SHA matches head)", "stale": "In-flight / Stale",
               "unverified": "Unverified (no head SHA named)", "none": "None"}[ai["currency"]]
    verdict_cell = f"[{verdict}]({ai['url']})" if ai["url"] else verdict
    reviewers = ", ".join(s["requested_reviewers"]) or "None"
    if s["blocking"]:
        reviewers = f"Changes requested by {', '.join(s['blocking'])}"
    lines += [
        "",
        "| PR | Author | AI Review Verdict | CI State | Reviewers Requested | Next Step |",
        "|:---|:---|:---:|:---:|:---:|:---|",
        f"| {link} | `{s['author']}` | {verdict_cell} | {ci_cell(s['ci'])} | {reviewers} | {s['next_step']} |",
        "",
        f"Head: {s['head_sha'][:12]} (committed {s['head_committed_at']}); behind {s['base_ref']}: {s['behind_by']}",
    ]
    threads = s["threads"]
    if threads["error"]:
        lines.append(f"Threads: UNKNOWN ({threads['error']})")
    else:
        capped = " (100-thread cap reached; may undercount)" if threads["capped"] else ""
        lines.append(f"Threads: {threads['open']} open, {threads['outdated']} outdated-unresolved{capped}")
    lines.append("Reviews to read in full (every one, whatever its first line says):")
    if ai["url"]:
        lines.append(f"  - {ai['login']} {ai['created_at']} {ai['url']} :: {ai['first_line']}")
    for r in s["all_reviews"]:
        lines.append(f"  - {r['login']} {r['state']} {r['submitted_at']} {r['url']} :: {r['first_line']}")
    if not ai["url"] and not s["all_reviews"]:
        lines.append("  (none)")
    lines.append(f"Once check-pr-fully-clean.py prints FULLY CLEAN: {s['if_clean']}")
    return "\n".join(lines)


def resolve_repo(explicit: Optional[str]) -> str:
    """OWNER/REPO from -R, else from the origin remote."""
    if explicit:
        return explicit
    try:
        out = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True,
                             text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as exc:
        raise StatusError(f"no -R given and the origin remote is unreadable: {exc}") from exc
    repo = repo_from_remote_url(out)
    if not repo:
        raise StatusError(f"cannot read OWNER/REPO from the origin remote {out.strip()!r}; pass -R")
    return repo


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("number", type=int, help="pull request number")
    parser.add_argument("-R", "--repo", help="OWNER/REPO (default: the origin remote)")
    parser.add_argument("--json", action="store_true", help="print the gathered facts as JSON")
    parser.add_argument("--maintainer", action="append", default=None,
                        help="login whose own PRs are self-merged once clean; repeatable "
                             "(default: the repo owner when it is a user)")
    args = parser.parse_args(argv)
    try:
        repo = resolve_repo(args.repo)
        status = gather(gh_api, gh_graphql_threads, repo, args.number)
        maintainers = args.maintainer
        if maintainers is None and status["state"] == "OPEN":
            # The repo route, not users/<owner>: a cloud session may read only
            # repository-scoped routes.
            owner = gh_api(f"repos/{repo}").get("owner") or {}
            maintainers = [owner.get("login")] if owner.get("type") == "User" else []
    except StatusError as exc:
        print(f"pr-status: {exc}", file=sys.stderr)
        return 2
    status["next_step"] = next_step(status)
    if status["state"] == "OPEN":
        status["if_clean"] = if_clean(status, maintainers or [])
    print(json.dumps(status, indent=2) if args.json else render(status))
    return 0


if __name__ == "__main__":
    sys.exit(main())
