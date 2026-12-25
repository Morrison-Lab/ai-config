#!/usr/bin/env python3
"""Pin the new-line-breaks job's pull_request gate in .github/workflows/validate.yml.

Morrison-Lab/ai-config#1730: on a push run the diff-scoped action skipped with
a warning and concluded success, which read as a pass. The fix is a job-level
`if:` plus a base-ref that names the PR base directly. Nothing else exercises
those two lines, so reverting either would leave every other suite green.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "validate.yml"

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover
    sys.exit("PyYAML is required: pip install pyyaml")

BASE = "origin/${{ github.base_ref || github.event.repository.default_branch }}"
passes = 0
failures = 0


def check(name, cond, extra=""):
    global passes, failures
    if cond:
        passes += 1
        print(f"PASS: {name}")
    else:
        failures += 1
        print(f"FAIL: {name} {extra}")


doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
job = (doc.get("jobs") or {}).get("new-line-breaks")
check("validate.yml has a new-line-breaks job", job is not None)
if job is not None:
    check("the job is gated on pull_request events",
          job.get("if") == "github.event_name == 'pull_request'", repr(job.get("if")))
    step = next((st for st in job.get("steps", []) if "check-new-line-breaks" in str(st.get("uses", ""))), None)
    check("the job calls the check-new-line-breaks action", step is not None)
    if step is not None:
        base_ref = str((step.get("with") or {}).get("base-ref", ""))
        # Not `pull_request.base.sha`, which lags the merge commit this job
        # checks out and so counts other PRs' lines as added (ai-config#7412).
        check("base-ref names the PR's base branch",
              base_ref.strip() == BASE, repr(base_ref))
    runs = [str(st.get("run", "")) for st in job.get("steps", [])]
    check("the job fails when the base branch was not fetched, before any step uses it",
          len(runs) > 1 and "git rev-parse --verify" in runs[1] and BASE in runs[1], repr(runs[:2]))
    stale = [st.get("name") for st in job.get("steps", [])
             if "pull_request.base.sha" in str(st.get("run", ""))]
    check("no step diffs against the event's base SHA", not stale, repr(stale))

print(f"\n{passes} passed, {failures} failed")
sys.exit(1 if failures else 0)
