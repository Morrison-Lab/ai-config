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


def check(desc, cond):
    print(("PASS" if cond else "FAIL"), desc)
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


CLI_EXITED = "OpenCode review failed: the CLI exited 124 without completing the review."
REFUSED = "OpenCode review failed: the review states no verdict."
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


def main():
    check("a timed-out review is lost", lost())
    check("an upper-case conclusion reads the same", lost(conclusion="FAILURE"))
    check("a review cut off by a runner shutdown is lost", lost(review=CUT_OFF))
    check("a review cancelled before any step is lost", lost(conclusion="cancelled", review=steps()))
    for headline in ("the run stopped before the CLI finished.",
                     "the agent exited successfully but produced no review.",
                     "the CLI exited 1 without completing the review."):
        check(f"a run that ended with {headline!r} is lost",
              lost(said=notes(f"OpenCode review failed: {headline}")))
    check("a finished review that gha refused is not lost", not lost(said=notes(REFUSED)))
    check("a refusal beside an unfinished headline is not lost",
          not lost(said=notes(CLI_EXITED, REFUSED)))
    check("a headline with more after it is not lost", not lost(said=notes(CLI_EXITED + " But no.")))
    check("a run that gives no reason is not lost",
          not lost(said=notes("Process completed with exit code 1.")))
    check("a run whose annotations cannot be read is not lost", not lost(said=None))
    check("a completed review is not lost", not lost(review=REVIEWED))
    check("a completed review whose job was then cancelled is not lost",
          not lost(conclusion="cancelled", review=REVIEWED))
    check("a review that failed at another step is not lost", not lost(review=INSTALL))
    check("a job that never reached the review is not lost", not lost(review=NEVER_RAN))
    check("a failed job with no steps is not lost", not lost(review=steps()))
    check("an unreadable job is not lost", not lost(review=None))
    check("a passing check is not lost", not lost(conclusion="success"))
    check("a check needing action is not lost", not lost(conclusion="action_required"))
    check("another job of the OpenCode workflow is not lost", not lost(name="review / notify"))
    check("another reviewer's workflow is not lost",
          not lost(path=".github/workflows/gemini-code-review.yml"))
    check("a run of gha's own caller is lost", lost(path=".github/workflows/opencode-review.yml"))
    check("another workflow with opencode in its name is not lost",
          not lost(path=".github/workflows/opencode-security-review.yml"))
    check("a directory named opencode does not make the workflow OpenCode's",
          not lost(path="opencode/workflows/validate.yml"))
    check("an unreadable run is not lost", not lost(path=None))
    check("a check that is not an Actions job is not lost", not lost(url="https://ci.example/"))

    gate = "review / require-review"
    check("the gate of a lost review is lost", lost(name=gate))
    check("the gate of a cancelled review is lost",
          lost(name=gate, review_conclusion="cancelled", review=steps()))
    check("the gate of a completed review is not lost", not lost(name=gate, review=REVIEWED))
    check("the gate that failed at another step is not lost", not lost(name=gate, gate=INSTALL))
    check("the gate beside no failed review is not lost",
          not lost(name=gate, review_conclusion="success"))
    check("the gate beside an unfinished review is not lost",
          not lost(name=gate, review_conclusion=None))
    check("the gate beside another failed job is not lost", not lost(
        name=gate, extra=[{"id": 73, "name": "review / notify", "conclusion": "failure"}]))
    check("the gate of a refused review is not lost", not lost(name=gate, said=notes(REFUSED)))
    check("the gate beside another job that failed at a step of the same name is not lost", not lost(
        name=gate, extra=[{"id": 75, "name": "review / notify", "conclusion": "failure"}]))
    check("the gate of a partly listed run is not lost", not lost(name=gate, total=150))

    print(f"{len(FAILURES)} failure(s)")
    sys.exit(1 if FAILURES else 0)


if __name__ == "__main__":
    main()
