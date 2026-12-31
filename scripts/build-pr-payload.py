#!/usr/bin/env python3
"""Build a --from-json payload for check-pr-fully-clean.py from REST alone.

Morrison-Lab/ai-config#2908.

Morrison-Lab/ai-config#2441 already split check-pr-fully-clean.py so a
remote/web session (no `gh` CLI) can feed it a pre-gathered payload instead
of shelling out. shared/workflow/fully-clean.md's documented way to gather
that payload is the MCP tools (pull_request_read, actions_get) -- but a
remote session's GraphQL endpoint can be pinned to a fixed operation set
(measured 2026-09-01: https://api.github.com/graphql returned a 403 naming
exactly that restriction), which is the surface `gh pr view --json` itself
depends on for several fields. The plain REST API is a separate surface and,
in the same session, was reachable: `GET /repos/{owner}/{repo}/pulls/{n}`
returned 200. So this script assembles the payload from REST endpoints only,
as a script an agent can run directly instead of hand-transcribing MCP tool
output into JSON (slow, and exactly the class of by-hand work
shared/principles/deterministic-tools.md asks to replace with an instrument).

Usage:
    python3 scripts/build-pr-payload.py OWNER/REPO PR_NUMBER OUT_FILE
    python3 scripts/check-pr-fully-clean.py PR_NUMBER -R OWNER/REPO --from-json OUT_FILE

Auth: reads GITHUB_TOKEN, falling back to GH_TOKEN. Fails fast with a clear
message when neither is set -- see shared/principles/fail-fast.md.

Field mapping mirrors shared/workflow/fully-clean.md's payload table: REST's
`head.sha` becomes `headRefOid`, an author becomes
`{"author": {"login": ...}}`, and reviewDecision is derived the way GitHub
computes it -- CHANGES_REQUESTED if any reviewer's latest review requests
changes, else APPROVED if any latest review approves, else "".

The payload also carries `actions_runs`, keyed by the Actions run id of every
check run, each with the run's workflow `path`. The checker's #2277 rule --
a `cancelled` check run is superseded by a later `success` under the same job
name in the SAME workflow file -- resolves that path through
`gh api repos/{repo}/actions/runs/{id}`, which the --from-json fetcher
answers from this key and otherwise answers with `{}`. Without it every
cancel-in-progress leftover scored a head NOT clean in remote sessions
(Morrison-Lab/ai-config#1697, measured on #2926 and #2917, 2026-09-01). A run
the API no longer has (404, past retention) is skipped with a warning on
stderr rather than aborting the build, since the omission only pushes the
verdict toward not-clean, the safe direction.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from merge_blockers import MergeBlockersError, find_open_blockers  # noqa: E402
from same_issue_prs import same_issue_notes  # noqa: E402
import copied_check_runs  # noqa: E402
import crossref_drift  # noqa: E402
import github_rate_limit  # noqa: E402
import preview_deploy  # noqa: E402
from ci_scripts import workflow_entries  # noqa: E402
from unlisted_sources import unlisted_sources  # noqa: E402
from workflows_tree import workflows_unchanged  # noqa: E402

USER_AGENT = "ai-config-build-pr-payload"
# The most files that GitHub's compare endpoint lists.
COMPARE_FILE_CAP = 300


class PayloadBuildError(Exception):
    """A precondition the builder needs was not met (auth, HTTP, shape).

    `status` is the HTTP status when an HTTP read failed, else None.
    """

    def __init__(self, message: str, status: Optional[int] = None):
        super().__init__(message)
        self.status = status


def _token() -> str:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        raise PayloadBuildError(
            "Neither GITHUB_TOKEN nor GH_TOKEN is set. This script needs one "
            "to authenticate REST reads against api.github.com."
        )
    return token


# Anchored on the endpoint, so a repository or owner named "contents" still pages.
CONTENTS_ENDPOINT_RE = re.compile(r"/repos/[^/]+/[^/]+/contents(?:[/?]|$)")


def _open(req: urllib.request.Request, what: str) -> Any:
    """Open *req*, waiting out a short rate limit, or raise PayloadBuildError."""
    while True:
        try:
            return urllib.request.urlopen(req)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            quota = ""
            if github_rate_limit.is_refusal(body):
                if (exc.headers.get("X-RateLimit-Remaining") != "0"
                        and github_rate_limit.wait_to_retry(exc.headers.get("Retry-After"))):
                    continue
                quota = github_rate_limit.header_quota(exc.headers)
            raise PayloadBuildError(f"{req.get_method()} {what} failed: {exc.code} {body}{quota}", status=exc.code) from exc


def rest_get(path: str, token: str, envelope: Optional[str] = None) -> Any:
    """GET a REST resource, paginating a list response to completion.

    A bare-array endpoint (reviews, comments, commits) paginates until a page
    comes back short. An enveloped endpoint (check-runs answers with
    ``{"total_count": N, "<envelope>": [...]}``) paginates the same way over
    the list under *envelope*, because returning the first envelope as-is
    silently drops every item past the first page -- a truncated
    ``check_runs[]`` is indistinguishable from a complete one, which is the
    one error the fully-clean instrument exists to prevent (ai-config#2909
    review round 1). A single-object endpoint (the PR itself) returns its
    dict on the first page. The contents endpoint lists a whole folder at once
    and ignores ``page``, so a folder of 100 entries or more would be asked for
    without end; it is read once (ai-config#7915 review).
    """
    paged = not CONTENTS_ENDPOINT_RE.match(path)
    items: List[Any] = []
    page = 1
    while True:
        sep = "&" if "?" in path else "?"
        url = f"https://api.github.com{path}{sep}per_page=100&page={page}"
        req = urllib.request.Request(
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "User-Agent": USER_AGENT,
            },
        )
        with _open(req, path) as resp:
            data = json.load(resp)
        if isinstance(data, dict):
            if envelope is None:
                return data
            chunk = data.get(envelope, [])
            items.extend(chunk)
            total = data.get("total_count")
            if len(chunk) < 100 or (isinstance(total, int) and len(items) >= total):
                return items
        else:
            items.extend(data)
            if len(data) < 100 or not paged:
                return items
        page += 1


def rest_get_text(path: str, token: str) -> str:
    """GET a non-JSON REST body, such as a job log (ai-config#6627).

    A log answers with a redirect to blob storage, so the token goes in an
    unredirected header: it is sent to api.github.com only.
    """
    req = urllib.request.Request(
        f"https://api.github.com{path}",
        headers={"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT},
    )
    req.add_unredirected_header("Authorization", f"Bearer {token}")
    with _open(req, path) as resp:
        return resp.read().decode("utf-8", "replace")


def derive_review_decision(reviews: List[Dict[str, Any]]) -> str:
    """Latest non-COMMENTED review per reviewer, then GitHub's own precedence.

    A reviewer's SUBSEQUENT review supersedes an earlier one -- only the last
    APPROVED/CHANGES_REQUESTED/DISMISSED state per login counts. Then
    CHANGES_REQUESTED wins over APPROVED if both are present across
    reviewers, matching gh pr view --json reviewDecision's own semantics.
    """
    latest: Dict[str, str] = {}
    for r in reviews:
        state = r.get("state") or ""
        if state in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            login = (r.get("author") or {}).get("login", "")
            latest[login] = state
    states = set(latest.values())
    if "CHANGES_REQUESTED" in states:
        return "CHANGES_REQUESTED"
    if "APPROVED" in states:
        return "APPROVED"
    return ""


# Same shape check-pr-fully-clean.py's _workflow_path_from_check_run applies, so
# every id gathered here is one the checker's own lookup will ask for.
_RUN_ID_RE = re.compile(r"/actions/runs/(\d+)/")


def run_ids_from_check_runs(check_runs_raw: List[Dict[str, Any]]) -> List[str]:
    """Distinct Actions run ids named by the check runs' `html_url`s, in first-seen order."""
    seen: List[str] = []
    for c in check_runs_raw:
        m = _RUN_ID_RE.search(str(c.get("html_url") or ""))
        if m and m.group(1) not in seen:
            seen.append(m.group(1))
    return seen


_COMMENT_RUN_ID_RE = re.compile(r"/actions/runs/(\d+)")


def run_ids_from_opencode_comments(comments_raw: List[Dict[str, Any]]) -> List[str]:
    """Run ids linked from the OpenCode CI review comments, in first-seen order.

    The checker credits such a comment as the head's non-Claude read only
    when its "View run" link resolves to an opencode workflow (gha#2294). A
    dispatched review's check run sits on the default branch, not the PR
    head, so `run_ids_from_check_runs` never sees that run id.
    """
    seen: List[str] = []
    for c in comments_raw:
        login = str((c.get("user") or {}).get("login") or "")
        if login not in ("github-actions", "github-actions[bot]"):
            continue
        body = str(c.get("body") or "")
        lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
        if not lines or not lines[0].lower().startswith("## opencode review ("):
            continue
        for m in _COMMENT_RUN_ID_RE.finditer(body):
            if m.group(1) not in seen:
                seen.append(m.group(1))
    return seen


def fetch_actions_runs(owner_repo: str, run_ids: List[str], token: str) -> Dict[str, Dict[str, Any]]:
    """GET each Actions run once; map run id -> {"path": workflow file path,
    "event": trigger, "head_sha": commit it ran on}.

    A 404 (a run past its retention window) is reported on stderr and skipped:
    the checker treats a missing entry as "path unknown", which can only
    withhold a supersession, never grant one. Any other HTTP failure still
    raises, per fail-fast.
    """
    out: Dict[str, Dict[str, Any]] = {}
    for run_id in run_ids:
        try:
            raw = rest_get(f"/repos/{owner_repo}/actions/runs/{run_id}", token)
        except PayloadBuildError as exc:
            if " failed: 404 " in str(exc):
                print(f"warning: actions run {run_id} not found (404); "
                      "its check runs will not be attributed to a workflow", file=sys.stderr)
                continue
            raise
        out[run_id] = {"path": raw.get("path") or "", "event": raw.get("event") or "",
                       "head_sha": raw.get("head_sha") or ""}
    return out


_JOB_ID_RE = re.compile(r"/actions/runs/\d+/job/(\d+)")


def fetch_failed_jobs(
    owner_repo: str, check_runs_raw: List[Dict[str, Any]], token: str
) -> Dict[str, Dict[str, Any]]:
    """GET the job of each failed check run; map job id -> {"steps": [...]}.

    The checker reads a failed Copilot reviewer run's steps to tell its agent
    step failing from a real failure (ai-config#6414). Only each step's name
    and conclusion are kept. A job that cannot be read is reported on stderr
    and skipped, which leaves the checker blocking on that run.
    """
    out: Dict[str, Dict[str, Any]] = {}
    for c in check_runs_raw:
        m = _JOB_ID_RE.search(str(c.get("html_url") or ""))
        if c.get("conclusion") != "failure" or not m or m.group(1) in out:
            continue
        try:
            raw = rest_get(f"/repos/{owner_repo}/actions/jobs/{m.group(1)}", token)
        except PayloadBuildError as exc:
            print(f"warning: could not read job {m.group(1)} ({exc})", file=sys.stderr)
            continue
        out[m.group(1)] = {
            "steps": [
                {"name": s.get("name") or "", "conclusion": s.get("conclusion")}
                for s in raw.get("steps") or []
            ]
        }
    return out


def fetch_gate_run_jobs(
    owner_repo: str, check_runs_raw: List[Dict[str, Any]], token: str
) -> Dict[str, List[Dict[str, Any]]]:
    """List the jobs of each run whose `require-review` gate failed; map run id -> jobs.

    The checker reads this list to tell an OpenCode review that was never
    produced from a real failure (ai-config#6976). Without it a cloud session,
    whose checker reads a payload, always blocked on the gate job. Only each
    job's id, name and conclusion are kept. A run that cannot be listed is
    reported on stderr and skipped, which leaves the checker blocking on it.
    """
    out: Dict[str, List[Dict[str, Any]]] = {}
    for c in check_runs_raw:
        m = _RUN_ID_RE.search(str(c.get("html_url") or ""))
        gate = str(c.get("name") or "").split(" / ")[-1] == "require-review"
        if c.get("conclusion") != "failure" or not gate or not m or m.group(1) in out:
            continue
        try:
            jobs = rest_get(
                f"/repos/{owner_repo}/actions/runs/{m.group(1)}/jobs?filter=latest", token, "jobs")
        except PayloadBuildError as exc:
            print(f"warning: could not list the jobs of run {m.group(1)} ({exc})", file=sys.stderr)
            continue
        out[m.group(1)] = [
            {"id": j.get("id"), "name": j.get("name") or "", "conclusion": j.get("conclusion")}
            for j in jobs
        ]
    return out


def build_payload(
    owner_repo: str,
    pr_raw: Dict[str, Any],
    reviews_raw: List[Dict[str, Any]],
    comments_raw: List[Dict[str, Any]],
    commits_raw: List[Dict[str, Any]],
    check_runs_raw: List[Dict[str, Any]],
    actions_runs: Optional[Dict[str, Dict[str, Any]]] = None,
    review_threads_raw: Optional[List[Dict[str, Any]]] = None,
    review_comments_raw: Optional[List[Dict[str, Any]]] = None,
    check_run_jobs: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Map REST JSON to the shape scripts/lib/payload_fetcher.py expects.

    Pure and network-free, so it is unit-testable on canned REST fixtures
    without a live token or an HTTP call -- see test_build_pr_payload.py.
    """
    reviews = [
        {
            "state": r.get("state") or "",
            "body": r.get("body") or "",
            "submittedAt": r.get("submitted_at") or "",
            "authorAssociation": r.get("author_association") or "",
            "author": {"login": (r.get("user") or {}).get("login", "")},
            "commit": {"oid": r.get("commit_id") or ""},
        }
        for r in reviews_raw
    ]
    comments = [
        {
            "body": c.get("body") or "",
            "createdAt": c.get("created_at") or "",
            "updatedAt": c.get("updated_at") or "",
            "authorAssociation": c.get("author_association") or "",
            "author": {"login": (c.get("user") or {}).get("login", "")},
        }
        for c in comments_raw
    ]
    commits = [
        {
            "oid": c.get("sha") or "",
            "committedDate": (c.get("commit") or {}).get("committer", {}).get("date", ""),
            "authors": [
                {
                    "login": (c.get("author") or {}).get("login", ""),
                    "name": (c.get("commit") or {}).get("author", {}).get("name", ""),
                }
            ],
        }
        for c in commits_raw
    ]

    pr = {
        "number": pr_raw["number"],
        "headRefOid": pr_raw["head"]["sha"],
        "headRefName": pr_raw["head"]["ref"],
        "baseRefName": pr_raw["base"]["ref"],
        "state": "MERGED" if pr_raw.get("merged") else str(pr_raw["state"]).upper(),
        "isDraft": pr_raw.get("draft", False),
        "body": pr_raw.get("body") or "",
        "mergeable": pr_raw.get("mergeable"),
        "mergeStateStatus": str(pr_raw.get("mergeable_state") or "").upper(),
        "reviewDecision": derive_review_decision(reviews),
        "labels": [{"name": lbl["name"]} for lbl in pr_raw.get("labels") or []],
        "commits": commits,
        "reviews": reviews,
        "comments": comments,
        "reviewRequests": [
            {"login": r.get("login") or ""}
            for r in (pr_raw.get("requested_reviewers") or [])
            if (r.get("login") or "")
        ] + [
            {"slug": t.get("slug") or t.get("name") or ""}
            for t in (pr_raw.get("requested_teams") or [])
            if (t.get("slug") or t.get("name") or "")
        ],
    }
    check_runs = [
        {
            "name": c.get("name") or "",
            "status": c.get("status") or "",
            "conclusion": c.get("conclusion"),
            "started_at": c.get("started_at") or "",
            "completed_at": c.get("completed_at") or "",
            "html_url": c.get("html_url") or "",
            "id": c.get("id"),
            "output": {"annotations_count": (c.get("output") or {}).get("annotations_count") or 0},
        }
        for c in check_runs_raw
    ]
    # gha's annotation-gate lists every annotation on the head in its
    # output.text; keep that one text so the checker can point at it in a
    # cloud session too (ai-config#7693).
    for kept, c in zip(check_runs, check_runs_raw):
        if kept["name"] == "annotation-gate" and (c.get("output") or {}).get("text"):
            kept["output"]["text"] = c["output"]["text"]
    payload = {
        "repo": owner_repo,
        "pr": pr,
        "check_runs": check_runs,
    }
    if actions_runs is not None:
        payload["actions_runs"] = actions_runs
    if check_run_jobs:
        payload["check_run_jobs"] = check_run_jobs
    if review_threads_raw is not None:
        payload["review_threads"] = review_threads_raw
    if review_comments_raw is not None:
        pr["reviewComments"] = [
            {
                "author": {"login": (c.get("user") or {}).get("login", "")},
                "commit_id": c.get("commit_id") or "",
                "original_commit_id": c.get("original_commit_id") or "",
                "createdAt": c.get("created_at") or "",
                "body": c.get("body") or "",
            }
            for c in review_comments_raw
        ]
        payload["review_comments"] = pr["reviewComments"]
    return payload


def _fetch_review_threads_graphql(owner_repo: str, pr_number: int, token: str) -> Optional[List[Dict[str, Any]]]:
    """Fetch review threads via GraphQL if reachable.

    Returns None if GraphQL is unreachable (e.g. pinned-proxy environment
    or token without GraphQL scope), warning on stderr so the fallback is
    visible. fetch_review_threads then tries the CCR route; only when both
    fail does the payload omit 'review_threads', causing
    check-pr-fully-clean.py --from-json to fail fast (exit 2) rather than
    silently assuming zero unresolved threads.
    """
    owner, name = owner_repo.split("/", 1)
    query = (
        "query($owner:String!,$name:String!,$n:Int!,$cursor:String){"
        "repository(owner:$owner,name:$name){"
        "pullRequest(number:$n){"
        "reviewThreads(first:100,after:$cursor){"
        "pageInfo{hasNextPage endCursor}"
        "nodes{id isResolved isOutdated path line}"
        "}}}}"
    )
    nodes: List[Dict[str, Any]] = []
    cursor: Optional[str] = None
    url = "https://api.github.com/graphql"
    while True:
        body = json.dumps({
            "query": query,
            "variables": {"owner": owner, "name": name, "n": pr_number, "cursor": cursor},
        }).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "User-Agent": USER_AGENT,
                "Content-Type": "application/json",
            },
        )
        try:
            with _open(req, "graphql") as resp:
                data = json.load(resp)
        except Exception as exc:  # noqa: BLE001
            print(
                f"warning: GraphQL reviewThreads query failed ({exc}); "
                "trying the CCR review_threads route",
                file=sys.stderr,
            )
            return None

        if "errors" in data:
            print(
                f"warning: GraphQL reviewThreads returned errors ({data['errors']}); "
                "trying the CCR review_threads route",
                file=sys.stderr,
            )
            return None

        threads_data = (
            data.get("data", {})
            .get("repository", {})
            .get("pullRequest", {})
            .get("reviewThreads", {})
        )
        nodes.extend(threads_data.get("nodes") or [])
        page_info = threads_data.get("pageInfo") or {}
        if not page_info.get("hasNextPage"):
            break
        cursor = page_info.get("endCursor")
        if not cursor:
            break
    return nodes


def _fetch_review_threads_ccr(owner_repo: str, pr_number: int, token: str) -> Optional[List[Dict[str, Any]]]:
    """Fetch review threads through the cloud-session proxy's CCR route.

    claude.ai cloud and project sessions refuse GraphQL with a 403 that names
    ``GET /repos/{o}/{r}/pulls/{n}/ccr/review_threads`` as the replacement
    (ai-config#4220). Measured 2026-10-07, it answers a bare list of
    ``{"resolved", "outdated", "path", "line", "comment_ids"}`` objects, so
    each is mapped onto the fields of the GraphQL node shape the payload
    carries. ``id`` is a surrogate (the comma-joined comment ids), not a
    GraphQL thread node id; the fully-clean check only prints it.
    (Measured on Morrison-Lab/rpt#192, one unresolved outdated thread, and
    Morrison-Lab/rme#1221, ``[]`` for a PR with no inline comments.)

    One GET asking for 100 threads: the route is not known to honour
    ``page``, and rest_get's short-page stop would loop forever on a route
    that ignores it. Because a cap could truncate silently, an answer of
    100 or more threads, or one carrying a ``rel="next"`` Link header, is
    refused rather than trusted. Returns None, with a warning, when the
    route is unavailable (a session outside that proxy), answers something
    other than a list of objects, or may be truncated, so the payload omits
    'review_threads' rather than reporting threads it never saw as clean.
    """
    url = (
        f"https://api.github.com/repos/{owner_repo}/pulls/{pr_number}"
        "/ccr/review_threads?per_page=100"
    )
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": USER_AGENT,
        },
    )
    try:
        with _open(req, "ccr/review_threads") as resp:
            data = json.load(resp)
            link = (getattr(resp, "headers", None) or {}).get("Link") or ""
    except Exception as exc:  # noqa: BLE001
        print(
            f"warning: CCR review_threads route failed ({exc}); "
            "review_threads will be omitted from payload",
            file=sys.stderr,
        )
        return None
    if not isinstance(data, list) or not all(isinstance(t, dict) for t in data):
        print(
            f"warning: CCR review_threads route answered {type(data).__name__}, "
            "not a list of threads; review_threads will be omitted from payload",
            file=sys.stderr,
        )
        return None
    if len(data) >= 100 or 'rel="next"' in link:
        print(
            f"warning: CCR review_threads route returned {len(data)} threads and may be "
            "truncated; review_threads will be omitted from payload",
            file=sys.stderr,
        )
        return None
    return [
        {
            "id": ",".join(str(c) for c in t.get("comment_ids") or []),
            "isResolved": bool(t.get("resolved")),
            "isOutdated": bool(t.get("outdated")),
            "path": t.get("path") or "",
            "line": t.get("line"),
        }
        for t in data
    ]


def fetch_review_threads(owner_repo: str, pr_number: int, token: str) -> Optional[List[Dict[str, Any]]]:
    """Review threads from GraphQL, else from the CCR route, else None."""
    threads = _fetch_review_threads_graphql(owner_repo, pr_number, token)
    if threads is not None:
        return threads
    return _fetch_review_threads_ccr(owner_repo, pr_number, token)


def fetch_ci_workflows(owner_repo: str, base_sha: str, token: str) -> Dict[str, str]:
    """The base commit's workflow files as path to text, or {"error": ...}."""
    base = f"/repos/{owner_repo}"
    try:
        entries = workflow_entries(rest_get(f"{base}/git/trees/{base_sha}?recursive=1", token))
        with ThreadPoolExecutor(max_workers=8) as pool:
            blobs = list(pool.map(lambda e: rest_get(f"{base}/git/blobs/{e['sha']}", token), entries))
        return {e["path"]: base64.b64decode(b["content"]).decode("utf-8", "replace")
                for e, b in zip(entries, blobs)}
    except Exception as exc:  # noqa: BLE001
        # Recorded, so `--mwr` refuses the merge (ai-config#5981).
        return {"error": f"fetch failed: {exc}"}


def fetch_payload(owner_repo: str, pr_number: int, token: str, mwr: bool = False) -> Dict[str, Any]:
    base = f"/repos/{owner_repo}"
    pr_raw = rest_get(f"{base}/pulls/{pr_number}", token)
    reviews_raw = rest_get(f"{base}/pulls/{pr_number}/reviews", token)
    comments_raw = rest_get(f"{base}/issues/{pr_number}/comments", token)
    commits_raw = rest_get(f"{base}/pulls/{pr_number}/commits", token)
    check_runs_raw = rest_get(
        f"{base}/commits/{pr_raw['head']['sha']}/check-runs", token, envelope="check_runs"
    )
    check_runs_raw = copied_check_runs.restore(check_runs_raw, rest_get(
        f"{base}/commits/{pr_raw['head']['sha']}/check-runs?filter=all",
        token, envelope="check_runs"))
    try:
        statuses = [
            {"context": s.get("context"), "state": s.get("state"),
             "target_url": s.get("target_url")}
            for s in rest_get(f"{base}/commits/{pr_raw['head']['sha']}/status",
                              token, envelope="statuses")
        ]
    except Exception as exc:  # noqa: BLE001
        # Recorded, so the checker refuses the payload (ai-config#3106).
        statuses = {"error": f"fetch failed: {exc}"}
    run_ids = run_ids_from_check_runs(check_runs_raw)
    run_ids += [r for r in run_ids_from_opencode_comments(comments_raw) if r not in run_ids]
    actions_runs = fetch_actions_runs(owner_repo, run_ids, token)
    review_threads = fetch_review_threads(owner_repo, pr_number, token)
    try:
        review_comments_raw = rest_get(f"{base}/pulls/{pr_number}/comments", token)
    except Exception as exc:  # noqa: BLE001
        print(
            f"warning: failed to fetch pulls comments ({exc}); "
            "review_comments will be omitted from payload",
            file=sys.stderr,
        )
        review_comments_raw = None
    payload = build_payload(
        owner_repo,
        pr_raw,
        reviews_raw,
        comments_raw,
        commits_raw,
        check_runs_raw,
        actions_runs,
        review_threads,
        review_comments_raw,
        fetch_failed_jobs(owner_repo, check_runs_raw, token),
    )
    payload["commit_statuses"] = statuses
    run_jobs = fetch_gate_run_jobs(owner_repo, check_runs_raw, token)
    if run_jobs:
        payload["run_jobs"] = run_jobs
    # Only needed when the head has no check runs (ai-config#5065); a failed
    # read leaves the key out, and the checker then keeps failing on no runs.
    if not check_runs_raw:
        try:
            workflows = rest_get(f"{base}/actions/workflows", token)
            suites = rest_get(
                f"{base}/commits/{pr_raw['head']['sha']}/check-suites", token)
            payload["ci_surface"] = {
                "workflows": workflows.get("total_count"),
                "check_suites": suites.get("total_count"),
            }
        except Exception as exc:  # noqa: BLE001
            print(f"warning: could not read the CI surface ({exc})", file=sys.stderr)
    # A failed fetch is recorded rather than omitted, so the checker refuses
    # the payload (exit 2) instead of scoring around the missing gate.
    base_ref = urllib.parse.quote(pr_raw["base"]["ref"], safe="/")
    try:
        compare = rest_get(f"{base}/compare/{pr_raw['head']['sha']}...{base_ref}", token)
    except Exception as exc:  # noqa: BLE001
        payload["base_compare"] = {"error": f"fetch failed: {exc}"}
    else:
        payload["base_compare"] = compact_compare(compare)
        # A comparison of 300 files is cut off, so say whether it can hide a
        # workflow change (ai-config#7910). A failed read says that it can.
        if len(payload["base_compare"].get("files") or []) >= COMPARE_FILE_CAP:
            try:
                same = workflows_unchanged(compare, owner_repo, base_ref,
                                           lambda path: rest_get(f"/{path}", token))
            except Exception:  # noqa: BLE001
                same = False
            payload["base_compare"]["workflows_unchanged"] = same
    # Read by check-pr-fully-clean.py --mwr, which refuses to merge a PR that
    # edits `.github/` (ai-config#3946). A failed read is recorded, and the
    # checker then blocks the merge. rest_get paginates this list to
    # completion (pages of 100 until a short page), so a `.github/` path past
    # page 1 is not missed; GitHub stops this route at 3000 files, and the
    # checker's PR_FILES_CAP check refuses a list that reaches its cap.
    try:
        files_raw = rest_get(f"{base}/pulls/{pr_number}/files", token)
    except Exception as exc:  # noqa: BLE001
        payload["pr_files"] = {"error": f"fetch failed: {exc}"}
    else:
        payload["pr_files"] = [
            {"filename": f.get("filename") or "",
             "changes": f.get("changes"),
             **({"previous_filename": f["previous_filename"]}
                if f.get("previous_filename") else {}),
             **({"patch": f.get("patch")} if crossref_drift.is_source(f.get("filename")) else {})}
            for f in (files_raw if isinstance(files_raw, list) else [])
            if isinstance(f, dict)]
        # Past the cap, a page whose id the base renamed may be missing from the
        # comparison (ai-config#7917). Without this key the checker blocks.
        mine = crossref_drift.id_changes(payload["pr_files"])
        if payload["base_compare"].get("workflows_unchanged") and crossref_drift.may_clash(mine):
            try:
                payload["base_compare"]["unlisted_sources"] = unlisted_sources(
                    compare, owner_repo, base_ref, crossref_drift.touched_ids(mine),
                    lambda path: rest_get(f"/{path}", token))
            except Exception as exc:  # noqa: BLE001
                print(f"warning: could not read the pages past the comparison's cap ({exc})",
                      file=sys.stderr)
    if mwr:  # one read per workflow file, which only `--mwr` needs
        payload["ci_workflows"] = fetch_ci_workflows(owner_repo, pr_raw["base"]["sha"], token)
    payload["merge_blockers"] = fetch_merge_blockers(owner_repo, pr_number, token)
    payload["same_issue_prs"] = same_issue_notes(
        owner_repo, pr_number, lambda path: rest_get_unpaged(path, token))
    payload["preview_deploy"] = fetch_preview_deploy(owner_repo, pr_number, token, pr_raw["head"]["sha"])
    return payload


def fetch_preview_deploy(owner_repo: str, pr_number: int, token: str, head: Optional[str]) -> Any:
    """Preview state for check_preview_deployed (ai-config#6603).

    Recorded as {"status", "stamp"}, or {"error": ...} when a read failed,
    so the checker refuses the payload rather than guessing.
    """
    envelopes = {"/runs": "workflow_runs", "/actions/workflows": "workflows", "/jobs": "jobs"}

    def why(bare: str, exc: PayloadBuildError) -> str:
        """The failure's reason: its HTTP status, or its own words when it has none."""
        return f"GET {bare} failed: " + (str(exc) if exc.status is None else f"HTTP {exc.status}")

    def get_json(path: str) -> Any:
        query = dict(p.split("=", 1) for p in path.partition("?")[2].split("&") if "=" in p)
        if int(query.pop("page", "1")) > 1:
            return []  # rest_get already read every page on page 1
        query.pop("per_page", None)
        bare = path.partition("?")[0]
        rest = "&".join(f"{k}={v}" for k, v in query.items())
        envelope = next((e for k, e in envelopes.items() if bare.endswith(k)), None)
        try:
            data = rest_get("/" + bare + (f"?{rest}" if rest else ""), token, envelope=envelope)
        except PayloadBuildError as exc:
            # preview_deploy reads "HTTP 404" as a missing file or branch, as from gh.
            raise preview_deploy.PreviewError(why(bare, exc)) from exc
        return {envelope: data} if envelope and isinstance(data, list) else data

    def get_text(path: str) -> str:
        bare = path.partition("?")[0]
        try:
            return rest_get_text("/" + bare, token)
        except PayloadBuildError as exc:
            raise preview_deploy.PreviewError(why(bare, exc)) from exc

    try:
        result = preview_deploy.check(owner_repo, str(pr_number), fetch=get_json, head=head or None,
                                      fetch_text=get_text)
    except (preview_deploy.PreviewError, AttributeError, KeyError, TypeError, ValueError,
            urllib.error.URLError) as exc:
        return {"error": str(exc)}
    return {"status": result.status, "stamp": result.stamp()}


def rest_get_unpaged(path: str, token: str) -> Any:
    """Read *path* without its query string, as rest_get adds its own paging.

    The one query dropped that is not paging is `state=open`, GitHub's default
    for a list of pull requests.
    """
    return rest_get("/" + path.split("?", 1)[0], token)


def fetch_merge_blockers(owner_repo: str, pr_number: int, token: str) -> Any:
    """Open prerequisites for check_merge_blockers (ai-config#6398).

    A failed read is recorded as {"error": ...}, so the checker refuses the
    payload rather than reading an empty list as "no prerequisites".
    """
    try:
        return find_open_blockers(owner_repo, pr_number, lambda path: rest_get_unpaged(path, token))
    except MergeBlockersError as exc:
        return {"error": str(exc)}


def compact_compare(compare: Any) -> Dict[str, Any]:
    """Keep only what check_base_drift reads (ai-config#2982): the full
    comparison carries every commit object and patch. It reads the patches of
    workflows, and of sources with cross-references (gha#3230)."""
    if not isinstance(compare, dict):
        return {"error": f"the comparison was a {type(compare).__name__}, not an object"}
    files = compare.get("files")
    if files is not None and not isinstance(files, list):
        return {"error": f"the comparison's 'files' was a {type(files).__name__}"}
    return {
        "ahead_by": compare.get("ahead_by"),
        "files": [{"filename": f.get("filename") or "",
                   **({"status": f.get("status"), "changes": f.get("changes"),
                       "patch": f.get("patch")}
                      if (f.get("filename") or "").startswith(".github/workflows/")
                      or crossref_drift.is_source(f.get("filename"))
                      else {})}
                  for f in (files or []) if isinstance(f, dict)],
    }


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="build-pr-payload.py",
        description=(
            "Build a check-pr-fully-clean.py --from-json payload straight from "
            "the GitHub REST API, for a remote/web session where the "
            "GraphQL surface `gh pr view --json` depends on is pinned to a "
            "fixed operation set but plain REST is reachable."
        ),
        epilog=(
            "Pairs with check-pr-fully-clean.py like this:\n"
            "  python3 scripts/build-pr-payload.py OWNER/REPO N out.json\n"
            "  python3 scripts/check-pr-fully-clean.py N -R OWNER/REPO --from-json out.json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("owner_repo", metavar="OWNER/REPO", help="Repository to query")
    parser.add_argument("pr_number", type=int, metavar="PR_NUMBER", help="Pull request number")
    parser.add_argument("out_file", metavar="OUT_FILE", help="Path to write the JSON payload to")
    return parser.parse_args(argv)


def main() -> int:
    args = parse_args()
    try:
        token = _token()
        payload = fetch_payload(args.owner_repo, args.pr_number, token)
    except PayloadBuildError as exc:
        print(f"build-pr-payload.py: {exc}", file=sys.stderr)
        return 2

    with open(args.out_file, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=1)

    pr = payload["pr"]
    print(
        f"{args.out_file}: head {pr['headRefOid'][:7]} {pr['state']} "
        f"{pr['mergeStateStatus']} decision={pr['reviewDecision'] or '-'} "
        f"reviews={len(pr['reviews'])} comments={len(pr['comments'])} "
        f"commits={len(pr['commits'])} checks={len(payload['check_runs'])} "
        f"actions_runs={len(payload.get('actions_runs') or {})} "
        f"threads={len(payload['review_threads']) if 'review_threads' in payload else '-'}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
