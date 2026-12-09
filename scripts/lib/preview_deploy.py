"""Is a PR's preview deployed for its current head? (ai-config#6603)

Ezra, 2026-12-09: "don't give me merge lines when the up-to-date preview
build isn't deployed". A preview URL alone is not evidence of that: the
rossjrw/pr-preview-action sticky comment keeps the same URL across pushes and
does not say which commit it was built from, and the URL answers 200 while it
still serves an older render (mcs#275, 2026-12-09: comment built 22:19 UTC,
head pushed 22:59 UTC, head build still running).

The deploy run cannot say either. A `workflow_run` run reports the default
branch's head as its `head_sha`, not the PR's, so the head is tied to the
preview through the BUILD run, whose `pull_request` event carries the PR head:

  1. the repo's preview build workflow has a run on the PR's head SHA, and it
     succeeded;
  2. the preview comment for this PR was updated after that run finished (for
     a split build/deploy pair) or after it started (one workflow doing both),
     so the deploy that wrote it came from this head's build or a later one;
  3. the preview URL answers 200.

A repo with no preview workflow, or whose build for this head was skipped,
is exempt: there is no preview to wait for.

Only the preview action's own comment counts, and a run the build skipped
(a label event starts one on the same head) is ignored while a real one
exists.

Residual gap, stated rather than hidden: an older head's deploy that was
queued behind the gh-pages lock could finish after the head build and still
update the comment. The window is one deploy's length; nothing in the REST
data closes it.
"""
from __future__ import annotations

import base64
import json
import re
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, List, Optional

Fetch = Callable[[str], object]
Probe = Callable[[str], int]

PREVIEW_RX = re.compile(r"preview", re.I)
DEPLOY_RX = re.compile(r"deploy", re.I)
NOT_PREVIEW_RX = re.compile(r"clean|remove|delete|prune", re.I)
COMMENT_RX = r"pr-?previews?/pr-?{n}/"
# The rossjrw/pr-preview-action sticky comment, as on mcs#275 (2026-12-09).
BOT_LOGIN = "github-actions[bot]"
DEPLOYED_RX = re.compile(r"preview available at|pr preview action", re.I)
REMOVED_RX = re.compile(r"preview (was )?removed", re.I)


@dataclass
class Result:
    status: str  # "deployed", "exempt" or "missing"
    repo: str
    number: str
    head: str
    detail: str
    url: str = ""

    def stamp(self) -> str:
        """The line hooks look for in a tool result (no-ready-before-preview.py)."""
        sha = self.head[:7]
        if self.status == "deployed":
            return f"PREVIEW DEPLOYED: {self.repo}#{self.number} head {sha} {self.url}"
        if self.status == "exempt":
            return f"PREVIEW EXEMPT: {self.repo}#{self.number} head {sha} ({self.detail})"
        return f"PREVIEW NOT DEPLOYED: {self.repo}#{self.number} head {sha} ({self.detail})"


class PreviewError(RuntimeError):
    """A read failed, so the preview state is unknown (which blocks)."""


def gh_api(path: str):
    try:
        proc = subprocess.run(["gh", "api", path], capture_output=True)
    except OSError as exc:
        raise PreviewError(f"could not run gh: {exc}") from exc
    if proc.returncode != 0:
        raise PreviewError(f"gh api {path} failed: {proc.stderr.decode(errors='replace').strip()}")
    return json.loads(proc.stdout or b"null")


def http_status(url: str) -> int:
    req = urllib.request.Request(url, method="GET", headers={"User-Agent": "curl/8"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except Exception as exc:  # noqa: BLE001 - reported, not swallowed
        raise PreviewError(f"could not fetch {url}: {exc}") from exc


def _time(value: str) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def preview_workflows(workflows: List[dict]) -> List[dict]:
    return [w for w in workflows
            if PREVIEW_RX.search(f"{w.get('name', '')} {w.get('path', '')}")
            and not NOT_PREVIEW_RX.search(f"{w.get('name', '')} {w.get('path', '')}")
            and w.get("state", "active") == "active"]


def site_url(repo: str) -> str:
    owner, _, name = repo.rpartition("/")
    return f"https://{(owner or 'Morrison-Lab').lower()}.github.io/{name}/"


def _glob_rx(pattern: str) -> "re.Pattern[str]":
    """GitHub's filter glob: `**` crosses `/`, `*` and `?` do not."""
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif pattern[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile(out + r"\Z")


def path_selected(path: str, paths: Optional[List[str]], ignore: Optional[List[str]]) -> bool:
    """Would a `paths` / `paths-ignore` filter let this file trigger the workflow?

    For `paths`, the last pattern that matches decides, and a `!` pattern
    excludes; a file matched by none is excluded.
    """
    if ignore is not None:
        return not any(_glob_rx(p).match(path) for p in ignore)
    if paths is None:
        return True
    selected = False
    for pat in paths:
        neg = pat.startswith("!")
        if _glob_rx(pat[1:] if neg else pat).match(path):
            selected = not neg
    return selected


def _paged(fetch: Fetch, path: str) -> List[dict]:
    out: List[dict] = []
    page = 1
    while True:
        batch = fetch(f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}")
        if not isinstance(batch, list):
            raise PreviewError(f"{path} returned {type(batch).__name__}, not a list")
        out += batch
        if len(batch) < 100:
            return out
        page += 1


def filtered_out(repo: str, wf_path: str, head: str, number: str, fetch: Fetch) -> bool:
    """True when the workflow's pull_request paths filter skips every changed file.

    A workflow with no paths filter, or none under `pull_request`, answers
    False. A failed read or a missing YAML parser raises PreviewError, so the
    caller reports the cause rather than a false "no run yet" (fail-fast.md).
    """
    try:
        import yaml  # type: ignore
    except ImportError as exc:
        raise PreviewError("PyYAML is needed to read the preview workflow's paths filter") from exc
    blob = fetch(f"repos/{repo}/contents/{wf_path}?ref={head}")
    try:
        doc = yaml.safe_load(base64.b64decode(blob["content"]).decode())
    except (KeyError, TypeError, ValueError, yaml.YAMLError) as exc:
        raise PreviewError(f"could not parse {wf_path} at {head[:7]}: {exc}") from exc
    on = doc.get("on", doc.get(True)) if isinstance(doc, dict) else None
    trig = on.get("pull_request") if isinstance(on, dict) else None
    if not isinstance(trig, dict):
        return False
    paths, ignore = trig.get("paths"), trig.get("paths-ignore")
    if paths is None and ignore is None:
        return False
    files = [f["filename"] for f in _paged(fetch, f"repos/{repo}/pulls/{number}/files")]
    return bool(files) and not any(path_selected(f, paths, ignore) for f in files)


def _is_preview_comment(c: dict, rx: "re.Pattern[str]") -> bool:
    """The pr-preview-action sticky comment that announces a finished deploy.

    Only the bot's own comment counts: an agent's or a reviewer's comment that
    quotes the preview URL says nothing about when the deploy finished.
    """
    body = c.get("body") or ""
    return ((c.get("user") or {}).get("login") == BOT_LOGIN
            and bool(rx.search(body))
            and bool(DEPLOYED_RX.search(body))
            and not REMOVED_RX.search(body))


def check(repo: str, number: str, fetch: Fetch = gh_api, probe: Probe = http_status,
          head: Optional[str] = None) -> Result:
    """Preview state of `repo#number` at `head` (the PR's current head if None)."""
    number = str(number).lstrip("#")
    if head is None:
        head = fetch(f"repos/{repo}/pulls/{number}")["head"]["sha"]
    flows = preview_workflows(fetch(f"repos/{repo}/actions/workflows?per_page=100").get("workflows", []))
    if not flows:
        return Result("exempt", repo, number, head, "the repo has no preview workflow")
    builds = [w for w in flows if not DEPLOY_RX.search(f"{w.get('name', '')} {w.get('path', '')}")]
    split = bool(builds) and len(builds) < len(flows)
    runs: List[dict] = []
    for w in builds or flows:
        # One page of one workflow's runs on one head: a page holds 100,
        # and a head gets one run per push or label event.
        listing = fetch(f"repos/{repo}/actions/workflows/{w['id']}/runs?head_sha={head}&per_page=100")
        runs += [r for r in listing.get("workflow_runs", []) if r.get("event") == "pull_request"]
    if not runs:
        if all(filtered_out(repo, w.get("path", ""), head, number, fetch) for w in (builds or flows)):
            return Result("exempt", repo, number, head,
                          "the preview build's paths filter skips every changed file")
        return Result("missing", repo, number, head, "no preview build run on this head yet")
    # A label event starts a new run on the same head that the build skips,
    # so a skipped run says nothing while a real one exists (mcs 4e34eef).
    real = [r for r in runs if r.get("conclusion") != "skipped"]
    if not real:
        return Result("exempt", repo, number, head, "every preview build on this head was skipped")
    run = max(real, key=lambda r: r.get("created_at") or "")
    if run.get("status") != "completed":
        return Result("missing", repo, number, head,
                      f"preview build run {run.get('id')} is {run.get('status')}")
    if run.get("conclusion") != "success":
        return Result("missing", repo, number, head,
                      f"preview build run {run.get('id')} ended {run.get('conclusion')}")
    since = _time(run.get("updated_at") if split else run.get("run_started_at") or run.get("created_at"))
    if since is None:
        raise PreviewError(f"preview build run {run.get('id')} has no readable time")
    rx = re.compile(COMMENT_RX.format(n=re.escape(number)), re.I)
    marks = [c for c in _paged(fetch, f"repos/{repo}/issues/{number}/comments") if _is_preview_comment(c, rx)]
    # An unreadable comment time counts as stale, so it cannot pass the gate.
    fresh = [c for c in marks if (_time(c.get("updated_at")) or datetime.min.replace(tzinfo=since.tzinfo)) >= since]
    if not fresh:
        return Result("missing", repo, number, head,
                      f"no preview comment updated since {since.strftime('%Y-%m-%d %H:%M UTC')}; "
                      "the deploy for this head has not finished")
    latest = max(fresh, key=lambda c: c.get("updated_at") or "")
    found = re.search(r"https?://[^\s)\]>\"']*" + COMMENT_RX.format(n=re.escape(number)),
                      latest.get("body") or "", re.I)
    url = found.group(0) if found else site_url(repo) + f"pr-preview/pr-{number}/"
    code = probe(url)
    if code != 200:
        return Result("missing", repo, number, head, f"{url} answered {code}", url)
    return Result("deployed", repo, number, head, "build, deploy and URL checked", url)
