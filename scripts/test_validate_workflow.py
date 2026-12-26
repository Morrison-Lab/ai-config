#!/usr/bin/env python3
"""Pin the new-line-breaks job's pull_request gate in .github/workflows/validate.yml.

Morrison-Lab/ai-config#1730: on a push run the diff-scoped action skipped with
a warning and concluded success, which read as a pass. The fix is a job-level
`if:` plus a base-ref that names the PR base directly. Nothing else exercises
those two lines, so reverting either would leave every other suite green.

Morrison-Lab/ai-config#6428: pr-ci-watchdog.yml dispatches workflows with a
`pr_number`, so each one it lists must take that input and run on every PR, and
validate.yml must then also run the checks that diff the PR against its base.
"""
import re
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
    check("the job is gated on runs that name a pull request",
          job.get("if") == "github.event_name == 'pull_request' || inputs.pr_number",
          repr(job.get("if")))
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

checkouts = [st.get("with") or {} for j in doc["jobs"].values()
             for st in j.get("steps", []) if "actions/checkout" in str(st.get("uses", ""))]
# A PR ref here would run the PR's code in a run dispatched from the default
# branch, with that branch's cache.
check("every checkout takes the dispatched ref, never a PR's",
      bool(checkouts) and not any("ref" in w for w in checkouts), repr(checkouts))
names = [st.get("name", "") for st in (job or {}).get("steps", [])]
check("a dispatched run refuses a PR with another base before any diff",
      "Check that a dispatched run's PR targets the default branch" in names[:3], repr(names[:4]))

watchdog = yaml.safe_load((WORKFLOW.parent / "pr-ci-watchdog.yml").read_text(encoding="utf-8"))
listed = [w for w in re.split(r"[,\s]+", watchdog["jobs"]["watchdog"]["with"]["workflows"]) if w]
check("the watchdog lists validate.yml", "validate.yml" in listed, repr(listed))
for name in listed:
    # PyYAML reads the bare key `on` as True.
    on = yaml.safe_load((WORKFLOW.parent / name).read_text(encoding="utf-8"))[True]
    pull = on.get("pull_request", "absent")
    check(f"{name} runs on every pull request",
          pull != "absent" and not {"paths", "paths-ignore"} & set(pull or {}), repr(pull))
    check(f"{name} takes a pr_number when dispatched",
          "pr_number" in ((on.get("workflow_dispatch") or {}).get("inputs") or {}))

print(f"\n{passes} passed, {failures} failed")
sys.exit(1 if failures else 0)
