"""Decide whether an OpenCode review check failed because no review was produced.

Shared by `scripts/check-pr-fully-clean.py` (`--reviewer-out-of-quota opencode`)
and `hooks/enforce-mwc-review-gate.py` (Ezra's own OpenCode waiver), so the two
cannot disagree about which failures a waiver may cover (ai-config#6976, #7186).

A lost review is a run that did not finish: a timeout, a rate limit, or a runner
that was shut down. A review that ran to the end is never lost, even when gha
refused it (no verdict, wrong commit) and failed the job at the same step a
timeout does. gha writes the reason in an error annotation on the job, so a job
that failed at `Fail the check unless the review completed` counts only when
that annotation is one of the headlines for an unfinished run
(`UNFINISHED_HEADLINE`, from gha's `classify-opencode-run.sh`).

Everything this module cannot read counts as not lost, so the check keeps blocking.
"""

import re

LOST_STEP = "Fail the check unless the review completed"
GATE_STEP = "Assert OpenCode review succeeded"
RUN_STEP = "Run OpenCode review"
CLASSIFY_STEP = "Classify and report OpenCode review result"

# Conclusions a run that never finished can carry. `action_required` and
# `startup_failure` are left out: neither is a review that started.
UNFINISHED = ("failure", "cancelled", "timed_out")

HEADLINE_START = "OpenCode review failed:"
UNFINISHED_HEADLINE = re.compile(
    re.escape(HEADLINE_START)
    + r" (?:the run stopped before the CLI finished"
    r"|the agent exited successfully but produced no review"
    r"|the CLI exited \d+ without completing the review)\.")

# The file names of the callers of gha's OpenCode review: every other repository's, and gha's own.
WORKFLOW_FILES = ("opencode-code-review.yml", "opencode-review.yml")

JOB_URL_RE = re.compile(r"/actions/runs/(\d+)/job/(\d+)(?!\d)")


def called_job(name):
    """The called job of a check name such as `review / require-review`."""
    return (name or "").split(" / ")[-1].strip()


def _steps(job):
    """List each (step name, conclusion) of a readable job, else None."""
    steps = job.get("steps") if isinstance(job, dict) else None
    if not isinstance(steps, list) or not all(isinstance(s, dict) for s in steps):
        return None
    return [(s.get("name"), s.get("conclusion")) for s in steps]


def _failed(steps):
    return [name for name, conclusion in steps if conclusion == "failure"]


def _said_unfinished(job_id, get):
    """True when the job's annotations say the run did not finish, and nothing else."""
    notes = get(f"check-runs/{job_id}/annotations?per_page=100")
    if not isinstance(notes, list) or not all(isinstance(n, dict) for n in notes):
        return False
    messages = [str(n.get("message") or "").strip() for n in notes]
    headlines = [m for m in messages if m.startswith(HEADLINE_START)]
    return bool(headlines) and all(map(UNFINISHED_HEADLINE.fullmatch, headlines))


def _review_job_lost(job_id, conclusion, get):
    """True when a `review` job ended without finishing a review."""
    steps = _steps(get(f"actions/jobs/{job_id}"))
    if steps is None or conclusion not in UNFINISHED:
        return False
    failed = _failed(steps)
    if failed == [LOST_STEP]:
        return _said_unfinished(job_id, get)
    if failed:
        return False
    # A runner shut down mid-run leaves no failed step (measured on
    # ai-config#7181): the job fails, and the steps after the review are skipped.
    by_name = dict(steps)
    if by_name.get(CLASSIFY_STEP) == "success":
        return False
    if conclusion == "cancelled":
        return True
    return by_name.get(RUN_STEP) not in (None, "skipped")


def check_lost(name, conclusion, url, get):
    """True when this check is an OpenCode review, or its gate, that was lost.

    `get(path)` returns the parsed JSON of `repos/<owner>/<repo>/<path>`, or
    None when it cannot be read. The run must belong to an OpenCode workflow
    file, since other reviewers' workflows also name their jobs `review` and
    `require-review`. The gate is lost only when every other unsuccessful job
    of its run is a lost `review` job.
    """
    job_name = called_job(name)
    conclusion = (conclusion or "").lower()
    match = JOB_URL_RE.search(url or "")
    if job_name not in ("review", "require-review") or conclusion not in UNFINISHED or not match:
        return False
    run_id, job_id = match.groups()
    run = get(f"actions/runs/{run_id}")
    path = run.get("path") if isinstance(run, dict) else None
    if not isinstance(path, str) or path.split("@")[0].rsplit("/", 1)[-1] not in WORKFLOW_FILES:
        return False
    if job_name == "review":
        return _review_job_lost(job_id, conclusion, get)
    steps = _steps(get(f"actions/jobs/{job_id}"))
    if steps is None:
        return False
    failed = _failed(steps)
    if failed != [GATE_STEP] and not (conclusion == "cancelled" and not failed):
        return False
    listing = get(f"actions/runs/{run_id}/jobs?filter=latest&per_page=100")
    jobs = listing.get("jobs") if isinstance(listing, dict) else None
    if not isinstance(jobs, list) or not all(isinstance(j, dict) for j in jobs):
        return False
    if listing.get("total_count", len(jobs)) != len(jobs):
        return False
    others = [j for j in jobs if str(j.get("id")) != job_id
              and j.get("conclusion") not in ("success", "skipped", "neutral")]
    return bool(others) and all(
        called_job(j.get("name")) == "review"
        and _review_job_lost(j.get("id"), j.get("conclusion"), get)
        for j in others)
