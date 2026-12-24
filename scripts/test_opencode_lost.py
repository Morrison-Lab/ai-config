"""Tests for scripts/lib/opencode_lost.py (ai-config#7186).

Usage: python3 scripts/test_opencode_lost.py
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "lib"))

from opencode_lost import CLASSIFY_STEP, GATE_STEP, LOST_STEP, RUN_STEP, check_lost  # noqa: E402

FAILURES = []
URL = "https://github.com/o/r/actions/runs/5/job/"
OPENCODE = ".github/workflows/opencode-code-review.yml"


def check(desc, cond, detail=""):
    print("PASS" if cond else "FAIL", desc, "" if cond else detail)
    if not cond:
        FAILURES.append(desc)


def steps(*pairs):
    return {"steps": [{"name": n, "conclusion": c} for n, c in pairs]}


TIMED_OUT = steps((RUN_STEP, "success"), (CLASSIFY_STEP, "success"), (LOST_STEP, "failure"))
CUT_OFF = steps((RUN_STEP, "success"), (CLASSIFY_STEP, "skipped"), (LOST_STEP, "skipped"))
REVIEWED = steps((RUN_STEP, "success"), (CLASSIFY_STEP, "success"), (LOST_STEP, "skipped"))
INSTALL = steps(("Install OpenCode", "failure"), (LOST_STEP, "skipped"))
NEVER_RAN = steps(("Set up job", "success"), (RUN_STEP, "skipped"))
GATE = steps((GATE_STEP, "failure"))


def notes(*messages):
    return [{"annotation_level": "failure", "message": m} for m in messages]


FAILED = "OpenCode review failed:"
CLI_EXITED = f"{FAILED} the CLI exited 124 without completing the review."
REFUSED = f"{FAILED} the review states no verdict."
UNFINISHED = notes(CLI_EXITED, "Process completed with exit code 1.")


def lost(name="review / review", conclusion="failure", review=TIMED_OUT, path=OPENCODE,
         review_conclusion="failure", extra=(), gate=GATE, total=None, url=URL, said=UNFINISHED):
    job = "72" if name.endswith("require-review") else "71"
    jobs = [{"id": 71, "name": "review / review", "conclusion": review_conclusion},
            {"id": 72, "name": "review / require-review", "conclusion": "failure"},
            {"id": 74, "name": "review / notify", "conclusion": "success"}, *extra]
    answers = {
        "actions/runs/5": path and {"path": path},
        "actions/jobs/71": review,
        "actions/jobs/72": gate,
        "actions/jobs/73": INSTALL,
        "actions/jobs/75": TIMED_OUT,
        "check-runs/71/annotations?per_page=100": said,
        "check-runs/75/annotations?per_page=100": UNFINISHED,
        "actions/runs/5/jobs?filter=latest&per_page=100":
            {"jobs": jobs, "total_count": len(jobs) if total is None else total},
    }
    return check_lost(name, conclusion, url + job, answers.get)


def failed_job(job_id):
    return {"id": job_id, "name": "review / notify", "conclusion": "failure"}


GATE_NAME = "review / require-review"
WORKFLOWS = ".github/workflows/"

LOST = (
    ("a timed-out review", {}),
    ("an upper-case conclusion", {"conclusion": "FAILURE"}),
    ("a review cut off by a runner shutdown", {"review": CUT_OFF}),
    ("a review cancelled before any step", {"conclusion": "cancelled", "review": steps()}),
    ("a run that stopped early", {"said": notes(f"{FAILED} the run stopped before the CLI finished.")}),
    ("a run with no review text",
     {"said": notes(f"{FAILED} the agent exited successfully but produced no review.")}),
    ("a run of gha's own caller", {"path": WORKFLOWS + "opencode-review.yml"}),
    ("the gate of a lost review", {"name": GATE_NAME}),
    ("the gate of a cancelled review",
     {"name": GATE_NAME, "review_conclusion": "cancelled", "review": steps()}),
)
NOT_LOST = (
    ("a finished review that gha refused", {"said": notes(REFUSED)}),
    ("a refusal beside an unfinished headline", {"said": notes(CLI_EXITED, REFUSED)}),
    ("a headline with more after it", {"said": notes(CLI_EXITED + " But no.")}),
    ("a run that gives no reason", {"said": notes("Process completed with exit code 1.")}),
    ("a run whose annotations cannot be read", {"said": None}),
    ("a completed review", {"review": REVIEWED}),
    ("a completed review whose job was then cancelled", {"conclusion": "cancelled", "review": REVIEWED}),
    ("a review that failed at another step", {"review": INSTALL}),
    ("a job that never reached the review", {"review": NEVER_RAN}),
    ("a failed job with no steps", {"review": steps()}),
    ("an unreadable job", {"review": None}),
    ("a passing check", {"conclusion": "success"}),
    ("a check needing action", {"conclusion": "action_required"}),
    ("another job of the OpenCode workflow", {"name": "review / notify"}),
    ("another reviewer's workflow", {"path": WORKFLOWS + "gemini-code-review.yml"}),
    ("another workflow with opencode in its name", {"path": WORKFLOWS + "opencode-security-review.yml"}),
    ("a workflow in a directory named opencode", {"path": "opencode/workflows/validate.yml"}),
    ("an unreadable run", {"path": None}),
    ("a check that is not an Actions job", {"url": "https://ci.example/"}),
    ("the gate of a completed review", {"name": GATE_NAME, "review": REVIEWED}),
    ("the gate of a refused review", {"name": GATE_NAME, "said": notes(REFUSED)}),
    ("the gate that failed at another step", {"name": GATE_NAME, "gate": INSTALL}),
    ("the gate beside no failed review", {"name": GATE_NAME, "review_conclusion": "success"}),
    ("the gate beside an unfinished review", {"name": GATE_NAME, "review_conclusion": None}),
    ("the gate beside another failed job", {"name": GATE_NAME, "extra": [failed_job(73)]}),
    ("the gate beside another job that failed at a step of the same name",
     {"name": GATE_NAME, "extra": [failed_job(75)]}),
    ("the gate of a partly listed run", {"name": GATE_NAME, "total": 150}),
)


def main():
    for desc, case in LOST:
        check(f"{desc} is lost", lost(**case))
    for desc, case in NOT_LOST:
        check(f"{desc} is not lost", not lost(**case))
    print(f"{len(FAILURES)} failure(s)")
    sys.exit(1 if FAILURES else 0)


if __name__ == "__main__":
    main()
