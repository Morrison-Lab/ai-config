#!/usr/bin/env python3
"""Tests for hooks/no-idle-wait-on-stalled-ci.py; optional arg: hook path."""
import json
import os
import subprocess
import sys
import tempfile

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-idle-wait-on-stalled-ci.py")
POST = "mcp__hearthbot__post_message"
WAITS = "PR #12 is waiting on CI, which has been queued for two hours."
REFUSAL = "PreToolUse:Bash hook error: [hook: some-hook] refused"


def bash(command, result="ok", is_error=False, n=[0]):
    """Two transcript lines: a Bash tool_use and its tool_result."""
    n[0] += 1
    tid = f"t{n[0]}"
    use = {"message": {"content": [
        {"type": "tool_use", "id": tid, "name": "Bash", "input": {"command": command}}]}}
    res = {"message": {"content": [
        {"type": "tool_result", "tool_use_id": tid, "content": result, "is_error": is_error}]}}
    return [use, res]


def transcript(*calls):
    fh = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8")
    for call in calls:
        for line in call:
            fh.write(json.dumps(line) + "\n")
    fh.close()
    return fh.name


def run(text, calls=(), tool=POST, field="text", path=None):
    tpath = path if path is not None else transcript(*calls)
    payload = {"tool_name": tool, "tool_input": {field: text}, "transcript_path": tpath}
    p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                       capture_output=True, text=True, timeout=20)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else {}
    return out.get("permissionDecision") == "deny", out.get("permissionDecisionReason", "")


PUSH = bash("git push -u origin claude/x")
LOCAL = bash("python3 tools/run_local_checks.py")

CASES = [
    # The founding shape (2026-12-02): waiting on stalled CI with nothing run locally.
    ("wait on queued CI with no run denies", WAITS, [], True, {}),
    ("blocked on checks denies", "Blocked on checks for lds#3582.", [], True, {}),
    ("CI never started denies", "The pull_request CI never started on 336709a.", [], True, {}),
    ("runners backlogged denies", "The runners are backlogged, so I'll wait.", [], True, {}),
    ("message_coordinator is checked", WAITS, [], True,
     {"tool": "mcp__hearthbot__message_coordinator"}),
    ("a check two pushes back does not count", WAITS, [LOCAL, PUSH, PUSH], True, {}),
    ("two pushes with no check deny", WAITS, [PUSH, PUSH], True, {}),
    ("a refused check does not count", WAITS,
     [bash("python3 tools/run_local_checks.py", REFUSAL, True)], True, {}),
    ("a CI read is not a local check", WAITS,
     [bash("python3 scripts/check-pr-fully-clean.py 12 -R o/r")], True, {}),
    ("gh api with a check name is not a local check", WAITS,
     [bash("gh api repos/o/r/actions/workflows/check-typos.yml/runs")], True, {}),
    ("echo of a check name is not a check", WAITS, [bash("echo typos")], True, {}),
    ("ls of a test file is not a check", WAITS, [bash("ls hooks/test-x.py")], True, {}),
    ("a commit message is not a check", WAITS,
     [bash("git commit -m 'fix typos' && git push")], True, {}),
    ("a quoted operator is not a check", WAITS,
     [bash("echo 'done && python3 tools/run_local_checks.py'")], True, {}),
    ("an echoed bash -c is not a check", WAITS,
     [bash("echo \"bash -c 'python3 tools/run_local_checks.py'\"")], True, {}),
    ("a pragma inside code does not pass",
     WAITS + "\n\n```\n<!-- no-local-checks: the check needs a CI secret -->\n```", [], True, {}),
    ("a check name in a shell comment is not a check", WAITS,
     [bash("python3 -c 'print(1)' # tools/run_local_checks.py")], True, {}),
    ("a three-word pragma does not pass", WAITS + "\n<!-- no-local-checks: no repo here -->",
     [], True, {}),
    ("waiting on required checks denies", "Waiting on required checks for #12.", [], True, {}),
    ("checks not running reliably are not a stall",
     "The checks are not running reliably on this runner.", [], False, {}),
    ("blocked by CI denies", "The PR is blocked by CI.", [], True, {}),
    ("CI is pending denies", "CI is pending on the head.", [], True, {}),
    ("CI appears to be queued denies", "CI appears to be queued.", [], True, {}),
    ("checks not running denies", "The checks are still not running on the head.", [], True, {}),
    # Passes.
    ("a check before the only push passes", WAITS, [LOCAL, PUSH], False, {}),
    ("a check between the last two pushes passes", WAITS, [PUSH, LOCAL, PUSH], False, {}),
    ("a local check after the push passes", WAITS, [PUSH, PUSH, LOCAL], False, {}),
    ("a check chained after gh passes", WAITS,
     [PUSH, PUSH, bash("gh pr view 1 && python3 tools/run_local_checks.py")], False, {}),
    ("git -C push is a push", WAITS,
     [bash("git -C /r -c push.negotiate=true push -u origin b"), PUSH], True, {}),
    ("a check under env counts", WAITS,
     [bash("env FOO=1 python3 tools/run_local_checks.py")], False, {}),
    ("a check behind timeout options counts", WAITS,
     [bash("timeout -s KILL 900 python3 tools/run_local_checks.py")], False, {}),
    ("a check after timeout -- counts", WAITS,
     [bash("timeout 900 -- python3 tools/run_local_checks.py")], False, {}),
    ("not waiting on CI passes", "I am not waiting on CI; the next PR is up.", [], False, {}),
    ("no longer waiting for checks passes", "No longer waiting for checks.", [], False, {}),
    ("not currently waiting on CI passes", "I am not currently waiting on CI.", [], False, {}),
    ("a negation before another phrase does not cancel a wait",
     "Not done yet: waiting on CI, which is queued.", [], True, {}),
    ("git --git-dir push is a push", WAITS,
     [bash("git --git-dir /r/.git --work-tree /r push -u origin b"), PUSH], True, {}),
    ("a check under sudo counts", WAITS,
     [bash("sudo -u ci python3 tools/run_local_checks.py")], False, {}),
    ("a check under uv run counts", WAITS, [bash("uv run --with pyyaml pytest")], False, {}),
    ("a check after cd -P counts", WAITS,
     [bash("cd -P /repo && python3 tools/run_local_checks.py")], False, {}),
    ("not just waiting on CI still waits", "I am not just waiting on CI; it is queued.", [],
     True, {}),
    ("checks that have not started failing are not a stall",
     "The checks have not started failing since the fix.", [], False, {}),
    ("a check under python3.12 counts", WAITS,
     [bash("python3.12 tools/run_local_checks.py")], False, {}),
    ("a check script by absolute path counts", WAITS,
     [bash("/home/u/lds/tools/run_local_checks.py")], False, {}),
    ("an absolute-path echo is not a check", WAITS, [bash("/usr/bin/echo typos")], True, {}),
    ("a quoted check path counts", WAITS,
     [bash("python3 \"tools/run_local_checks.py\"")], False, {}),
    ("a check name in a python -c script is not a check", WAITS,
     [bash("python3 -c \"print('run_local_checks')\"")], True, {}),
    ("a quoted check path as python -c code is not a check", WAITS,
     [bash("python3 -c \"tools/run_local_checks.py\"")], True, {}),
    ("Rscript -e devtools::check() counts", WAITS,
     [bash("Rscript -e \"devtools::check()\"")], False, {}),
    ("Rscript -e lintr::lint() counts", WAITS,
     [bash("Rscript -e 'lintr::lint(\"a.qmd\")'")], False, {}),
    ("Rscript -e print() is not a check", WAITS,
     [bash("Rscript -e \"print('devtools')\"")], True, {}),
    ("a one-word python -c script is not a check", WAITS,
     [bash("python3 -c \"typos\"")], True, {}),
    ("an escaped quote does not end the masking", WAITS,
     [bash("echo \"a \\\" && python3 tools/run_local_checks.py \\\" b\"")], True, {}),
    ("a literal placeholder-like token does not crash the hook open", WAITS,
     [bash("echo __Q0__ && bash -c __Q0__")], True, {}),
    ("bash -e -c counts", WAITS,
     [bash("bash -e -o pipefail -c 'python3 tools/run_local_checks.py'")], False, {}),
    ("/usr/bin/git push is a push", WAITS,
     [LOCAL, bash("/usr/bin/git push -u origin b"), PUSH], True, {}),
    ("a backgrounded push is a push", WAITS,
     [LOCAL, bash("sleep 1 & git push -u origin b"), PUSH], True, {}),
    ("a check before a backgrounded command counts", WAITS,
     [bash("python3 tools/run_local_checks.py 2>&1 & wait")], False, {}),
    ("a check in a brace group counts", WAITS,
     [bash("{ python3 tools/run_local_checks.py; } 2>&1")], False, {}),
    ("no waiting on CI passes", "There is no waiting on CI right now.", [], False, {}),
    ("a script with test_ inside its name is not a check", WAITS,
     [bash("python3 generate_test_data.py")], True, {}),
    ("a script with check_ inside its name is not a check", WAITS,
     [bash("python3 scripts/spellcheck_report.py")], True, {}),
    ("tools/check_site.py counts", WAITS, [bash("python3 tools/check_site.py")], False, {}),
    ("make -C dir check counts", WAITS, [bash("make -C pkg check")], False, {}),
    ("npm --prefix pkg test counts", WAITS, [bash("npm --prefix pkg test")], False, {}),
    ("make -C test build is not a check", WAITS, [bash("make -C test build")], True, {}),
    ("npm run build is not a check", WAITS, [bash("npm run build")], True, {}),
    ("npm run lint counts", WAITS, [bash("npm run lint:md")], False, {}),
    ("cd -P alone is not a check", WAITS, [bash("cd -P tools/tests")], True, {}),
    ("a check behind env -u counts", WAITS,
     [bash("env -u FOO python3 tools/run_local_checks.py")], False, {}),
    ("a check inside bash -c counts", WAITS,
     [bash("bash -c 'python3 tools/run_local_checks.py'")], False, {}),
    ("a gh call in a check's arguments does not discount it", WAITS,
     [bash("python3 tools/run_local_checks.py --base $(gh api repos/o/r --jq .x)")], False, {}),
    ("a device_bash check counts", WAITS, [[
        {"message": {"content": [{"type": "tool_use", "id": "d1",
                                  "name": "mcp__remote-devices__device_bash",
                                  "input": {"command": "python3 tools/run_local_checks.py"}}]}},
        {"message": {"content": [{"type": "tool_result", "tool_use_id": "d1",
                                  "content": "ok"}]}}]], False, {}),
    ("a failing local check still counts", WAITS,
     [bash("python3 scripts/run-local-validation.py --changed", "1 failed", True)], False, {}),
    ("a check failing with Permission denied still counts", WAITS,
     [bash("python3 tools/run_local_checks.py", "open: Permission denied", True)], False, {}),
    ("checks down to one pass", "The failing checks are down to one.", [], False, {}),
    ("all green with nothing queued passes", "All checks are green, nothing queued.", [],
     False, {}),
    ("a past stall passes", "The pipelines were stuck earlier but now pass.", [], False, {}),
    ("a gha check script counts", WAITS,
     [bash("python3 ../gha/check-term-links/check-term-links.py")], False, {}),
    ("a render counts", WAITS, [bash("quarto render chapters/a.qmd --to html")], False, {}),
    ("a hook test counts", WAITS, [bash("python3 hooks/test-foo.py")], False, {}),
    ("the four-word pragma passes",
     WAITS + "\n<!-- no-local-checks: the check needs a CI secret -->", [], False, {}),
    ("CI that passed is not a stall", "CI passed on the head.", [], False, {}),
    ("CI that is running is not a stall", "CI is running on the new head.", [], False, {}),
    ("a fenced quote is not read", "Log:\n\n```\nwaiting on CI\n```", [], False, {}),
    ("a blockquote is not read", "> waiting on CI\n\nDone.", [], False, {}),
    ("a code span is not read", "The hook matches `waiting on CI`.", [], False, {}),
    ("another tool is not checked", WAITS, [], False, {"tool": "Bash"}),
    ("a missing transcript fails open", WAITS, [], False, {"path": "/nonexistent.jsonl"}),
]


def main():
    failed = 0
    for name, text, calls, want, kw in CASES:
        got, reason = run(text, calls, **kw)
        if got != want:
            failed += 1
            print(f"FAIL: {name}: denied={got}, want {want} {reason[:120]!r}")
    denied, reason = run(WAITS, [PUSH, PUSH])
    if not (denied and "since the push before your last one" in reason
            and "ai-config#6397" in reason
            and "waiting on CI" in reason):
        failed += 1
        print(f"FAIL: the reason names the phrase, the push and the issue: {reason!r}")
    denied, reason = run(WAITS, [PUSH])
    if not (denied and "since the session began" in reason):
        failed += 1
        print(f"FAIL: one push reads as since the session began: {reason!r}")
    p = subprocess.run([sys.executable, HOOK], input="not json",
                       capture_output=True, text=True, timeout=20)
    if p.returncode != 0 or p.stdout.strip():
        failed += 1
        print("FAIL: bad input must fail open")
    total = len(CASES) + 3
    print(f"{total - failed}/{total} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
