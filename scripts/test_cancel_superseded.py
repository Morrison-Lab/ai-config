#!/usr/bin/env python3
"""Regression tests for cancel-superseded.py (ai-config#6693, #4889).

Offline: `main` takes its CLI runner as an argument, so canned answers stand
in for `gh api` and `glab api`, and the recorded calls show what would have
been cancelled.
"""
import importlib.util
import io
import sys
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

spec = importlib.util.spec_from_file_location("cancel_superseded", Path(__file__).parent / "cancel-superseded.py")
cs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cs)

passes = 0
failures = 0


def check(name, condition):
    global passes, failures
    if condition:
        print(f"PASS: {name}")
        passes += 1
    else:
        print(f"FAIL: {name}")
        failures += 1


def run(id_, wf, sha, status, at):
    return {"id": id_, "workflow_id": wf, "head_sha": sha, "status": status, "created_at": at, "name": f"wf{wf}"}


runs = [
    run(1, 10, "old", "in_progress", "2026-01-01T00:00:00Z"),
    run(2, 10, "new", "queued", "2026-01-02T00:00:00Z"),
    run(3, 20, "old", "queued", "2026-01-01T00:00:00Z"),
    run(4, 20, "new", "completed", "2026-01-02T00:00:00Z"),
    run(5, 30, "old", "in_progress", "2026-01-01T00:00:00Z"),
    run(6, 40, "new", "in_progress", "2026-01-02T00:00:00Z"),
    run(7, 40, "new", "queued", "2026-01-02T01:00:00Z"),
    run(8, 10, "older", "completed", "2026-01-01T00:00:00Z"),
]
ids = [r["id"] for r in cs.github_superseded(runs)]
check("an active run under a newer run of the same workflow on another SHA is superseded", 1 in ids)
check("superseded even when the newer run has already finished", 3 in ids)
check("a workflow with only one run is never superseded", 5 not in ids)
check("two runs on the same SHA (a re-run or second event) are both kept", 6 not in ids and 7 not in ids)
check("the newest run itself is kept", 2 not in ids)
check("a finished old run is not cancelled", 8 not in ids)
check("exactly the superseded runs", ids == [1, 3])

pipes = [
    {"id": 1, "status": "running", "created_at": "2026-01-01T00:00:00Z"},
    {"id": 2, "status": "pending", "created_at": "2026-01-03T00:00:00Z"},
    {"id": 3, "status": "success", "created_at": "2026-01-04T00:00:00Z"},
    {"id": 4, "status": "created", "created_at": "2026-01-02T00:00:00Z"},
]
check("GitLab: keep the newest active pipeline, cancel older active ones, ignore finished ones",
      [p["id"] for p in cs.gitlab_superseded(pipes)] == [4, 1])
check("GitLab: one active pipeline cancels nothing",
      cs.gitlab_superseded([{"id": 1, "status": "running", "created_at": "x"}]) == [])

check("GitLab path from https remote", cs.gitlab_project_from_url("https://gitlab.example.edu/grp/sub/proj.git") == "grp/sub/proj")
check("GitLab path from scp-style remote", cs.gitlab_project_from_url("git@gitlab.example.edu:grp/proj.git") == "grp/proj")

calls = []


def fake(argv):
    calls.append(argv)
    path = argv[-1]
    if "actions/runs?" in path:
        return {"workflow_runs": runs}
    if path.endswith("/cancel"):
        if "/runs/3/" in path:
            raise cs.CancelError("HTTP 409 already finished")
        return {}
    if "pipelines?" in path:
        return pipes
    raise cs.CancelError(f"unexpected {path}")


out = io.StringIO()
with redirect_stdout(out):
    code = cs.main(["--forge", "github", "-R", "o/r", "--branch", "feat"], api=fake)
check("preview: exit 0 and no cancel call made",
      code == 0 and not any(c[-1].endswith("/cancel") for c in calls))
check("preview names what it would cancel", "would cancel #1" in out.getvalue())

calls.clear()
out = io.StringIO()
with redirect_stdout(out):
    code = cs.main(["--forge", "github", "-R", "o/r", "--branch", "feat", "--execute"], api=fake)
posted = [c[-1] for c in calls if c[-1].endswith("/cancel")]
check("execute: cancels each superseded run by its id",
      posted == ["repos/o/r/actions/runs/1/cancel", "repos/o/r/actions/runs/3/cancel"])
check("execute: a failed cancel is reported and exits 1", code == 1 and "FAILED to cancel #3" in out.getvalue())

calls.clear()
with redirect_stdout(io.StringIO()):
    code = cs.main(["--forge", "gitlab", "-R", "grp/proj", "--branch", "feat", "--execute"], api=fake)
check("GitLab execute: URL-encoded project path and the right pipeline ids",
      [c[-1] for c in calls if c[-1].endswith("/cancel")]
      == ["projects/grp%2Fproj/pipelines/4/cancel", "projects/grp%2Fproj/pipelines/1/cancel"] and code == 0)


def broken(argv):
    raise cs.CancelError("HTTP 404")


with redirect_stdout(io.StringIO()):
    code = cs.main(["--forge", "github", "-R", "o/r", "--branch", "feat"], api=broken)
check("a failed listing exits 2, never 'nothing superseded'", code == 2)

print(f"\n{passes} passed, {failures} failed")
sys.exit(1 if failures else 0)
