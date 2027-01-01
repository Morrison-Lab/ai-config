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
  3. the preview branch (gh-pages) has a commit for pr-preview/pr-N/ since
     that build, and a GitHub Pages deployment of the branch created after
     that commit succeeded, since the comment is posted before Pages
     publishes it (ai-config#6615);
  4. the preview URL answers 200, or, for a private Pages site, redirects to
     GitHub's login, where step 3 is the only evidence (mcsg).

A preview workflow is one whose name says preview, or one a pull request
starts that runs rossjrw/pr-preview-action or calls a gha preview workflow:
mcsg deploys from the `pages` job of check-student-copy.yml (ai-config#6615).
A repo with no preview workflow, whose build for this head was skipped, or
whose build logged that Pages is not enabled (grt, a template), or whose
build took an infra-only "Bypass render" step and nothing else (rme), or whose
own filter job skipped every job that builds the preview (win), is exempt:
there is no preview to wait for.

Only the preview action's own comment counts, and a run the build skipped
(a label event starts one on the same head) is ignored while a real one
exists. Such a run can still end `success`, when a required check reports in
it beside the skipped build (qbt#134, 2027-01-01, ai-config#7978), so its jobs
are read when a head has more than one run.

A rebuild whose output did not change writes no preview commit, so step 3
finds none since the build. For a private site, where step 4 cannot look,
the older preview commit counts as this head's only when the head's build run
logged pr-preview-action's `deployment_status: skipped` for a deploy (no
change to publish), or the matching line of gha's own `preview-deploy.yml`
(ai-config#7054), and a successful Pages deployment published that commit
(ai-config#6627). A split build/deploy pair is not read this way.
Some workflows also leave their comment alone after such a rebuild (rmb#31,
2027-01-01, ai-config#7954). The same log line then lets the older comment
count, on a public site too, and step 3 must hold for the older commit.

Residual gap, stated rather than hidden: an older head's deploy that was
queued behind the gh-pages lock could finish after the head build and still
update the comment. The window is one deploy's length; nothing in the REST
data closes it.
"""
from __future__ import annotations

import base64
import concurrent.futures
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Callable, List, Optional

from github_rate_limit import run_gh

Fetch = Callable[[str], object]
Probe = Callable[[str], int]

PREVIEW_RX = re.compile(r"preview", re.I)
DEPLOY_RX = re.compile(r"deploy", re.I)
NOT_PREVIEW_RX = re.compile(r"clean|remove|delete|prune", re.I)
# A workflow whose name says nothing about previews can still deploy one, as
# mcsg's check-student-copy.yml does from its `pages` job (ai-config#6615), so
# a workflow also counts when it runs the preview action or calls a gha
# preview workflow. A mention of pr-preview/ is not enough: publish.yml keeps
# that subtree and check-equation-renders.yml reads it (dsa, 2026-12-10).
CONTENT_RX = re.compile(
    r"^\s*(?:-\s*)?uses:\s*['\"]?(?:rossjrw/pr-preview-action@"
    r"|Morrison-Lab/gha/\.github/workflows/[\w-]*preview[\w-]*\.ya?ml@"
    r"|\./\.github/workflows/[\w-]*preview[\w-]*\.ya?ml)", re.M | re.I)
# A build that runs the preview action itself deploys and comments within its
# own run, so it is not half of a pair. A repository that moves to the pair
# holds both kinds for a while, since the deploy half has to reach the default
# branch first (quarto-callouty-theorem#54, 2026-12-26, ai-config#7509).
SELF_DEPLOY_RX = re.compile(r"^\s*(?:-\s*)?uses:\s*['\"]?rossjrw/pr-preview-action@", re.M | re.I)
PR_EVENTS = ("pull_request", "pull_request_target")
COMMENT_RX = r"pr-?previews?/pr-?{n}/"
# The rossjrw/pr-preview-action sticky comment, as on mcs#275 (2026-12-09).
BOT_LOGIN = "github-actions[bot]"
DEPLOYED_RX = re.compile(r"preview available at|view preview at|pr preview action", re.I)
REMOVED_RX = re.compile(r"preview (was )?removed", re.I)
BRANCH_RX = re.compile(r"Built to branch \[`([^`]+)`\]")
# A private Pages site sends a visitor with no session to GitHub's login, so
# its URL cannot be probed; the probe reports that as PAGES_AUTH, which is not
# an HTTP status, so a real 401 is not read as a private site (mcsg, 2026-12-10).
PAGES_AUTH_RX = re.compile(r"^https://github\.com/pages/auth")
PAGES_AUTH = -1
# A cloud session's agent proxy can refuse the Pages host outright (a CONNECT
# answered 403, "Tunnel connection failed"), so the URL cannot be probed from
# there either; step 3 is then the only evidence, as for a private site
# (ai-config#7011, 2026-12-22). A refusal by the site itself is an HTTP status
# and is still read as one.
PROXY_BLOCKED = -2
PROXY_BLOCKED_RX = re.compile(r"Tunnel connection failed: 403")
# A blocked public host is fixable, unlike a private site, so every
# PROXY_BLOCKED detail tells the reader how to restore the probe.
ACCESS_HINT = "request access to the Pages host for this environment to restore the URL probe"
PAGES_RUN_PREFIX = "dynamic/pages/"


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
        proc = run_gh(["gh", "api", path])
    except OSError as exc:
        raise PreviewError(f"could not run gh: {exc}") from exc
    if proc.returncode != 0:
        raise PreviewError(f"gh api {path} failed: {proc.stderr.decode(errors='replace').strip()}")
    return json.loads(proc.stdout or b"null")


ESCAPE_REFUSAL = "--allow-escape-sequences"


def gh_text(path: str) -> str:
    """A non-JSON REST read, such as a job log.

    gh 2.102 refuses a body with terminal escape sequences, which every
    coloured job log has, unless given --allow-escape-sequences; older gh
    rejects that flag. So retry with it only when gh names it (mcsg#178,
    2026-12-10).
    """
    try:
        proc = run_gh(["gh", "api", path])
        if proc.returncode != 0 and ESCAPE_REFUSAL in proc.stderr.decode(errors="replace"):
            proc = run_gh(["gh", "api", ESCAPE_REFUSAL, path])
    except OSError as exc:
        raise PreviewError(f"could not run gh: {exc}") from exc
    if proc.returncode != 0:
        raise PreviewError(f"gh api {path} failed: {proc.stderr.decode(errors='replace').strip()}")
    return proc.stdout.decode(errors="replace")


# pr-preview-action prints `deployment_action: deploy` and, about 600
# characters on, `deployment_status: skipped` when the deploy had nothing to
# change, or `success` when it wrote a commit (mcsg#178 and #179 job logs,
# 2026-12-10).
UNCHANGED_RX = re.compile(r"^\S*\s*deployment_action: deploy\s*$[\s\S]{0,1500}?"
                          r"^\S*\s*deployment_status: skipped\s*$", re.M)
# gha's own preview-deploy.yml prints this line instead when gh-pages already
# holds the same files (csci201g#381, 2026-12-22, ai-config#7054). A log also
# echoes the script's source, where the number is still `${target}`.
GHA_UNCHANGED = r"^\S*\s*gh-pages already holds this pr-preview/pr-{n}; nothing to push\.\s*$"


# A repo with no Pages site cannot publish a preview at all. The lab's Pages
# guard (grt and its children's tools/pages_guard.sh) then logs this warning
# and the deploy step does nothing, so the build succeeds with no comment
# (grt#21, 2026-12-10: grt is a template and has Pages off).
PAGES_OFF_RX = re.compile(r"^\S*\s*##\[warning\]GitHub Pages is not enabled for this repository", re.M)
# The exemption detail for either Pages-off test (the build log or the repo setting).
NO_PAGES_DETAIL = "the repo has no Pages site, so the preview build publishes nothing"


def pages_disabled(repo: str, run_id, fetch: Fetch, fetch_text: Callable[[str], str]) -> bool:
    """True when a successful job of the build run logged that Pages is off."""
    jobs = _run_jobs(repo, run_id, fetch)
    for job in jobs:
        if job.get("conclusion") != "success":
            continue
        if PAGES_OFF_RX.search(fetch_text(f"repos/{repo}/actions/jobs/{job.get('id')}/logs") or ""):
            return True
    return False


def has_pages(repo: str, fetch: Fetch) -> bool:
    """False only when the repo itself reports `has_pages: false`.

    A read failure counts as Pages on, so the gate stays closed (fail-fast.md).
    """
    try:
        data = fetch(f"repos/{repo}")
    except PreviewError:
        return True
    return not (isinstance(data, dict) and data.get("has_pages") is False)


BYPASS_STEP_RX = re.compile(r"^bypass render\b", re.I)
BUILD_STEP_RX = re.compile(r"render|deploy|preview|publish", re.I)


def render_bypassed(repo: str, run_id, fetch: Fetch) -> bool:
    """True when the build run took its infra-only bypass and built nothing.

    rme's preview.yml routes a PR that changes no rendered file to a job whose
    only step is "Bypass render for infra-only PRs", so no preview comment
    ever comes (rme#1532, 2026-12-14). Any other successful step that renders,
    deploys or publishes means a real build ran, and the run is not exempt.
    """
    jobs = _run_jobs(repo, run_id, fetch)
    steps = [s for j in jobs if j.get("conclusion") == "success" for s in j.get("steps") or []
             if s.get("conclusion") == "success"]
    bypass = [s for s in steps if BYPASS_STEP_RX.search(s.get("name", ""))]
    built = [s for s in steps if BUILD_STEP_RX.search(s.get("name", ""))
             and not BYPASS_STEP_RX.search(s.get("name", ""))]
    return bool(bypass) and not built


# gha's `preview` composite builds and deploys the preview from a step.
PREVIEW_ACTION_RX = re.compile(r"^Morrison-Lab/gha/preview@", re.I)
# The one `if:` that marks a filter job's decision. Any other condition (a
# draft, a label, an actor) does not say the PR leaves the site unchanged.
FILTER_IF_RX = re.compile(r"^\s*(?:\$\{\{)?\s*needs\.([\w-]+)\.outputs\.[\w-]+\s*==\s*'true'\s*(?:\}\})?\s*$")


def _workflow_jobs(text: str) -> "dict[str, dict]":
    """The workflow's `jobs:`; {} when it does not parse as a map of jobs."""
    try:
        import yaml  # type: ignore
    except ImportError as exc:
        raise PreviewError("PyYAML is needed to read a workflow's jobs") from exc
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError:
        return {}
    jobs = doc.get("jobs") if isinstance(doc, dict) else None
    if not isinstance(jobs, dict) or not all(isinstance(j, dict) for j in jobs.values()):
        return {}
    return jobs


def _makes_preview(job: dict) -> bool:
    """Whether the job, or a step of it, `uses:` what builds or deploys a preview."""
    used = [job.get("uses")] + [s.get("uses") for s in job.get("steps") or [] if isinstance(s, dict)]
    return any(CONTENT_RX.search(f"uses: {u}") or PREVIEW_ACTION_RX.match(str(u)) for u in used if u)


def _run_jobs(repo: str, run_id, fetch: Fetch) -> List[dict]:
    return (fetch(f"repos/{repo}/actions/runs/{run_id}/jobs?per_page=100") or {}).get("jobs", [])


def built_nothing(repo: str, run: dict, path: str, ref: str, fetch: Fetch) -> bool:
    """True when a successful run skipped every job that makes the preview.

    A skipped job that calls a workflow is listed as `build`, and one whose
    called workflow skipped inside as `build / <job>`, so both are read. A
    preview job the run does not list under its name leaves the answer False.
    A job that calls a cleanup workflow makes no preview, so its skip says
    nothing about the build.
    """
    if run.get("conclusion") != "success":
        return False
    names = [str(job.get("name") or key)
             for key, job in _workflow_jobs(_workflow_text(repo, path, fetch, ref)).items()
             if _makes_preview(job) and not NOT_PREVIEW_RX.search(str(job.get("uses") or ""))]
    if not names:
        return False
    jobs = _run_jobs(repo, run.get("id"), fetch)
    return all({j.get("conclusion") for j in jobs
                if j.get("name") == name or str(j.get("name")).startswith(f"{name} / ")} == {"skipped"}
               for name in names)


def filtered_preview_jobs(text: str) -> "dict[str, str]":
    """{display name of a preview job: display name of the job that filters it}.

    A preview job is one that _makes_preview names. Returns {} unless every such job has exactly
    the FILTER_IF_RX condition and needs only that filter job, so any other
    shape leaves the gate closed. A second needed job could skip the preview
    job by being skipped itself, whatever the filter said.
    """
    jobs = _workflow_jobs(text)
    out = {}
    for key, job in jobs.items():
        if not _makes_preview(job):
            continue
        cond = FILTER_IF_RX.match(str(job.get("if", "")))
        if cond is None or cond.group(1) not in jobs or job.get("needs") not in (cond.group(1), [cond.group(1)]):
            return {}
        out[str(job.get("name") or key)] = str(jobs[cond.group(1)].get("name") or cond.group(1))
    return out


def preview_jobs_skipped(repo: str, runs: List[dict], paths: "dict[object, str]", ref: str,
                         fetch: Fetch) -> bool:
    """True when a filter job skipped the preview jobs in every run on the head.

    win's preview.yml has no `paths:` filter, because its last job is a
    required check. A first job decides instead, and skips the job that calls
    gha's preview workflow (win#168, 2026-12-22). A skipped caller job is
    listed under its own name; a preview workflow that ran and skipped inside
    lists `build / <job>`, so it does not match. Every run is read, because a
    label event's run can skip a build that an earlier run on the head did.
    """
    for run in runs:
        if run.get("conclusion") != "success":
            return False
        pairs = filtered_preview_jobs(_workflow_text(repo, paths.get(run.get("workflow_id"), ""), fetch, ref))
        jobs = _run_jobs(repo, run.get("id"), fetch)
        # Every job listed under a name must agree, since two jobs may share one.
        ended = lambda name: {j.get("conclusion") for j in jobs if j.get("name") == name}  # noqa: E731
        if not pairs or any(ended(job) != {"skipped"} or ended(filt) != {"success"}
                            for job, filt in pairs.items()):
            return False
    return bool(runs)


def deploy_unchanged(repo: str, run_id, number: str, fetch: Fetch,
                     fetch_text: Callable[[str], str]) -> bool:
    """True when a successful job of the build run deployed nothing new."""
    gha_rx = re.compile(GHA_UNCHANGED.format(n=re.escape(number)), re.M)
    jobs = _run_jobs(repo, run_id, fetch)
    for job in jobs:
        if job.get("conclusion") != "success":
            continue
        log = fetch_text(f"repos/{repo}/actions/jobs/{job.get('id')}/logs") or ""
        if UNCHANGED_RX.search(log) or gha_rx.search(log):
            return True
    return False


class _StopAtPagesAuth(urllib.request.HTTPRedirectHandler):
    """Follow redirects, except the one to a private site's login page."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if PAGES_AUTH_RX.match(newurl):
            raise urllib.error.HTTPError(newurl, PAGES_AUTH, "private Pages site", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def http_status(url: str) -> int:
    """The URL's status; PAGES_AUTH when it redirects to a private site's login;
    PROXY_BLOCKED when the session's agent proxy refuses the tunnel to the host.

    Any other fetch failure raises PreviewError.

    urlopen would follow that redirect to the login page and answer 200, which
    would pass a preview that does not exist.
    """
    req = urllib.request.Request(url, method="GET", headers={"User-Agent": "curl/8"})
    opener = urllib.request.build_opener(_StopAtPagesAuth)
    try:
        with opener.open(req, timeout=30) as resp:  # noqa: text-encoding - an HTTP request, not a file
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except Exception as exc:  # noqa: BLE001 - reported, not swallowed
        if PROXY_BLOCKED_RX.search(str(exc)):
            return PROXY_BLOCKED
        raise PreviewError(f"could not fetch {url}: {exc}") from exc


def _time(value: str) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _workflow_text(repo: str, path: str, fetch: Fetch, ref: Optional[str] = None) -> str:
    """The workflow file at `ref`; "" when that ref has no such file.

    GitHub lists a workflow that ran from any branch, so a listed path can be
    missing at the PR's head (mcs check-def-wiktionary.yml, 2026-12-10).
    """
    try:
        blob = fetch(f"repos/{repo}/contents/{path}" + (f"?ref={ref}" if ref else ""))
    except PreviewError as exc:
        if "HTTP 404" in str(exc):
            return ""
        raise
    try:
        return base64.b64decode(blob["content"]).decode(errors="replace")
    except (KeyError, TypeError, ValueError) as exc:
        raise PreviewError(f"could not read {path}: {exc}") from exc


def _triggers(text: str) -> "set[str]":
    """The event names in the workflow's `on:`; {"?"} when it does not parse."""
    try:
        import yaml  # type: ignore
    except ImportError as exc:
        raise PreviewError("PyYAML is needed to read a workflow's triggers") from exc
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError:
        return {"?"}
    on = doc.get("on", doc.get(True)) if isinstance(doc, dict) else None
    if isinstance(on, str):
        return {on}
    return {str(k) for k in on} if isinstance(on, (list, dict)) else set()


def _pr_triggered(text: str) -> bool:
    """Whether the workflow's `on:` names a pull request event.

    A file that does not parse counts as triggered, so it blocks (no run on
    the head) rather than passing as exempt (fail-fast.md).
    """
    events = _triggers(text)
    return "?" in events or any(event in events for event in PR_EVENTS)


def _mark_non_pr(named: List[dict], repo: Optional[str], fetch: Optional[Fetch],
                 ref: Optional[str]) -> List[dict]:
    """Mark a named workflow that no pull request event starts `deploy_only`.

    A workflow_run workflow named like preview ("Website Preview Equation
    Check") has no paths filter, so counting it as the build left a PR whose
    real build its filter skipped "missing" for good (ai-config#6633). One
    read per named workflow; a file absent at `ref` stays as listed.
    """
    if fetch is None or not repo:
        return named
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        texts = list(pool.map(lambda w: _workflow_text(repo, w["path"], fetch, ref), named))
    return [w if not text or _pr_triggered(text) else dict(w, deploy_only=True)
            for w, text in zip(named, texts)]


def _owes_run(text: str) -> bool:
    """Whether a PR could start the workflow: by a pull request or after one.

    A workflow_call-only one runs only inside a caller, so it owes no run of
    its own; a workflow_run deploy still does (it follows a build).
    """
    return _pr_triggered(text) or "workflow_run" in _triggers(text)


def preview_workflows(workflows: List[dict], repo: Optional[str] = None,
                      fetch: Optional[Fetch] = None, ref: Optional[str] = None) -> List[dict]:
    """Active workflows that build or deploy a PR preview.

    A name or path that says preview is enough. Given `repo` and `fetch`, a
    workflow named otherwise also counts when its file writes pr-preview/ or
    calls a gha preview workflow (CONTENT_RX), which costs one read per such
    workflow. GitHub's own dynamic workflows (Pages builds) are not read.
    """
    active = [w for w in workflows if w.get("state", "active") == "active"
              and not NOT_PREVIEW_RX.search(f"{w.get('name', '')} {w.get('path', '')}")]
    named = [w for w in active if PREVIEW_RX.search(f"{w.get('name', '')} {w.get('path', '')}")]
    # A repo whose preview workflows are named so reads only those few files,
    # which keeps the check inside a hook's timeout (ai-config#6619).
    if named:
        return _mark_non_pr(named, repo, fetch, ref)
    if fetch is None or not repo:
        return named
    rest = [w for w in active if w.get("path", "").startswith(".github/workflows/")]
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        texts = list(pool.map(lambda w: _workflow_text(repo, w["path"], fetch, ref), rest))
    out = []
    for w, text in zip(rest, texts):
        if not CONTENT_RX.search(text):
            continue
        # A pull request starts the build; a workflow_run one deploys what
        # another workflow built, so it is never read as the build.
        if _pr_triggered(text):
            out.append(w)
        elif "workflow_run" in _triggers(text):
            out.append(dict(w, deploy_only=True))
    return out


def pages_deploy(repo: str, number: str, comment_body: str, since: datetime,
                 fetch: Fetch) -> "tuple[str, str]":
    """State of the GitHub Pages deploy that serves this PR's preview.

    pr-preview-action commits the preview to a branch (named in its comment,
    gh-pages by default), and GitHub's Pages build then publishes that branch,
    so the comment appears before the preview is live. Returns ("deployed",
    ""), ("missing", why), or ("unknown", why) when the branch has no commit
    for this preview, so the caller falls back to the URL probe.
    """
    found = BRANCH_RX.search(comment_body or "")
    branch = found.group(1) if found else "gh-pages"
    try:
        commits = fetch(f"repos/{repo}/commits?sha={urllib.parse.quote(branch)}"
                        f"&path=pr-preview/pr-{number}&per_page=1")
    except PreviewError as exc:
        return "unknown", f"could not read the {branch} branch ({exc})"
    if not isinstance(commits, list) or not commits:
        return "unknown", f"no {branch} commit writes pr-preview/pr-{number}/"
    sha = commits[0].get("sha") or ""
    written = _time(((commits[0].get("commit") or {}).get("committer") or {}).get("date"))
    if written is None or written < since:
        # A rebuild whose output did not change writes no commit, so an older
        # commit may still hold this head's preview; only the URL can say.
        return "unknown", f"no {branch} commit for pr-preview/pr-{number}/ since the head's build"
    # The committer date is the runner's clock, so allow for skew; which runs
    # count is decided by SHA below, not by time.
    floor = (written - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        listing = fetch(f"repos/{repo}/actions/runs?branch={urllib.parse.quote(branch)}"
                        f"&created={urllib.parse.quote('>=' + floor)}&per_page=100")
    except PreviewError as exc:
        return "missing", f"could not read the Pages deployments of {branch} ({exc})"
    pages = [r for r in (listing or {}).get("workflow_runs", [])
             if str(r.get("path", "")).startswith(PAGES_RUN_PREFIX)]
    done = sorted((r for r in pages if r.get("conclusion") == "success"),
                  key=lambda r: r.get("created_at") or "", reverse=True)
    done.sort(key=lambda r: r.get("head_sha") != sha)
    # Only a successful run can pass, so only those are compared, the
    # preview commit's own run and then the newest first, since a run older
    # than the preview commit cannot hold it (ai-config#6622); one compare
    # each (ai-config's busy gh-pages listed 11 runs in ten minutes).
    if any(_contains(repo, r.get("head_sha") or "", sha, fetch) for r in done):
        return "deployed", ""
    pages = [r for r in pages if r.get("conclusion") != "success"]
    if any(r.get("status") != "completed" for r in pages):
        return "missing", f"a Pages deployment of {branch} is still running; none has published {sha[:7]} yet"
    if pages:
        return "missing", f"no successful Pages deployment of {branch} has published {sha[:7]}"
    return "missing", f"no Pages deployment of {branch} at {sha[:7]} or later has started"


def _contains(repo: str, run_sha: str, sha: str, fetch: Fetch) -> bool:
    """Whether a Pages run at `run_sha` publishes the preview commit `sha`."""
    if not run_sha or not sha:
        return False
    if run_sha == sha:
        return True
    try:
        cmp = fetch(f"repos/{repo}/compare/{sha}...{run_sha}")
    except PreviewError:
        return False
    return isinstance(cmp, dict) and cmp.get("status") in ("ahead", "identical")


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


def _all_workflows(repo: str, fetch: Fetch) -> List[dict]:
    """Every workflow of the repo; the listing pages at 100 (gha has 194).

    A fetcher that reads every page itself (build-pr-payload.py) returns them
    all on page 1, more than 100, so only a page of exactly 100 asks for more.
    """
    out: List[dict] = []
    for page in range(1, 51):
        data = fetch(f"repos/{repo}/actions/workflows?per_page=100&page={page}")
        batch = data.get("workflows", []) if isinstance(data, dict) else list(data)
        out += batch
        if len(batch) != 100:
            return out
    raise PreviewError(f"{repo} lists more than 5000 workflows")


def check(repo: str, number: str, fetch: Fetch = gh_api, probe: Probe = http_status,
          head: Optional[str] = None,
          fetch_text: Optional[Callable[[str], str]] = None) -> Result:
    """Preview state of `repo#number` at `head` (the PR's current head if None).

    The result names the repository by its current name, read from the pull
    request, while every API call keeps the name given: a cloud session may
    reach a renamed repository only under its old name, and GitHub Pages does
    not redirect the old address (ai-config#7015).

    `fetch_text` reads job logs; it defaults to `gh_text` only when `fetch`
    is `gh_api`, so another fetcher never reaches `gh` behind its back.
    build-pr-payload.py passes its own (ai-config#6627).
    """
    if fetch_text is None and fetch is gh_api:
        fetch_text = gh_text
    number = str(number).lstrip("#")
    pull = fetch(f"repos/{repo}/pulls/{number}")
    name = current_name(pull, repo)
    result = _check_head(repo, name, number, fetch, probe, head or pull["head"]["sha"], fetch_text)
    return replace(result, repo=name)


def current_name(pull: object, given: str) -> str:
    """The repository's current full name from its pull request, else `given`.

    A payload with no name (a trimmed or test payload) keeps the given one.
    """
    base = pull.get("base") if isinstance(pull, dict) else None
    named = base.get("repo") if isinstance(base, dict) else None
    full = named.get("full_name") if isinstance(named, dict) else None
    return full if isinstance(full, str) and full else given


def _check_head(repo: str, name: str, number: str, fetch: Fetch, probe: Probe, head: str,
                fetch_text: Optional[Callable[[str], str]]) -> Result:
    """`check` at one head: `repo` is the name to call, `name` the one Pages serves."""
    flows = preview_workflows(_all_workflows(repo, fetch), repo, fetch, head)
    if not flows:
        return Result("exempt", repo, number, head, "the repo has no preview workflow")
    builds = [w for w in flows if not w.get("deploy_only")
              and not DEPLOY_RX.search(f"{w.get('name', '')} {w.get('path', '')}")]
    split = bool(builds) and len(builds) < len(flows)
    runs: List[dict] = []
    for w in builds or flows:
        # One page of one workflow's runs on one head: a page holds 100,
        # and a head gets one run per push or label event.
        listing = fetch(f"repos/{repo}/actions/workflows/{w['id']}/runs?head_sha={head}&per_page=100")
        runs += [r for r in listing.get("workflow_runs", []) if r.get("event") == "pull_request"]
    if not runs:
        # A reusable workflow named preview (gha's own preview.yml, run only
        # through workflow_call) never runs on a PR head, so only the ones a
        # pull request starts can owe a run (gha#2401, 2026-12-10).
        live = [w for w in (builds or flows)
                if _owes_run(_workflow_text(repo, w.get("path", ""), fetch, head))]
        if not live:
            return Result("exempt", repo, number, head,
                          "no preview workflow here runs on a pull request")
        if all(filtered_out(repo, w.get("path", ""), head, number, fetch) for w in live):
            return Result("exempt", repo, number, head,
                          "the preview build's paths filter skips every changed file")
        return Result("missing", repo, number, head, "no preview build run on this head yet")
    # A label event starts a new run on the same head that the build skips,
    # so a skipped run says nothing while a real one exists (mcs 4e34eef).
    real = [r for r in runs if r.get("conclusion") != "skipped"]
    if not real:
        return Result("exempt", repo, number, head, "every preview build on this head was skipped")
    # Opening a PR with a label starts two builds in the same second, and one
    # cancels the other. The one that went on to build speaks for the head
    # (pds#733, 2026-12-28).
    newest = sorted(real, key=lambda r: (r.get("created_at") or "", r.get("conclusion") != "cancelled"), reverse=True)
    paths = {w["id"]: w.get("path", "") for w in flows}
    # Newest first, stop at the first run that did not pass with its preview
    # jobs all skipped. When every run did, the newest speaks for the head, as
    # it does when it is the only one.
    run = newest[0] if len(newest) == 1 else next(
        (r for r in newest if not built_nothing(repo, r, paths.get(r.get("workflow_id"), ""), head, fetch)), newest[0])
    if run.get("status") != "completed":
        return Result("missing", repo, number, head,
                      f"preview build run {run.get('id')} is {run.get('status')}")
    if run.get("conclusion") != "success":
        return Result("missing", repo, number, head,
                      f"preview build run {run.get('id')} ended {run.get('conclusion')}")
    if fetch_text is not None and pages_disabled(repo, run.get("id"), fetch, fetch_text):
        return Result("exempt", repo, number, head, NO_PAGES_DETAIL)
    started = _time(run.get("run_started_at") or run.get("created_at"))
    since = _time(run.get("updated_at")) if split else started
    if since is None:
        raise PreviewError(f"preview build run {run.get('id')} has no readable time")
    rx = re.compile(COMMENT_RX.format(n=re.escape(number)), re.I)
    marks = [c for c in _paged(fetch, f"repos/{repo}/issues/{number}/comments") if _is_preview_comment(c, rx)]
    # An unreadable comment time counts as stale, so it cannot pass the gate.
    updated = {id(c): _time(c.get("updated_at")) or datetime.min.replace(tzinfo=since.tzinfo) for c in marks}
    fresh = [c for c in marks if updated[id(c)] >= since]
    if split and started and not fresh and any(updated[id(c)] >= started for c in marks):
        # Read the build's file only here, so other heads cost no extra call.
        path = next((w.get("path", "") for w in builds if w.get("id") == run.get("workflow_id")), "")
        if SELF_DEPLOY_RX.search(_workflow_text(repo, path, fetch, head)):
            split, since = False, started
            fresh = [c for c in marks if updated[id(c)] >= since]
    unchanged = False
    if not fresh:
        # Read the jobs only here, so a deployed head costs no extra call.
        if render_bypassed(repo, run.get("id"), fetch):
            return Result("exempt", repo, number, head,
                          "the preview build took its infra-only bypass and rendered nothing")
        if preview_jobs_skipped(repo, real, paths, head, fetch):
            return Result("exempt", repo, number, head,
                          "the preview workflow's own filter skipped the build for this head")
        unchanged = (not split and bool(marks) and fetch_text is not None
                     and deploy_unchanged(repo, run.get("id"), number, fetch, fetch_text))
        fresh = marks if unchanged else []
    if not fresh:
        return Result("missing", repo, number, head,
                      f"no preview comment updated since {since.strftime('%Y-%m-%d %H:%M UTC')}; "
                      "the deploy for this head has not finished")
    latest = max(fresh, key=lambda c: c.get("updated_at") or "")
    # The URL stops at `?`, `&` and `=`, so the QR-code image that
    # rossjrw/pr-preview-action puts first in its comment
    # (https://qr.rossjrw.com/?color.dark=...&url=<preview>) is not taken for
    # the preview: the search skips to the preview URL inside it (ai-config#6639).
    found = re.search(r"https?://[^\s)\]>\"'?&=]*" + COMMENT_RX.format(n=re.escape(number)),
                      latest.get("body") or "", re.I)
    url = found.group(0) if found else site_url(name) + f"pr-preview/pr-{number}/"
    if unchanged and pages_deploy(repo, number, latest.get("body") or "", since, fetch)[0] != "unknown":
        # A commit newer than this build came from another push's run.
        return Result("missing", repo, number, head, "another run wrote this preview after this build started", url)
    # With nothing to publish, this head's preview is the newest commit, whatever its date.
    floor = datetime.min.replace(tzinfo=since.tzinfo)
    state, why = pages_deploy(repo, number, latest.get("body") or "", floor if unchanged else since, fetch)
    if unchanged and state == "unknown":
        return Result("missing", repo, number, head, why, url)
    if state == "missing":
        if not has_pages(repo, fetch):
            # A private repo with Pages off never runs a Pages deployment, so
            # the preview commit is all there is (ai-config#6961).
            return Result("exempt", repo, number, head, NO_PAGES_DETAIL)
        return Result("missing", repo, number, head, why, url)
    code = probe(url)
    unprobed = "private site" if code == PAGES_AUTH else ("this session's network proxy refuses the Pages host"
                                                          f" ({ACCESS_HINT})")
    if (code in (PAGES_AUTH, PROXY_BLOCKED) and state == "unknown" and not split and fetch_text is not None
            and deploy_unchanged(repo, run.get("id"), number, fetch, fetch_text)):
        # The head's build changed nothing, so the newest preview commit, from
        # before it, is this head's preview if Pages published it.
        state, why = pages_deploy(repo, number, latest.get("body") or "", floor, fetch)
        if state == "deployed":
            return Result("deployed", repo, number, head,
                          "build changed nothing; the earlier preview commit's Pages deployment checked; "
                          f"{unprobed}, URL not probed", url)
    if code == PAGES_AUTH and state == "deployed":
        return Result("deployed", repo, number, head,
                      "build, preview commit and Pages deployment checked; private site, URL not probed", url)
    if code == PROXY_BLOCKED and state == "deployed":
        return Result("deployed", repo, number, head,
                      "build, preview commit and Pages deployment checked; "
                      f"this session's network proxy refuses the Pages host ({ACCESS_HINT}), URL not probed", url)
    if code == PROXY_BLOCKED:
        return Result("missing", repo, number, head,
                      f"this session's network proxy refuses {url}, so the URL cannot be probed"
                      f" ({ACCESS_HINT}); {why}", url)
    if code == PAGES_AUTH:
        return Result("missing", repo, number, head,
                      f"{url} is on a private Pages site and cannot be probed; {why}", url)
    if code != 200:
        return Result("missing", repo, number, head, f"{url} answered {code}", url)
    return Result("deployed", repo, number, head, "build, deploy and URL checked", url)
