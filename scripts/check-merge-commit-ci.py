#!/usr/bin/env python3
"""Verify that every workflow run triggered on a given commit succeeded.

`fully-clean.md` and `check-pr-fully-clean.py` both answer "is this PR's
HEAD clean" -- a question scoped to the PR's own checks. Neither answers
"is the commit that landed on `main` clean", and that is a different
question whenever a repo runs checks on `push` that it does not run on
`pull_request` -- a full render, a PDF build, a deploy. A PR whose own CI
was green can still turn `main` red the moment it merges, and nothing in
the PR's own check list would have shown it.

This script is the deterministic instrument for that second question: list
every workflow run GitHub attaches to one commit SHA, and exit non-zero if
any of them is not a completed success (or a deliberate skip).
It says nothing about PR-level checks, review state, or mergeability --
`check-pr-fully-clean.py` already owns those.

RUNS THAT BELONG TO ANOTHER BRANCH. GitHub attaches every `workflow_run`
run to the default branch's HEAD at that moment, whatever commit the run
that triggered it was for. So while a merge commit is `main`'s HEAD, each
open PR's preview deploy or annotation gate lands on that commit's list,
and a red one says nothing about the merge (ai-config#4651). The runs API
does not name the triggering run, so this script asks the opposite
question: could any run of THIS commit have triggered it? A trigger fires
when a run is requested, starts, or completes, and the triggered run
appears within seconds. When no run of this commit has such a moment
in the `TRIGGER_LAG` before the `workflow_run` run was created, that run is
listed as "not counted" and does not affect the verdict. Every doubtful
case is counted: a missing timestamp, a run that was re-run (its earlier
finish time is gone), or a coincidence in time. The one exception is a run
of this commit that GitHub creates later than `TRIGGER_LAG`: it is listed as
"not counted" too, so read that list. Runs started by a comment
or a review are not possible triggers: they attach to `main`'s HEAD too,
but they are about a PR.

NOT COVERED. A workflow triggered by `workflow_run` (a deploy that waits on
a build, a post-publish check) does not start until that upstream run
finishes -- so a check made immediately after the push-triggered runs
complete can miss a `workflow_run` job that has not started registering yet. This script has no
way to know such a workflow exists on the SHA it has not yet seen; re-run
the check once, after the push-triggered runs are confirmed complete, to
catch a late-starting one. See `verify-merge-commit-ci.md` for the
scheduling guidance this implies.

Incident this exists for: Morrison-Lab/mds's `publish.yml` renders every
format, PDF included, on push to `main`; its `preview.yml` renders HTML
only. Several PRs merged green on their own (HTML-only) preview checks,
and the push-triggered publish run then failed on the merge commit with a
lualatex error -- a `####` theorem-div title containing `$[0, 1]$`, which
Quarto emits as `\begin{example}[...]`, so the `]` closed the LaTeX
optional argument early
(https://github.com/Morrison-Lab/mds/actions/runs/36405007145/job/108871519751,
fixed in Morrison-Lab/mds#19). The merges were reported done without
anyone looking at that job.

Exit codes:
0: every workflow run on this SHA completed successfully (or was
   deliberately skipped by design).
1: at least one run on this SHA failed, or is still queued/in progress --
   NOT clean. Distinguished from 3 below: this code means runs exist and
   at least one of them is bad or unfinished.
2: called wrong, the repository could not be resolved, `--sha` is not a
   full 40-character hex SHA, `--sha` does not resolve to a real commit on
   the repository, or `gh` is not installed. Never used for a verdict about
   the commit -- a typo'd, truncated, or wrong-repo SHA must not produce the
   same exit as "no runs registered yet" (3), which is why `--sha` is
   validated against the commit itself before the runs are ever queried.
3: `--sha` resolved to a real commit, but no workflow runs are attached to
   it yet, or only runs that belong to another branch are. This is NOT a clean verdict -- a repo with push-triggered
   workflows takes a few seconds to register them, and a `main`-only
   workflow's absence here means it has not started, not that it does not
   apply. Retry, but bound the retry: if this SHA still reads exit 3 after
   about 15 minutes, check whether the repository has any workflow
   triggered by `push` to the default branch at all. If it has none, say so
   explicitly -- that is the permanent, expected case, not a stuck check.
   If it has one, escalate that the run never registered, since a push
   trigger normally queues within seconds.

CANCELLED-BUT-SUPERSEDED RUNS. A `concurrency: cancel-in-progress` group
cancels an in-flight run when a newer commit is pushed to the same branch
before it finishes, which leaves a `cancelled` run sitting on an otherwise
clean SHA. Two shapes, decided differently, both measured on this repo's
own `main` (merge commit `25bd0c6`'s `Quarto Publish` was cancelled by the
concurrency group when `1d5b337` was pushed a minute later, and
`1d5b337`'s own `Quarto Publish` succeeded):

(a) A same-named run of the same workflow, on the SAME sha, that
    succeeded -- ordinarily a manual or automatic re-run. Treated as
    clean, silently, mirroring `check-pr-fully-clean.py`'s identical
    handling (ai-config#2277) rather than reimplementing a second
    incompatible rule for the same shape.
(b) The NEXT run of the same workflow on the same branch after this
    cancelled one -- not the next SUCCESS, and not the next COMPLETED run
    either.
    Not the next success: given cancelled X, failed Z, then successful Y
    in that order, X is reported NOT clean, naming Z, because Z is the run
    that actually answers "did the change X carried pass" -- a
    success-only query would silently skip Z and report X "superseded by
    Y (success)" instead.
    Not the next completed run: given cancelled X, in-progress Z, then
    successful Y, X is reported NOT clean, naming Z as still unresolved --
    skipping past an unfinished Z to reach Y would report X clean while Z
    has not actually finished. This reports the same exit code
    (`NOT_CLEAN_EXIT`) as an ordinary in-progress run elsewhere in this
    script, rather than `NO_RUNS_EXIT`: a run exists here, it just has not
    resolved yet, which is a different situation from no run existing for
    the SHA being checked at all.
    A chain of cancellations (X, then W, also cancelled by a still-newer
    push) is walked past rather than treated as an answer, so the same
    rule reaches through as many cancellations as it takes to find the
    first run that is not itself cancelled. When that run's conclusion is
    in `OK_CONCLUSIONS` (success, or a deliberate skip -- judged by the
    SAME set as every other run this script reads, not a stricter one), X
    is treated as clean, with an explicit "superseded by <sha>
    (<conclusion>)" note in the output -- never silently, since the SHA
    actually being reported on did not itself produce a passing run. This
    is a judgment call, made here because the next run's own result is a
    more direct answer about the branch state X merged into than X's own
    cancellation was; note that the check against a branch's CURRENT head
    (no next run possible, since nothing is later) is still the one that
    matters for the "is `main` OK right now" question this script exists
    to answer.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple


USAGE_EXIT = 2
NOT_CLEAN_EXIT = 1
NO_RUNS_EXIT = 3

# Conclusions that do not block a clean verdict on their own. `neutral` is
# deliberately excluded: GitHub's own docs describe it as a step that
# "completed and returned neither a passing nor a failing result", so
# treating it as clean would be the more permissive reading with no stated
# reason to prefer it. Callers who want a `neutral` run to count as clean
# report so explicitly rather than getting it for free.
OK_CONCLUSIONS = {"success", "skipped"}

# Events whose runs attach to `main`'s HEAD although they are about a PR or
# an issue. Every other event, a manual or scheduled run included, counts as
# a possible trigger.
CONVERSATION_EVENTS = {
    "issue_comment",
    "issues",
    "pull_request_review",
    "pull_request_review_comment",
    "pull_request_target",
}

# How long after a run's request, start or finish a run it triggers can
# still be created. Measured on this repo on 2026-12-25: 1 to 3 seconds over
# 20 preview deploys. The margin is wide because a longer value only counts
# more runs, never fewer.
TRIGGER_LAG = timedelta(seconds=30)

FULL_SHA_RE = re.compile(r"^[0-9a-f]{40}$")


def die(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(USAGE_EXIT)


def run_gh(args: List[str]) -> str:
    try:
        res = subprocess.run(
            ["gh", *args], capture_output=True, encoding="utf-8", check=False
        )
    except FileNotFoundError:
        die("`gh` is not installed or not on PATH.")
    if res.returncode != 0:
        die(f"gh {' '.join(args)} failed:\n{res.stderr}")
    return res.stdout


def resolve_repo(explicit: Optional[str]) -> str:
    if explicit:
        return explicit
    out = run_gh(["repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner"])
    repo = out.strip()
    if not repo:
        die(
            "Could not resolve the current repository. "
            "Pass -R/--repo OWNER/REPO explicitly."
        )
    return repo


def resolve_sha(repo: str, explicit: Optional[str]) -> str:
    """Resolve the SHA to check, and prove it names a real commit.

    A typo'd, truncated, or wrong-repo SHA and a genuinely un-registered
    push produce the SAME symptom against `actions/runs?head_sha=` --- an
    empty list --- so nothing downstream of that query can tell them apart.
    Settling it here, against the commit itself, is what lets exit 3 mean
    only "this real commit has no runs yet" rather than "this string did
    not match anything".
    """
    if explicit is None:
        out = run_gh(["api", f"repos/{repo}/commits/HEAD", "-q", ".sha"])
        sha = out.strip()
        if not sha:
            die("Could not resolve HEAD's SHA. Pass --sha explicitly.")
        return sha

    if not FULL_SHA_RE.match(explicit):
        die(
            f"--sha must be a full 40-character hex commit SHA, got: {explicit!r}\n"
            "A short/abbreviated SHA is not accepted: it can under-match "
            "another commit, and the runs query below needs the exact "
            "value, not a prefix."
        )

    # `run_gh` already exits 2 with the API's own error text on a 404, which
    # is exactly the "does not resolve" case -- so the die() below only
    # fires on the pathological case where the API returns 200 with an
    # empty/mismatched sha field.
    out = run_gh(["api", f"repos/{repo}/commits/{explicit}", "-q", ".sha"])
    resolved = out.strip()
    if resolved.lower() != explicit.lower():
        die(
            f"--sha {explicit!r} did not resolve to itself on {repo} "
            f"(API returned {resolved!r}); refusing to guess which commit "
            "was meant."
        )
    return explicit


def _run_key(run: Dict[str, Any]) -> tuple:
    """Identify "the same workflow's same job" across runs.

    Scoped by `workflow_id` rather than `name` alone, since a job name is
    not unique across workflows (two workflows can each define a job
    called the same thing) -- the same ambiguity `check-pr-fully-clean.py`
    disambiguates for the same reason.
    """
    return (run.get("workflow_id"), run.get("name"))


def find_same_sha_success(cancelled: Dict[str, Any], runs: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Case (a): a same-workflow run on the SAME sha that succeeded."""
    key = _run_key(cancelled)
    for other in runs:
        if other is cancelled:
            continue
        if _run_key(other) != key:
            continue
        if other.get("status") == "completed" and other.get("conclusion") == "success":
            return other
    return None


def parse_runs(out: str) -> List[Dict[str, Any]]:
    """Parse workflow runs from gh api --paginate --jq '.workflow_runs[]'.

    `--jq '.workflow_runs[]'` flattens every page into NDJSON (one JSON object
    per line), avoiding both `--slurp` (unsupported on gh CLI 2.46) and custom
    multi-document stream decoding. See `scripts/rotate-claude-token.py:176`
    for the same pattern.
    """
    runs: List[Dict[str, Any]] = []
    for line in out.splitlines():
        line = line.strip()
        if not line:
            continue
        runs.append(json.loads(line))
    return runs


def find_next_branch_run(
    repo: str, cancelled: Dict[str, Any]
) -> Optional[Dict[str, Any]]:
    """Case (b): the run of the same workflow, on the same branch, that
    actually follows this cancellation and can answer what happened next.

    Deliberately not "the next SUCCESS" -- querying for `status=success`
    alone would silently skip an intervening failure. Given cancelled X,
    failed Z, successful Y in that order, a success-only query returns Y
    and reports X "superseded by Y (success)" with Z's failure invisible.

    Just as deliberately not "the next COMPLETED run" either: a still
    queued/in-progress run is exactly as relevant as a finished one -- it
    means "not resolved yet", which the caller must report as such rather
    than skip past to whatever finishes after it. Given cancelled X,
    in-progress Z, successful Y, walking past Z because it has not
    completed and returning Y would report X clean while Z's outcome is
    still unknown. Fetching every conclusion, walking chronologically, and
    stopping at the first non-cancelled run regardless of its status is
    what lets the caller see Z either way.

    Other CANCELLED runs are skipped when walking forward, not treated as
    the answer: a chain of cancellations (X cancelled, then W also
    cancelled by a still-newer push) supersedes across the whole chain,
    and W is exactly as uninformative about "is main OK" as X's own
    cancellation was. A `cancelled` conclusion only ever appears on a
    `completed` run -- GitHub sets `conclusion` only once a run finishes --
    so `conclusion == "cancelled"` is the one case skipped regardless of
    `status`.
    """
    workflow_id = cancelled.get("workflow_id")
    branch = cancelled.get("head_branch")
    created_at = cancelled.get("created_at")
    cancelled_sha = cancelled.get("head_sha")
    if not (workflow_id and branch and created_at):
        return None
    out = run_gh(
        [
            "api",
            f"repos/{repo}/actions/workflows/{workflow_id}/runs",
            "-X",
            "GET",
            "-f",
            f"branch={branch}",
            "--paginate",
            "--jq",
            ".workflow_runs[]",
        ]
    )
    candidates = parse_runs(out)
    later = [
        r
        for r in candidates
        if r.get("created_at", "") > created_at and r.get("head_sha") != cancelled_sha
    ]
    later.sort(key=lambda r: r.get("created_at", ""))
    for r in later:
        if r.get("conclusion") == "cancelled":
            continue
        return r
    return None


def fetch_runs(repo: str, sha: str) -> List[Dict[str, Any]]:
    """All workflow runs GitHub attaches to this commit, paginated."""
    out = run_gh(
        [
            "api",
            f"repos/{repo}/actions/runs",
            "-X",
            "GET",
            "-f",
            f"head_sha={sha}",
            "--paginate",
            "--jq",
            ".workflow_runs[]",
        ]
    )
    return parse_runs(out)


def _time(run: Dict[str, Any], field: str) -> Optional[datetime]:
    value = run.get(field)
    return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None


def could_have_triggered(trigger: Dict[str, Any], run: Dict[str, Any]) -> bool:
    """Whether `trigger` was requested, started or finished just before `run`.

    `run` has a `created_at`. A missing timestamp on `trigger` answers True, so
    a run that may be this commit's own is still counted.
    """
    created = _time(run, "created_at")
    requested = _time(trigger, "created_at")
    if requested is None:
        return True
    if created < requested:
        return False
    if (trigger.get("run_attempt") or 1) > 1:
        return True
    moments = [requested, _time(trigger, "run_started_at")]
    if trigger.get("status") == "completed":
        finished = _time(trigger, "updated_at")
        if finished is None:
            return True
        moments.append(finished)
    return any(
        moment is not None and timedelta(0) <= created - moment <= TRIGGER_LAG
        for moment in moments
    )


def split_foreign_runs(
    runs: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Split runs into this commit's own and those another branch triggered.

    A `workflow_run` run can itself trigger another, so each one found to be
    this commit's own joins the possible triggers for the ones after it. A run
    with no creation time is counted, whether or not anything could trigger it.
    """
    chained = [run for run in runs if run.get("event") == "workflow_run"]
    triggers = [
        run
        for run in runs
        if run.get("event") not in CONVERSATION_EVENTS | {"workflow_run"}
    ]
    foreign = []
    for run in sorted(chained, key=lambda r: r.get("created_at") or ""):
        if not run.get("created_at") or any(
            could_have_triggered(trigger, run) for trigger in triggers
        ):
            triggers.append(run)
        else:
            foreign.append(run)
    own = [run for run in runs if not any(run is other for other in foreign)]
    return own, foreign


def evaluate(runs: List[Dict[str, Any]], repo: Optional[str] = None) -> int:
    """`repo` enables the cross-commit supersede lookup (case (b) above);
    without it, only the same-SHA supersede case (a) is checked, and a
    cancelled run with no same-SHA success is reported not-clean. Tests
    that want case (b) pass `repo` and monkeypatch `run_gh`.
    """
    runs, foreign = split_foreign_runs(runs)
    for run in foreign:
        print(
            f"Not counted: {run.get('name')} (conclusion={run.get('conclusion')}) "
            "was triggered by a run for another branch, not by this commit "
            f"{run.get('html_url', '')}"
        )
    if not runs:
        if foreign:
            print(
                "Every run found for this SHA was triggered by a run for "
                "another branch; this commit has none of its own yet.",
                file=sys.stderr,
            )
        else:
            print("No workflow runs found for this SHA yet.", file=sys.stderr)
        print(
            "This is NOT a clean verdict -- retry once the push-triggered "
            "workflows have had time to register.",
            file=sys.stderr,
        )
        return NO_RUNS_EXIT

    not_clean: List[str] = []
    notes: List[str] = []
    for run in runs:
        name = run.get("name") or run.get("path") or "(unnamed workflow)"
        status = run.get("status")
        conclusion = run.get("conclusion")
        url = run.get("html_url", "")
        if status != "completed":
            not_clean.append(f"  - {name}: status={status} (not yet completed) {url}")
            continue
        if conclusion in OK_CONCLUSIONS:
            continue
        if conclusion == "cancelled":
            # Case (a): a same-SHA re-run succeeded. Silent, mirroring
            # check-pr-fully-clean.py's identical handling (ai-config#2277).
            if find_same_sha_success(run, runs) is not None:
                continue
            # Case (b): a later commit on the same branch superseded this
            # one via a concurrency group. Read the NEXT run on that
            # branch (skipping only further cancellations), not the next
            # SUCCESS and not the next COMPLETED run -- an intervening
            # failure must not be skipped over to reach a later success,
            # and an intervening run that has not finished yet must not be
            # skipped over either (that would report X clean via a later
            # success while the actual next run's outcome is still
            # unknown). Reported explicitly in every branch, never
            # silently, since this exact SHA did not itself produce a
            # passing run.
            if repo is not None:
                next_run = find_next_branch_run(repo, run)
                if next_run is not None:
                    next_sha = (next_run.get("head_sha") or "")[:8]
                    next_url = next_run.get("html_url", "")
                    if next_run.get("status") != "completed":
                        # Not exit 3 (NO_RUNS_EXIT): that code means no run
                        # exists at all for the SHA being checked. Here a
                        # run exists and is simply unresolved, which is the
                        # same "still in progress" shape the direct
                        # (non-superseded) in-progress case above already
                        # reports as NOT_CLEAN_EXIT -- this matches it
                        # rather than inventing a second convention.
                        not_clean.append(
                            f"  - {name}: cancelled on this SHA; the next "
                            f"run on this branch ({next_sha}) is still "
                            f"{next_run.get('status')} -- not yet resolved, "
                            f"so this cannot be read as superseded-clean "
                            f"{next_url}"
                        )
                        continue
                    # `next_run`'s conclusion is judged by the SAME
                    # OK_CONCLUSIONS set as any other run in this script
                    # (so a "skipped" successor counts as clean too, not
                    # only "success") -- there is no stated reason for a
                    # successor to be held to a stricter bar than every
                    # other run this script reads.
                    next_conclusion = next_run.get("conclusion")
                    if next_conclusion in OK_CONCLUSIONS:
                        notes.append(
                            f"  - {name}: cancelled on this SHA, but "
                            f"superseded by {next_sha} ({next_conclusion}) "
                            "-- treated as clean"
                        )
                        continue
                    not_clean.append(
                        f"  - {name}: cancelled on this SHA; the next run "
                        f"on this branch ({next_sha}) concluded "
                        f"'{next_conclusion}', not success -- NOT "
                        f"superseded-clean {next_url}"
                    )
                    continue
        not_clean.append(f"  - {name}: conclusion={conclusion} {url}")

    total = len(runs)
    if not_clean:
        print(f"NOT CLEAN: {len(not_clean)} of {total} workflow run(s) on this SHA:")
        for line in not_clean:
            print(line)
        return NOT_CLEAN_EXIT

    print(f"CLEAN: all {total} workflow run(s) on this SHA completed successfully.")
    for run in runs:
        name = run.get("name") or run.get("path") or "(unnamed workflow)"
        print(f"  - {name}: {run.get('conclusion')}")
    for line in notes:
        print(line)
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "-R",
        "--repo",
        help="OWNER/REPO to check (default: resolve from the current checkout)",
    )
    parser.add_argument(
        "--sha",
        help="commit SHA to check (default: the repo's current HEAD on GitHub)",
    )
    args = parser.parse_args(argv)

    repo = resolve_repo(args.repo)
    sha = resolve_sha(repo, args.sha)
    print(f"Checking workflow runs for {repo}@{sha}...")
    runs = fetch_runs(repo, sha)
    return evaluate(runs, repo=repo)


if __name__ == "__main__":
    sys.exit(main())
