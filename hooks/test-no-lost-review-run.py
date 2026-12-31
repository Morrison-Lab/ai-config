#!/usr/bin/env python3
"""Tests for hooks/no-lost-review-run.py (ai-config#5699).

Run: python3 hooks/test-no-lost-review-run.py [hooks/no-lost-review-run.py]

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
    os.path.dirname(os.path.realpath(__file__)), "no-lost-review-run.py")

OLD, NEW, DONE, HAND, MERGED = "a" * 40, "b" * 40, "c" * 40, "d" * 40, "e" * 40
HEADS = {7: NEW, 8: DONE, 9: HAND, 14: MERGED}  # each PR's head now
CLOSED = {14}
CLAUDE, CHECKS = ".github/workflows/claude-review.yml", ".github/workflows/validate.yml"
PREVIEW = ".github/workflows/preview.yml"  # its name also ends in "review.yml"
# run: (workflow, event, status, the run's head, its PRs)
RUNS = {
    1: (CLAUDE, "pull_request", "in_progress", NEW, [7]),
    2: (CLAUDE, "pull_request", "in_progress", OLD, [7]),     # superseded head
    3: (CLAUDE, "pull_request", "completed", DONE, [8]),
    4: (CLAUDE, "workflow_dispatch", "queued", HAND, []),
    5: (CHECKS, "pull_request", "in_progress", NEW, [7]),
    6: (CLAUDE, "pull_request", "in_progress", OLD, []),      # a fork
    10: (CLAUDE + "@refs/heads/x", "pull_request", "pending", NEW, [7]),
    11: (CLAUDE, "workflow_dispatch", "completed", HAND, []),
    12: (PREVIEW, "pull_request", "in_progress", NEW, [7]),
    13: (CLAUDE, "pull_request", "in_progress", MERGED, [14]),
}
FAKE_GH = f"""#!{sys.executable}
import json, re, sys
HEADS, CLOSED, RUNS = {HEADS!r}, {CLOSED!r}, {RUNS!r}
if sys.argv[1] != "api" or len(sys.argv) != 3:
    sys.exit("unexpected call: " + " ".join(sys.argv[1:]))
path = re.sub(r"^repos/(o/r|[{{]owner[}}]/[{{]repo[}}])/", "", sys.argv[2])
def record(number):
    path, event, status, head, prs = RUNS[number]
    return {{"id": number, "path": path, "event": event, "status": status, "head_sha": head,
            "pull_requests": [{{"number": pr, "head": {{"sha": HEADS[pr]}}}} for pr in prs]}}
pull = re.fullmatch(r"pulls/(\\d+)", path)
run = re.fullmatch(r"actions/runs/(\\d+)", path)
runs = re.fullmatch(r"actions/workflows/([\\w.-]+)/runs[?]head_sha=(\\w+)&per_page=50", path)
if pull and int(pull.group(1)) in HEADS:
    number = int(pull.group(1))
    print(json.dumps({{"state": "closed" if number in CLOSED else "open", "head": {{"sha": HEADS[number]}}}}))
elif run and int(run.group(1)) in RUNS:
    print(json.dumps(record(int(run.group(1)))))
elif runs:
    print(json.dumps({{"workflow_runs": [record(n) for n, r in RUNS.items()
          if r[0].endswith("/" + runs.group(1)) and r[3] == runs.group(2)]}}))
else:
    sys.exit("HTTP 404")
"""


def bash(command):
    return {"tool_name": "Bash", "tool_input": {"command": command}}


def mcp(method, **fields):
    return {"tool_name": "mcp__github__actions_run_trigger",
            "tool_input": {"owner": "o", "repo": "r", "method": method, **fields}}


SECOND = "Run 1 of claude-review.yml is already reviewing #7 at its current head bbbbbbbb."
LAST = "Run 1 is reviewing #7 at its current head bbbbbbbb."
BY_HAND = "Run 4 is an unfinished review that was started by hand."
API = "gh api -X POST repos/o/r/actions/"
CASES = [
    # (name, payload, a phrase of the denial, or None when it must pass)
    ("dispatch", bash("gh workflow run claude-review.yml -R o/r -f pr_number=7"), SECOND),
    ("dispatch, fields first", bash("gh workflow run -f pr_number=7 --ref main claude-review.yml"), SECOND),
    ("dispatch, attached -f", bash("gh workflow run claude-review.yml -fpr_number=7"), SECOND),
    ("dispatch, --field=", bash("gh workflow run claude-review.yml --field=pr_number=7"), SECOND),
    ("dispatch, --raw-field", bash("gh workflow run claude-review.yml --raw-field pr-number=7"), SECOND),
    ("dispatch by path", bash("gh workflow run .github/workflows/claude-review.yml -f pr_number=7"), SECOND),
    ("REST dispatch", bash(API + "workflows/claude-review.yml/dispatches -f ref=main -f 'inputs[pr_number]=7'"), SECOND),
    ("dispatch inside bash -c", bash("bash -c 'gh workflow run claude-review.yml -f pr_number=7'"), SECOND),
    ("dispatch after a push", bash("git push && gh workflow run claude-review.yml -f pr_number=7"), SECOND),
    ("GH_REPO with a host", bash("GH_REPO=github.com/o/r gh workflow run claude-review.yml -f pr_number=7"), SECOND),
    ("MCP dispatch", mcp("run_workflow", workflow_id="claude-review.yml", ref="main", inputs={"pr_number": 7}), SECOND),
    ("MCP dispatch, pr-number", mcp("run_workflow", workflow_id="claude-review.yml", inputs={"pr-number": "7"}), SECOND),
    ("cancel", bash("gh run cancel 1 -R o/r"), LAST),
    ("cancel --force", bash("gh run cancel --force 1"), LAST),
    ("REST cancel", bash(API + "runs/1/cancel"), LAST),
    ("REST force-cancel", bash(API + "runs/1/force-cancel"), LAST),
    ("MCP cancel", mcp("cancel_workflow_run", run_id=1), LAST),
    ("cancel, path with a ref", bash("gh run cancel 10"), "Run 10 is reviewing #7"),
    ("cancel of a dispatched review", bash("gh run cancel 4 -R o/r"), BY_HAND),
    ("the second cancel of two", bash("gh run cancel 2; gh run cancel 1"), LAST),
    ("a denied call after an unreadable one", bash("gh run cancel 99; gh run cancel 1"), LAST),

    ("dispatch once the head's review is done", bash("gh workflow run claude-review.yml -f pr_number=8"), None),
    ("dispatch beside a dispatched run", bash("gh workflow run claude-review.yml -f pr_number=9"), None),
    ("dispatch of a workflow with no active run", bash("gh workflow run opencode-code-review.yml -f pr_number=7"), None),
    ("dispatch of a check workflow", bash("gh workflow run validate.yml -f pr_number=7"), None),
    ("dispatch of the preview", bash("gh workflow run preview.yml -f pr_number=7"), None),
    ("REST dispatch of the preview", bash(API + "workflows/preview.yml/dispatches -f 'inputs[pr_number]=7'"), None),
    ("cancel of a preview", bash("gh run cancel 12 -R o/r"), None),
    ("dispatch with no PR number", bash("gh workflow run claude-review.yml"), None),
    ("dispatch with the PR in a variable", bash("gh workflow run claude-review.yml -f pr_number=$PR"), None),
    ("the dispatch override", bash("ALLOW_REVIEW_RUN_CHANGE=1 gh workflow run claude-review.yml -f pr_number=7"), None),
    ("a dispatch only quoted", bash("echo 'gh workflow run claude-review.yml -f pr_number=7'"), None),
    ("listing the runs", bash("gh run list -w claude-review.yml"), None),
    ("viewing the workflow", bash("gh workflow view claude-review.yml"), None),
    ("cancel of a superseded head", bash("gh run cancel 2 -R o/r"), None),
    ("cancel of a finished review", bash("gh run cancel 3 -R o/r"), None),
    ("cancel of a finished dispatched review", bash("gh run cancel 11 -R o/r"), None),
    ("cancel of a check run", bash("gh run cancel 5 -R o/r"), None),
    ("cancel of a fork's run", bash("gh run cancel 6 -R o/r"), None),
    ("cancel when the PR is closed", bash("gh run cancel 13 -R o/r"), None),
    ("the cancel override", bash("ALLOW_REVIEW_RUN_CHANGE=1 gh run cancel 1 -R o/r"), None),
    ("the override inside bash -c", bash("bash -c 'ALLOW_REVIEW_RUN_CHANGE=1 gh run cancel 1 -R o/r'"), None),
    ("cancel with the id in a variable", bash("gh run cancel $ID"), None),
    ("cancel with no id", bash("gh run cancel"), None),
    ("reading the run", bash("gh api repos/o/r/actions/runs/1 # cancel"), None),
    ("MCP rerun", mcp("rerun_workflow_run", run_id=1), None),
    ("MCP dispatch of a check", mcp("run_workflow", workflow_id="validate.yml", inputs={"pr_number": 7}), None),
    ("MCP dispatch with no inputs", mcp("run_workflow", workflow_id="claude-review.yml"), None),
    ("another tool", {"tool_name": "Read", "tool_input": {"file_path": "cancel"}}, None),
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
            good = (out.get("permissionDecision") == "deny"
                    and phrase in out["permissionDecisionReason"]) if phrase else not out
            if not good or err:
                failures.append(f"{name}: {out} {err}")
        out, _ = run(bash("gh run cancel 99 -R o/r"), path)
        if "permissionDecision" in out or "cancel o/r 99 was not checked" not in out.get("additionalContext", ""):
            failures.append(f"a failed read must pass with a note: {out}")
        # With no repository named, gh reads it from the session's directory.
        write_fake_exe(tmp, "gh", f"#!{sys.executable}\nimport os, sys\nsys.exit('ran in ' + os.getcwd())\n")
        where = os.path.realpath(tmp)
        out, _ = run({**bash("gh run cancel 1"), "cwd": where}, path)
        if f"ran in {where}" not in out.get("additionalContext", ""):
            failures.append(f"the read must run in the session's directory: {out}")
    for failure in failures:
        print("FAIL", failure)
    total = len(CASES) + 2
    print(f"{total - len(failures)}/{total} correct")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
