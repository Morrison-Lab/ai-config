#!/usr/bin/env python3
"""Tests for hooks/no-stale-head-rerun.py (ai-config#7030).

Run: python3 hooks/test-no-stale-head-rerun.py [hooks/no-stale-head-rerun.py]

A stand-in `gh` answers from a small set of runs, so the tests stay offline.
"""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from shell_fixtures import write_fake_exe  # noqa: E402

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-stale-head-rerun.py")

OLD, NEW = "a" * 40, "b" * 40
# run: (event, the run's head, [(PR, the PR's head now)])
RUNS = {
    1: ("pull_request", OLD, [(7, NEW)]),
    2: ("pull_request", NEW, [(7, NEW)]),
    3: ("pull_request", OLD, []),                    # a fork, or a closed PR
    4: ("workflow_dispatch", OLD, [(7, NEW)]),
    5: ("push", OLD, [(7, NEW)]),
    6: ("pull_request_target", OLD, [(7, NEW)]),
    7: ("pull_request", OLD, [(7, NEW), (8, OLD)]),  # one of two PRs is still there
    8: ("pull_request_review", OLD, [(7, NEW)]),
}
JOBS = {11: 1, 12: 2}
FAKE_GH = f"""#!{sys.executable}
import json, re, sys
RUNS, JOBS = {RUNS!r}, {JOBS!r}
m = re.fullmatch(r"repos/(?:o/r|[{{]owner[}}]/[{{]repo[}}])/actions/(run|job)s/(\\d+)", sys.argv[2])
if sys.argv[1] != "api" or len(sys.argv) != 3 or not m:
    sys.exit("unexpected call: " + " ".join(sys.argv[1:]))
kind, number = m.group(1), int(m.group(2))
if number not in (RUNS if kind == "run" else JOBS):
    sys.exit("HTTP 404")
if kind == "job":
    print(json.dumps({{"run_id": JOBS[number]}}))
else:
    event, head, prs = RUNS[number]
    print(json.dumps({{"event": event, "head_sha": head, "pull_requests": [
        {{"number": n, "head": {{"sha": sha}}}} for n, sha in prs]}}))
"""


def bash(command):
    return {"tool_name": "Bash", "tool_input": {"command": command}}


def api(path):
    return bash(f"gh api -X POST repos/o/r/actions/{path}")


def mcp(method, run_id):
    return {"tool_name": "mcp__github__actions_run_trigger",
            "tool_input": {"owner": "o", "repo": "r", "method": method, "run_id": run_id}}


STALE = "Run 1 checked aaaaaaaa, which is no longer the head of its pull request: #7 (now at bbbbbbbb)."
CASES = [
    # (name, payload, a phrase of the denial, or None when it must pass)
    ("rerun of an old head", api("runs/1/rerun"), STALE),
    ("rerun-failed-jobs of an old head", api("runs/1/rerun-failed-jobs"), STALE),
    ("a job of an old head", api("jobs/11/rerun"), STALE),
    ("a leading slash", bash("gh api --method POST /repos/o/r/actions/runs/1/rerun"), STALE),
    ("gh run rerun", bash("gh run rerun 1 -R o/r"), STALE),
    ("gh run rerun, flags first", bash("gh run rerun --failed --repo=o/r 1"), STALE),
    ("gh run rerun -Ro/r", bash("gh run rerun -Ro/r 1 --debug"), STALE),
    ("gh run rerun with a host", bash("gh run rerun 1 -R github.com/o/r"), STALE),
    ("gh run rerun, no -R", bash("gh run rerun 1"), STALE),
    ("gh run rerun --job", bash("gh run rerun --job 11 -R o/r"), STALE),
    ("gh run rerun --job=", bash("gh run rerun --job=11 -R o/r"), STALE),
    ("gh run rerun -j", bash("gh run rerun -j 11 -R o/r"), STALE),
    ("gh run rerun -j11", bash("gh run rerun -j11 -R o/r"), STALE),
    ("gh run rerun -dR", bash("gh run rerun -dR o/r 1"), STALE),
    ("-R before the subcommand", bash("gh -R o/r run rerun 1"), STALE),
    ("-R inside the subcommand", bash("gh run -R o/r rerun 1"), STALE),
    ("GH_REPO", bash("GH_REPO=o/r gh run rerun 1"), STALE),
    ("a full path to gh", bash("/usr/bin/gh run rerun 1 -R o/r"), STALE),
    ("a full API address", bash("gh api -X POST https://api.github.com/repos/o/r/actions/runs/1/rerun"), STALE),
    ("under timeout", bash("timeout 60 gh run rerun 1 -R o/r"), STALE),
    ("gh api under timeout", bash("timeout 60 gh api -X POST repos/o/r/actions/runs/1/rerun"), STALE),
    ("under sudo -u", bash("sudo -u me gh run rerun 1 -R o/r"), STALE),
    ("after another command", bash("echo x && gh run rerun 1 -R o/r"), STALE),
    ("inside bash -c", bash("bash -c 'gh run rerun 1 -R o/r'"), STALE),
    ("the second rerun of two", bash("gh run rerun 2 -R o/r; gh run rerun 1 -R o/r"), STALE),
    ("an old head after an unreadable run", bash("gh run rerun 99 -R o/r; gh run rerun 1 -R o/r"), STALE),
    ("another variable set first", bash("GH_DEBUG=1 gh run rerun 1 -R o/r"), STALE),
    ("MCP rerun_failed_jobs", mcp("rerun_failed_jobs", 1), STALE),
    ("MCP rerun_workflow_run, id as text", mcp("rerun_workflow_run", "1"), STALE),
    ("a dispatched review of an old head", api("runs/4/rerun"), "Run 4 checked"),
    ("a review event on an old head", api("runs/8/rerun"), "Run 8 checked"),

    ("the current head", api("runs/2/rerun"), None),
    ("a job of the current head", api("jobs/12/rerun"), None),
    ("MCP, the current head", mcp("rerun_failed_jobs", 2), None),
    ("a run with no open PR", api("runs/3/rerun"), None),
    ("a push run", api("runs/5/rerun"), None),
    ("a pull_request_target run", api("runs/6/rerun"), None),
    ("one of two PRs still at the run's head", api("runs/7/rerun"), None),
    ("the override", bash("ALLOW_STALE_RERUN=1 gh run rerun 1 -R o/r"), None),
    ("the override inside bash -c", bash("bash -c 'ALLOW_STALE_RERUN=1 gh run rerun 1 -R o/r'"), None),
    ("the override under timeout", bash("ALLOW_STALE_RERUN=1 timeout 60 gh run rerun 1 -R o/r"), None),
    ("a workflow file given to gh run list", bash("gh run list -R o/r -w rerun"), None),
    ("reading the run", bash("gh api repos/o/r/actions/runs/1"), None),
    ("viewing the run", bash("gh run view 1 -R o/r"), None),
    ("a rerun only quoted", bash("echo 'gh run rerun 1 -R o/r'"), None),
    ("a run id in a variable", bash("gh run rerun $ID -R o/r"), None),
    # gh puts the argument into the API path as it is, so it refuses an address.
    ("a run's web address", bash("gh run rerun https://github.com/o/r/actions/runs/1 -R o/r"), None),
    ("no run id", bash("gh run rerun -R o/r"), None),
    ("a trailing --job", bash("gh run rerun --job"), None),
    ("MCP run_workflow", mcp("run_workflow", 1), None),
    ("MCP with no run id", mcp("rerun_failed_jobs", None), None),
    ("another tool", {"tool_name": "Read", "tool_input": {"file_path": "rerun"}}, None),
    ("no tool input", {"tool_name": "Bash"}, None),
]


def run(payload, path):
    p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                       capture_output=True, encoding="utf-8", errors="replace", timeout=30,
                       env={**os.environ, "PATH": path})
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else {}
    return out, p.stderr


def main():
    failures = []
    with tempfile.TemporaryDirectory() as tmp:
        write_fake_exe(tmp, "gh", FAKE_GH)
        path = tmp + os.pathsep + os.environ["PATH"]
        for name, payload, phrase in CASES:
            out, err = run(payload, path)
            reason = out.get("permissionDecisionReason", "")
            good = (out.get("permissionDecision") == "deny" and phrase in reason
                    and "{" not in reason) if phrase else not out
            if not good or err:
                failures.append(f"{name}: {out} {err}")
        out, _ = run(api("runs/99/rerun"), path)
        if "permissionDecision" in out or "run 99 was not checked" not in out.get("additionalContext", ""):
            failures.append(f"a failed read must pass with a note: {out}")
        # With no repository named, gh reads it from the session's directory.
        write_fake_exe(tmp, "gh", f"#!{sys.executable}\nimport os, sys\nsys.exit('ran in ' + os.getcwd())\n")
        where = os.path.realpath(tmp)
        out, _ = run({**bash("gh run rerun 1"), "cwd": where}, path)
        if f"ran in {where}" not in out.get("additionalContext", ""):
            failures.append(f"the read must run in the session's directory: {out}")
    for failure in failures:
        print("FAIL", failure)
    total = len(CASES) + 2
    print(f"{total - len(failures)}/{total} correct")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
