#!/usr/bin/env python3
"""Cancel CI runs that a newer push to the same branch superseded.

Morrison-Lab/ai-config#6693 (shortlist item 2); advances #4889.

The `cancel-superseded` skill carried the same inline Python three times, for
GitLab only, and told GitHub users to cancel by hand. This script does both
forges with one rule each, previews by default, and cancels only with
`--execute`.

GitHub Actions: runs are grouped by workflow. Within a workflow, the newest
run's head SHA is the branch's current work; an older run that is still
active (queued, in progress, waiting, requested, pending) on a DIFFERENT SHA
is superseded. A run on the same SHA is a re-run or a second event for the
same commit and is left alone. The listing is read newest first and stops at
the first page holding no active run, so an old run still queued behind a
full page of finished runs is missed; that errs toward cancelling less.

GitLab CI: pipelines on the ref, newest first. The newest active pipeline is
kept; every older active one is superseded (the skill's existing rule).

Usage:
    python3 scripts/cancel-superseded.py [--branch B ...] [-R OWNER/REPO]
        [--forge github|gitlab] [--execute]

Exit codes:
    0  preview printed, or every cancel succeeded
    1  at least one cancel failed
    2  called wrong, or a listing read failed (shared/principles/fail-fast.md)
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import quote

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from pr_view import repo_from_remote_url  # noqa: E402

GITHUB_ACTIVE = {"queued", "in_progress", "waiting", "requested", "pending"}
GITLAB_ACTIVE = {"created", "waiting_for_resource", "preparing", "pending", "running", "scheduled"}

Api = Callable[[List[str]], Any]


class CancelError(Exception):
    """A read failed; the message says which and why."""


def run_json(argv: List[str]) -> Any:
    """Parsed JSON stdout of one CLI call; raises CancelError on any failure."""
    try:
        result = subprocess.run(argv, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        raise CancelError(f"{' '.join(argv[:3])} failed to run: {exc}") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip() or f"exit {result.returncode}"
        raise CancelError(f"{' '.join(argv[:3])} failed: {detail}")
    text = (result.stdout or "").strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except ValueError as exc:
        raise CancelError(f"{' '.join(argv[:3])} answered unparseable JSON: {exc}") from exc


def github_superseded(runs: List[dict]) -> List[dict]:
    """Active runs whose workflow has a newer run on a different head SHA."""
    newest: Dict[Any, dict] = {}
    for r in runs:
        key = r.get("workflow_id")
        if key not in newest or (r.get("created_at") or "") > (newest[key].get("created_at") or ""):
            newest[key] = r
    return sorted(
        (r for r in runs
         if r.get("status") in GITHUB_ACTIVE
         and r.get("head_sha") != newest[r.get("workflow_id")].get("head_sha")),
        key=lambda r: r.get("created_at") or "",
    )


def gitlab_superseded(pipelines: List[dict]) -> List[dict]:
    """Every active pipeline but the newest active one."""
    active = [p for p in pipelines if p.get("status") in GITLAB_ACTIVE]
    active.sort(key=lambda p: p.get("created_at") or "", reverse=True)
    return active[1:]


def github_plan(api: Api, repo: str, branch: str) -> Tuple[List[dict], List[List[str]]]:
    """(superseded runs, cancel commands) for one branch on GitHub."""
    runs: List[dict] = []
    page = 1
    while True:
        answer = api(["gh", "api",
                      f"repos/{repo}/actions/runs?branch={quote(branch, safe='')}&per_page=100&page={page}"])
        batch = answer.get("workflow_runs") if isinstance(answer, dict) else None
        if not isinstance(batch, list):
            raise CancelError(f"the runs listing for {branch} answered no workflow_runs list")
        runs.extend(batch)
        # Active runs are the newest ones, so the first page that holds no
        # active run ends the scan without reading the branch's whole history.
        if len(batch) < 100 or not any(r.get("status") in GITHUB_ACTIVE for r in batch):
            break
        page += 1
    superseded = github_superseded(runs)
    commands = [["gh", "api", "-X", "POST", f"repos/{repo}/actions/runs/{r['id']}/cancel"]
                for r in superseded]
    return superseded, commands


def gitlab_plan(api: Api, project: str, branch: str) -> Tuple[List[dict], List[List[str]]]:
    """(superseded pipelines, cancel commands) for one ref on GitLab."""
    encoded = quote(project, safe="")
    pipelines = api(["glab", "api",
                     f"projects/{encoded}/pipelines?ref={quote(branch, safe='')}&sort=desc&per_page=50"])
    if not isinstance(pipelines, list):
        raise CancelError(f"the pipelines listing for {branch} answered something other than a list")
    superseded = gitlab_superseded(pipelines)
    commands = [["glab", "api", "-X", "POST", f"projects/{encoded}/pipelines/{p['id']}/cancel"]
                for p in superseded]
    return superseded, commands


def describe(item: dict) -> str:
    """One line naming a run or pipeline."""
    name = item.get("name") or item.get("source") or ""
    sha = (item.get("head_sha") or item.get("sha") or "")[:8]
    return f"#{item.get('id')} {item.get('status')} {sha} {name}".rstrip()


def origin_url() -> str:
    """The origin remote's URL."""
    try:
        return subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise CancelError(f"the origin remote is unreadable: {exc}") from exc


def gitlab_project_from_url(url: str) -> Optional[str]:
    """group/subgroup/project from a GitLab remote URL, or None."""
    for prefix in ("https://", "http://", "ssh://"):
        if url.startswith(prefix):
            path = url[len(prefix):].split("/", 1)[-1]
            break
    else:
        if "@" in url and ":" in url:
            path = url.split(":", 1)[1]
        else:
            return None
    path = path[:-4] if path.endswith(".git") else path
    return path.strip("/") or None


def current_branch() -> str:
    """The checked-out branch name."""
    try:
        name = subprocess.run(["git", "branch", "--show-current"], capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise CancelError(f"cannot read the current branch: {exc}") from exc
    if not name:
        raise CancelError("no branch is checked out; pass --branch")
    return name


def main(argv: Optional[List[str]] = None, api: Api = run_json) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--branch", action="append", help="branch or ref; repeatable (default: current)")
    parser.add_argument("-R", "--repo", help="OWNER/REPO on GitHub, or group/project path on GitLab "
                                             "(default: from the origin remote)")
    parser.add_argument("--forge", choices=["github", "gitlab"],
                        help="default: github when the origin is github.com, else gitlab")
    parser.add_argument("--execute", action="store_true", help="cancel; without it, only preview")
    args = parser.parse_args(argv)

    try:
        url = "" if (args.repo and args.forge) else origin_url()
        # pr_view's remote patterns are the one definition of a GitHub remote:
        # github.com over https or ssh, and the cloud git proxy's
        # `http://.../git/<owner>/<repo>` form. Anything else is GitLab.
        github_repo = repo_from_remote_url(url) if url else None
        forge = args.forge or ("github" if github_repo else "gitlab")
        repo = args.repo or (github_repo if forge == "github" else gitlab_project_from_url(url))
        if not repo:
            raise CancelError(f"cannot read the repository from {url!r}; pass -R")
        branches = args.branch or [current_branch()]
        plan = github_plan if forge == "github" else gitlab_plan
        plans = [(b,) + plan(api, repo, b) for b in branches]
    except CancelError as exc:
        print(f"cancel-superseded: {exc}", file=sys.stderr)
        return 2

    failed = 0
    for branch, superseded, commands in plans:
        print(f"=== {forge} {repo} {branch}")
        if not superseded:
            print("  nothing superseded")
            continue
        for item, command in zip(superseded, commands):
            if not args.execute:
                print(f"  would cancel {describe(item)}")
                continue
            try:
                api(command)
                print(f"  cancelled {describe(item)}")
            except CancelError as exc:
                failed += 1
                print(f"  FAILED to cancel {describe(item)}: {exc}")
    if not args.execute:
        print("(preview only; rerun with --execute to cancel)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
