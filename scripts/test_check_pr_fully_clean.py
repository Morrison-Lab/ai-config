#!/usr/bin/env python3
"""Regression and unit tests for scripts/check-pr-fully-clean.py.

Tests:
1. CI check run status filtering (completed with success/neutral/skipped vs in_progress/failure).
2. Review comment parsing (clean verdict vs finding pattern matching).
3. Formal GitHub review parsing with empty top-level comments (state: CHANGES_REQUESTED vs APPROVED/COMMENTED).
4. Review prose containing modifier variations like "No major changes requested".
5. Robust handling of None author objects in review payloads.
"""
import base64
import contextlib
import importlib.util
import io
import json
import os
import tempfile
import re
import shlex
import time
import types
from unittest.mock import patch
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "checker", Path(__file__).parent / "check-pr-fully-clean.py"
)
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)

# Most fixtures here state a verdict in prose alone, to test how prose is read.
# A payload would decide each one before its prose is read, so the payload
# requirement (ai-config#4402) is off, and its own cases turn it back on.
LACKS_REQUIRED_PAYLOAD = checker._lacks_required_payload
checker._lacks_required_payload = lambda body, state, login: False


def clean_payload(sha):
    """The review-data comment of a clean review of *sha*."""
    return ("\n\n<!-- review-data:\n" + json.dumps(
        {"schema_version": "1.0", "commit_sha": sha, "verdict": "CLEAN", "findings": []})
        + "\n-->")


# Deliberately NOT Morrison-Lab/ai-config. A test run against this repo's own
# name passes under both the hardcoded and the parameterized version, so it
# would be vacuous -- the population holds no positive instance of the class it
# is supposed to catch (Morrison-Lab/ai-config#1243).
TEST_REPO = "octocat/example"
HARDCODED = "Morrison-Lab/ai-config"

passes = 0
failures = 0

# Backtick, built rather than typed: a doubled-backslash/backtick literal is
# not reliably preserved across every tool transport this repo is edited
# through (see CLAUDE.md, "Tool transport collapses doubled backslashes").
B = chr(96)


class CmdRecorder:
    """Stand in for run_cmd, recording every argv it is handed.

    The recorded argv is what makes the repo-threading testable at all: the
    defect was in which repository a command NAMED, which no return value
    reveals.
    """

    def __init__(self, result: str = "{}"):
        self.result = result
        self.calls = []

    def __call__(self, cmd):
        self.calls.append(list(cmd))
        return self.result

    @property
    def flat(self) -> str:
        return " ".join(" ".join(c) for c in self.calls)


seen_check_names = set()

def check(name: str, condition: bool):
    global passes, failures
    if name in seen_check_names:
        print(f"FAIL: duplicated check name: {name}")
        failures += 1
        return
    seen_check_names.add(name)
    if condition:
        print(f"PASS: {name}")
        passes += 1
    else:
        print(f"FAIL: {name}")
        failures += 1



# Compatibility wrappers for refactored check_ci_runs and check_review_comments
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.lib.proc_stub import make_proc, recording_run
from scripts.lib.pull_request import CheckRun, PullRequest, Review

original_check_ci_runs = checker.check_ci_runs
def wrapped_check_ci_runs(sha, repo, *args, comments=None, commit_date="",
        base_ref="", **kwargs):
    pr = PullRequest.__new__(PullRequest)
    pr.pr_num = "123"
    pr.repo = repo
    pr._fetcher = checker.run_cmd
    pr._data = {"headRefOid": sha, "comments": comments or [],
                "commits": [{"committedDate": commit_date}] if commit_date else [],
                "baseRefName": base_ref}
    pr._check_runs = None
    # These cases mock the check-runs reply for every command; the commit
    # statuses have cases of their own (ai-config#3106).
    with patch.object(checker, "_commit_status_issues", return_value=[]):
        return original_check_ci_runs(pr)

original_check_review_comments = checker.check_review_comments
def wrapped_check_review_comments(pr_num, sha, repo, review_decision="", branch="", quorum=1):
    pr = PullRequest.__new__(PullRequest)
    pr.pr_num = pr_num
    pr.repo = repo
    pr._fetcher = checker.run_cmd
    import json
    out = checker.run_cmd(["gh", "pr", "view", pr_num, "--repo", repo, "--json", "comments,reviews"])
    if isinstance(out, str):
        data = json.loads(out)
    else:
        data = {}
    data["headRefOid"] = sha
    data["reviewDecision"] = review_decision
    data["headRefName"] = branch
    pr._data = data
    pr._check_runs = None
    return original_check_review_comments(pr, quorum)

checker.check_ci_runs = wrapped_check_ci_runs
checker.check_review_comments = wrapped_check_review_comments


def _no_review_issue(is_draft, runs=(), comments=()):
    """`check_review_comments`' message when a PR has no usable automated review.

    Built directly rather than through the wrapper above, which does not carry
    `isDraft`. The two states produce the same absence and need opposite
    responses, so the message has to distinguish them (ai-config#3651).
    """
    pr = PullRequest.__new__(PullRequest)
    pr.pr_num, pr.repo = "3635", TEST_REPO
    pr._fetcher = checker.run_cmd
    pr._data = {"headRefOid": "sha123", "reviewDecision": "",
                "headRefName": "b", "comments": list(comments), "reviews": [],
                "isDraft": is_draft}
    pr._check_runs = [CheckRun({"name": n, "status": "completed" if c else "queued",
                                        "conclusion": c}) for n, c in runs]
    ok, issues = original_check_review_comments(pr, 1)
    assert not ok, "a PR with no review must never read clean"
    return " ".join(issues)


_draft_msg = _no_review_issue(True)
_ready_msg = _no_review_issue(False)
check("a DRAFT with no review says the workflow will not run on it",
      "DRAFT" in _draft_msg and "Mark it ready" in _draft_msg)
check("a READY PR with no review does not claim it is a draft",
      "DRAFT" not in _ready_msg and "No automated review" in _ready_msg)
check("a draft and a ready PR do not produce the identical no-review message",
      _draft_msg != _ready_msg)
_SKIPPED = [("review / claude-review", "skipped"), ("review / require-review", "skipped"),
            ("hook-tests", "success")]
check("a ready PR whose review checks were all skipped says to start one",
      "SKIPPED" in _no_review_issue(False, _SKIPPED))
check("one queued review check among skipped ones may still deliver",
      "SKIPPED" not in _no_review_issue(False, _SKIPPED + [("OpenCode / review", None)]))
check("a skipped check that is not a review says nothing about the review",
      "SKIPPED" not in _no_review_issue(False, [("hook-tests", "skipped")]))
_FAILED_REVIEW = [("review / claude-review", "success"), ("review / require-review", "failure")]
check("review checks that all finished with no review say to start one (#8025)",
      "has finished" in _no_review_issue(False, _FAILED_REVIEW)
      and "start one now" in _no_review_issue(False, _FAILED_REVIEW))
check("an unfinished review check among finished ones may still deliver (#8025)",
      "start one" not in _no_review_issue(False, _FAILED_REVIEW + [("OpenCode / review", None)]))
check("an unfinished check that is not a review does not hide the message (#8025)",
      "start one now" in _no_review_issue(False, _FAILED_REVIEW + [("hook-tests", None)]))
check("one skipped and one failed review check are not all skipped (#8025)",
      "has finished" in _no_review_issue(
          False, [("review / claude-review", "skipped"), ("review / require-review", "failure")]))
check("the hint sends the reader to look for a run on the default branch (#8025)",
      "default branch" in _no_review_issue(False, _FAILED_REVIEW))
check("the hint gives the limits on a new run (#8025)",
      "unless your next step is a push" in _no_review_issue(False, _FAILED_REVIEW))
check("dependency-review is not a review of the PR (#8025)",
      "start one now" not in _no_review_issue(False, [("dependency-review", "success")]))
_OLD_HEAD_REVIEW = {
    "body": "**Claude finished review**\n\n### Findings\nNone.\n\n### Verdict\n\n"
            f"**Ready for merge**\n\nReviewed commit: {'b' * 40}",
    "author": {"login": "github-actions[bot]"}, "createdAt": "2027-01-01T00:00:00Z",
    "authorAssociation": "NONE"}
_NO_VERDICT_AT_HEAD = dict(
    _OLD_HEAD_REVIEW, body="**Claude finished review**\n\nI read the diff at sha123.",
    createdAt="2027-01-01T01:00:00Z")
_old_head_msg = _no_review_issue(False, _FAILED_REVIEW, [_OLD_HEAD_REVIEW])
check("a review of an older head only says to start one (#8025)",
      "No review comment has been posted" in _old_head_msg and "start one now" in _old_head_msg)
_no_verdict_msg = _no_review_issue(False, _FAILED_REVIEW, [_NO_VERDICT_AT_HEAD])
check("a review of the head with no verdict says to start one (#8025)",
      "No valid clean review" in _no_verdict_msg and "start one now" in _no_verdict_msg)
for _name, _comments in (("an older review", [_OLD_HEAD_REVIEW]),
                         ("no verdict", [_NO_VERDICT_AT_HEAD])):
    check(f"a draft with {_name} is not told to start a review (#8025)",
          "start one now" not in _no_review_issue(True, _FAILED_REVIEW, _comments))
check("a ready PR with no review check at all is not called skipped",
      "SKIPPED" not in _ready_msg)

def best_of_three(fn, *args):
    """Fastest of three runs, with the last return value.

    A timing check is about complexity, not about how busy the machine
    is, so a single sample makes it flaky: one of these failed under
    contention at 6.7x headroom while measuring 0.148s standalone.
    Taking the minimum keeps the threshold tight enough to catch a
    quadratic -- which misses by orders of magnitude, not by noise --
    without failing on a loaded runner.
    """
    best = None
    value = None
    for _ in range(3):
        start = time.time()
        value = fn(*args)
        elapsed = time.time() - start
        if best is None or elapsed < best:
            best = elapsed
    return best, value


def _actions_env(**overrides):
    """os.environ with every variable the own-job lookup reads replaced.

    Starts from a copy with those variables removed, so a test run that
    itself executes inside GitHub Actions (validate.yml) cannot leak the
    real runner's identity into a case that expects none.
    """
    keys = ("GITHUB_ACTIONS", "GITHUB_REPOSITORY", "GITHUB_RUN_ID",
            "GITHUB_RUN_ATTEMPT", "RUNNER_NAME")
    env = {k: v for k, v in os.environ.items() if k not in keys}
    env.update(overrides)
    return env


def _test_own_actions_job():
    """The caller's own Actions job is a NOTE, never a pass (ai-config#4521).

    Measured on Morrison-Lab/rme#1322: run inside `review / claude-review`,
    the checker blocked on that same job's `in_progress`, so the reviewer
    posted NOT_CLEAN every round.
    """
    run_url = "https://github.com/octocat/example/actions/runs/555"
    in_actions = dict(GITHUB_ACTIONS="true", GITHUB_REPOSITORY=TEST_REPO,
                      GITHUB_RUN_ID="555", GITHUB_RUN_ATTEMPT="2",
                      RUNNER_NAME="GitHub Actions 7")
    check_runs = json.dumps({"check_runs": [
        {"name": "review / claude-review", "status": "in_progress",
         "conclusion": None, "html_url": f"{run_url}/job/9001"},
        {"name": "review / sibling", "status": "in_progress",
         "conclusion": None, "html_url": f"{run_url}/job/9002"},
        {"name": "build", "status": "completed", "conclusion": "success",
         "html_url": "https://github.com/octocat/example/actions/runs/1/job/1"},
    ]})
    jobs = {"jobs": [
        {"id": 9001, "runner_name": "GitHub Actions 7", "status": "in_progress"},
        {"id": 9002, "runner_name": "GitHub Actions 8", "status": "in_progress"},
    ]}

    def router(jobs_payload):
        calls = []

        def route(cmd):
            calls.append(" ".join(cmd))
            if "/jobs" in cmd[-1]:
                if isinstance(jobs_payload, Exception):
                    raise jobs_payload
                return json.dumps(jobs_payload)
            if "check-runs" in cmd[-1]:
                return check_runs
            return "{}"
        return route, calls

    def reset():
        checker._OWN_JOB_CACHE.clear()
        checker._OWN_JOB_ON_HEAD.clear()

    def score(env, jobs_payload=jobs, runs=None):
        reset()
        route, calls = router(jobs_payload)

        def routed(c):
            if runs is not None and "check-runs" in c[-1]:
                calls.append(" ".join(c))
                return runs
            return route(c)

        with patch.dict(os.environ, env, clear=True), \
                patch.object(checker, "run_cmd", side_effect=routed):
            ok, issues = checker.check_ci_runs("sha123", TEST_REPO)
        on_head = TEST_REPO in checker._OWN_JOB_ON_HEAD
        reset()
        return ok, issues, calls, on_head

    def blocking(issues):
        return [i for i in issues if not i.startswith("NOTE: ")]

    def lookup_notes(issues):
        return [i for i in issues if i.startswith("NOTE: running inside GitHub Actions")]

    ok, issues, calls, on_head = score(_actions_env(**in_actions))
    check("own Actions job in progress is a NOTE, not a blocker (#4521)",
          any(i.startswith("NOTE: check run 'review / claude-review'")
              and "#4521" in i for i in issues)
          and not any("claude-review" in i for i in blocking(issues)))
    check("a sibling job in the caller's own run still blocks (#4521)",
          not ok and blocking(issues)
          == ["Check run 'review / sibling' is still in status 'in_progress'"])
    check("the jobs lookup names the run attempt from GITHUB_RUN_ATTEMPT",
          any("actions/runs/555/attempts/2/jobs" in c for c in calls))
    check("matching the own job on the head records it for main()'s note",
          on_head and not lookup_notes(issues))

    _, _, calls, _ = score(_actions_env(**dict(in_actions, GITHUB_RUN_ATTEMPT="")))
    check("an empty GITHUB_RUN_ATTEMPT falls back to attempt 1",
          any("actions/runs/555/attempts/1/jobs" in c for c in calls))

    only_own = json.dumps({"check_runs": [
        {"name": "review / claude-review", "status": "in_progress",
         "conclusion": None, "html_url": f"{run_url}/job/9001"}]})
    ok, issues, _, _ = score(_actions_env(**in_actions), runs=only_own)
    check("check_ci_runs returns ok when the only open run is the caller's own",
          ok and len(issues) == 1 and issues[0].startswith("NOTE: "))

    failed_own = json.dumps({"check_runs": [
        {"name": "review / claude-review", "status": "completed",
         "conclusion": "failure", "html_url": f"{run_url}/job/9001"}]})
    ok, issues, _, on_head = score(_actions_env(**in_actions), runs=failed_own)
    check("a completed failure of the caller's own job still blocks",
          not ok and not on_head and blocking(issues) == [
              "Check run 'review / claude-review' completed with conclusion 'failure'"])

    copilot_failed = json.dumps({"check_runs": [
        {"name": "copilot-pull-request-reviewer", "status": "completed",
         "conclusion": "failure", "html_url": f"{run_url}/job/9002"}]})
    def copilot_score(job_payload, out_of_quota):
        def routed(c):
            if "check-runs" in c[-1]:
                return copilot_failed
            if "actions/jobs/9002" in c[-1]:
                if isinstance(job_payload, Exception):
                    raise job_payload
                return json.dumps(job_payload)
            return "{}"
        reset()
        with patch.dict(os.environ, _actions_env(), clear=True), \
                patch.object(checker, "_OUT_OF_QUOTA", out_of_quota), \
                patch.object(checker, "run_cmd", side_effect=routed):
            ok, issues = checker.check_ci_runs("sha123", TEST_REPO)
        reset()
        return ok, issues

    agent_job = {"steps": [
        {"name": "Set up job", "conclusion": "success"},
        {"name": "Processing Request", "conclusion": "failure"}]}
    other_job = {"steps": [
        {"name": "Set up job", "conclusion": "failure"},
        {"name": "Processing Request", "conclusion": "skipped"}]}
    ok, issues = copilot_score(agent_job, set())
    check("a failed Copilot agent step blocks without --reviewer-out-of-quota (#6414)",
          not ok and len(blocking(issues)) == 1)
    ok, issues = copilot_score(agent_job, {"copilot"})
    check("a failed Copilot agent step is a NOTE with copilot out of quota (#6414)",
          ok and any("#6414" in i for i in issues) and not blocking(issues))
    ok, issues = copilot_score(other_job, {"copilot"})
    check("a Copilot run failing in another step still blocks (#6414)",
          not ok and len(blocking(issues)) == 1)
    ok, issues = copilot_score(RuntimeError("no logs"), {"copilot"})
    check("an unreadable Copilot job still blocks (#6414)",
          not ok and len(blocking(issues)) == 1)
    ok, issues = copilot_score({}, {"copilot"})
    check("a Copilot job with no step list still blocks (#6414)",
          not ok and len(blocking(issues)) == 1)

    # The user's waiver of one failed check run or one reviewer, by name
    # (ai-config#5046, #5566).
    waived_runs = json.dumps({"check_runs": [
        {"id": 40, "name": "lint", "status": "completed", "conclusion": "success"},
        {"id": 41, "name": "validate (macos)", "status": "completed", "conclusion": "failure"},
        {"id": 42, "name": "build", "status": "completed", "conclusion": "failure"},
        {"id": 43, "name": "build", "status": "completed", "conclusion": "failure"},
        {"id": 44, "name": "validate", "status": "completed", "conclusion": "failure"},
        {"id": 45, "name": "relay:kimi-k3", "status": "completed", "conclusion": "failure"}]})

    def waived_main(*argv, failing=(41,), comments=()):
        runs = json.loads(waived_runs)
        runs["check_runs"] = [r for r in runs["check_runs"] if r["id"] in (40, *failing)]
        reset()
        for held in (checker._WAIVED_REVIEWERS, checker._WAIVED_RUNS, checker._WAIVED,
                     checker._REVIEWERS_SEEN):
            held.clear()
        pr = PullRequest.__new__(PullRequest)
        pr.pr_num, pr.repo = "5", TEST_REPO
        pr._fetcher = lambda c: checker.run_cmd(c)
        pr._data = {"headRefOid": "a" * 40, "headRefName": "b", "state": "OPEN",
                    "reviewDecision": "", "comments": list(comments), "reviews": []}
        pr._check_runs = None
        out = io.StringIO()
        quiet = {name: (True, []) for name in (
            "check_review_threads", "check_maintainer_feedback", "check_copilot_suppressed",
            "check_review_suggestions", "check_preview_reports",
            "check_base_drift", "check_required_checks", "check_section_links",
            "check_preview_deployed", "check_merge_blockers")}
        quiet["same_issue_pr_notes"] = []
        with contextlib.ExitStack() as stack:
            for name, value in quiet.items():
                stack.enter_context(patch.object(checker, name, return_value=value))
            stack.enter_context(patch.object(
                checker, "check_review_comments",
                *([original_check_review_comments] if comments else []),
                **({} if comments else {"return_value": (True, [])})))
            stack.enter_context(patch.object(checker, "check_ci_runs", original_check_ci_runs))
            stack.enter_context(patch.object(checker, "_commit_status_issues", return_value=[]))
            stack.enter_context(patch.dict(os.environ, _actions_env(CLAUDE_CODE_REMOTE=""), clear=True))
            stack.enter_context(patch.object(checker, "get_pr_info", return_value=pr))
            stack.enter_context(patch.object(checker, "resolve_repo", return_value=TEST_REPO))
            stack.enter_context(patch.object(checker, "_commit_activity", return_value=None))
            stack.enter_context(patch.object(
                checker, "run_cmd",
                side_effect=lambda c: json.dumps(runs) if "check-runs" in c[-1] else "{}"))
            stack.enter_context(patch.object(sys, "argv", ["checker", "5", "-R", TEST_REPO, *argv]))
            stack.enter_context(contextlib.redirect_stdout(out))
            try:
                checker.main()
                code = 0
            except SystemExit as exc:
                code = exc.code
        for held in (checker._WAIVED_REVIEWERS, checker._WAIVED_RUNS, checker._WAIVED):
            held.clear()
        reset()
        return code, out.getvalue()

    words = ("--waiver-words", "waive validate (macos) on PR 5")
    code, text = waived_main("--waive-check-run", "41", *words)
    check("a waived check run passes with its own exit code and line (#5566)",
          code == checker.WAIVED_EXIT and f"CLEAN EXCEPT WAIVED on HEAD {'a' * 40}" in text
          and "validate (macos)" in text and "FULLY CLEAN" not in text)
    code, text = waived_main("--waive-check-run", "41", *words, failing=(41, 42))
    check("a waiver covers the named run and no other (#5566)",
          code == 1 and "'build'" in text and "EXCEPT WAIVED" not in text)
    code, text = waived_main("--waive-check-run", "41", "--waiver-words", "go ahead")
    check("words that do not name the run waive nothing (#5566)",
          code == 1 and "does not name the check run" in text)
    code, text = waived_main("--waive-check-run", "42", "--waiver-words",
                             "waive preview-build-docs", failing=(42,))
    check("a name inside a longer one is not named (#5566)", code == 1)
    code, text = waived_main("--waive-check-run", "41", "--waive-check-run", "44",
                             *words, failing=(41, 44))
    check("naming one check does not name another inside it (#5566)",
          code == 1 and "does not name the check run 'validate' (44)" in text
          and "'validate (macos)'" in text)
    code, text = waived_main("--waive-check-run", "41", "--waive-check-run", "44",
                             "--waiver-words", "waive validate and validate (macos)",
                             failing=(41, 44))
    check("naming both checks waives both (#5566)", code == checker.WAIVED_EXIT)
    code, text = waived_main("--waive-check-run", "42", "--waive-check-run", "43",
                             "--waiver-words", "waive build", failing=(42, 43))
    check("a name two failed runs share does not say which is waived (#5566)",
          code == 1 and "2 failed runs share it" in text)
    code, text = waived_main("--waive-check-run", "42", "--waive-check-run", "43",
                             "--waiver-words", "waive builds 42 and 43", failing=(42, 43))
    check("ids tell two runs of one name apart (#5566)", code == checker.WAIVED_EXIT)
    code, text = waived_main("--waive-check-run", "99", "--waiver-words", "waive 99", failing=())
    check("a waiver for a run not on this head blocks (#5566)",
          code == 1 and "no failed check run with that id" in text)
    code, text = waived_main("--waive-check-run", "41", "--mwr", *words)
    check("a waiver cannot be combined with --mwr", code == checker.USAGE_EXIT)

    def bot_comment(body, login, when):
        return {"body": body, "author": {"login": login}, "createdAt": when,
                "authorAssociation": "NONE"}

    copilot_no = bot_comment("### Verdict\n\n**Needs more work.**",
                             "copilot-pull-request-reviewer[bot]", "2026-12-01T00:00:00Z")
    claude_yes = bot_comment(
        "**Claude finished review**\n\n### Findings\nNone.\n\n### Verdict\n\n"
        f"**Ready for merge**\n\nReviewed commit: {'a' * 40}", "github-actions[bot]",
        "2026-12-02T00:00:00Z")
    name = checker._reviewer_identity(copilot_no["body"], copilot_no["author"]["login"])
    both = (copilot_no, claude_yes)
    code, text = waived_main(failing=(), comments=both)
    check("a standing not-clean reviewer blocks without a waiver (#5046)",
          code == 1 and name in text)
    code, text = waived_main("--waive-reviewer", name, "--waiver-words", "go ahead",
                             failing=(), comments=both)
    check("words that do not name the reviewer waive nothing (#5046)",
          code == 1 and "does not name the reviewer" in text)
    say = ("--waiver-words", f"merge PR 5 without {name}")
    code, text = waived_main("--waive-reviewer", name, *say, failing=(), comments=both)
    check("a waived reviewer no longer blocks (#5046)",
          code == checker.WAIVED_EXIT and f"reviewer {name.lower()}" in text)
    code, text = waived_main("--waive-reviewer", name, *say, failing=(), comments=(copilot_no,))
    check("a waived reviewer leaves the quorum to the others (#5046)",
          code == 1 and "No automated review" in text)
    code, text = waived_main("--waive-reviewer", "nobody", "--waiver-words", "waive nobody",
                             failing=(), comments=(claude_yes,))
    check("a waiver for an unknown reviewer blocks (#5046)",
          code == 1 and "no verdict from a bot or relayed reviewer" in text)
    human_no = dict(bot_comment("### Verdict\n\n**Needs more work.**", "octo", "2026-12-01T00:00:00Z"),
                    authorAssociation="MEMBER")
    code, text = waived_main("--waive-reviewer", "octo", "--waiver-words", "waive octo",
                             failing=(), comments=(human_no, claude_yes))
    check("a person's objection cannot be waived as a reviewer (#5046)",
          code == 1 and "from octo" in text and "WAIVED by the user" not in text)

    marked_no = dict(bot_comment("Verdict: Block. This deletes user data.", "octo",
                                 "2026-12-01T00:00:00Z"), authorAssociation="MEMBER")
    marker = checker._reviewer_identity(marked_no["body"], "octo")
    code, text = waived_main("--waive-reviewer", marker, "--waiver-words", f"waive {marker}",
                             failing=(), comments=(marked_no, claude_yes))
    check("a person's objection stands under a reviewer's marker too (#5046)",
          marker != "octo" and code == 1 and "WAIVED by the user" not in text)

    relay_no = bot_comment(
        "Cross-model review by OpenCode, model `kimi-k3`\n\n### Verdict\n\n"
        "**Needs more work.**\n\n_Posted by Claude Code (AI agent) --- not written by a human._",
        "d-morrison", "2026-12-01T00:00:00Z")
    relay = checker._reviewer_identity(relay_no["body"], "d-morrison")
    for role, expected in (("OWNER", checker.WAIVED_EXIT), ("NONE", 1)):
        code, text = waived_main("--waive-reviewer", relay, "--waiver-words", f"waive {relay}",
                                 failing=(), comments=(dict(relay_no, authorAssociation=role),
                                                       claude_yes))
        check(f"a relayed review posted with role {role} exits {expected} (#5046)",
              checker._is_relay_identity(relay) and code == expected)
    longer = relay_no["body"].replace("`kimi-k3`", "`kimi-k3:480b`")
    code, text = waived_main(
        "--waive-reviewer", relay, "--waive-reviewer", f"{relay}:480b",
        "--waiver-words", f"waive {relay}:480b", failing=(),
        comments=(dict(relay_no, authorAssociation="OWNER"),
                  dict(relay_no, authorAssociation="OWNER", body=longer), claude_yes))
    check("naming one reviewer does not name another inside it (#5046)",
          code == 1 and f"does not name the reviewer {relay}\n" in text + "\n"
          and f"does not name the reviewer {relay}:480b" not in text)
    for flags in (("--waive-check-run", "45"), ()):
        code, text = waived_main(
            "--waive-reviewer", relay, *flags, "--waiver-words", f"waive {relay}",
            failing=(45,), comments=(dict(relay_no, authorAssociation="OWNER"), claude_yes))
        check(f"one name never waives a reviewer and a check that share it, flags {flags} (#5046)",
              relay == "relay:kimi-k3" and code == 1
              and ("is both a waived reviewer" in text) == bool(flags))
    check("a model's name is not named by a longer version of it (#5046)",
          not checker._names(f"waive {relay}.1", relay) and checker._names(f"waive {relay}.", relay))

    # OpenCode review lost to an outage (ai-config#6976): run 777 holds the
    # review job 9101 and the require-review gate 9102.
    oc_url = "https://github.com/Morrison-Lab/x/actions/runs/777"
    oc_runs = json.dumps({"check_runs": [
        {"name": "review / review", "status": "completed", "conclusion": "failure",
         "html_url": f"{oc_url}/job/9101"},
        {"name": "review / require-review", "status": "completed", "conclusion": "failure",
         "html_url": f"{oc_url}/job/9102"}]})
    lost = {"steps": [
        {"name": "Run OpenCode review", "conclusion": "success"},
        {"name": "Fail the check unless the review completed", "conclusion": "failure"}]}
    broken = {"steps": [
        {"name": "Install OpenCode", "conclusion": "failure"},
        {"name": "Fail the check unless the review completed", "conclusion": "skipped"}]}
    gate = {"steps": [{"name": "Assert OpenCode review succeeded", "conclusion": "failure"}]}

    two_jobs = json.dumps({"jobs": [
        {"id": 9101, "conclusion": "failure"},
        {"id": 9102, "conclusion": "failure"}]})

    def opencode_score(review_job, out_of_quota, run_jobs=two_jobs, runs=None):
        def routed(c):
            if "check-runs" in c[-1]:
                return runs or oc_runs
            if "actions/jobs/9101" in c[-1]:
                return json.dumps(review_job)
            if "actions/jobs/9102" in c[-1]:
                return json.dumps(gate)
            if "actions/jobs/9103" in c[-1]:
                return json.dumps(broken)
            if "actions/runs/777/jobs" in c[-1]:
                return run_jobs
            return "{}"
        reset()
        with patch.dict(os.environ, _actions_env(), clear=True), \
                patch.object(checker, "_OUT_OF_QUOTA", out_of_quota), \
                patch.object(checker, "run_cmd", side_effect=routed):
            ok, issues = checker.check_ci_runs("sha123", TEST_REPO)
        reset()
        return ok, issues

    ok, issues = opencode_score(lost, set())
    check("a lost OpenCode review blocks without --reviewer-out-of-quota (#6976)",
          not ok and len(blocking(issues)) == 2)
    ok, issues = opencode_score(lost, {"opencode"})
    check("a lost OpenCode review and its gate are NOTEs with opencode out of quota (#6976)",
          ok and sum("#6976" in i for i in issues) == 2 and not blocking(issues))
    ok, issues = opencode_score(broken, {"opencode"})
    check("an OpenCode run failing in another step still blocks, gate included (#6976)",
          not ok and len(blocking(issues)) == 2)
    ok, issues = opencode_score(lost, {"copilot"})
    check("a lost OpenCode review still blocks when only copilot is out of quota (#6976)",
          not ok and len(blocking(issues)) == 2)
    ok, issues = opencode_score(lost, {"opencode"}, run_jobs="not json")
    check("the OpenCode gate still blocks when its run's jobs cannot be listed (#6976)",
          not ok and len(blocking(issues)) == 1
          and "require-review" in blocking(issues)[0])
    sibling = json.dumps({"jobs": [
        {"id": 9101, "conclusion": "failure"},
        {"id": 9102, "conclusion": "failure"},
        {"id": 9103, "conclusion": "failure"}]})
    ok, issues = opencode_score(lost, {"opencode"}, run_jobs=sibling)
    check("the OpenCode gate still blocks beside an unrelated failed job (#6976)",
          not ok and len(blocking(issues)) == 1
          and "require-review" in blocking(issues)[0])
    renamed = json.dumps({"check_runs": [
        {"name": "lint / check", "status": "completed", "conclusion": "failure",
         "html_url": f"{oc_url}/job/9101"}]})
    ok, issues = opencode_score(lost, {"opencode"}, runs=renamed)
    check("a non-OpenCode check reusing the lost-review step name still blocks (#6976)",
          not ok and len(blocking(issues)) == 1)

    ok, issues, calls, on_head = score(_actions_env())
    check("outside GitHub Actions the in-progress review job still blocks",
          not ok and len(blocking(issues)) == 2 and not on_head
          and not any("/jobs" in c for c in calls))
    check("outside GitHub Actions no own-job lookup note is printed",
          not lookup_notes(issues))

    ok, issues, calls, _ = score(_actions_env(
        **dict(in_actions, GITHUB_REPOSITORY="someone/else")))
    check("an Actions run in a different repo does not exempt the PR's check run",
          not ok and len(blocking(issues)) == 2 and not lookup_notes(issues)
          and not any("/jobs" in c for c in calls))

    ok, issues, _, _ = score(_actions_env(**in_actions),
                             jobs_payload=RuntimeError("HTTP 403"))
    check("a failed jobs lookup leaves the caller's own job blocking",
          not ok and len(blocking(issues)) == 2)
    check("a failed jobs lookup says why, once (#4521)",
          len(lookup_notes(issues)) == 1 and "HTTP 403" in lookup_notes(issues)[0])

    twin = {"jobs": [
        {"id": 9001, "runner_name": "GitHub Actions 7", "status": "in_progress"},
        {"id": 9002, "runner_name": "GitHub Actions 7", "status": "in_progress"}]}
    ok, issues, _, _ = score(_actions_env(**in_actions), jobs_payload=twin)
    check("two in-progress jobs on the same runner name exempt neither",
          not ok and len(blocking(issues)) == 2
          and "2 in-progress job(s)" in " ".join(lookup_notes(issues)))

    finished = {"jobs": [
        {"id": 9001, "runner_name": "GitHub Actions 7", "status": "completed"}]}
    ok, issues, _, _ = score(_actions_env(**in_actions), jobs_payload=finished)
    check("a job on this runner that is not in_progress is not the caller's",
          not ok and len(blocking(issues)) == 2)

    from scripts.lib.payload_fetcher import PayloadFetcher
    checker._FETCHER = PayloadFetcher({"check_runs": json.loads(check_runs)})
    try:
        ok, issues, calls, _ = score(_actions_env(**in_actions))
    finally:
        checker._FETCHER = None
    check("under --from-json the own-job lookup is skipped and says so",
          not ok and len(blocking(issues)) == 2
          and "--from-json" in " ".join(lookup_notes(issues)))

    ok, issues, _, _ = score(_actions_env(**dict(in_actions, RUNNER_NAME="")))
    check("an empty RUNNER_NAME exempts nothing and says why",
          not ok and len(blocking(issues)) == 2
          and "RUNNER_NAME" in " ".join(lookup_notes(issues)))

    other_run = json.dumps({"check_runs": [
        {"name": "review / claude-review", "status": "in_progress",
         "conclusion": None,
         "html_url": "https://github.com/octocat/example/actions/runs/556/job/9001"}]})
    ok, issues, _, _ = score(_actions_env(**in_actions), runs=other_run)
    check("the same job id under a different run id is not the caller's job",
          not ok and len(blocking(issues)) == 1)

    # main(), end to end through the real check_ci_runs: the reviewer note
    # rides alongside a standing NOT_CLEAN, and the exit status still counts
    # it, so a merging agent's gate is unchanged.
    from types import SimpleNamespace
    standing = ("Latest verdict-bearing review statement (2026-10-15T06:37:03Z) "
                "is NOT clean, and no later comment supersedes it")
    human = "PR has active formal review state 'CHANGES_REQUESTED' from alice"

    def run_main(env, review_issues, runs=only_own, drift=None):
        reset()
        route, _ = router(jobs)

        def routed(c):
            if "/status?" in c[-1]:
                return json.dumps({"statuses": []})
            return runs if "check-runs" in c[-1] else route(c)

        pr = PullRequest.__new__(PullRequest)
        pr.pr_num, pr.repo = "1322", TEST_REPO
        pr._fetcher = lambda c: checker.run_cmd(c)
        pr._data = {"headRefOid": "sha12345678", "headRefName": "b",
                    "state": "OPEN", "reviewDecision": ""}
        pr._check_runs = None
        out = io.StringIO()
        args = SimpleNamespace(from_json="", pr_number="1322", repo=TEST_REPO, quorum=1)
        # Cloud containers set CLAUDE_CODE_REMOTE, which makes main() build its
        # own REST payload; this test drives the `gh` path.
        env = {k: v for k, v in env.items() if k != "CLAUDE_CODE_REMOTE"}
        with patch.dict(os.environ, env, clear=True), \
                patch.object(checker, "run_cmd", side_effect=routed), \
                patch.object(checker, "parse_args", return_value=args), \
                patch.object(checker, "resolve_repo", return_value=TEST_REPO), \
                patch.object(checker, "get_pr_info", return_value=pr), \
                patch.object(checker, "check_ci_runs", original_check_ci_runs), \
                patch.object(checker, "check_review_threads", return_value=(True, [])), \
                patch.object(checker, "check_review_comments",
                             return_value=(not review_issues, review_issues)), \
                patch.object(checker, "check_base_drift",
                             return_value=(not drift, list(drift or []))), \
                patch.object(checker, "check_merge_blockers", return_value=(True, [])), \
                patch.object(checker, "same_issue_pr_notes", return_value=[]), \
                patch.object(checker, "check_preview_deployed", return_value=(True, [])), \
                contextlib.redirect_stdout(out):
            try:
                checker.main()
                code = 0
            except SystemExit as exc:
                code = exc.code
        reset()
        return code, out.getvalue()

    note = "running inside a CI job whose check run is on this PR's head"
    code, text = run_main(_actions_env(**in_actions), [])
    check("inside its own CI job with nothing else open, main() exits 0 (#4521)",
          code == 0 and "FULLY CLEAN" in text and note not in text)
    steps = {}
    for on in ("", "1"):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            run_main(dict(_actions_env(**in_actions), AI_CONFIG_CHECKER_STEPS=on), [])
        steps[on] = [ln for ln in err.getvalue().splitlines() if ln.startswith("step: ")]
    check("main() names its steps on stderr only when the merge gate asks (#7759)",
          steps[""] == [] and len(steps["1"]) >= 5 and "annotations" in steps["1"][0])
    code, text = run_main(_actions_env(**in_actions), [standing])
    check("inside its own CI job a standing NOT_CLEAN still exits 1 (#4521)",
          code == 1 and standing in text)
    check("inside its own CI job the output tells a reviewer not to echo a standing verdict",
          note in text and "render a fresh verdict" in text
          and "1 blocking review item(s)" in text)
    code, text = run_main(_actions_env(**in_actions), [human])
    check("a human's CHANGES_REQUESTED gets no reviewer note and still exits 1",
          code == 1 and human in text and note not in text)
    code, text = run_main(_actions_env(), [standing])
    check("outside a CI job no reviewer note is printed",
          code == 1 and note not in text)
    code, text = run_main(_actions_env(**in_actions), [standing], runs=json.dumps(
        {"check_runs": [{"name": "build", "status": "completed",
                         "conclusion": "success",
                         "html_url": f"{run_url}/job/1"}]}))
    check("a job in the repo whose check run is not on this head gets no reviewer note",
          code == 1 and note not in text)

    # Base drift as the only blocker prints a distinct line and still exits 1;
    # drift beside any other blocker does not (ai-config#6028).
    # These run inside the PR's own CI job, so its in-progress run is not a blocker.
    drift_issue = ("Base 'main' gained 1 commit(s) since this head, including a "
                   "change under .github/workflows/")
    code, text = run_main(_actions_env(**in_actions), [], drift=[drift_issue])
    check("drift as the only blocker prints CLEAN EXCEPT BASE DRIFT and exits 1 (#6028)",
          code == 1 and "CLEAN EXCEPT BASE DRIFT" in text and "FULLY CLEAN" not in text)
    code, text = run_main(_actions_env(**in_actions), [human], drift=[drift_issue])
    check("drift beside another blocker does not print CLEAN EXCEPT BASE DRIFT (#6028)",
          code == 1 and "CLEAN EXCEPT BASE DRIFT" not in text)
    code, text = run_main(_actions_env(**in_actions), [human])
    check("a blocker with no drift does not print CLEAN EXCEPT BASE DRIFT (#6028)",
          code == 1 and "CLEAN EXCEPT BASE DRIFT" not in text)
    from refused_prs import VERDICT_RX
    last = VERDICT_RX.search(text.rstrip().splitlines()[-1])
    check("a refusal ends with a line that names its PR, which refused_prs.py reads (#6662)",
          last is not None and not last.group("clean"))

    # The prefixes are matched against message text built elsewhere in the
    # checker, so a reworded message would silently drop out of the note.
    source = (Path(__file__).parent / "check-pr-fully-clean.py").read_text(encoding="utf-8")
    check("every reviewer-replaceable prefix starts a real review message",
          all('f"' + p in source
              for p in checker.REVIEWER_REPLACEABLE_PREFIXES))


def _test_preview_live_branch():
    """check_preview_deployed outside payload mode (ai-config#6603)."""
    pd = checker.preview_deploy
    pr = types.SimpleNamespace(repo="o/r", pr_num=7, head_sha="abc1234def")
    seen = {}

    def result(status):
        def fake(repo, number, head=None):
            seen.update(repo=repo, number=number, head=head)
            return pd.Result(status, repo, number, head or "", "detail", "https://x/pr-7/")
        return fake

    def broken(repo, number, head=None):
        raise pd.PreviewError("unreadable paths filter")

    for status, want in (("deployed", True), ("exempt", True), ("missing", False)):
        with patch.object(checker, "_FETCHER", None), \
                patch.object(pd, "check", result(status)), \
                contextlib.redirect_stdout(io.StringIO()):
            ok, issues = checker.check_preview_deployed(pr)
        check(f"live preview branch: {status} gives ok={want}", ok is want and bool(issues) is not want)
    check("live preview branch reads the checker's own head",
          seen == {"repo": "o/r", "number": "7", "head": "abc1234def"})
    err, code = io.StringIO(), None
    with patch.object(checker, "_FETCHER", None), patch.object(pd, "check", broken), \
            contextlib.redirect_stderr(err):
        try:
            checker.check_preview_deployed(pr)
        except SystemExit as exc:
            code = exc.code
    check("live preview branch exits 2 on a failed read (ai-config#7931)",
          code == 2 and "could not be read" in err.getvalue())


def _test_stale_in_progress_check_run():
    """A finished run whose `status` GitHub left at in_progress (ai-config#5637).

    Outside Actions with no html_url, check_ci_runs needs no network.
    """
    stale_at = "2026-11-14T00:47:43Z"

    def score(**fields):
        run = {"id": 1, "name": "gather-context", "status": "in_progress",
               "conclusion": None, "html_url": None, "completed_at": None,
               "annotations_count": 0}
        run.update(fields)
        pr = types.SimpleNamespace(
            head_sha="sha123", repo=TEST_REPO,
            get_check_runs=lambda: [types.SimpleNamespace(**run)])
        with patch.dict(os.environ, {}, clear=True), \
                patch.object(checker, "_commit_status_issues", return_value=[]):
            return original_check_ci_runs(pr)

    ok, issues = score(conclusion="success", completed_at=stale_at)
    check("a stale in_progress run with a conclusion and completed_at passes (#5637)",
          ok)
    check("the stale run is named in a NOTE (#5637)",
          any(i.startswith("NOTE: check run 'gather-context'")
              and "in_progress" in i and "#5637" in i for i in issues))
    ok, issues = score(conclusion="failure", completed_at=stale_at)
    check("a stale in_progress run that concluded failure still blocks (#5637)",
          not ok and any("conclusion 'failure'" in i for i in issues
                         if not i.startswith("NOTE: ")))
    ok, issues = score()
    check("a genuinely in-progress run with no conclusion still blocks (#5637)",
          not ok and "is still in status 'in_progress'" in " ".join(issues))
    ok, issues = score(conclusion="success")
    check("a conclusion without completed_at still blocks (#5637)", not ok)
    ok, issues = score(completed_at=stale_at)
    check("completed_at without a conclusion still blocks (#5637)", not ok)

    # Mutation: with the condition removed the first case must flip to blocked.
    source = (Path(__file__).parent / "check-pr-fully-clean.py").read_text(encoding="utf-8")
    for old, new in (
        ('cr["status"] != "completed" and cr.get("conclusion")',
         'False and cr.get("conclusion")'),
        ('and _completed_at(cr) is not None):\n            issues.append(\n                f"NOTE: check run',
         'and False):\n            issues.append(\n                f"NOTE: check run'),
    ):
        mutant = types.ModuleType("mutant")
        mutant.__file__ = str(Path(__file__).parent / "check-pr-fully-clean.py")
        mutated = source.replace(old, new, 1)
        check("mutation anchor is present: " + old[:40], old in source)
        with patch.dict(os.environ, {}, clear=True):
            exec(compile(mutated, mutant.__file__, "exec"), mutant.__dict__)
            mutant._commit_status_issues = lambda repo, sha: []
            pr = types.SimpleNamespace(
                head_sha="sha123", repo=TEST_REPO,
                get_check_runs=lambda: [types.SimpleNamespace(
                    id=1, name="gather-context", status="in_progress",
                    conclusion="success", html_url=None, completed_at=stale_at,
                    annotations_count=0)])
            m_ok, _ = mutant.check_ci_runs(pr)
        check("mutation flips the stale-run case to blocked: " + old[:40], not m_ok)


def main() -> int:
    print("Testing check-pr-fully-clean.py...")

    clean_comment = {
        "createdAt": "2026-08-05T18:14:14Z",
        "author": {"login": "github-actions"},
        "body": "### \ud83e\udd16 Antigravity Agent Report (Code-Review)\n\nEverything looks great! No issues found.\n\nReviewed HEAD sha123.\n\nVerdict: Clean / Ready for merge."
    }

    findings_comment = {
        "createdAt": "2026-08-05T18:14:37Z",
        "author": {"login": "github-actions"},
        "body": "### \ud83e\udd16 Antigravity Agent Report (Code-Review)\n\nReviewed HEAD sha123.\n\n## Actionable Findings\n\n### 1. Link Syntax Error\n**Location:** memories/tools.md:L843"
    }

    formal_changes_requested_review = {
        "submittedAt": "2026-08-05T18:20:00Z",
        "body": "",
        "state": "CHANGES_REQUESTED",
        "commit": {"oid": "sha123"}
    }

    no_major_changes_comment = {
        "createdAt": "2026-08-05T18:14:14Z",
        "author": {"login": "github-actions"},
        "body": "### \ud83e\udd16 Antigravity Agent Report\n\nReviewed HEAD sha123.\n\n### Verdict\n\n**Ready for merge**\n\nNo major changes requested."
    }

    none_author_review = {
        "submittedAt": "2026-08-05T18:14:14Z",
        "body": "### \ud83e\udd16 Code Review\n\nLooks clean.",
        "state": "COMMENTED",
        "author": None,
        "commit": {"oid": "sha123"}
    }

    human_approved_review = {
        "submittedAt": "2026-08-05T18:14:14Z",
        "body": "LGTM, thanks!",
        "state": "APPROVED",
        "author": {"login": "example-maintainer"},
        "commit": {"oid": "sha123"}
    }

    # Test 1: Clean review comment returns True
    mock_clean_data = json.dumps({"comments": [clean_comment], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_clean_data):
        clean_ok, clean_issues = checker.check_review_comments("1167", "sha123", TEST_REPO)
        check("clean review comment passes check_review_comments", clean_ok and clean_issues == [])

    # Test 2: Findings review comment returns False
    mock_findings_data = json.dumps({"comments": [findings_comment], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_findings_data):
        findings_ok, findings_issues = checker.check_review_comments("1167", "sha123", TEST_REPO)
        check("findings review comment fails check_review_comments", not findings_ok and len(findings_issues) > 0)

    # Test 3: Formal review with empty comments list and CHANGES_REQUESTED state fails
    mock_formal_review_data = json.dumps({"comments": [], "reviews": [formal_changes_requested_review]})
    with patch.object(checker, "run_cmd", return_value=mock_formal_review_data):
        formal_ok, formal_issues = checker.check_review_comments("1167", "sha123", TEST_REPO)
        check("formal CHANGES_REQUESTED review with empty comments fails check_review_comments", not formal_ok and len(formal_issues) > 0)

    # Test 4: Review with 'No major changes requested' passes check_review_comments
    mock_no_major_data = json.dumps({"comments": [no_major_changes_comment], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_no_major_data):
        no_major_ok, no_major_issues = checker.check_review_comments("1167", "sha123", TEST_REPO)
        check("review with 'No major changes requested' passes check_review_comments", no_major_ok and no_major_issues == [])

    # Test 5: Payload with None author in reviews does not raise (reaching the
    # check at all proves no exception), and a None-author review is NOT admitted
    # as automated -- author identity, not the bot-looking body, is what qualifies
    # a review as automated (round 12). A deleted-account (None-author) review
    # cannot be confirmed automated, so it fails criterion 2 (fail-closed).
    mock_none_author_data = json.dumps({"comments": [], "reviews": [none_author_review]})
    with patch.object(checker, "run_cmd", return_value=mock_none_author_data):
        none_author_ok, none_author_issues = checker.check_review_comments("1167", "sha123", TEST_REPO)
        check("None-author review handled safely and not admitted as automated",
              (not none_author_ok) and any("No automated review" in i for i in none_author_issues))

    # Test 6: Plain human APPROVED review without bot review fails criterion 2
    mock_human_data = json.dumps({"comments": [], "reviews": [human_approved_review]})
    with patch.object(checker, "run_cmd", return_value=mock_human_data):
        human_ok, human_issues = checker.check_review_comments("1167", "sha123", TEST_REPO)
        check("human APPROVED review without bot review fails criterion 2", not human_ok and any("No automated review" in i for i in human_issues))

    # Regression: a bot-authored review comment that omits the HEAD SHA is now
    # accepted when its "View run" link resolves to a run whose head_sha matches
    # the target (#1520, #1213). The run proves the reviewer was dispatched
    # against this commit.
    stale_no_sha_comment = {
        "createdAt": "2026-08-05T18:30:00Z",
        "body": "### \ud83e\udd16 Antigravity Agent Report\n\nEverything looks great.\n\nVerdict: Clean / Ready for merge.\n\n[View run](https://github.com/test/repo/actions/runs/99999)",
        "author": {"login": "claude[bot]"},
    }
    mock_pr_data = json.dumps({"comments": [stale_no_sha_comment], "reviews": []})
    mock_run_data = json.dumps({"head_sha": "sha123", "event": "push", "head_branch": "main"})
    with patch.object(checker, "run_cmd", side_effect=[mock_pr_data, mock_run_data]):
        stale_ok, stale_issues = checker.check_review_comments("1167", "sha123", TEST_REPO)
        check("bot comment without SHA accepted when run head_sha matches (#1520)",
              stale_ok and stale_issues == [])

    # New: a bot comment without SHA must be rejected when its run's head_sha
    # does NOT match the target.
    mock_pr_data2 = json.dumps({"comments": [stale_no_sha_comment], "reviews": []})
    mock_run_data2 = json.dumps({"head_sha": "other_sha", "event": "push", "head_branch": "main"})
    with patch.object(checker, "run_cmd", side_effect=[mock_pr_data2, mock_run_data2]):
        stale_no_match_ok, stale_no_match_issues = checker.check_review_comments("1167", "sha123", TEST_REPO)
        check("bot comment without SHA rejected when run head_sha does not match",
              (not stale_no_match_ok) and len(stale_no_match_issues) > 0)

    # New: a workflow_dispatch run with head_branch matching the PR branch is
    # accepted (dispatcher passed explicit --ref).
    mock_pr_data_disp = json.dumps({"comments": [stale_no_sha_comment], "reviews": []})
    mock_run_data_disp = json.dumps({"head_sha": "sha123", "event": "workflow_dispatch", "head_branch": "my-branch"})
    with patch.object(checker, "run_cmd", side_effect=[mock_pr_data_disp, mock_run_data_disp]):
        disp_ok, disp_issues = checker.check_review_comments("1167", "sha123", TEST_REPO, branch="my-branch")
        check("workflow_dispatch run with matching head_branch is accepted",
              disp_ok and disp_issues == [])

    # New: a workflow_dispatch run with head_branch NOT matching the PR branch
    # is rejected (dispatcher defaulted to main, head_sha is unreliable).
    mock_pr_data_disp2 = json.dumps({"comments": [stale_no_sha_comment], "reviews": []})
    mock_run_data_disp2 = json.dumps({"head_sha": "sha123", "event": "workflow_dispatch", "head_branch": "main"})
    with patch.object(checker, "run_cmd", side_effect=[mock_pr_data_disp2, mock_run_data_disp2]):
        disp_no_ok, disp_no_issues = checker.check_review_comments("1167", "sha123", TEST_REPO, branch="my-branch")
        check("workflow_dispatch run with non-matching head_branch is rejected",
              (not disp_no_ok) and len(disp_no_issues) > 0)

    # New: a bot comment without SHA and without a run link must be rejected.
    no_link_comment = {
        "createdAt": "2026-08-05T18:30:00Z",
        "body": "### \ud83e\udd16 Antigravity Agent Report\n\nVerdict: Clean / Ready for merge.",
        "author": {"login": "claude[bot]"},
    }
    mock_pr_data3 = json.dumps({"comments": [no_link_comment], "reviews": []})
    with patch.object(checker, "run_cmd", side_effect=[mock_pr_data3]):
        no_link_ok, no_link_issues = checker.check_review_comments("1167", "sha123", TEST_REPO)
        check("bot comment without SHA and without run link is rejected",
              (not no_link_ok) and len(no_link_issues) > 0)

    # New: a non-bot comment without SHA must still require SHA in the body,
    # even when a matching run exists.
    human_no_sha = {
        "createdAt": "2026-08-05T18:30:00Z",
        "body": "Looks good to me!",
        "author": {"login": "example-maintainer"},
    }
    mock_pr_data4 = json.dumps({"comments": [human_no_sha], "reviews": []})
    with patch.object(checker, "run_cmd", side_effect=[mock_pr_data4]):
        human_after_ok, human_after_issues = checker.check_review_comments("1167", "sha123", TEST_REPO)
        check("non-bot comment without SHA rejected even with matching run",
              (not human_after_ok) and len(human_after_issues) > 0)

    # Regression (round 12): a plain human formal review whose body merely
    # contains an automated-review marker phrase ("verdict:", "code review", ...)
    # must NOT satisfy criterion 2 on its own. Reviews carry a real commit.oid, so
    # once admitted they attribute to HEAD with no body check -- admission must
    # therefore key on author identity, never body content. Two independent
    # phrasings, both colliding with a marker, from a non-bot author.
    human_marker_verdict = {
        "submittedAt": "2026-08-05T18:14:14Z",
        "body": "My verdict: this looks great, ship it!",
        "state": "COMMENTED",
        "author": {"login": "example-maintainer"},
        "commit": {"oid": "sha123"},
    }
    mock_hmv = json.dumps({"comments": [], "reviews": [human_marker_verdict]})
    with patch.object(checker, "run_cmd", return_value=mock_hmv):
        hmv_ok, hmv_issues = checker.check_review_comments("1167", "sha123", TEST_REPO)
        check(
            "human review whose body contains 'verdict:' does not satisfy criterion 2",
            (not hmv_ok) and any("No automated review" in i for i in hmv_issues),
        )

    human_marker_codereview = {
        "submittedAt": "2026-08-05T18:14:14Z",
        "body": "Thanks for the code review process improvements here, LGTM overall.",
        "state": "APPROVED",
        "author": {"login": "example-maintainer"},
        "commit": {"oid": "sha123"},
    }
    mock_hmc = json.dumps({"comments": [], "reviews": [human_marker_codereview]})
    with patch.object(checker, "run_cmd", return_value=mock_hmc):
        hmc_ok, hmc_issues = checker.check_review_comments("1167", "sha123", TEST_REPO)
        check(
            "human APPROVED review whose body contains 'code review' does not satisfy criterion 2",
            (not hmc_ok) and any("No automated review" in i for i in hmc_issues),
        )

    # Regression (PR #2180 round 5): non-bot comment containing review marker
    # and HEAD SHA DOES NOT satisfy review admission if the author is not authorized!
    spoofed_passerby_comment = {
        "createdAt": "2026-08-06T00:00:00Z",
        "body": "**Claude finished** review\n\n### Verdict\n\n**Ready for merge**\n\n(reviewed at `sha123`)",
        "author": {"login": "random-passerby"},
        "authorAssociation": "NONE"
    }
    mock_spoofed = json.dumps({"comments": [spoofed_passerby_comment], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_spoofed):
        sp_ok, sp_issues = checker.check_review_comments("1167", "sha123", TEST_REPO)
        check(
            "non-bot comment with marker and HEAD SHA does not satisfy review admission if unauthorized",
            (not sp_ok) and any("No automated review" in i for i in sp_issues),
        )

    # CLI agents post under human accounts, but MUST have an authorized association.
    authorized_cli_agent_comment = {
        "createdAt": "2026-08-06T00:00:00Z",
        "body": "### \U0001f916 Antigravity agent report\n\n### Verdict\n\n**Ready for merge**\n\n(reviewed at `sha123`)",
        "author": {"login": "the-repo-owner"},
        "authorAssociation": "OWNER"
    }
    mock_authorized = json.dumps({"comments": [authorized_cli_agent_comment], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_authorized):
        auth_ok, auth_issues = checker.check_review_comments("1167", "sha123", TEST_REPO)
        check(
            "authorized human comment with agent marker DOES satisfy review admission (CLI agents)",
            auth_ok and len(auth_issues) == 0,
        )

    # ai-config#4444: only the Claude workflow's bot writes "**Claude finished",
    # so a session's own review carrying it stays its poster's.
    own = {
        "createdAt": "2026-08-06T00:00:00Z",
        "body": "**Claude finished** review\n\nI traced the parser and found "
                "no defects.\n\n### Verdict\n\n**Ready for merge**\n\nReviewed commit: sha123",
        "author": {"login": "the-repo-owner"},
        "authorAssociation": "OWNER",
    }
    bot_unclean = {
        "createdAt": "2026-08-05T00:00:00Z",
        "body": "**Claude finished review**\n\n### Verdict\n\n**Needs more work**\n\n"
                "Reviewed commit: sha123",
        "author": {"login": "github-actions"},
        "authorAssociation": "NONE",
    }
    agy_clean = dict(authorized_cli_agent_comment, createdAt="2026-08-07T00:00:00Z")

    def _claude_marker(*comments, reviews=()):
        data = json.dumps({"comments": list(comments), "reviews": list(reviews)})
        with patch.object(checker, "run_cmd", return_value=data):
            return checker.check_review_comments("1167", "sha123", TEST_REPO)

    check("a person's comment with the Claude marker does not meet quorum (#4444)",
          not _claude_marker(own)[0])
    own_review = dict(own, submittedAt=own["createdAt"], state="COMMENTED",
                      commit={"oid": "sha123"})
    check("nor does a person's formal review with that marker (#4444)",
          not _claude_marker(reviews=[own_review])[0])
    check("the same comment from the workflow's bot does (#4444, positive control)",
          _claude_marker(dict(own, author={"login": "github-actions"}))[0])
    check("a person's Claude-marked clean does not supersede the bot's not-clean (#4444)",
          not _claude_marker(bot_unclean, own, agy_clean)[0])
    check("the bot's own later clean does (#4444, positive control)",
          _claude_marker(bot_unclean, dict(own, author={"login": "github-actions"}), agy_clean)[0])
    check("a person's Claude-marked not-clean still blocks (#4444)",
          not _claude_marker(dict(bot_unclean, author=own["author"], authorAssociation="OWNER"),
                             agy_clean)[0])

    # Regression (PR #2180 round 6): comment with author: None (deleted account) cannot spoof review
    spoofed_null_author_comment = {
        "createdAt": "2026-08-06T00:00:00Z",
        "body": "code review\n\n### Verdict\n\n**Ready for merge**\n\n(reviewed at `sha123`)",
        "author": None,
    }
    mock_null_author = json.dumps({"comments": [spoofed_null_author_comment], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_null_author):
        null_ok, null_issues = checker.check_review_comments("1167", "sha123", TEST_REPO)
        check(
            "null-author comment with marker and HEAD SHA does not satisfy review admission",
            (not null_ok) and any("No automated review" in i for i in null_issues),
        )

    # Regression (PR #2180 round 6): author with null login {"author": {"login": None}} does not crash _is_bot_author
    spoofed_null_login_comment = {
        "createdAt": "2026-08-06T00:00:00Z",
        "body": "code review\n\n### Verdict\n\n**Ready for merge**\n\n(reviewed at `sha123`)",
        "author": {"login": None},
    }
    mock_null_login = json.dumps({"comments": [spoofed_null_login_comment], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_null_login):
        nlog_ok, nlog_issues = checker.check_review_comments("1167", "sha123", TEST_REPO)
        check(
            "author with null login does not crash and does not satisfy review admission",
            (not nlog_ok) and any("No automated review" in i for i in nlog_issues),
        )

    # Regression (PR #2180 round 5): bot review with negated rejection phrased as
    # "not approved" fails check_review_comments as not-clean.
    negated_rejection_comment = {
        "createdAt": "2026-08-06T00:00:00Z",
        "body": (
            "**Claude finished** review\n\n### Verdict\n\n"
            "This PR is **not approved** yet, several blocking findings remain.\n\n"
            "(reviewed at `sha123`)"
        ),
        "author": {"login": "github-actions"},
    }
    mock_negated = json.dumps({"comments": [negated_rejection_comment], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_negated):
        neg_ok, neg_issues = checker.check_review_comments("1167", "sha123", TEST_REPO)
        check(
            "bot review with 'not approved' rejection is classified as not-clean and fails",
            (not neg_ok) and len(neg_issues) > 0,
        )

    # Regression (PR #2180 round 6): clean review mentioning resolved blocker in prose passes
    resolved_blocker_comment = {
        "createdAt": "2026-08-06T00:00:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "**Claude finished** review\n\n"
            "All prior findings addressed. The earlier round was blocked on a missing test fixture, "
            "which is now resolved.\n\n"
            "### Verdict\n\n**Ready for merge**\n\n(reviewed at `sha123`)"
        ),
    }
    mock_res_blk = json.dumps({"comments": [resolved_blocker_comment], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_res_blk):
        rblk_ok, rblk_issues = checker.check_review_comments("1167", "sha123", TEST_REPO)
        check(
            "clean review mentioning resolved blocker in prose passes check_review_comments",
            rblk_ok and rblk_issues == [],
        )

    # Regression (PR #2180 round 6): clean review mentioning resolved impasse in prose passes
    resolved_impasse_comment = {
        "createdAt": "2026-08-06T00:00:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "**Claude finished** review\n\n"
            "No deadlock or impasse here -- the prior rebuttal convinced the reviewer.\n\n"
            "### Verdict\n\n**Ready for merge**\n\n(reviewed at `sha123`)"
        ),
    }
    mock_res_imp = json.dumps({"comments": [resolved_impasse_comment], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_res_imp):
        rimp_ok, rimp_issues = checker.check_review_comments("1167", "sha123", TEST_REPO)
        check(
            "clean review mentioning resolved impasse in prose passes check_review_comments",
            rimp_ok and rimp_issues == [],
        )

    # Regression (PR #2180 round 8): standard bolded rejection verdicts must fail check_review_comments
    for rejected_word in ["Rejected", "Blocked", "Unapproved", "Impasse", "Deadlock", "Changes requested"]:
        rej_body = (
            f"**Claude finished** review\n\n### Verdict\n\n**{rejected_word}** -- several blocking findings remain.\n\n(reviewed at `sha123`)"
        )
        check(
            f"classify_verdict: '### Verdict\\n\\n**{rejected_word}**' classifies as not-clean",
            checker.classify_verdict(rej_body) == "not-clean",
        )
        rej_comment = {
            "createdAt": "2026-08-06T00:00:00Z",
            "author": {"login": "github-actions"},
            "body": rej_body,
        }
        mock_rej_data = json.dumps({"comments": [rej_comment], "reviews": []})
        with patch.object(checker, "run_cmd", return_value=mock_rej_data):
            rej_ok, rej_issues = checker.check_review_comments("1167", "sha123", TEST_REPO)
            check(
                f"check_review_comments: '### Verdict\\n\\n**{rejected_word}**' fails as not clean",
                (not rej_ok) and len(rej_issues) > 0,
            )

    # Regression (PR #2180 round 9): non-HEAD negated rejection caught by check_latest_verdict
    non_head_round1 = {
        "createdAt": "2026-08-05T00:00:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "**Claude finished** review\n\n### Verdict\n\n"
            "**Not approved** -- several blocking findings remain.\n\n"
            "(reviewed at `abc1234`)"
        ),
    }
    non_head_round2 = {
        "createdAt": "2026-08-06T00:00:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "**Claude finished** review\n\n"
            "I examined the diff and left some notes below, but got cut short before concluding.\n\n"
            "(reviewed at `def5678f`)"
        ),
    }
    items_non_head = [
        ("comment", non_head_round1["createdAt"], non_head_round1["body"], "", "", non_head_round1["author"]["login"]),
        ("comment", non_head_round2["createdAt"], non_head_round2["body"], "", "", non_head_round2["author"]["login"]),
    ]
    nh_ok, nh_issues = checker.check_latest_verdict(items_non_head)
    check(
        "check_latest_verdict: non-HEAD marked rejection blocks clean verdict",
        (not nh_ok) and any("NOT clean" in i for i in nh_issues),
    )

    # ai-config#2482: an EXPIRED driver ledger from an exclusive-login bot
    # stops standing as that reviewer's verdict; anything short of the full
    # positive signature (exclusive login + Disposition table + hold phrase
    # + >2h idle) stays a verdict.
    ledger_body = (
        "Addressed GitHub Claude of `9508454e` (Needs more work). "
        "Pushed `8af4edc9`.\n\n"
        "| # | Tag | Disposition |\n|---|---|---|\n"
        "| 1 conflated cases | **Address** | Recreate rule is MERGED only. |\n\n"
        "Do not merge. Blocked on review of `8af4edc9`.\n"
    )
    stale = "2026-08-26T20:52:56Z"
    ledger_items = [
        ("comment", stale, ledger_body, "", "", "cursor"),
        ("comment", "2026-08-26T21:15:09Z",
         "**Claude finished review**\n\n### Verdict\n**Ready for merge**\n",
         "", "", "github-actions"),
    ]
    lv_ok, lv_issues = checker.check_latest_verdict(ledger_items)
    check(
        "an expired exclusive-login driver ledger is excluded, with a NOTE",
        lv_ok and any("expired driver ledger" in i for i in lv_issues),
    )
    shared_items = [("comment", stale, ledger_body, "", "", "github-actions")]
    sv_ok, _ = checker.check_latest_verdict(shared_items)
    check(
        "the same ledger under a shared login stays a verdict",
        not sv_ok,
    )
    check(
        "a cursor item without the ledger shape stays a verdict",
        not checker.check_latest_verdict(
            [("comment", stale,
              "### Verdict\n**Needs more work** -- real finding.\n",
              "", "", "cursor")])[0],
    )
    from datetime import datetime, timezone, timedelta
    fresh_now = datetime.fromisoformat(stale.replace("Z", "+00:00")) \
        + timedelta(minutes=30)
    check(
        "a ledger from a login active within 2h stays a verdict",
        checker._is_expired_driver_ledger(
            ledger_body, "cursor", stale, {"cursor": stale}, now=fresh_now)
        is False,
    )
    check(
        "a zone-naive timestamp is read as UTC rather than crashing",
        checker._is_expired_driver_ledger(
            ledger_body, "cursor", "2026-08-26T20:52:56",
            {"cursor": "2026-08-26T20:52:56"}) is True,
    )
    check(
        "commit activity keeps a quietly-pushing driver's ledger standing",
        not checker.check_latest_verdict(
            ledger_items[:1],
            commit_activity={"cursor": datetime.now(timezone.utc)
                             .strftime("%Y-%m-%dT%H:%M:%SZ")})[0],
    )

    # Regression (PR #2180 round 10): non-HEAD unmarked prose rejection under ### Verdict
    non_head_prose_round1 = {
        "createdAt": "2026-08-05T00:00:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "**Claude finished** review\n\n### Verdict\n\n"
            "This PR is not approved -- several blocking findings remain.\n\n"
            "(reviewed at `abc1234`)"
        ),
    }
    items_non_head_prose = [
        ("comment", non_head_prose_round1["createdAt"], non_head_prose_round1["body"], "", "", non_head_prose_round1["author"]["login"]),
        ("comment", non_head_round2["createdAt"], non_head_round2["body"], "", "", non_head_round2["author"]["login"]),
    ]
    nhp_ok, nhp_issues = checker.check_latest_verdict(items_non_head_prose)
    check(
        "check_latest_verdict: non-HEAD unmarked prose rejection under ### Verdict blocks clean verdict",
        (not nhp_ok) and any("NOT clean" in i for i in nhp_issues),
    )

    # Regression: check_latest_verdict sorts by createdAt timestamp (field index 1),
    # not by author login or other fields. Both logins are bots, so both items
    # are Claude's and only the order decides which verdict is the latest.
    items_diff_login = [
        ("comment", "2026-08-05T00:00:00Z", "**Claude finished** review\n\n### Verdict\n\n**Ready for merge**", "", "", "zzz[bot]"),
        ("comment", "2026-08-06T00:00:00Z", "**Claude finished** review\n\n### Verdict\n\n**Not approved**, blocking.", "", "", "aaa[bot]"),
    ]
    dl_ok, dl_issues = checker.check_latest_verdict(items_diff_login)
    check(
        "check_latest_verdict: sorts by timestamp when later item has alphabetically earlier login",
        (not dl_ok) and any("NOT clean" in i for i in dl_issues),
    )

    # ai-config#2274: a later all-clear from a DIFFERENT reviewer must not
    # supersede an earlier not-clean. Both comments use the same bot login,
    # which is why identity is taken from the agent marker, not the author.
    items_cross_reviewer = [
        (
            "comment",
            "2026-08-26T00:00:00Z",
            (
                "**Claude finished** review\n\n### Verdict\n\n"
                "**Needs more work** -- two findings remain.\n\n"
                "(reviewed at `oldsha00`)"
            ),
            "",
            "",
            "github-actions",
        ),
        (
            "comment",
            "2026-08-26T01:00:00Z",
            (
                "### \U0001f916 Antigravity Agent Report (Code-Review)\n\n"
                "Reviewed HEAD sha123.\n\n"
                "Verdict: Clean / Ready for merge."
            ),
            "",
            "",
            "github-actions",
        ),
    ]
    xr_ok, xr_issues = checker.check_latest_verdict(items_cross_reviewer)
    check(
        "check_latest_verdict: later all-clear from a different reviewer does not "
        "supersede an earlier not-clean (#2274)",
        (not xr_ok)
        and any("different reviewer" in i for i in xr_issues)
        and any("Claude" in i for i in xr_issues),
    )

    # ai-config#3587: a reviewer that reports it CANNOT review this head is
    # unavailable, not pending, so its stale not-clean must stop blocking --
    # waiting on it cannot end. The notice is not a clean verdict, so the
    # release is reported as a NOTE that still demands ARD of its findings.
    QUOTA_NOTICE = (
        "Copilot was unable to review this pull request because the user who "
        "requested the review has reached their quota limit."
    )
    COPILOT_BLOCKS = (
        "### Changes recommended\n\nTwo findings remain.\n\n"
        "### Verdict\n\n**Needs more work**"
    )
    CLAUDE_CLEAR = (
        "**Claude finished** review\n\n### Verdict\n\n**Ready for merge**"
    )

    def _review(when, body, author):
        return ("review", when, body, "", "", author)

    items_outage_cross = [
        _review("2026-09-11T05:00:00Z", COPILOT_BLOCKS, "copilot-pull-request-reviewer"),
        _review("2026-09-11T06:00:00Z", QUOTA_NOTICE, "copilot-pull-request-reviewer"),
        _review("2026-09-11T07:00:00Z", CLAUDE_CLEAR, "github-actions"),
    ]
    oc_ok, oc_issues = checker.check_latest_verdict(items_outage_cross)
    check(
        "check_latest_verdict: an outage newer than a reviewer's stale not-clean "
        "releases the per-reviewer block (#3587)",
        oc_ok and any(i.startswith("NOTE: ") and "UNAVAILABLE" in i for i in oc_issues),
    )

    # The same release has to reach the global-latest branch, which is the case
    # a PR hits when the unavailable reviewer is the ONLY one that ever posted.
    items_outage_sole = [
        _review("2026-09-11T05:00:00Z", COPILOT_BLOCKS, "copilot-pull-request-reviewer"),
        _review("2026-09-11T06:00:00Z", QUOTA_NOTICE, "copilot-pull-request-reviewer"),
    ]
    os_ok, os_issues = checker.check_latest_verdict(items_outage_sole)
    check(
        "check_latest_verdict: an outage releases the global-latest branch too, "
        "for a sole unavailable reviewer (#3587)",
        os_ok and any(i.startswith("NOTE: ") and "UNAVAILABLE" in i for i in os_issues),
    )

    # The negative control, and the one that decides whether the release is
    # sound: an outage that PRECEDES the finding says nothing about the
    # reviewer's ability to have produced it, so the finding still blocks.
    items_outage_stale = [
        _review("2026-09-11T04:00:00Z", QUOTA_NOTICE, "copilot-pull-request-reviewer"),
        _review("2026-09-11T05:00:00Z", COPILOT_BLOCKS, "copilot-pull-request-reviewer"),
        _review("2026-09-11T07:00:00Z", CLAUDE_CLEAR, "github-actions"),
    ]
    ost_ok, ost_issues = checker.check_latest_verdict(items_outage_stale)
    check(
        "check_latest_verdict: an outage OLDER than the not-clean still blocks (#3587)",
        (not ost_ok) and any("NOT clean" in i for i in ost_issues),
    )

    check(
        "is_reviewer_unavailable_notice: a review quoting the outage it stands "
        "in for is still a review (#3587)",
        checker.is_reviewer_unavailable_notice(QUOTA_NOTICE)
        and not checker.is_reviewer_unavailable_notice(
            "**Claude finished** review\n\n" + QUOTA_NOTICE + "\n\n### Verdict\n\nClean"
        ),
    )

    # Copilot's out-of-quota wording as of 2026-12-02 (psw#726 to psw#729):
    # the same outage, so it must release a stale not-clean the same way.
    QUOTA_NOTICE_REMAINING = (
        "Copilot was unable to review this pull request because the user who "
        "requested the review has insufficient remaining quota. Try requesting "
        "a review at a lower effort level."
    )
    items_outage_remaining = [
        _review("2026-12-02T05:00:00Z", COPILOT_BLOCKS, "copilot-pull-request-reviewer"),
        _review("2026-12-02T06:00:00Z", QUOTA_NOTICE_REMAINING, "copilot-pull-request-reviewer"),
        _review("2026-12-02T07:00:00Z", CLAUDE_CLEAR, "github-actions"),
    ]
    or_ok, or_issues = checker.check_latest_verdict(items_outage_remaining)
    check(
        "check_latest_verdict: Copilot's 'insufficient remaining quota' notice "
        "is an outage that releases a stale not-clean",
        checker.is_reviewer_unavailable_notice(QUOTA_NOTICE_REMAINING)
        and or_ok
        and any(i.startswith("NOTE: ") and "UNAVAILABLE" in i for i in or_issues),
    )

    # ai-config#5064: a reviewer out of quota cannot refresh a stale not-clean,
    # so a clean substitute on the live head fills its slot; a not-clean on the
    # live head itself, or no substitute, still vetoes.
    HEAD = "abcdef1234567890abcdef1234567890abcdef12"
    CLAUDE_CLEAR_HEAD = (
        "**Claude finished** review\n\nReviewed `abcdef1`.\n\n### Verdict\n\n"
        "**Ready for merge**"
    )
    stale_copilot = ("review", "2026-11-07T05:00:00Z", COPILOT_BLOCKS, "1111111aaaa", "",
                     "copilot-pull-request-reviewer")
    head_copilot = ("review", "2026-11-07T05:00:00Z", COPILOT_BLOCKS, HEAD, "",
                    "copilot-pull-request-reviewer")
    sub_clean = ("comment", "2026-11-07T07:00:00Z", CLAUDE_CLEAR_HEAD, "", "", "github-actions")
    sub_stale = ("comment", "2026-11-07T07:00:00Z",
                 CLAUDE_CLEAR_HEAD.replace("abcdef1", "9999999"), "", "", "github-actions")
    q_ok, q_issues = checker.check_latest_verdict(
        [stale_copilot, sub_clean], head_oid=HEAD, out_of_quota=["copilot"])
    check(
        "check_latest_verdict: out-of-quota reviewer's stale not-clean is replaced "
        "by a clean substitute on the live head, with a NOTE (#5064)",
        q_ok and any(i.startswith("NOTE: ") and "substitute reviewer" in i
                     and "Copilot" in i and "Claude" in i for i in q_issues),
    )
    qh_ok, _qh = checker.check_latest_verdict(
        [head_copilot, sub_clean], head_oid=HEAD, out_of_quota=["copilot"])
    check("check_latest_verdict: out-of-quota reviewer's not-clean ON the live head still vetoes (#5064)",
          not qh_ok)
    qn_ok, _qn = checker.check_latest_verdict(
        [stale_copilot], head_oid=HEAD, out_of_quota=["copilot"])
    check("check_latest_verdict: out-of-quota with no substitute still vetoes (#5064)", not qn_ok)
    qs_ok, _qs = checker.check_latest_verdict(
        [stale_copilot, sub_stale], head_oid=HEAD, out_of_quota=["copilot"])
    check("check_latest_verdict: a substitute clean on an older head does not count (#5064)", not qs_ok)
    stale_other = ("review", "2026-11-07T05:00:00Z",
                   "### Verdict\n\n**Needs more work**", "1111111aaaa", "", "other-reviewer")
    qd_ok, _qd = checker.check_latest_verdict([stale_other, sub_clean], head_oid=HEAD)
    qo_ok, _qo = checker.check_latest_verdict(
        [stale_other, sub_clean], head_oid=HEAD, out_of_quota=["other-reviewer"])
    check("check_latest_verdict: without the out-of-quota flag the stale veto stands (#5064)",
          not qd_ok and qo_ok)

    # ai-config#3033: Copilot reviews a PR once, so its stale not-clean needs
    # no flag to be replaced, on the same terms as an out-of-quota reviewer.
    def copilot_answer(sha="1111111", item="- Bug: fixed in abcdef1", when="2026-11-07T06:00:00Z",
                       who="MEMBER", tail=""):
        return (when, who, f"Copilot findings answered on {sha}:\n\n{item}\n\n"
                "_Posted by Claude Code (AI agent) --- not written by a human._\n" + tail)

    c_answer = [copilot_answer()]
    c1_ok, c1_issues = checker.check_latest_verdict(
        [stale_copilot, sub_clean], head_oid=HEAD, copilot_answers=c_answer)
    check("check_latest_verdict: Copilot's stale not-clean is replaced with no flag (#3033)",
          c1_ok and any("reviews a PR once" in i and "#3033" in i for i in c1_issues))
    for label, c_items in (
            ("on the live head", [head_copilot, sub_clean]),
            ("with no substitute", [stale_copilot]),
            ("with a substitute on an older head", [stale_copilot, sub_stale])):
        c_ok, _c = checker.check_latest_verdict(
            c_items, head_oid=HEAD, copilot_answers=c_answer)
        check(f"check_latest_verdict: Copilot's not-clean {label} still vetoes (#3033)", not c_ok)
    no_oid = stale_copilot[:3] + ("",) + stale_copilot[4:]
    for label, review, answers in (
            ("with no answer", stale_copilot, []),
            ("answered before the review", stale_copilot, [copilot_answer(when="2026-11-07T04:00:00Z")]),
            ("answered in the same second", stale_copilot, [copilot_answer(when="2026-11-07T05:00:00Z")]),
            ("answered for another commit", stale_copilot, [copilot_answer(sha="2222222")]),
            ("answered by an outsider", stale_copilot, [copilot_answer(who="CONTRIBUTOR")]),
            ("answered with no list item", stale_copilot, [copilot_answer(item="All fixed.")]),
            ("answered with only a - - - separator", stale_copilot, [copilot_answer(item="All fixed.\n\n- - -")]),
            ("answered with only a * * * separator", stale_copilot, [copilot_answer(item="All fixed.\n\n* * *")]),
            ("answered with text after the footer", stale_copilot, [copilot_answer(tail="- more")]),
            ("on an unknown commit", no_oid, c_answer)):
        c_ok, _c = checker.check_latest_verdict(
            [review, sub_clean], head_oid=HEAD, copilot_answers=answers)
        check(f"check_latest_verdict: Copilot's stale not-clean {label} still vetoes (#3033)", not c_ok)
    earlier = ("review", "2026-11-07T03:00:00Z", stale_copilot[2], "2222222bbbb") + stale_copilot[4:]
    for label, answers, want in (
            ("one of two unanswered vetoes", c_answer, False),
            ("both answered are released", c_answer + [copilot_answer(sha="2222222")], True)):
        c_ok, _c = checker.check_latest_verdict(
            [earlier, stale_copilot, sub_clean], head_oid=HEAD, copilot_answers=answers)
        check(f"check_latest_verdict: Copilot not-cleans, {label} (#3033)", c_ok is want)

    # ai-config#5065: a repo with no CI workflows and no check suites has no
    # check runs to find; a repo WITH workflows but no runs is a stalled CI.
    import json as _json

    class _NoRunsPR:
        repo = "Morrison-Lab/stats-allowlist"
        head_sha = "ebbb8d39" + "0" * 32
        base_ref = "main"

        def get_check_runs(self):
            return []

    def _no_ci_score(workflows, suites):
        replies = {
            "/status?": [],
            "/actions/workflows": workflows,
            "/check-suites": suites,
        }

        def _fake_fetch(cmd):
            if "/git/trees/" in cmd[-1]:
                return _json.dumps({"tree": [], "truncated": False})
            if cmd[-1].endswith("/status"):
                return _json.dumps({"total_count": 0, "statuses": []})
            for key, value in replies.items():
                if key in cmd[-1]:
                    if value is None:
                        raise RuntimeError("HTTP 404")
                    if key == "/status?":
                        return _json.dumps({"statuses": value})
                    return _json.dumps({"total_count": value})
            raise AssertionError(cmd)

        with patch.object(checker, "fetch", side_effect=_fake_fetch):
            return original_check_ci_runs(_NoRunsPR())

    nc_ok, nc_issues = _no_ci_score(0, 0)
    check("check_ci_runs: a repo with no workflows and no check suites passes with a NOTE (#5065)",
          nc_ok and any(i.startswith("NOTE: ") and "no CI workflows" in i for i in nc_issues))
    nw_ok, nw_issues = _no_ci_score(3, 0)
    check("check_ci_runs: a repo with workflows but no check runs still fails (#5065)",
          (not nw_ok) and any("No check runs found" in i for i in nw_issues))
    ns_ok, _ns = _no_ci_score(0, 1)
    check("check_ci_runs: no workflows but a check suite on the head still fails (#5065)", not ns_ok)
    ne_ok, _ne = _no_ci_score(None, 0)
    check("check_ci_runs: an unreadable workflow count keeps failing (#5065)", not ne_ok)

    # ai-config#5892: an app's empty suite, or a workflow on another branch, is not CI.
    def _suite(slug="claude", runs=0):
        return {"app": {"slug": slug}, "latest_check_runs_count": runs}

    def _wf(path=".github/workflows/lint.yaml"):
        return {"path": path, "state": "active"}

    def _tree(*paths, truncated=False):
        return {"tree": [{"path": p} for p in paths], "truncated": truncated}

    _plain = _tree("README.md", "docs/.github/workflows/x.yml")
    _with_wf = _tree("README.md", ".github/workflows/lint.yaml")

    def _surface(workflows=(), suites=(), head=_plain, base=_plain, default=_plain,
                 base_ref="rel/1", total=None, tip_suites=(), base_suites=(),
                 head_statuses=(), statuses=(), tip_statuses=(), status_reply=None,
                 broken="", payload=False, auto=False):
        class _PR(_NoRunsPR):
            pass
        _PR.base_ref = base_ref

        def _reply(cmd):
            url = cmd[-1]
            if broken and url.endswith(broken):
                raise RuntimeError("HTTP 502")
            if "/status?" in url:
                return _json.dumps({"statuses": []})
            if "/actions/workflows" in url:
                return _json.dumps({"total_count": len(workflows) if total is None else total,
                                    "workflows": list(workflows)})
            if "/check-suites" in url:
                rows = suites if _NoRunsPR.head_sha in url else (
                    tip_suites if "/HEAD/" in url else base_suites)
                return _json.dumps({"total_count": len(rows), "check_suites": list(rows)})
            if url.endswith("/status"):
                if status_reply is not None:
                    return _json.dumps(status_reply)
                rows = {"HEAD": tip_statuses, "rel%2F1": statuses,
                        _NoRunsPR.head_sha: head_statuses}[url.split("/")[-2]]
                return _json.dumps({"total_count": len(rows), "statuses": list(rows)})
            tree = {f"/git/trees/{_NoRunsPR.head_sha}?": head, "/git/trees/rel%2F1?": base,
                    "/git/trees/HEAD?": default}
            got = next(v for k, v in tree.items() if k in url)
            if got is None:
                raise RuntimeError("HTTP 502")
            return _json.dumps(got)

        def _counts_only(cmd):  # what a cloud run's own payload holds
            url = cmd[-1]
            if "/status" in url:
                return _json.dumps({"statuses": []})
            key = "workflows" if "/actions/workflows" in url else "check_suites"
            return _json.dumps({"total_count": len(locals_[key])})

        locals_ = {"workflows": workflows, "check_suites": suites}
        with patch.object(checker, "fetch", side_effect=_counts_only if auto else _reply), \
                patch.object(checker, "run_cmd", side_effect=_reply), \
                patch.object(checker, "_AUTO_PAYLOAD", auto), \
                patch.object(checker, "_FETCHER", object() if payload or auto else None):
            return original_check_ci_runs(_PR())[0]

    _copilot = _wf("dynamic/copilot-swe-agent/copilot")
    _green = [{"context": "jenkins", "state": "success"}]
    _head = _NoRunsPR.head_sha
    for label, want, kw in (
        ("empty app suites", True, {"suites": [_suite(), _suite("cursor")]}),
        ("a suite with a run", False, {"suites": [_suite(), _suite("codecov", 1)]}),
        ("a suite with no run count", False, {"suites": [{"app": {"slug": "codecov"}}]}),
        ("an empty GitHub Actions suite", False, {"suites": [_suite("github-actions")]}),
        ("a suite with no app", False, {"suites": [{"latest_check_runs_count": 0}]}),
        ("an outside CI service's empty suite", False, {"suites": [_suite("circleci-checks")]}),
        ("an unregistered workflow on the head", False, {"suites": [_suite()], "head": _with_wf}),
        ("an unregistered workflow and no suite", False, {"head": _with_wf}),
        ("no workflow, suite or status anywhere", True, {}),
        ("a suite whose app name is a list", False, {"suites": [_suite(["x"])]}),
        ("a CI suite on the default branch", False,
         {"suites": [_suite()], "tip_suites": [_suite("circleci-checks", 1)]}),
        ("a CI suite on the base branch", False, {"base_suites": [_suite("circleci-checks", 1)]}),
        ("a commit status on the base branch", False, {"suites": [_suite()], "statuses": _green}),
        ("a commit status on the default branch", False, {"tip_statuses": _green}),
        ("a passing commit status on the head", False, {"head_statuses": _green}),
        ("a status list cut at one page", False,
         {"status_reply": {"total_count": 41, "statuses": _green * 30}}),
        ("a zero count beside a listed status", False,
         {"status_reply": {"total_count": 0, "statuses": _green}}),
        ("a tree entry with no path", False, {"head": {"tree": [{}], "truncated": False}}),
        ("a suite whose app has no slug", False,
         {"suites": [{"app": {}, "latest_check_runs_count": 0}]}),
        ("a suite row that is not an object", False, {"suites": ["x"]}),
        ("a CircleCI config on the head", False, {"head": _tree(".circleci/config.yml")}),
        ("a Jenkinsfile on the base", False, {"base": _tree("Jenkinsfile")}),
        ("a Travis config on the default branch", False, {"default": _tree(".travis.yml")}),
        ("a Jenkinsfile kept as documentation", True, {"head": _tree("docs/Jenkinsfile")}),
        *((f"an unreadable {url}", False, {"broken": url}) for url in (
            "/actions/workflows?per_page=100",
            *(f"/{ref}{tail}" for ref in (_head, "rel%2F1", "HEAD")
              for tail in ("/check-suites?per_page=100", "/status", "?recursive=1")))),
        ("a payload with no workflows", True, {"payload": True}),
        ("a payload with a passing commit status", False,
         {"payload": True, "head_statuses": _green}),
        ("a payload with no status list", False,
         {"payload": True, "status_reply": {"_not_in_payload": True}}),
        ("a cloud run's payload and an empty app suite", True,
         {"auto": True, "suites": [_suite()], "workflows": [_wf()]}),
        ("a cloud run's payload and a workflow file", False, {"auto": True, "head": _with_wf}),
        ("a cloud run's payload and a CI suite on the default branch", False,
         {"auto": True, "tip_suites": [_suite("circleci-checks", 1)]}),
        ("a payload with a workflow", False, {"payload": True, "workflows": [_wf()]}),
        ("a workflow on the default branch", False, {"workflows": [_wf()], "default": _with_wf}),
        ("a malformed tree", False,
         {"workflows": [_wf()], "head": {"tree": ["x"], "truncated": False}}),
        ("workflows on another branch only", True, {"workflows": [_wf(), _copilot]}),
        ("a workflow on the head", False, {"workflows": [_wf()], "head": _with_wf}),
        ("a workflow on the base", False, {"workflows": [_wf()], "base": _with_wf}),
        ("a code scanning workflow", False,
         {"workflows": [_wf("dynamic/github-code-scanning/codeql")]}),
        ("a workflow list cut short", False, {"workflows": [_wf()], "total": 101}),
        ("a cut tree", False, {"workflows": [_wf()], "head": _tree("README.md", truncated=True)}),
        ("an unreadable base tree", False, {"workflows": [_wf()], "base": None}),
        ("no known base branch", False, {"workflows": [_wf()], "base_ref": None}),
    ):
        check(f"check_ci_runs: no runs with {label} -> {want} (#5892)", _surface(**kw) is want)

    # ai-config#3106: a legacy commit status is not a check run.
    def _status_issues(reply):
        with patch.object(checker, "fetch", side_effect=reply):
            return checker._commit_status_issues("o/r", "a" * 40)

    def _row(state, context="jules/review"):
        return {"context": context, "state": state, "target_url": None}

    def _one_page(*rows):
        return lambda cmd: _json.dumps({"state": "pending", "statuses": list(rows)})

    check("commit statuses: an empty list is clean though its state reads pending (#3106)",
          _status_issues(_one_page()) == [])
    check("commit statuses: a successful status is clean (#3106)",
          _status_issues(_one_page(_row("success"))) == [])
    for st in ("pending", "failure", "error"):
        got = _status_issues(_one_page(_row("success", "ci"), _row(st)))
        check(f"commit statuses: a {st} status blocks and is named (#3106)",
              len(got) == 1 and "jules/review" in got[0] and st in got[0])
    pages = iter([[_row("success")] * 100, [_row("failure", "late")]])
    got = _status_issues(lambda cmd: _json.dumps({"statuses": next(pages)}))
    check("commit statuses: the second page is read (#3106)", len(got) == 1 and "late" in got[0])
    check("commit statuses: a reply with no list blocks (#3106)",
          len(_status_issues(lambda cmd: "{}")) == 1)

    def _refused(cmd):
        raise RuntimeError("HTTP 502")
    got = _status_issues(_refused)
    check("commit statuses: a failed read blocks (#3106)", len(got) == 1 and "502" in got[0])

    class _OneGreenPR(_NoRunsPR):
        def get_check_runs(self):
            return [checker_check_run]

    checker_check_run = sys.modules["scripts.lib.pull_request"].CheckRun(
        {"name": "ci", "status": "completed", "conclusion": "success", "html_url": "",
         "started_at": "2026-12-01T00:00:00Z", "completed_at": "2026-12-01T00:01:00Z", "id": 1})
    for st, want in (("pending", False), ("success", True)):
        with patch.object(checker, "fetch", side_effect=_one_page(_row(st))):
            st_ok, _st = original_check_ci_runs(_OneGreenPR())
        with patch.object(checker, "fetch", side_effect=_one_page(_row(st))), \
                patch.object(checker, "_repo_has_no_ci", return_value=True):
            none_ok, _st = original_check_ci_runs(_NoRunsPR())
        check(f"check_ci_runs: a repo with no CI and a {st} status scores {want} (#3106)",
              none_ok is want)
        check(f"check_ci_runs: green check runs beside a {st} status score {want} (#3106)",
              st_ok is want)

    # ai-config#2417 and #2418: a heading's all-clear holds only when its
    # section lists nothing after it.
    ready = "\n\n### Verdict\n\n**Ready for merge**\n"
    for label, body in (
        ("a listed item after 'No new issues.'", "### Issues\n\nNo new issues.\n\n1. The loop leaks a handle."),
        ("a listed item after 'None.' under Nits", "## Nits\n\nNone.\n\n- P1: crash on empty input"),
        ("'No new tests cover' under Nits", "### Nits\n\nNo new tests cover the error branch."),
        ("'No new tests cover' as an item", "### Findings\n\n- No new tests cover the error branch"),
        ("'No new comments explain' under Nits", "### Nits\n\nNo new comments explain the retry."),
        ("'No new user docs describe' under Findings", "### Findings\n\nNo new user docs describe the flag."),
        ("'No new test covers the bug'", "### Findings\n\nNo new test covers the bug."),
        ("a finding on the verdict label line", "### Findings\n\nNone.\n\n"
         "**Verdict:** Ready for merge. P1: a.py:3 leaks a handle."),
        ("a bold line that opens with 'Verdict-label'", "### Findings\n\nNone.\n\n"
         "**Verdict-label regex drops rows** in a.py:3"),
        ("a finding on a stopping-point line", "### Findings\n\nNone.\n\n"
         "**Stopping Point - P1: a.py:3 leaks**"),
        ("a plain finding under a bold verdict label", "### Findings\n\nNone.\n\n"
         "**Verdict**\n\nHowever, one thing: the lexer leaks memory."),
        ("a code span after an outcome bullet", "### Findings\n\nNone.\n\n"
         "- Clean `the cache is never invalidated`"),
        ("a contrast on a stopping-point line", "### Findings\n\nNone.\n\n"
         "**Stopping Point**: clean stopping point, but the lexer leaks memory"),
        ("a label line with text before a later all-clear", "### Findings\n\n"
         "**Verdict:** two defects remain in a.py.\n\nNo issues elsewhere."),
        ("an item after a bold verdict label", "### Findings\n\nNo issues found.\n\n"
         "**Verdict:** Ready for merge\n\n- [Defect] a.py:3 drops the last row"),
        ("an item after a bold commit label", "## Nits\n\nNone.\n\n**Reviewed commit:** abc1234"
         "\n\n- P1: crash on empty input"),
        ("an item under a finding-part label", "**Nits**\n\nNone.\n\n**Location:**\n\n"
         "- The loop leaks a handle."),
        ("a bold line that only starts with 'Verdict'", "### Findings\n\nNone.\n\n"
         "**Verdict on the lexer**: it leaks a handle"),
    ):
        check(f"finding scan: {label} is a finding (#2417, #2418)",
              checker._unresolved_finding_pattern(body + ready) is not None)
    for label, body in (
        ("a bold heading with a bold 'None.'", "**Nits**\n\n**None.**\n\n**Verdict:** Clean"),
        ("an item under a later bold section", "**Nits**\n\nNone.\n\n**Fixed since last round**\n\n"
         "- The loop closes its handle."),
        ("a bold verdict label after 'None.'", "## Nits\n\nNone.\n\n**Verdict: Ready for merge**"),
        ("a reviewed-commit line after 'None.'", "## Nits\n\nNone.\n\n---\n\n**Reviewed commit:** `abc1234`"),
        ("an outcome listed under a bold verdict label", "## Nits\n\nNone.\n\n**Verdict**\n\n- Ready for merge"),
        ("'No new comments in this round'", "### Findings\n\nNo new comments in this round."),
        ("'No new warnings.'", "## Nits\n\nNo new warnings."),
        ("'No new test failures.'", "### Findings\n\nNo new test failures."),
        ("'No new comments.'", "### Findings\n\nNo new comments."),
        ("'No new comments since'", "### Findings\n\nNo new comments since the last round."),
        ("'No new comments on this head'", "### Findings\n\nNo new comments on this head."),
        ("'No new inline or summary comments'", "### Nits\n\nNo new inline or summary comments."),
        ("'No new errors.'", "### Findings\n\nNo new errors."),
        ("'No new **blocking** issues.'", "### Findings\n\nNo new **blocking** issues."),
        ("'No new changes requested.'", "### Findings\n\nNo new changes requested."),
        ("'No new correctness, safety findings.'", "### Findings\n\nNo new correctness, safety findings."),
    ):
        check(f"finding scan: {label} is clean (#2417, #2418)",
              checker._unresolved_finding_pattern(body + ready) is None)
    check("finding scan: text on a last-line Findings heading is a finding (#2417)",
          checker._unresolved_finding_pattern(
              "Ready for merge\n\n### Findings: 0 tests cover the retry path") is not None)
    check("finding scan: '## Nits: none' at the end of the body is clean (#2417)",
          checker._unresolved_finding_pattern("Looks right.\n\n## Nits: none") is None)

    # ai-config#3495: a bot's verdict with nothing behind it is not a review.
    stub_sha = "432d05cc1f2064c20aefeb392e490dd8e98726fd"
    stub_body = (
        "**Claude finished review** --- [View run](https://github.com/o/r/actions/runs/1)"
        "\n\n---\n\n### Verdict\n**Ready for merge**\n\n**Stopping Point**: Clean "
        f"stopping point reached --- review posted.\n\nReviewed commit: {stub_sha}\n")
    reason = "\nThe parser change matches its tests, and I found no defects.\n"

    def _quorum(body, login, state=None):
        entry = {"body": body, "author": {"login": login}, "authorAssociation": "OWNER"}
        if state:
            entry.update(submittedAt="2026-08-26T00:00:00Z", state=state,
                         commit={"oid": stub_sha})
        else:
            entry.update(createdAt="2026-08-26T00:00:00Z")
        data = {"comments": [] if state else [entry], "reviews": [entry] if state else []}
        with patch.object(checker, "run_cmd", return_value=_json.dumps(data)):
            return checker.check_review_comments("1", stub_sha, TEST_REPO)

    sb_ok, sb_issues = _quorum(stub_body, "github-actions")
    check("quorum: a bot's bare verdict does not count and the reason is named (#3495)",
          not sb_ok and any("#3495" in i for i in sb_issues))
    check("quorum: the same bot verdict with its reasoning counts (#3495)",
          _quorum(stub_body + reason, "github-actions")[0])
    link = stub_body.split("\n")[0] + "\n\n---\n\n"
    for label, text, want in (
        ("a flagged stopping point", "### Verdict\n**Ready for merge**\n\n**FLAG** --- Clean "
         "stopping point reached --- session done; UMS executed; no items pending.", True),
        ("a hard-wrapped stopping point", "**Verdict: Ready for merge**\n\n**Stopping Point**: "
         "Clean ---\nreview posted, no commits or pushes made or pending.", True),
        ("a reason on the verdict line", "**Verdict: Ready for merge.** I traced the retry loop "
         "and found no defects in its callers.", False),
        ("a sentence that opens with 'Commit'", "Commit abc fixes the leak I reported, and the "
         "new test fails without it.\n\n**Verdict:** Ready for merge", False),
        ("an empty Findings section", "### Findings\n\nNone.\n\n### Verdict\n\nClean", False),
    ):
        check(f"stub: {label} scores {want} (#3495)",
              checker._is_bare_verdict_stub(link + text) is want)
    check("quorum: a person's bare verdict still counts (#3495)",
          _quorum("### \U0001f916 Antigravity agent report\n\n### Verdict\n\n**Ready for merge**"
                  "\n\nReviewed commit: " + stub_sha,
                  "the-repo-owner")[0])
    check("quorum: a bot's formal approval still counts (#3495)",
          _quorum(stub_body, "github-actions", "APPROVED")[0])

    # ai-config#4402: an agent's clean verdict counts only with its payload.
    payload = clean_payload(stub_sha)
    reasoned = stub_body + reason
    local = ("## OpenCode review (`glm-5.4`)\n\nNo defects found.\n\n"
             f"### Verdict: Ready for merge\n\nReviewed-Commit: {stub_sha}\n")
    with patch.object(checker, "_lacks_required_payload", LACKS_REQUIRED_PAYLOAD):
        no_ok, no_issues = _quorum(reasoned, "github-actions")
        check("payload: a bot's clean prose verdict alone does not count, and says why (#4402)",
              not no_ok and any("#4402" in i for i in no_issues))
        check("payload: the same verdict with its payload counts (#4402)",
              _quorum(reasoned + payload, "github-actions")[0])
        check("payload: a payload quoted in a code fence does not count (#4402)",
              not _quorum(reasoned + "\n```html" + payload + "\n```\n", "github-actions")[0])
        check("payload: a bot's formal approval counts without one (#4402)",
              _quorum(reasoned, "github-actions", "APPROVED")[0])
    footer = "\n_Posted by Claude Code (AI agent) --- not written by a human._"
    own = f"Reviewed {stub_sha}. No defects.\n\n### Verdict: Ready for merge\n"
    for label, text, state, login, want in (
        ("a bot's review", reasoned, "", "github-actions", True),
        ("an agent's report under a person's login", local, "", "d-morrison", True),
        ("a self-review with the agent footer", own + footer, "", "d-morrison", True),
        ("the same self-review with its payload", own + payload + footer, "", "d-morrison", False),
        ("a person's own review", own, "", "d-morrison", False),
        ("Copilot, which cannot be asked for one", "## Copilot review\n\nLooks good.", "",
         "copilot-pull-request-reviewer[bot]", False),
    ):
        check(f"payload: {label} lacks a required payload: {want} (#4402)",
              LACKS_REQUIRED_PAYLOAD(text, state, login) is want)

    items_same_reviewer = [
        (
            "comment",
            "2026-08-26T00:00:00Z",
            (
                "**Claude finished** review\n\n### Verdict\n\n"
                "**Needs more work** -- two findings remain.\n\n"
                "(reviewed at `oldsha00`)"
            ),
            "",
            "",
            "github-actions",
        ),
        (
            "comment",
            "2026-08-26T01:00:00Z",
            (
                "**Claude finished** review\n\n### Verdict\n\n"
                "**Ready for merge**\n\n(reviewed at `sha123`)"
            ),
            "",
            "",
            "github-actions",
        ),
    ]
    sr_ok, sr_issues = checker.check_latest_verdict(items_same_reviewer)
    check(
        "check_latest_verdict: later clean from the SAME reviewer still supersedes",
        sr_ok and not any(
            ("NOT clean" in i and not i.startswith("NOTE:")) for i in sr_issues
        ),
    )
    check(
        "_reviewer_identity: Claude and Antigravity differ under the same bot login",
        checker._reviewer_identity(items_cross_reviewer[0][2], "github-actions")
        == "Claude"
        and checker._reviewer_identity(items_cross_reviewer[1][2], "github-actions")
        == "Antigravity",
    )

    quoted_claude_in_agy = (
        "### \U0001f916 Antigravity Agent Report (Code-Review)\n\n"
        "Reviewed HEAD sha123.\n\n"
        "Round 1 opened with **Claude finished** at the earlier SHA.\n\n"
        "Verdict: Clean / Ready for merge."
    )
    check(
        "_reviewer_identity: a later quote of Claude's opener does not inherit Claude",
        checker._reviewer_identity(quoted_claude_in_agy, "github-actions")
        == "Antigravity",
    )
    items_quoted = [
        items_cross_reviewer[0],
        (
            "comment",
            "2026-08-26T01:00:00Z",
            quoted_claude_in_agy,
            "",
            "",
            "github-actions",
        ),
    ]
    q_ok, q_issues = checker.check_latest_verdict(items_quoted)
    check(
        "check_latest_verdict: quoted Claude opener in an Antigravity all-clear "
        "does not collapse the two reviewers (#2274)",
        (not q_ok) and any("Claude" in i and "different reviewer" in i for i in q_issues),
    )

    quoted_claude_same_para = (
        "### \U0001f916 Antigravity Agent Report (Code-Review)\n"
        "Round 1 opened with **Claude finished** at the earlier SHA.\n\n"
        "Verdict: Clean / Ready for merge."
    )
    check(
        "_reviewer_identity: Claude quoted on line 2 of an Antigravity header "
        "does not inherit Claude",
        checker._reviewer_identity(quoted_claude_same_para, "github-actions")
        == "Antigravity",
    )
    quoted_claude_on_agy_first_line = (
        "### \U0001f916 Antigravity Agent Report --- see **Claude finished** "
        "from round 1"
    )
    check(
        "_reviewer_identity: leftmost marker on the first line wins, not "
        "REVIEW_AGENT_MARKERS dict order",
        checker._reviewer_identity(quoted_claude_on_agy_first_line, "github-actions")
        == "Antigravity",
    )
    items_first_line_quote = [
        items_cross_reviewer[0],
        (
            "comment",
            "2026-08-26T01:00:00Z",
            quoted_claude_on_agy_first_line + "\n\nVerdict: Clean / Ready for merge.",
            "",
            "",
            "github-actions",
        ),
    ]
    fl_ok, fl_issues = checker.check_latest_verdict(items_first_line_quote)
    check(
        "check_latest_verdict: Antigravity header quoting Claude on the same "
        "line does not collapse the two reviewers (#2274)",
        (not fl_ok) and any("Claude" in i and "different reviewer" in i for i in fl_issues),
    )
    # Morrison-Lab/gha#1255, 2026-10-26: the router posted an Argon FINDINGS
    # review under the owner's login with the header below, which carried no
    # known agent marker, so its identity fell back to the login. The later
    # CLEAN reports open with the Antigravity header, a different identity, and
    # so never superseded it: the checker kept reading a stale FINDINGS as the
    # latest verdict although the same reviewer had since passed the head.
    argon_findings = (
        "## Independent adversarial review at `73866348` (Argon / `agy`, "
        "verified by Claude Code)\n\n"
        "Reviewer: Antigravity CLI (`agy --mode plan`, no tools).\n\n"
        "### Findings\n\n**1. False positive on ordinary code.**\n\n"
        "### Verdict\n\nVERDICT: FINDINGS (not clean): items 1 and 2.\n\n"
        "Reviewed-Commit: 73866348e01e18666d82ec4b888186c76fc574d3\n\n"
        "_Posted by Claude Code (AI agent) --- not written by a human._\n"
    )
    argon_clean = (
        "### \U0001f916 Antigravity agent report\n\n"
        "### Cross-harness review (Argon: Gemini 4 Argon (Medium) via "
        "Antigravity `agy` 1.3.5) at 91bb0f0\n\n"
        "### Verdict\n\nVERDICT: CLEAN\n\n"
        "Reviewed-Commit: 91bb0f0b21766a825ee315a3ad38c3e73e573846\n\n"
        "_Posted by Claude Code (AI agent) --- not written by a human._\n"
    )
    check(
        "_reviewer_identity: an Argon `Independent adversarial review` header "
        "is Antigravity, not the posting login",
        checker._reviewer_identity(argon_findings, "dem-extra1") == "Antigravity",
    )
    check(
        "classify_verdict: the Argon FINDINGS body still reads as not-clean",
        checker.classify_verdict(argon_findings, "", "dem-extra1") == "not-clean",
    )
    items_argon = [
        ("comment", "2026-10-26T10:03:27Z", argon_findings, "", "", "dem-extra1"),
        ("comment", "2026-10-26T10:06:00Z", argon_clean, "", "", "dem-extra1"),
    ]
    with contextlib.redirect_stdout(io.StringIO()):
        ar_ok, ar_issues = checker.check_latest_verdict(items_argon)
    check(
        "check_latest_verdict: a later Argon CLEAN at a newer head supersedes "
        "the same reviewer's earlier FINDINGS (gha#1255)",
        ar_ok and not any(not i.startswith("NOTE:") for i in ar_issues),
    )
    items_argon_reversed = [
        ("comment", "2026-10-26T10:03:27Z", argon_clean, "", "", "dem-extra1"),
        ("comment", "2026-10-26T10:06:00Z", argon_findings, "", "", "dem-extra1"),
    ]
    with contextlib.redirect_stdout(io.StringIO()):
        ar2_ok, _ar2_issues = checker.check_latest_verdict(items_argon_reversed)
    check(
        "check_latest_verdict: an Argon FINDINGS posted AFTER the CLEAN still blocks",
        not ar2_ok,
    )
    items_argon_vs_claude = [
        ("comment", "2026-10-26T10:03:27Z", argon_findings, "", "", "dem-extra1"),
        (
            "comment",
            "2026-10-26T10:06:37Z",
            "**Claude finished review** --- [View run](x)\n\n### Verdict\n\n"
            "**Ready for merge**",
            "",
            "",
            "github-actions[bot]",
        ),
    ]
    with contextlib.redirect_stdout(io.StringIO()):
        avc_ok, _avc_issues = checker.check_latest_verdict(items_argon_vs_claude)
    check(
        "check_latest_verdict: a Claude CLEAN does not supersede an Argon FINDINGS "
        "(different reviewers, #2274)",
        not avc_ok,
    )
    unmarked_ga = (
        "**Round-2 verification** --- adversarial re-check.\n\n"
        "### Verdict\n\n**Ready for merge**"
    )
    check(
        "_reviewer_identity: a shared-login body with no first-line agent "
        "marker falls back to the login",
        checker._reviewer_identity(unmarked_ga, "github-actions") == "github-actions",
    )
    quoted_claude_multi_backtick = (
        "A quote of ``**Claude finished**`` on the first line.\n\n"
        "### Verdict\n\n**Ready for merge**"
    )
    check(
        "_reviewer_identity: multi-backtick quoted agent marker falls back to login (#2525)",
        checker._reviewer_identity(quoted_claude_multi_backtick, "github-actions") == "github-actions",
    )
    items_unmarked_after_claude = [
        items_cross_reviewer[0],
        (
            "comment",
            "2026-08-26T01:00:00Z",
            unmarked_ga,
            "",
            "",
            "github-actions",
        ),
    ]
    um_ok, um_issues = checker.check_latest_verdict(items_unmarked_after_claude)
    check(
        "check_latest_verdict: an unmarked later all-clear does not clear a "
        "marked Claude not-clean (#2274 residual: unmarked bodies share the "
        "login, which is a different identity from Claude)",
        (not um_ok) and any("Claude" in i and "different reviewer" in i for i in um_issues),
    )
    items_same_para = [
        items_cross_reviewer[0],
        (
            "comment",
            "2026-08-26T01:00:00Z",
            quoted_claude_same_para,
            "",
            "",
            "github-actions",
        ),
    ]
    sp_ok, sp_issues = checker.check_latest_verdict(items_same_para)
    check(
        "check_latest_verdict: same-paragraph Claude quote in an Antigravity "
        "all-clear does not collapse the two reviewers (#2274)",
        (not sp_ok) and any("Claude" in i and "different reviewer" in i for i in sp_issues),
    )

    check(
        "_reviewer_identity: Jules login is Jules on both block and approve",
        checker._reviewer_identity("VERDICT: block -- two findings.", "jules[bot]")
        == "Jules"
        and checker._reviewer_identity(
            "VERDICT: approve\n\nReady for merge.", "jules[bot]"
        )
        == "Jules",
    )
    items_jules = [
        (
            "comment",
            "2026-08-26T00:00:00Z",
            "VERDICT: block -- two findings must be addressed.",
            "",
            "",
            "jules[bot]",
        ),
        (
            "comment",
            "2026-08-26T01:00:00Z",
            "VERDICT: approve\n\nReady for merge.",
            "",
            "",
            "jules[bot]",
        ),
    ]
    ju_ok, ju_issues = checker.check_latest_verdict(items_jules)
    check(
        "check_latest_verdict: later Jules approve supersedes Jules block "
        "(same reviewer, #2274)",
        ju_ok and not any(
            ("NOT clean" in i and not i.startswith("NOTE:")) for i in ju_issues
        ),
    )

    copilot_cr = (
        "review",
        "2026-08-26T00:00:00Z",
        "Please rename the helper.",
        "oldsha00",
        "CHANGES_REQUESTED",
        "copilot-pull-request-reviewer[bot]",
    )
    claude_ready = items_same_reviewer[1]
    cr_ok, cr_issues = checker.check_latest_verdict([copilot_cr, claude_ready])
    check(
        "check_latest_verdict: Copilot CHANGES_REQUESTED is not cleared by a "
        "later Claude all-clear (#2274)",
        # The blocker names the reviewer IDENTITY, which for every Copilot
        # login spelling is now "Copilot" (ai-config#3066). The assertion is
        # unchanged in substance: Copilot's own standing not-clean is still
        # what has to survive Claude's later all-clear.
        (not cr_ok) and any("Copilot" in i for i in cr_issues),
    )
    cr_approved_ok, cr_approved_issues = checker.check_latest_verdict(
        [copilot_cr, claude_ready],
        approved_authors={"copilot-pull-request-reviewer[bot]"},
    )
    check(
        "check_latest_verdict: Copilot APPROVED supersedes Copilot's own "
        "earlier CHANGES_REQUESTED",
        cr_approved_ok and not any(
            ("NOT clean" in i and not i.startswith("NOTE:"))
            for i in cr_approved_issues
        ),
    )
    copilot_empty_approved = (
        "review",
        "2026-08-26T01:00:00Z",
        "",
        "sha123",
        "APPROVED",
        "copilot-pull-request-reviewer[bot]",
    )
    cr_then_approved_ok, cr_then_approved_issues = checker.check_latest_verdict(
        [copilot_cr, copilot_empty_approved],
        approved_authors={"copilot-pull-request-reviewer[bot]"},
    )
    check(
        "check_latest_verdict: Copilot empty APPROVED after CR is still "
        "cleared when Copilot is in approved_authors",
        cr_then_approved_ok and not any(
            ("NOT clean" in i and not i.startswith("NOTE:"))
            for i in cr_then_approved_issues
        ),
    )
    cr_then_approved_uncleared_ok, cr_then_approved_uncleared = (
        checker.check_latest_verdict([copilot_cr, copilot_empty_approved])
    )
    check(
        "check_latest_verdict: Copilot empty APPROVED does not clear CR "
        "without approved_authors",
        (not cr_then_approved_uncleared_ok)
        and any("Latest verdict-bearing review statement" in i for i in cr_then_approved_uncleared),
    )
    jules_cr = (
        "review",
        "2026-08-26T00:00:00Z",
        "VERDICT: block -- rename the helper.",
        "oldsha00",
        "CHANGES_REQUESTED",
        "jules[bot]",
    )
    jules_cr_ok, jules_cr_issues = checker.check_latest_verdict(
        [jules_cr, claude_ready],
    )
    check(
        "check_latest_verdict: Jules CHANGES_REQUESTED is not cleared by a "
        "later Claude all-clear (#2274)",
        (not jules_cr_ok) and any("Jules" in i for i in jules_cr_issues),
    )
    jules_approved_ok, jules_approved_issues = checker.check_latest_verdict(
        [jules_cr, claude_ready],
        approved_authors={"jules[bot]"},
    )
    check(
        "check_latest_verdict: Jules APPROVED supersedes Jules's own "
        "earlier CHANGES_REQUESTED",
        jules_approved_ok and not any(
            ("NOT clean" in i and not i.startswith("NOTE:"))
            for i in jules_approved_issues
        ),
    )
    ga_ok, ga_issues = checker.check_latest_verdict(
        items_cross_reviewer,
        approved_authors={"github-actions"},
    )
    check(
        "check_latest_verdict: a github-actions APPROVED does not clear Claude "
        "(shared login, #2274)",
        (not ga_ok) and any("Claude" in i and "different reviewer" in i for i in ga_issues),
    )

    # Regression (PR #2180 round 11): incidental prose negation outside verdict section does not fail
    incidental_negation_comment = {
        "createdAt": "2026-08-06T00:00:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "**Claude finished** review\n\n"
            "The working tree wasn't clean until I reran git status.\n\n"
            "### Verdict\n\n"
            "**Ready for merge** -- all findings addressed.\n\n"
            "(reviewed at `sha123`)\n\n"
            "Note: this isn't ready for python 2, but python 2 is deprecated."
        ),
    }
    mock_inc = json.dumps({"comments": [incidental_negation_comment], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_inc):
        inc_ok, inc_issues = checker.check_review_comments("1160", "sha123", TEST_REPO)
        check(
            "check_review_comments: incidental prose negation outside verdict section does not raise finding",
            inc_ok and inc_issues == [],
        )
    check(
        "classify_verdict: incidental prose negation outside verdict section returns clean",
        checker.classify_verdict(incidental_negation_comment["body"]) == "clean",
    )
    check(
        "classify_verdict: unmarked prose rejection in verdict paragraph returns not-clean",
        checker.classify_verdict(non_head_prose_round1["body"]) == "not-clean",
    )

    # Regression (PR #2180 round 12): 'Needs more work: none identified' evaluates to clean
    needs_work_none_comment = {
        "createdAt": "2026-08-06T00:00:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "**Claude finished** review\n\n### Verdict\n\n"
            "Needs more work: none identified\n\n"
            "**Ready for merge**\n\n"
            "(reviewed at `sha123`)"
        ),
    }
    mock_nwn = json.dumps({"comments": [needs_work_none_comment], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_nwn):
        nwn_ok, nwn_issues = checker.check_review_comments("1160", "sha123", TEST_REPO)
        check(
            "check_review_comments: 'Needs more work: none identified' evaluates to clean",
            nwn_ok and nwn_issues == [],
        )
    check(
        "classify_verdict: 'Needs more work: none identified' classifies as clean",
        checker.classify_verdict(needs_work_none_comment["body"]) == "clean",
    )

    # Regression (ai-config#3937): NOT_CLEAN_NEGATION_SUFFIX must not cross a
    # blank line / paragraph break into a next-paragraph "None ...".
    # Stated not-clean verdicts must remain not-clean.
    base_nwn = "### Verdict\n**Needs more work**\n\n%s\n"
    check(
        "classify_verdict: next-paragraph 'None are deferred...' does NOT blank not-clean verdict (#3937)",
        checker.classify_verdict(base_nwn % "None are deferred; all five are addressed.") == "not-clean",
    )
    check(
        "classify_verdict: next-paragraph 'None are blocked.' does NOT blank not-clean verdict (#3937)",
        checker.classify_verdict(base_nwn % "None are blocked.") == "not-clean",
    )
    check(
        "classify_verdict: next-paragraph 'Nothing is deferred.' does NOT blank not-clean verdict (#3937)",
        checker.classify_verdict(base_nwn % "Nothing is deferred.") == "not-clean",
    )
    # The `Needs ... work` path shares the #2359 contrast guard.
    check(
        "classify_verdict: 'Needs more work: none, but X' stays not-clean (#2359)",
        checker.classify_verdict(
            "### Verdict\nNeeds more work: none, but the login flow is broken.\n"
        ) == "not-clean",
    )
    check(
        "classify_verdict: 'Needs more work: nothing major, however X' stays not-clean (#2359)",
        checker.classify_verdict(
            "### Verdict\nNeeds more work: nothing major, however the cache leaks.\n"
        ) == "not-clean",
    )
    check(
        "classify_verdict: 'Needs more work: nothing' with a contrast on the next line stays not-clean (#2359)",
        checker.classify_verdict(
            "### Verdict\nNeeds more work: nothing major\nbesides the cache leak.\n"
        ) == "not-clean",
    )
    for _nwn_tail in (
        "none. Nonetheless the cache leaks.",
        "none. Nevertheless the cache leaks.",
        "none. That said, the cache leaks.",
        "none, albeit the cache leaks.",
        "none, with the exception of the cache leak.",
        "none, short of the cache leak.",
        "none. Yet, the cache leaks.",
        "none\r\nbut the cache leaks.",
        "0-day exploit in the auth handler.",
    ):
        check(
            f"classify_verdict: 'Needs more work: {_nwn_tail!r}' stays not-clean (#2359)",
            checker.classify_verdict(
                "### Verdict\nNeeds more work: " + _nwn_tail + "\n"
            ) == "not-clean",
        )
    # Verification prose in a later sentence of the same paragraph stays
    # clean: only the negation's own sentence and the opening of the next
    # one are read for a contrast.
    for _heading in ("### Findings", "## Nits", "### Issues"):
        for _tail in (
            "None.\nChecked the parser and tests; they still pass.",
            "None.\nI only reviewed the changed files.",
            "None. I verified all claims while reading the diff.",
            "No blockers. The author fixed it instead of deferring.",
            "None. Ran the suite; all pass but one skipped.",
            "0 findings. CI passes, though slowly.",
            "0 issues.\nThe tests all pass, while the lint is slow.",
            # while/still/only/just count only after a comma.
            "No issues while reading.",
            "No issues found while reviewing; checks pass.",
            "No issues in just one pass.",
            "No issues, with no exceptions.",
            # Ordinary words and identifiers, not contrasts.
            "No issues in the save path.",
            "None in bar.py.",
            "No issues found in foo/bar.",
            "No issues with the progress bar.",
            "No issues in the try/except block.",
            "No issues in the minus-sign handling.",
            "No issues; it uses a set instead of a list.",
            "No issues in handle_except_clause or is_yet_done.",
        ):
            _body = (
                _heading + "\n\n" + _tail + "\n\n### Verdict: Ready for merge\n"
            )
            check(
                f"{_heading} verification prose {_tail!r} stays clean (#2359)",
                checker._unresolved_finding_pattern(_body) is None,
            )
    # A heading, list item or blockquote on the next line ends the scan, so
    # its prose is not read as the empty section's contrast.
    for _body in (
        "## Nits\nNone\n## Verdict\nReady for merge, but wait for CI.\n",
    ):
        check(
            f"next-line block {_body!r} stays clean (#2359)",
            checker._unresolved_finding_pattern(_body) is None,
        )
    # An item or quote after the "None" is a listed finding as far as the scan
    # can tell, so the section is flagged for the item (ai-config#2417), while
    # the contrast guard still stops at the end of the negation's own line.
    for _body in (
        "## Nits\nNone\n- Checked the diff, but fine\n",
        "## Nits\nNone\n> Quoted: but fine\n",
        "## Nits\nNone\n1. Checked the diff, but fine\n",
        "## Nits\nNone.\n- Still waiting on CI\n",
        "## Nits\nNone.\n> However, quoted from the thread\n",
    ):
        check(
            f"next-line block {_body!r} is no contrast for the negation (#2359)",
            bool(checker.FINDING_HEADING_NEGATION_SUFFIX.search(
                checker._negation_suffix(_body, len("## Nits")))),
        )
        check(
            f"next-line block {_body!r} is flagged as a listed item (#2417)",
            checker._unresolved_finding_pattern(_body) is not None,
        )
    # In-scope contrasts in the negation's own sentence, or opening the next.
    for _tail in (
        "None, save one: foo leaks.",
        "None, just the leak in foo.",
        "No issues, just a nit: foo leaks.",
        "None, only the cache leaks.",
        "None. Still, the cache leaks.",
        "No issues. That said, the cache leaks.",
        "None. On the other hand, the cache leaks.",
        "None. That being said, the cache leaks.",
        "None. Even so, the cache leaks.",
        "None. Even though, the cache leaks.",
        "None.\n**However**, the cache leaks.",
        "None.\nBut the cache leaks on retry.",
        "None, _but_ the cache leaks.",
        "None. _However_, the cache leaks.",
        "None. (However, the loop leaks.)",
        "None. 'But' the loop leaks.",
        "None. [However, the loop leaks.]",
        "None, **only** the cache leaks.",
        "None, bar the crash in login.",
        "None, instead the cache leaks.",
        "No issues; only the cache leaks.",
        "No issues - only the cache leaks.",
        "No issues -- bar the crash.",
        "No issues, with one exception: the cache leaks.",
        "No issues, with a few exceptions.",
        "No issues." + chr(0xA0) + "However, the cache leaks.",
        "No issues, except the leak in login.",
        "Nothing blocking yet the cache is never cleared.",
        "Nothing besides the crash on empty input.",
        "None beyond the leak in login.",
        "No issues other than the crash.",
        "Nothing apart from the leak in login.",
        "No bugs, aside from the crash.",
        "Nothing save for the crash.",
        "Nothing unless the login flow counts.",
        "Nothing in the parser, whereas the lexer is broken.",
        # An abbreviation does not end the negation's sentence.
        "None, i.e. nothing broken, but the cache leaks.",
        "None, e.g. the parser, but the lexer leaks.",
        "No issues (see Fig. 2), but the cache leaks.",
        "Nothing major vs. the base, however the cache leaks.",
        "No issues, cf. item 3, but the cache leaks.",
    ) + tuple(f"None, {_w} the cache leak." for _w in (
        "excepting", "excluding", "notwithstanding", "outside of", "whilst",
    )) + tuple(f"None. {_m}, the cache leaks." for _m in (
        "Conversely", "In contrast", "Despite this", "Despite that", "Rather",
        "At the same time", "Having said that", "Whereas", "All the same",
        "With that said", "Then again", "Albeit",
    )):
        for _heading in ("## Nits", "### Findings"):
            check(
                f"{_heading} + {_tail!r} is a finding (#2359, #5402)",
                checker._unresolved_finding_pattern(
                    _heading + "\n\n" + _tail + "\n"
                ) is not None,
            )
    # The `### Findings` heading also resolves through a heading trailer and
    # a hard-wrapped first line; both share the guard (#5402).
    for _label, _body in (
        ("CRLF hard-wrapped 'However'",
         "### Findings\n\nNo issues\r\nHowever, X is broken.\r\n"),
        ("heading trailer 'none, but'",
         "### Findings: none, but X leaks.\n\nMore text.\n"),
        ("heading trailer then a next-line 'However'",
         "### Findings: None\nHowever, the leak.\n"),
        ("'0-day'", "### Findings\n\n0-day exploit possible\n"),
    ):
        check(
            f"### Findings + {_label} is a finding (#5402)",
            checker._unresolved_finding_pattern(_body) is not None,
        )
    for _label, _body in (
        ("'None.'", "### Findings\n\nNone.\n"),
        ("'0 findings.'", "### Findings\n\n0 findings.\n"),
        ("trailer 'none'", "### Findings: none\n\nSee the thread, but fine.\n"),
        ("'None.' then a 'but' paragraph",
         "### Findings\n\nNone.\n\nI checked the thread, but it is fine.\n"),
        ("'- None.' bullet", "### Findings\n\n- None.\n"),
    ):
        check(
            f"### Findings + {_label} stays clean (#5402 control)",
            checker._unresolved_finding_pattern(_body) is None,
        )
    # Long whitespace runs must not make the guard quadratic: before the
    # bounded openers, 20,000 spaces took about 6 s and " -" * 10,000 9 s.
    _t0 = time.monotonic()
    for _run in (" ", " -", "\t", chr(0xA0), ", ", "\n", "\r\n", " ; *"):
        _text = "None" + _run * (20000 // len(_run)) + "x"
        checker.NOT_CLEAN_NEGATION_SUFFIX.match(_text)
        checker.FINDING_HEADING_NEGATION_SUFFIX.match(_text)
    check("whitespace runs after a negation scan in under 2 s (#2359)",
          time.monotonic() - _t0 < 2.0)
    # _negation_suffix bounds each match's scan (ai-config#5401): it keeps the
    # blank line between a heading and its "None.", stops at the next
    # paragraph break, and caps a paragraph with no break.
    check(
        "_negation_suffix keeps a heading's blank line and stops at the next break",
        checker._negation_suffix("## Nits\n\nNone.\n\nNext.", 7) == "\n\nNone.",
    )
    check(
        "_negation_suffix stops at a CRLF paragraph break",
        checker._negation_suffix("## Nits\r\n\r\nNone.\r\n\r\nNext.", 7)
        == "\r\n\r\nNone.",
    )
    check(
        "_negation_suffix caps a paragraph with no break",
        len(checker._negation_suffix("x" + "y" * 5000, 1))
        == checker.NEGATION_SUFFIX_CAP,
    )
    # A contrast past the old 60-character slice is now seen, on the
    # `## Nits` path and the `Needs more work` path alike (#5401).
    _late = ("None in the parser module, the lexer module or any of their many"
             " unit tests, but the lexer leaks.")
    check(
        "## Nits + a contrast past 60 characters is a finding (#5401)",
        checker._unresolved_finding_pattern("## Nits\n\n" + _late + "\n")
        is not None,
    )
    check(
        "classify_verdict: 'Needs more work:' + a late contrast stays not-clean (#5401)",
        checker.classify_verdict("### Verdict\nNeeds more work: " + _late + "\n")
        == "not-clean",
    )
    # A contrast inside the cap is seen, and a paragraph that runs past the
    # cap never clears, since its end was not read (ai-config#5389).
    _pad = "x " * ((checker.NEGATION_SUFFIX_CAP - 200) // 2)
    check(
        "a contrast inside NEGATION_SUFFIX_CAP is seen (#5401)",
        checker._unresolved_finding_pattern(
            "## Nits\n\nNone in " + _pad + "but the login flow is broken.\n"
        ) is not None,
    )
    check(
        "a paragraph inside NEGATION_SUFFIX_CAP with no contrast is clean (#5389)",
        checker._unresolved_finding_pattern(
            "## Nits\n\nNone in " + _pad + "at all.\n"
        ) is None,
    )
    _pad = "x " * (checker.NEGATION_SUFFIX_CAP // 2 + 100)
    for _heading in ("## Nits", "### Findings"):
        check(
            f"{_heading} + a contrast beyond NEGATION_SUFFIX_CAP is a finding (#5389)",
            checker._unresolved_finding_pattern(
                _heading + "\n\nNone in " + _pad + "but the login flow is broken.\n"
            ) is not None,
        )
    check(
        "a long next section does not count toward NEGATION_SUFFIX_CAP (#5389)",
        checker._unresolved_finding_pattern(
            "## Nits\nNone.\n## Verdict\nReady for merge. " + _pad + "\n"
        ) is None,
    )
    # A defect stated with no contrast word, and a contrast that opens the
    # next paragraph (ai-config#5389).
    for _tail in (
        "None. Next item: the login flow is broken.",
        "No issues found. The retry loop leaks a file handle.",
        "Nothing wrong with the parser; the lexer is broken.",
        "0 regressions, a crash exists",
        "None. I ran it and the lexer is still broken.",
        "None. `parse()` crashes on an empty file.",
        "None. There is a race condition in the cache.",
        "None. There's a memory leak in the pool.",
        "None.\nThe v1.2 parser hangs on CRLF input.",
        "None. The sign in the update is wrong.",
        "None. (The lexer is broken.)",
        "**None.** The lexer is broken.",
        "None.\n\nBut the cache leaks.",
        "None.\r\n\r\nHowever, the cache leaks.",
        "None.\n\n**That said**, the cache is never cleared.",
        "None.\n- The lexer is broken.",
        "None.\n- The docs read well.\n- The lexer is broken.",
        "None.\n\n- The lexer is broken.",
        "None.\n\nThe lexer is broken.",
        "None.\n\nThe docs read well.\n\nThe lexer is broken.",
        "None.\n- The docs read well.\n\nBut the cache is never cleared.",
        "None. The parser crashes and is not fixed.",
        "None. The parser crashes and the test is fixed.",
        "None. The parser crashes, but the test is fixed.",
        "None. The parser crashes and has not been resolved.",
        "None.\n\n#### Details\nThe lexer is broken.",
        "None.\n\n#### Notes without a period\n\nThe lexer is broken.",
        "None.\n\n#### Details\n\nBut the cache is never cleared.",
        "None\n\nNo tests changed\n\nThe lexer is broken.",
        # "still" opens a contrast, so this harmless line costs a second look.
        "None.\n\nStill, CI is green.",
    ):
        for _heading in ("## Nits", "### Findings"):
            check(
                f"{_heading} + {_tail!r} is a finding (#5389)",
                checker._unresolved_finding_pattern(
                    _heading + "\n\n" + _tail + "\n"
                ) is not None,
            )
        check(
            f"classify_verdict: 'Needs more work: {_tail!r}' stays not-clean (#5389)",
            checker.classify_verdict(
                "### Verdict\nNeeds more work: " + _tail + "\n"
            ) == "not-clean",
        )
    # A denial, a condition, a search, the past, and what a check does are not defects.
    for _tail in (
        "None. The loop no longer leaks a handle.",
        "None. The check warns when a link is broken.",
        "None. I confirmed that the old parser crashes and the new one does not.",
        "None. The earlier crash is fixed.",
        "None. The parser crashes without this change, and the test pins it.",
        "None. There is no race condition in the cache.",
        "None. The lint fails on a warning, as the page says.",
        "None. The message names the link that is broken.",
        "None. I looked for a leak or a crash, and found neither.",
        "None. I checked the pool for memory leaks.",
        "None. The test was wrong before this commit.",
        "None.\n\nI checked the thread, but it is fine.",
        "None.\n\nThe diff only renames a file.",
        "None.\n\nI ran the tests.\n\nThe parser no longer crashes.",
        "None.\n\n## Verdict\nReady for merge. The old lexer is broken on main.",
        "None.\n\n#### Details\nThe parser no longer crashes.",
        "None. The parser crashes without the fix.",
        "None.\n\n## Verdict\nHowever small, the change is ready.",
    ):
        for _heading in ("## Nits", "### Findings"):
            check(
                f"{_heading} + {_tail!r} stays clean (#5389)",
                checker._unresolved_finding_pattern(
                    _heading + "\n\n" + _tail + "\n"
                ) is None,
            )
    check(
        "classify_verdict: a defect under a heading right after 'Needs more work: None.' stays not-clean (#5389)",
        checker.classify_verdict(
            "### Verdict\nNeeds more work: None.\n#### Details\nThe lexer is broken.\n"
        ) == "not-clean",
    )
    for _next in ("The parser crashes on empty input.", "However small, it is ready."):
        for _heading in ("## Summary", "### Summary"):
            check(
                f"classify_verdict: {_heading} right after 'Needs more work: None.' "
                f"starts another section: {_next!r} (#5389)",
                checker.classify_verdict(
                    f"### Verdict\nNeeds more work: None.\n{_heading}\n{_next}\n"
                ) != "not-clean",
            )
    for _text in (
        "The code that handles retries is broken.",
        "The parser for config files is still wrong.",
        "The code that checks for errors is broken.",
        "The parser crashes on fixed-width input.",
        "The pool leaks a handle in the fixed-size allocator.",
        "The parser crashes on fixed input.",
        "The parser still crashes after the leak is fixed.",
        "The parser crashes when the flag is fixed.",
        "The parser crashes although the leak is fixed.",
        "The parser crashes unless the leak is fixed.",
        "The parser crashes before the leak is fixed.",
        "The parser crashes whereas the leak is fixed.",
        "\n\nI ran the tests.\n\nBut the cache is never cleared.",
        "\n\nI ran the tests.\n\nThey pass.\n\n- However, the cache is never cleared.",
        "The code that was added is broken.",
        "The parser that used to work is broken.",
        "\n\n#### The lexer crashes",
        "\n\n#### The lexer crashes\nSee the log.",
        "\n\n- But the cache is never cleared.",
        "\n\n> However, the cache is never cleared.",
        "The parser crashes \u2014 the unit test is fixed.",
        "The parser crashes - the unit test is fixed.",
        "The parser crashes: the unit test is fixed.",
        "\n\n#### Details\nThe lexer is broken.",
        "\n\n  #### Details\nThe lexer is broken.",
    ):
        check(
            f"a defect after 'None.' keeps the finding: {_text!r} (#5389)",
            checker.classify_verdict(f"**Needs more work**: None. {_text}\n")
            == "not-clean"
            and checker._unresolved_finding_pattern(
                f"### Findings\n\nNone. {_text}\n") is not None,
        )
    for _body in (
        "## Nits\nNone\nThe lexer is broken.\n",
        "## Nits\n\nNo issues found and the parser crashes.\n",
        "**Nits**\n\nNone\nThe lexer is broken.\n",
    ):
        check(f"a negation with no period does not hide a defect: {_body!r} (#5389)",
              checker._unresolved_finding_pattern(_body) is not None)
    _long = ("The lexer reads well. " * 40 + "\n\n") * 4
    check("a long bold section after a negated bold label does not flag it (#5389)",
          checker._unresolved_finding_pattern(
              f"**Nits**\n\n**None.**\n\n**Summary**\n\n{_long}The old lexer is broken.\n")
          is None)
    check("a bold label's section ends when 'None.' is on the label's line (#5389)",
          checker.classify_verdict(
              "### Verdict\n**Needs more work**: None.\n\n"
              "**Summary**\nThe old lexer is broken on main.\n") != "not-clean")
    check("a list item 'But' right after a negation keeps the finding (#5389)",
          checker.classify_verdict(
              "### Verdict\nNeeds more work: None.\n- But the cache is never cleared.\n")
          == "not-clean")
    check("a list item 'But' after a subheading's text keeps the finding (#5389)",
          checker._unresolved_finding_pattern(
              "## Nits\n\nNone.\n\n#### Details\n\nSome text\n"
              "- But the cache is never cleared.\n") is not None)
    check("a defect under a subheading that ends in 'that' keeps the finding (#5389)",
          checker._unresolved_finding_pattern(
              "### Findings\n\nNone.\n\n#### Steps that\nThe parser crashes.\n")
          is not None)
    check("'fixed' after a closing parenthesis does not settle a defect (#5389)",
          checker._unresolved_finding_pattern(
              "### Findings\n\nNone. (The parser crashes) the test is fixed.\n")
          is not None)
    for _text in (
        "The fix is broken.",
        "The fixes are wrong.",
        "This fix crashes on empty input.",
        "The parser crashes without the leak fixed.",
        "The parser crashes with the leak fixed.",
        "The parser crashes despite the leak being fixed.",
    ):
        check(f"a defect about a fix keeps the finding: {_text!r} (#5389)",
              checker._unresolved_finding_pattern(
                  f"### Findings\n\nNone. {_text}\n") is not None)
    check("a defect 'before this guard' keeps the finding (#5389)",
          checker._unresolved_finding_pattern(
              "### Findings\n\nNone. The parser crashes before this guard runs.\n")
          is not None)
    check("a defect 'before this change' clears the finding (#5389)",
          checker._unresolved_finding_pattern(
              "### Findings\n\nNone. The parser crashes before this change.\n")
          is None)
    check("a subheading's text past the text read keeps the finding (#5389)",
          checker._unresolved_finding_pattern(
              f"### Findings\n\nNone.\n\n#### Details\n\n{_long}The lexer is broken.\n")
          is not None)
    check("a section whose end is past the text read keeps the finding (#5389)",
          checker._unresolved_finding_pattern(
              f"## Nits\n\nNone.\n\n{_long}The lexer is broken.\n") is not None)
    check("a verdict's negation with no period does not hide a defect (#5389)",
          checker.classify_verdict(
              "### Verdict\nNeeds more work: None\nThe lexer is broken.\n") == "not-clean")
    check("a negation with no period and a harmless next line clears (#5389)",
          checker._unresolved_finding_pattern("## Nits\nNone\nThe lexer reads well.\n") is None)
    for _text in (
        "The check warns that the link is broken.",
        "This fixes crashes in the parser.",
        "The change is meant to fix leaks.",
        "The parser crashes without this change.",
        "The test that finds memory leaks passes.",
        "The review looked for memory leaks.",
        "It reports a link that is broken.",
        "The parser crashes on fixed-width input before this change.",
        "The old crash remains fixed in this diff.",
        "The leak that was reported is fixed.",
        "The lexer crashes on main (fixed by this pull request).",
        "\n\n#### The lexer no longer crashes",
        "\n\n- Still reads well.\n- Docs match the code.",
        "\n\n## Summary\nThe lexer is broken.",
    ):
        check(
            f"text after 'None.' that states no defect clears: {_text!r} (#5389)",
            checker.classify_verdict(f"**Needs more work**: None. {_text}\n")
            != "not-clean",
        )
    for _text, _stays in (
        ("#### Details\nThe lexer is broken.", True),
        ("#### Details\nIt reads well.\n#### More\nThe lexer is broken.", True),
        ("#### Details\nThe lexer reads well.", False),
        ("## Summary\nThe lexer is broken on main.", False),
    ):
        check(
            f"a bold Nits label and {_text!r}: finding stays is {_stays} (#5389)",
            (checker._unresolved_finding_pattern(
                f"**Nits**\n\nNone.\n\n{_text}\n") is not None) == _stays,
        )
    check(
        "classify_verdict: a harmless list after 'Needs more work: None.' is not a rejection (#5389)",
        checker.classify_verdict(
            "### Verdict\nNeeds more work: None.\n- The lexer reads well.\n"
        ) != "not-clean",
    )
    # The defect scan is linear in a paragraph of clause separators.
    _t0 = time.monotonic()
    for _run in ("a, ", "a b c d e f g h i ", ". ", "- ", "there is "):
        checker._DEFECT_CLAUSE.search(_run * (20000 // len(_run)))
    for _run in ("it crashes) ", "it crashes, ", "it crashes "):
        checker._DEFECT_CLAUSE.search(". " + _run * (20000 // len(_run)) + "is fixed.")
    check("the defect scan reads 160,000 characters in under 2 s (#5389)",
          time.monotonic() - _t0 < 2.0)
    # Many negated headings in one long paragraph must stay linear: an
    # unbounded suffix took 4.5 s on a 62 KB body, the capped one 0.5 s.
    _t0 = time.monotonic()
    checker._unresolved_finding_pattern("### Issues: None\nall good here\n" * 4000)
    check(
        "a 124 KB paragraph of negated headings is scanned in under 6 s (#5401)",
        time.monotonic() - _t0 < 6.0,
    )
    # With no heading above them, each label once walked back to the start.
    _t0 = time.monotonic()
    _pattern = checker._unresolved_finding_pattern("**Nits**\n\nNone.\n\n" * 4000)
    check(
        "4,000 negated bold labels with no heading all clear in under 6 s (#5389)",
        _pattern is None and time.monotonic() - _t0 < 6.0,
    )
    unbolded_nwn = "### Verdict\nNeeds more work\n\nNone are blocked.\n"
    check(
        "classify_verdict: unbolded next-paragraph 'None are blocked.' does NOT blank not-clean verdict (#3937)",
        checker.classify_verdict(unbolded_nwn) == "not-clean",
    )
    check(
        "classify_verdict: same-line '**Needs more work**: none' classifies without not-clean verdict (#3937)",
        checker.classify_verdict("**Needs more work**: none\n") != "not-clean",
    )
    check(
        "classify_verdict: next-line 'Needs more work:\\n  none' classifies without not-clean verdict (#3937)",
        checker.classify_verdict("Needs more work:\n  none\n") != "not-clean",
    )

    # Regression (PR #2180 round 13): '### Findings\n\nNo new high-confidence bugs...' evaluates to clean
    findings_none_comment = {
        "createdAt": "2026-08-06T00:00:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "### Findings\n\n"
            "No new high-confidence bugs or CLAUDE.md violations found in this round's diff.\n\n"
            "### Verdict\n\n"
            "**Ready for merge** -- all findings addressed.\n\n"
            "(reviewed at `sha123`)"
        ),
    }
    mock_fn = json.dumps({"comments": [findings_none_comment], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_fn):
        fn_ok, fn_issues = checker.check_review_comments("1160", "sha123", TEST_REPO)
        check(
            "check_review_comments: '### Findings\\n\\nNo new...' evaluates to clean",
            fn_ok and fn_issues == [],
        )

    # Regression (PR #2180 round 14): 'none of' after rejection keywords does NOT negate the rejection
    rej_none_of_comment = {
        "createdAt": "2026-08-06T00:00:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "**Claude finished** review\n\n### Verdict\n\n"
            "Rejected: none of the fixes from the last round were applied.\n\n"
            "(reviewed at `sha123`)"
        ),
    }
    mock_rno = json.dumps({"comments": [rej_none_of_comment], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_rno):
        rno_ok, rno_issues = checker.check_review_comments("1160", "sha123", TEST_REPO)
        check(
            "check_review_comments: 'Rejected: none of...' fails as not clean",
            (not rno_ok) and any("contains findings" in i for i in rno_issues),
        )
    check(
        "classify_verdict: 'Rejected: none of...' classifies as not-clean",
        checker.classify_verdict(rej_none_of_comment["body"]) == "not-clean",
    )

    not_ready_none_of_comment = {
        "createdAt": "2026-08-06T00:00:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "**Claude finished** review\n\n### Verdict\n\n"
            "This PR is not ready: none of the required tests pass.\n\n"
            "(reviewed at `sha123`)"
        ),
    }
    mock_nrn = json.dumps({"comments": [not_ready_none_of_comment], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_nrn):
        nrn_ok, nrn_issues = checker.check_review_comments("1160", "sha123", TEST_REPO)
        check(
            "check_review_comments: 'not ready: none of...' fails as not clean",
            (not nrn_ok) and any("contains findings" in i for i in nrn_issues),
        )
    check(
        "classify_verdict: 'not ready: none of...' classifies as not-clean",
        checker.classify_verdict(not_ready_none_of_comment["body"]) == "not-clean",
    )

    # Regression: an unmarked, mid-sentence 'ready for merge' mention inside a
    # ### Verdict paragraph that merely recaps or quotes an earlier comment while
    # findings remain open must NOT be classified as clean.
    unmarked_verdict_section_recap = {
        "createdAt": "2026-08-06T00:00:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "**Claude finished** review\n\n### Verdict\n\n"
            "A teammate's earlier comment said this was ready for merge. "
            "I re-checked and both findings from round 1 are still open here.\n\n"
            "(reviewed at `sha123`)"
        ),
    }
    check(
        "classify_verdict: unmarked mid-sentence 'ready for merge' in verdict paragraph does NOT classify as clean",
        checker.classify_verdict(unmarked_verdict_section_recap["body"]) != "clean",
    )

    # Regression (#1202): a CLEAN verdict that merely quotes finding vocabulary
    # inside a code span or double-quotes must NOT be read as raising a finding.
    # Both were live false positives on PRs about the review tooling itself.

    # #1160: clean verdict quoting `**Location:**` inside an inline code span.
    location_codespan_clean = {
        "createdAt": "2026-08-06T00:00:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "### \ud83e\udd16 Antigravity Agent Report (Code-Review)\n\n"
            "Reviewed HEAD sha123.\n\n"
            "Ready for merge. No new findings. The gha#412 inline tag examples "
            "use `**Location:** [file.py:L12]`.\n\nVerdict: Clean / Ready for merge."
        ),
    }
    mock_loc = json.dumps({"comments": [location_codespan_clean], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_loc):
        loc_ok, loc_issues = checker.check_review_comments("1160", "sha123", TEST_REPO)
        check(
            "clean verdict quoting `**Location:**` in a code span passes (#1202)",
            loc_ok and loc_issues == [],
        )

    # #1167: clean verdict discussing "Needs more work" in double quotes.
    needs_work_quoted_clean = {
        "createdAt": "2026-08-06T00:00:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "### \ud83e\udd16 Antigravity Agent Report (Code-Review)\n\n"
            "Reviewed HEAD sha123.\n\n"
            "Ready for merge. No new findings. This PR improves the "
            "`finding_patterns` coverage of \"Needs more work\" verdicts."
        ),
    }
    mock_nwq = json.dumps({"comments": [needs_work_quoted_clean], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_nwq):
        nwq_ok, nwq_issues = checker.check_review_comments("1167", "sha123", TEST_REPO)
        check(
            "clean verdict quoting \"Needs more work\" in double quotes passes (#1202)",
            nwq_ok and nwq_issues == [],
        )

    # Positive control (#1202): a REAL bold `**Location:**` finding label, with no
    # findings heading, must still be detected -- proving the strip removes cited
    # vocabulary only, not genuine (unquoted, uncode-spanned) finding labels.
    location_real_finding = {
        "createdAt": "2026-08-06T00:00:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "### \ud83e\udd16 Antigravity Agent Report (Code-Review)\n\n"
            "Reviewed HEAD sha123.\n\n"
            "**Location:** memories/tools.md:L843 -- broken link syntax."
        ),
    }
    mock_locreal = json.dumps({"comments": [location_real_finding], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_locreal):
        locreal_ok, locreal_issues = checker.check_review_comments("1167", "sha123", TEST_REPO)
        check(
            "real bold **Location:** finding (not quoted) still fails the check (#1202)",
            (not locreal_ok) and len(locreal_issues) > 0,
        )

    # Adversarial (#1231 review): a genuine `**Location:**` finding that happens
    # to fall inside a double-quoted span on the same line must still be detected.
    # The strip preserves a quoted span carrying a bold finding label, so blanking
    # it cannot silently hide a real finding (the unsafe direction).
    quoted_real_finding = {
        "createdAt": "2026-08-06T00:00:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "### 🤖 Antigravity Agent Report (Code-Review)\n\n"
            "Reviewed HEAD sha123.\n\n"
            "He said \"hi. **Location:** foo.py:1 -- bug\" and left."
        ),
    }
    mock_qrf = json.dumps({"comments": [quoted_real_finding], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_qrf):
        qrf_ok, qrf_issues = checker.check_review_comments("1167", "sha123", TEST_REPO)
        check(
            "genuine **Location:** inside a double-quoted span is still detected (#1231 review)",
            (not qrf_ok) and len(qrf_issues) > 0,
        )

    # Adversarial (#1567): an unclosed fence must NOT swallow subsequent text to EOF,
    # ensuring a genuine finding after an unclosed code block is still detected.
    unclosed_fence_finding = {
        "createdAt": "2026-08-06T00:00:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "### \ud83e\udd16 Antigravity Agent Report (Code-Review)\n\n"
            "Reviewed HEAD sha123.\n\n"
            "```python\n"
            "def foo():\n"
            "    pass\n\n"
            "**Location:** foo.py:1 -- real bug after unclosed fence."
        ),
    }
    mock_uff = json.dumps({"comments": [unclosed_fence_finding], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_uff):
        uff_ok, uff_issues = checker.check_review_comments("1167", "sha123", TEST_REPO)
        check(
            "genuine finding after unclosed fence is still detected (#1567)",
            (not uff_ok) and len(uff_issues) > 0,
        )

    # --- Criterion 4: the latest verdict-bearing statement (#1275) ---------
    # Unit-level classification first, so a failure below is attributable.
    check(
        "classify_verdict: 'Needs more work' is not-clean",
        checker.classify_verdict("Round 2: **Needs more work** -- 8 findings.") == "not-clean",
    )
    check(
        "classify_verdict: 'Ready for merge' is clean",
        checker.classify_verdict("Verdict: Clean / Ready for merge.") == "clean",
    )
    check(
        "classify_verdict: a long verification section with no verdict is NEITHER",
        checker.classify_verdict(
            "### Verification\n\nI re-derived every figure. The counts agree. "
            "Every one of the eight items checks out.\n\nNot merging."
        ) == "",
    )
    check(
        "classify_verdict: a QUOTED 'Needs more work' is not a verdict (#1202 strip)",
        checker.classify_verdict(
            "Ready for merge. This PR widens coverage of \"Needs more work\" verdicts."
        ) == "clean",
    )
    # A bold-labeled citation of a PAST verdict's SHA, in the exact shape
    # from ai-config#1752 that #1760 fixes. Neither the code-span nor the
    # quote handling touches this -- there are no quotes, and stripping the
    # backticks first would hide the SHA gate this relies on.
    check(
        "classify_verdict: a bold-plus-SHA PAST-verdict citation is not a "
        "verdict (#1760 strip, verbatim #1752 shape)",
        checker.classify_verdict(
            "The one finding from the previous review round "
            "(**Needs more work**, reviewed at `53f9acbf`) is now Addressed."
            "\n\n### Verdict\n**Ready for merge** -- no new issues found."
        ) == "clean",
    )
    # #1762's finding 1: an EARLIER version of this gate keyed only on
    # citation-shaped WORDING co-occurring anywhere in the parenthetical, and
    # blanked the WHOLE span -- so a genuine, still-unaddressed finding that
    # mentions "the previous round" in its own text was silently erased
    # along with the citation. The bold span here is NOT immediately
    # followed by "reviewed at `sha`" (it's followed by ordinary prose), so
    # the tightened adjacency-based gate must leave it alone.
    check(
        "classify_verdict: a LIVE finding mentioning 'the previous round' "
        "in its own text is NOT erased (#1762 round-1 finding regression test)",
        checker.classify_verdict(
            "### Verdict\n**Ready for merge**\n\n"
            "(**Needs more work:** src/a.py:10 was flagged in the previous "
            "round and is still unfixed)"
        ) == "not-clean",
    )
    # #1762's round-2 finding: the adjacency-only gate (no resolution-wording
    # requirement) ALSO regressed -- a still-unresolved finding re-raised
    # across rounds naturally cites the commit it was first flagged at, in
    # the identical "**bold**, reviewed at `sha`" syntax as a genuinely
    # resolved citation. Only the trailing prose ("is now Addressed" vs "is
    # still present") distinguishes the two.
    check(
        "classify_verdict: a LIVE finding using the SAME citation syntax as "
        "a resolved one, but with 'still present/unaddressed' wording, is "
        "NOT erased (#1762 round-2 finding regression test)",
        checker.classify_verdict(
            "The one finding from the previous review round "
            "(**Needs more work**, reviewed at `53f9acbf`) is still present "
            "and unaddressed in this diff."
            "\n\n### Verdict\n**Ready for merge** -- no new issues found."
        ) == "not-clean",
    )
    check(
        "classify_verdict: 'has been fixed' is also recognized as "
        "resolution wording, not just 'is now Addressed'",
        checker.classify_verdict(
            "The prior finding (**Needs more work**, reviewed at "
            "`abc1234`) has been fixed in this round."
            "\n\nVerdict: Ready for merge."
        ) == "clean",
    )
    check(
        "classify_verdict: a bold-in-parens finding with NO citation wording "
        "is still a real finding (#1760 safety direction)",
        checker.classify_verdict(
            "Found an issue (**Location:** foo.py:42) that still needs "
            "fixing. Needs more work before merge."
        ) == "not-clean",
    )
    check(
        "classify_verdict: a bold-in-parens finding citing a SHA that is NOT "
        "immediately adjacent to 'reviewed at' is still a real finding "
        "(#1760/#1762 safety direction)",
        checker.classify_verdict(
            "Found a regression (**Bug:** off-by-one, introduced in "
            "`abc1234`). Needs more work."
        ) == "not-clean",
    )
    check(
        "classify_verdict: 'reviewed' elsewhere in the sentence, not "
        "adjacent to the bold span, does not trigger the strip",
        checker.classify_verdict(
            "(**Bug:** foo.py:10) -- this was reviewed at length and still "
            "needs more work."
        ) == "not-clean",
    )
    check(
        "classify_verdict: findings win over a clean line in the same body",
        checker.classify_verdict("Ready for merge. But: Needs more work on the tests.") == "not-clean",
    )
    # A bare clean phrase survives intact inside a sentence that says the
    # opposite. Classifying one of these as clean would let it supersede a
    # standing "Needs more work" -- the exact failure criterion 4 exists to
    # stop, arriving through the check meant to stop it (found by the round-1
    # review of this PR, #1278). Negations sit BEFORE the phrase, conditions
    # AFTER it, so both sides are exercised.
    #
    # The primary guard is POSITION though, not this vocabulary: a bare phrase
    # counts only where the comment marks it as the verdict. The unmarked
    # cases below pin that, and they are what makes the word lists a second
    # line rather than the only one.
    check(
        "classify_verdict: 'not ready for merge' states NO clean verdict",
        checker.classify_verdict(
            "This PR is not ready for merge until the two remaining findings are fixed."
        ) == "",
    )
    check(
        "classify_verdict: 'still not approved for merge' states NO clean verdict",
        checker.classify_verdict("Still not approved for merge; two findings remain.") == "",
    )
    check(
        "classify_verdict: 'not yet ready for merge' (two words between) is NOT clean",
        checker.classify_verdict("It is not yet ready for merge.") == "",
    )
    check(
        "classify_verdict: a CONDITIONAL 'ready for merge once ...' is NOT clean",
        checker.classify_verdict(
            "Ready for merge once the following items are addressed: the two nits above."
        ) == "",
    )
    check(
        "classify_verdict: 'approved for merge pending CI' is NOT clean",
        checker.classify_verdict("Approved for merge pending a green CI run.") == "",
    )
    # ai-config#1318: a verdict line that names an open nit is not clean.
    check(
        "classify_verdict: 'Ready for merge (one minor nit noted above, non-blocking)' is not clean",
        checker.classify_verdict(
            "### Verdict\n\n**Ready for merge** (one minor doc-accuracy nit noted above, non-blocking)"
        ) != "clean",
    )
    check(
        "classify_verdict: 'Ready for merge -- three nits fixed' stays clean",
        checker.classify_verdict("### Verdict\n\n**Ready for merge** -- three nits fixed.") == "clean",
    )
    check(
        "classify_verdict: 'annotated above' and 'units remaining' do not veto (word boundaries)",
        checker.classify_verdict(
            "### Verdict\n\n**Ready for merge** -- annotated above, 3 units remaining checked."
        ) == "clean",
    )
    # NEGATIVE CONTROLS -- the guard must not swallow a genuine sign-off, or
    # criterion 4 never passes and the gate becomes unusable.
    check(
        "classify_verdict: a plain 'Ready for merge' is still clean",
        checker.classify_verdict("### Verdict\n\n**Ready for merge** -- all findings fixed.") == "clean",
    )
    check(
        "classify_verdict: a negated mention does not veto a genuine verdict elsewhere",
        checker.classify_verdict(
            "Round 1 said it was not ready for merge.\n\n### Verdict\n\n**Ready for merge**"
        ) == "clean",
    )
    check(
        "classify_verdict: 'Verdict: Ready' needs no guard (adjacency already binds it)",
        checker.classify_verdict("Verdict: Ready") == "clean",
    )
    check(
        "classify_verdict: 'Verdict: Not Ready' is not clean",
        checker.classify_verdict("Verdict: Not Ready") in ("", "not-clean"),
    )
    # Adversative connectors, which the round-1 word lists missed entirely.
    # Note two of them separate the qualifier with a comma or a dash rather
    # than a space, so a whitespace-only anchor does not see it.
    check(
        "classify_verdict: 'Ready for merge, but not until ...' is NOT clean",
        checker.classify_verdict(
            "Ready for merge, but not until it addresses the following: item A, item B."
        ) == "",
    )
    check(
        "classify_verdict: 'Ready for merge -- however, ...' is NOT clean",
        checker.classify_verdict(
            "Ready for merge -- however, two items still need attention first."
        ) == "",
    )
    check(
        "classify_verdict: 'Ready for merge except for ...' is NOT clean",
        checker.classify_verdict("Ready for merge except for the two remaining items below.") == "",
    )
    check(
        "classify_verdict: a hedged 'Almost ready for merge' is NOT clean",
        checker.classify_verdict(
            "Almost ready for merge; still needs the following two items addressed."
        ) == "",
    )
    # POSITION, the primary guard. An unmarked mention mid-sentence is not a
    # verdict however friendly its wording, and this is the case no vocabulary
    # list would ever have reached.
    check(
        "classify_verdict: an unmarked mid-sentence mention is NOT a verdict",
        checker.classify_verdict(
            "I mentioned it was ready for merge in passing, mid-sentence."
        ) == "",
    )
    check(
        "classify_verdict: a heading-marked verdict IS clean",
        checker.classify_verdict("### Ready for merge") == "clean",
    )
    # The NOT-CLEAN list needs the same negation handling the clean list has,
    # and it needs it per-list rather than per-pattern. Widening the `Needs
    # ... work` filler to admit intervening words also admitted the words that
    # INVERT the phrase, so a positive per-section remark anywhere in a long
    # review forced the whole comment to not-clean and could suppress a genuine
    # clean verdict indefinitely.
    for phrase in (
        "This section needs no work.",
        "The implementation is solid and needs no more work before merging.",
        "Nothing here needs any further work.",
        "No changes requested.",
        "There are no changes requested on this round.",
        # ai-config#3487: the guard's prefix test required a space between
        # "no" and what follows, so a hyphenated negation slipped through
        # even though it says the identical thing.
        "No-changes requested.",
    ):
        check(
            f"classify_verdict: a NEGATED not-clean phrase is not a verdict -- {phrase!r}",
            checker.classify_verdict(phrase) == "",
        )
    # The other direction, which is the dangerous one: a negator belonging to
    # an EARLIER clause must not discharge the signal. Punctuation is what
    # separates them, and the guard's filler cannot cross it.
    for phrase, why in (
        ("This is not done. Needs work.", "a negator in the previous sentence"),
        ("It is not ready; needs more work.", "a negator before a semicolon"),
        ("Needs minor work", "the bare widened form still matches"),
        ("Needs a little more work", "multi-word filler still matches"),
        ("Verdict: Changes requested", "a labelled not-clean verdict"),
    ):
        check(
            f"classify_verdict: still not-clean -- {why}",
            checker.classify_verdict(phrase) == "not-clean",
        )
    check(
        "classify_verdict: a bullet-marked verdict IS clean",
        checker.classify_verdict("- **Approved for merge**") == "clean",
    )
    check(
        "classify_verdict: a line-initial verdict IS clean",
        checker.classify_verdict("Ready for merge.") == "clean",
    )
    check(
        "classify_verdict: Anthropic code-review plugin clean comment is clean",
        checker.classify_verdict(
            "## Code review\n\nNo issues found. Checked for bugs and CLAUDE.md compliance."
        ) == "clean",
    )
    check(
        "classify_verdict: Anthropic code-review plugin clean comment with AGENTS.md is clean",
        checker.classify_verdict(
            "## Code review\n\nNo issues found. Checked for bugs and AGENTS.md compliance."
        ) == "clean",
    )
    check(
        "classify_verdict: Anthropic code-review plugin clean comment with bold prefix is clean",
        checker.classify_verdict(
            "## Review Summary\n\n**No issues found.** Checked for bugs and CLAUDE.md compliance."
        ) == "clean",
    )
    check(
        "classify_verdict: Anthropic code-review plugin clean comment with bold prefix and AGENTS.md is clean",
        checker.classify_verdict(
            "## Review Summary\n\n**No issues found.** Checked for bugs and AGENTS.md compliance."
        ) == "clean",
    )
    check(
        "classify_verdict: code-review clean comment with trailing qualifier is NOT clean",
        checker.classify_verdict(
            "## Code review\n\nNo issues found. Checked for bugs and CLAUDE.md compliance once tests pass."
        ) == "",
    )
    # Bold-label **Verdict:** No blocking issues (closes #4107, qmt#8 real fixture)
    check(
        "classify_verdict: bold-label '**Verdict:** No blocking issues' is clean (closes #4107)",
        checker.classify_verdict(
            "### Review of PR #8\n\n**Verdict:** No blocking issues."
        ) == "clean",
    )
    check(
        "classify_verdict: bold-label '**Verdict:** No blocking issues, and I have no line-specific findings...' (qmt#8 real fixture) is clean",
        checker.classify_verdict(
            "**Claude finished @d-morrison's task in 10s** \u2014\u2014 [View job](https://github.com/Morrison-Lab/qmt/actions/runs/36534122023)\n\n"
            "---\n### Review of PR #8\n\n"
            "**Verdict:** No blocking issues, and I have no line-specific findings, so I posted no inline comments. "
            "I read the diff (`git diff origin/main...HEAD`) and did not render anything.\n\n"
            "**Minor, non-blocking**\n- Note about preview"
        ) == "clean",
    )
    check(
        "classify_verdict: unbolded 'Verdict: No blocking issues' is clean",
        checker.classify_verdict(
            "Verdict: No blocking issues."
        ) == "clean",
    )
    check(
        "classify_verdict: bold variation '**Verdict**: No blocking issues' (colon outside bold) is clean",
        checker.classify_verdict(
            "**Verdict**: No blocking issues."
        ) == "clean",
    )
    check(
        "classify_verdict: italic label '_Verdict:_ No blocking issues' is clean",
        checker.classify_verdict(
            "_Verdict:_ No blocking issues."
        ) == "clean",
    )
    check(
        "classify_verdict: bold-label '**Verdict:** No blocking issues found' is clean",
        checker.classify_verdict(
            "**Verdict:** No blocking issues found."
        ) == "clean",
    )
    check(
        "classify_verdict: bold-label '**Verdict:** No blocking issues' with trailing qualifier is NOT clean",
        checker.classify_verdict(
            "**Verdict:** No blocking issues once the auth bug is resolved."
        ) == "",
    )
    check(
        "classify_verdict: bold-label '**Verdict:** No blocking issues yet' is NOT clean (disqualified by 'yet')",
        checker.classify_verdict(
            "**Verdict:** No blocking issues yet; I have not finished the review."
        ) == "",
    )
    check(
        "classify_verdict: bold-label '**Verdict:** No blocking issues found so far' is NOT clean (disqualified by 'so far')",
        checker.classify_verdict(
            "**Verdict:** No blocking issues found so far."
        ) == "",
    )
    check(
        "classify_verdict: bold-italic '***Verdict:*** No blocking issues' is clean",
        checker.classify_verdict(
            "***Verdict:*** No blocking issues."
        ) == "clean",
    )
    check(
        "classify_verdict: negative control bold-label '**Verdict:** Blocking issues remain' is not-clean",
        checker.classify_verdict(
            "**Verdict:** Blocking issues remain. Please fix auth token handling."
        ) == "not-clean",
    )
    check(
        "classify_verdict: negative control unbolded 'Verdict: Blocking issues remain' is not-clean",
        checker.classify_verdict(
            "Verdict: Blocking issues remain."
        ) == "not-clean",
    )
    check(
        "classify_verdict: negative control bold label '**Verdict:** Rejected' is not-clean",
        checker.classify_verdict(
            "**Verdict:** Rejected -- changes requested."
        ) == "not-clean",
    )
    # End-to-end check that findings in **Minor, non-blocking** win over clean verdict
    qmt8_body = (
        "**Claude finished @d-morrison's task in 10s** \u2014\u2014 [View job](https://github.com/Morrison-Lab/qmt/actions/runs/36534122023)\n\n"
        "---\n### Review of PR #8\n\n"
        "**Verdict:** No blocking issues, and I have no line-specific findings, so I posted no inline comments. "
        "I read the diff (`git diff origin/main...HEAD`) and did not render anything.\n\n"
        "**Minor, non-blocking**\n- Note about preview"
    )
    check(
        "_unresolved_finding_pattern: **Minor, non-blocking** with items is recognized as unresolved finding",
        bool(checker._unresolved_finding_pattern(qmt8_body)),
    )
    qmt8_items = [("comment", "2026-09-29T07:00:40Z", qmt8_body, "", "", "github-actions")]
    qmt8_ok, qmt8_issues = checker.check_latest_verdict(qmt8_items)
    check(
        "check_latest_verdict: findings under **Minor, non-blocking** veto clean verdict (findings win)",
        (not qmt8_ok) and any("NOT clean" in i for i in qmt8_issues),
    )
    # Regression test for reviewer template (Critical Finding 1 from review)
    adv_template_body = (
        "Verdict: Ready for merge\n\n"
        "### Critical Findings\n\nNone.\n\n"
        "### Observations & Non-Blocking Suggestions\n\nNone.\n"
    )
    check(
        "_unresolved_finding_pattern: adversarial review template with None observations is not flagged",
        checker._unresolved_finding_pattern(adv_template_body) is None,
    )
    # Regression test for prose mentioning resolved/absent minor items (Critical Finding 2 from review)
    check(
        "_unresolved_finding_pattern: 'The minor issues from round 2 are all fixed' is not flagged",
        checker._unresolved_finding_pattern("**Verdict:** Clean. The minor issues from round 2 are all fixed.") is None,
    )
    check(
        "_unresolved_finding_pattern: 'zero optional suggestions' is not flagged",
        checker._unresolved_finding_pattern("**Verdict:** Clean. There are zero optional suggestions.") is None,
    )

    # But clean review without finding section passes check_latest_verdict cleanly
    clean_qmt8_body = (
        "**Claude finished @d-morrison's task in 10s**\n\n"
        "### Review of PR #8\n\n"
        "**Verdict:** No blocking issues, and I have no line-specific findings, so I posted no inline comments.\n\n"
        "**Checked**\n- Registration: ok"
    )
    check(
        "_unresolved_finding_pattern: clean review without findings section returns None",
        checker._unresolved_finding_pattern(clean_qmt8_body) is None,
    )
    clean_qmt8_items = [("comment", "2026-09-29T07:00:40Z", clean_qmt8_body, "", "", "github-actions")]
    clean_qmt8_ok, clean_qmt8_issues = checker.check_latest_verdict(clean_qmt8_items)
    check(
        "check_latest_verdict: clean review with **Verdict:** No blocking issues and no findings is clean",
        clean_qmt8_ok and clean_qmt8_issues == [],
    )
    # Conversational verdict heading: 'looks good with ... nit' (closes #4471, lab-manual#556 real fixture)
    check(
        "classify_verdict: '### Verdict: Looks good with one minor nit' is not-clean (closes #4471)",
        checker.classify_verdict(
            "### Verdict: Looks good with one minor nit\n\nThe restructuring is clean."
        ) == "not-clean",
    )
    check(
        "classify_verdict: unbolded 'Verdict: Looks good with one minor nit' is not-clean",
        checker.classify_verdict(
            "Verdict: Looks good with one minor nit."
        ) == "not-clean",
    )
    check(
        "classify_verdict: bold-label '**Verdict:** Looks good with 2 nits' is not-clean",
        checker.classify_verdict(
            "**Verdict:** Looks good with 2 nits."
        ) == "not-clean",
    )
    check(
        "classify_verdict: 'Verdict: Looks good with minor nits' is not-clean",
        checker.classify_verdict(
            "Verdict: Looks good with minor nits."
        ) == "not-clean",
    )
    check(
        "classify_verdict: 'Verdict: Looks good with a nit' is not-clean",
        checker.classify_verdict(
            "Verdict: Looks good with a nit."
        ) == "not-clean",
    )
    check(
        "classify_verdict: 'Verdict: Looks good with one minor issue' is not-clean",
        checker.classify_verdict(
            "Verdict: Looks good with one minor issue."
        ) == "not-clean",
    )
    check(
        "classify_verdict: 'Verdict: Looks good with minor issues' is not-clean",
        checker.classify_verdict(
            "Verdict: Looks good with minor issues."
        ) == "not-clean",
    )
    check(
        "classify_verdict: bold '**Looks good with one minor nit**' is not-clean",
        checker.classify_verdict(
            "**Looks good with one minor nit**"
        ) == "not-clean",
    )
    check(
        "classify_verdict: bullet '- Looks good with one minor nit' is not-clean",
        checker.classify_verdict(
            "- Looks good with one minor nit"
        ) == "not-clean",
    )
    # Conversational verdict heading: 'no new issues' / 'nothing new to flag' (closes #4471, lab-manual#556 real fixture)
    check(
        "classify_verdict: '### Verdict: Confirming prior review --- still looks good, no new issues' is clean (closes #4471)",
        checker.classify_verdict(
            "### Verdict: Confirming prior review \u2014 still looks good, no new issues\n\nAll items resolved."
        ) == "clean",
    )
    check(
        "classify_verdict: '### Verdict: Still looks good, no new issues' is clean",
        checker.classify_verdict(
            "### Verdict: Still looks good, no new issues"
        ) == "clean",
    )
    check(
        "classify_verdict: '### Verdict: Looks good, no new issues' is clean",
        checker.classify_verdict(
            "### Verdict: Looks good, no new issues"
        ) == "clean",
    )
    check(
        "classify_verdict: '### Verdict: No new issues' is clean",
        checker.classify_verdict(
            "### Verdict: No new issues"
        ) == "clean",
    )
    check(
        "classify_verdict: '### Verdict: No new issues found' is clean",
        checker.classify_verdict(
            "### Verdict: No new issues found"
        ) == "clean",
    )
    check(
        "classify_verdict: '### Verdict: Nothing new to flag' is clean",
        checker.classify_verdict(
            "### Verdict: Nothing new to flag"
        ) == "clean",
    )
    check(
        "classify_verdict: '### Verdict: Nothing to flag' is clean",
        checker.classify_verdict(
            "### Verdict: Nothing to flag"
        ) == "clean",
    )
    check(
        "classify_verdict: '**Verdict:** No new issues' is clean",
        checker.classify_verdict(
            "**Verdict:** No new issues."
        ) == "clean",
    )
    check(
        "classify_verdict: '**Verdict:** Nothing new to flag' is clean",
        checker.classify_verdict(
            "**Verdict:** Nothing new to flag."
        ) == "clean",
    )
    check(
        "classify_verdict: 'Verdict: No new issues' is clean",
        checker.classify_verdict(
            "Verdict: No new issues."
        ) == "clean",
    )
    check(
        "classify_verdict: 'Verdict: Nothing to flag' is clean",
        checker.classify_verdict(
            "Verdict: Nothing to flag."
        ) == "clean",
    )
    check(
        "classify_verdict: standalone 'Nothing new to flag.' is clean",
        checker.classify_verdict(
            "Nothing new to flag."
        ) == "clean",
    )
    check(
        "classify_verdict: bold '**Nothing new to flag.**' is clean",
        checker.classify_verdict(
            "**Nothing new to flag.**"
        ) == "clean",
    )
    check(
        "classify_verdict: bullet '- Nothing new to flag.' is clean",
        checker.classify_verdict(
            "- Nothing new to flag."
        ) == "clean",
    )
    check(
        "classify_verdict: standalone 'No new issues.' is clean",
        checker.classify_verdict(
            "No new issues."
        ) == "clean",
    )
    check(
        "classify_verdict: bold '**No new issues.**' is clean",
        checker.classify_verdict(
            "**No new issues.**"
        ) == "clean",
    )
    check(
        "classify_verdict: bullet '- No new issues.' is clean",
        checker.classify_verdict(
            "- No new issues."
        ) == "clean",
    )
    # Negative controls for #4471
    check(
        "classify_verdict: 'Verdict: Looks good with one minor nit, no new issues' is not-clean (finding wins)",
        checker.classify_verdict(
            "Verdict: Looks good with one minor nit, no new issues."
        ) == "not-clean",
    )
    check(
        "classify_verdict: 'Verdict: No new issues once tests pass' is disqualified by 'once'",
        checker.classify_verdict(
            "Verdict: No new issues once tests pass."
        ) == "",
    )
    check(
        "classify_verdict: 'Verdict: No new issues, but one item remains' is disqualified by 'but'",
        checker.classify_verdict(
            "Verdict: No new issues, but one item remains."
        ) == "",
    )
    check(
        "classify_verdict: unmarked mid-sentence 'no new issues' does not count as clean",
        checker.classify_verdict(
            "The author addressed all comments with no new issues introduced in this commit."
        ) == "",
    )
    check(
        "classify_verdict: 'Verdict: 2 blocking items remain... No new issues...' does not cross sentence boundary",
        checker.classify_verdict(
            "Verdict: 2 blocking items remain from last round. No new issues were introduced in this commit."
        ) != "clean",
    )
    check(
        "classify_verdict: '**Verdict:** The SQL injection fix from round 1 is still missing. No new issues beyond that.' does not classify as clean",
        checker.classify_verdict(
            "**Verdict:** The SQL injection fix from round 1 is still missing. No new issues beyond that."
        ) != "clean",
    )
    check(
        "classify_verdict: 'Verdict: 2 blocking items remain, no new issues' does not classify as clean",
        checker.classify_verdict(
            "Verdict: 2 blocking items remain, no new issues"
        ) != "clean",
    )
    check(
        "classify_verdict: 'Verdict: Looks good with no new issues' is clean",
        checker.classify_verdict(
            "Verdict: Looks good with no new issues"
        ) == "clean",
    )
    check(
        "classify_verdict: 'Verdict: All looks good, no new issues' is clean",
        checker.classify_verdict(
            "Verdict: All looks good, no new issues"
        ) == "clean",
    )
    check(
        "classify_verdict: 'Verdict: Confirming prior review, still looks good, no new issues' is clean",
        checker.classify_verdict(
            "Verdict: Confirming prior review, still looks good, no new issues"
        ) == "clean",
    )
    # End-to-end check_latest_verdict with real lab-manual#556 fixtures (closes #4471)
    lab_manual_556_r1 = (
        "**Claude finished @dem-extra1's task in 3m 34s** \u2014\u2014 [View job](https://github.com/UCD-SERG/lab-manual/actions/runs/38214553419)\n\n"
        "---\n### Code Review\n\n"
        "- [x] Gather context\n- [x] Post findings\n\n"
        "---\n\n### Verdict: Looks good with one minor nit\n\n"
        "The restructuring is clean and the citation corrections are well-reasoned. One inline suggestion posted; one observation below.\n\n"
        "**Citation corrections (`book.bib`)**\nBoth corrections appear accurate."
    )
    lab_manual_556_r2 = (
        "**Claude finished @dem-extra1's task in 2m 2s** \u2014\u2014 [View job](https://github.com/UCD-SERG/lab-manual/actions/runs/38214948251)\n\n"
        "---\n### Code Review\n\n"
        "- [x] Gather context\n- [x] Post findings\n\n"
        "---\n\n### Verdict: Confirming prior review \u2014 still looks good, no new issues\n\n"
        "Both findings from the prior review are now resolved by commit `677e7b4`:\n\n"
        "- **Missing link on `resources.qmd:15`** \u2014 linked.\n- **Orphaned `rougier2014` entry** \u2014 dropped.\n\n"
        "Nothing new to flag. Summary of what I verified for this pass:\n\n"
        "**Citation corrections (`book.bib`)**\n- Checked: ok"
    )
    check(
        "classify_verdict: lab-manual#556 R1 real fixture classifies as not-clean",
        checker.classify_verdict(lab_manual_556_r1, author="claude[bot]") == "not-clean",
    )
    check(
        "classify_verdict: lab-manual#556 R2 real fixture classifies as clean",
        checker.classify_verdict(lab_manual_556_r2, author="claude[bot]") == "clean",
    )
    r1_items = [("comment", "2026-10-12T08:00:00Z", lab_manual_556_r1, "", "", "claude[bot]")]
    r1_ok, r1_issues = checker.check_latest_verdict(r1_items)
    check(
        "check_latest_verdict: lab-manual#556 R1 alone fails with not-clean",
        (not r1_ok) and any("is NOT clean" in i for i in r1_issues),
    )
    r2_items = [
        ("comment", "2026-10-12T08:00:00Z", lab_manual_556_r1, "", "", "claude[bot]"),
        ("comment", "2026-10-12T08:30:00Z", lab_manual_556_r2, "", "", "claude[bot]"),
    ]
    r2_ok, r2_issues = checker.check_latest_verdict(r2_items)
    check(
        "check_latest_verdict: lab-manual#556 R1 superseded by clean R2 passes cleanly",
        r2_ok and r2_issues == [],
    )
    # Where the vocabulary guards are still load-bearing after the position
    # guard: this corpus writes semantic line breaks, so a negation or hedge
    # routinely sits at the END of the PREVIOUS line, leaving the phrase itself
    # line-initial and therefore "marked". Position cannot see across the
    # break; the prefix scan can.
    check(
        "classify_verdict: a negation on the PREVIOUS line still blocks",
        checker.classify_verdict(
            "The PR is not\nready for merge until the findings are fixed."
        ) == "",
    )
    check(
        "classify_verdict: a hedge on the previous line still blocks",
        checker.classify_verdict("It is almost\nready for merge.") == "",
    )
    # A `Verdict:` label was exempted from every guard on the reasoning that
    # adjacency after the label already binds the phrase. That is true of what
    # PRECEDES it and says nothing about what FOLLOWS, so the labelled form was
    # the one path a trailing qualifier still walked straight through.
    check(
        "classify_verdict: 'Verdict: Ready, but ...' is NOT clean",
        checker.classify_verdict("Verdict: Ready, but two items remain.") == "",
    )
    check(
        "classify_verdict: 'Verdict: Clean once ...' is NOT clean",
        checker.classify_verdict("Verdict: Clean once the findings are fixed.") == "",
    )
    check(
        "classify_verdict: 'Verdict: Approved except for ...' is NOT clean",
        checker.classify_verdict("Verdict: Approved except for the nit below.") == "",
    )
    check(
        "classify_verdict: 'Verdict: Ready -- however, ...' is NOT clean",
        checker.classify_verdict("Verdict: Ready -- however, one item stands.") == "",
    )
    check(
        "classify_verdict: a bare 'Verdict: Ready' IS still clean",
        checker.classify_verdict("Verdict: Ready") == "clean",
    )
    # Where a match ENDS is an artifact of which pattern matched: two patterns
    # hit the same text at the same position with different lengths, so an
    # anchored suffix check on the shorter one lands past the qualifier and
    # sees nothing. Scanning the rest of the sentence does not depend on the
    # match length.
    check(
        "classify_verdict: 'Verdict: Ready for merge once ...' is NOT clean",
        checker.classify_verdict(
            "Verdict: Ready for merge once the following items are addressed: item A."
        ) == "",
    )
    check(
        "classify_verdict: 'Verdict: Approved for merge, but ...' is NOT clean",
        checker.classify_verdict("Verdict: Approved for merge, but two items remain.") == "",
    )
    # ...and sentence scope is what stops that from over-reaching: a qualifier
    # in the NEXT sentence is a separate statement, not a retraction.
    check(
        "classify_verdict: a qualifier in the NEXT sentence does not retract",
        checker.classify_verdict(
            "Ready for merge. The tests pass, but coverage is unchanged."
        ) == "clean",
    )
    # The not-clean side had the mirror gap, found by running this classifier
    # over real verdict bodies rather than over invented ones: three rounds of
    # "Needs MINOR work" on ai-config#1293 each classified as NO verdict, so a
    # genuine not-clean verdict neither blocked nor superseded anything.
    check(
        "classify_verdict: 'Needs minor work' is not-clean",
        checker.classify_verdict("Needs minor work") == "not-clean",
    )
    check(
        "classify_verdict: 'Needs a little more work' is not-clean",
        checker.classify_verdict("Needs a little more work") == "not-clean",
    )
    # A bare newline does not end a sentence in a semantic-line-break corpus,
    # so a qualifier starting the next line still retracts. Same corpus
    # property the negation guard is built around, mirrored to the other side.
    check(
        "classify_verdict: a qualifier on the NEXT line still retracts",
        checker.classify_verdict("**Ready for merge**\nonce the two findings are fixed.") == "",
    )
    check(
        "classify_verdict: an adversative on the next line still retracts",
        checker.classify_verdict("Ready for merge,\nbut two items remain.") == "",
    )
    # ...bounded, because a qualifier only RETRACTS when it sits close. A real
    # sign-off continues past the verdict with ordinary prose that may contain
    # `but` far downstream; retracting on that makes criterion 4 unsatisfiable
    # for a clean PR. Taken from an actual verdict body on ai-config#1293.
    check(
        "classify_verdict: a distant 'but' in a long sign-off does NOT retract",
        checker.classify_verdict(
            "**Ready for merge** -- all three carried-over nits are fixed, the two new "
            "worked-example additions are correctly sourced against the live threads, "
            "but I noted one wording nit for later."
        ) == "clean",
    )

    # --- #1524: unreadable-format detection ---
    # Antigravity reviews that use "### Conclusion" with prose (no "### Verdict"
    # heading and no classifiable phrase) must be detected as "unreadable" rather
    # than falling through to "" (no verdict) which would trigger self-review
    # fallback and waste a round.
    antigravity_conclusion = (
        "### \U0001f916 Antigravity Agent Report (Code-Review)\n\n"
        "The PR is complete, robust, well-documented, and thoroughly tested.\n\n"
        "### Conclusion\n\n"
        "The PR is complete, robust, well-documented, and thoroughly tested."
    )
    check(
        "classify_verdict: Antigravity conclusion prose returns 'unreadable'",
        checker.classify_verdict(antigravity_conclusion) == "unreadable",
    )
    # But an Antigravity review WITH a classifiable verdict still works.
    antigravity_with_verdict = (
        "### \U0001f916 Antigravity Agent Report (Code-Review)\n\n"
        "Verdict: Clean / Ready for merge."
    )
    check(
        "classify_verdict: Antigravity with Verdict heading still classifies as clean",
        checker.classify_verdict(antigravity_with_verdict) == "clean",
    )
    # A Jules review with "VERDICT: block" is a not-clean verdict, not unreadable.
    jules_block = "VERDICT: block -- two findings must be addressed."
    check(
        "classify_verdict: Jules 'VERDICT: block' is not-clean, not unreadable",
        checker.classify_verdict(jules_block) == "not-clean",
    )
    # A non-bot comment with no verdict is still "" (not unreadable).
    check(
        "classify_verdict: a human comment with no verdict stays ''",
        checker.classify_verdict("Looks good to me!") == "",
    )
    # _detect_review_agent unit tests
    check(
        "_detect_review_agent: Claude marker detected",
        checker._detect_review_agent("**Claude finished** -- adversarial review") == "Claude",
    )
    check(
        "_detect_review_agent: Antigravity marker detected",
        checker._detect_review_agent("### \U0001f916 Antigravity Agent Report (Code-Review)") == "Antigravity",
    )
    check(
        "_detect_review_agent: unknown body returns None",
        checker._detect_review_agent("Just a regular comment.") is None,
    )

    # POSITIVE CONTROL -- the exact #1267 shape that bypassed the gate.
    # An explicit "Needs more work" at an EARLIER commit (so it never enters
    # matching_items), followed by a rich, evidence-dense comment at HEAD that
    # states no verdict at all. Every pre-existing criterion passes on this
    # payload; only criterion 4 catches it. The test asserts BOTH halves, so it
    # cannot go vacuous if a future edit makes some other check fail instead.
    needs_work_earlier_sha = {
        "createdAt": "2026-08-07T21:56:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "### \ud83e\udd16 Antigravity Agent Report (Code-Review)\n\n"
            "Reviewed HEAD oldsha0.\n\n"
            "Verdict: Needs more work -- 8 findings below."
        ),
    }
    verification_no_verdict_at_head = {
        "createdAt": "2026-08-07T23:05:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "### \ud83e\udd16 Antigravity Agent Report (Code-Review)\n\n"
            "Reviewed HEAD sha123.\n\n"
            "### Verification\n\nI re-derived each figure against the source. "
            "The line counts agree, the citations resolve, and the reflow "
            "preserved every word.\n\nNot merging."
        ),
    }
    mock_1267 = json.dumps({
        "comments": [needs_work_earlier_sha, verification_no_verdict_at_head],
        "reviews": [],
    })
    with patch.object(checker, "run_cmd", return_value=mock_1267):
        v_ok, v_issues = checker.check_review_comments("1267", "sha123", TEST_REPO)
        check(
            "POSITIVE CONTROL: verdict-less comment at HEAD does not clear an earlier "
            "'Needs more work' (#1267/#1275)",
            (not v_ok) and any("Latest verdict-bearing" in i for i in v_issues),
        )
        check(
            "POSITIVE CONTROL is non-vacuous: criterion 4 is the ONLY thing that fires",
            len(v_issues) == 1
        )

    # NEGATIVE CONTROL -- the ordinary ARDI flow the check must not break:
    # the same earlier "Needs more work", superseded by a real clean verdict
    # at HEAD. If this fails, the check is over-blocking every iterated PR.
    clean_verdict_at_head = {
        "createdAt": "2026-08-07T23:05:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "### \ud83e\udd16 Antigravity Agent Report (Code-Review)\n\n"
            "Reviewed HEAD sha123.\n\n"
            "All eight findings are addressed.\n\nVerdict: Clean / Ready for merge."
        ),
    }
    mock_superseded = json.dumps({
        "comments": [needs_work_earlier_sha, clean_verdict_at_head],
        "reviews": [],
    })
    with patch.object(checker, "run_cmd", return_value=mock_superseded):
        s_ok, s_issues = checker.check_review_comments("1267", "sha123", TEST_REPO)
        check(
            "NEGATIVE CONTROL: a later clean verdict DOES supersede an earlier 'Needs more work'",
            s_ok and s_issues == [],
        )

    # ai-config#2274 through check_review_comments: Claude not-clean at an
    # earlier SHA, Antigravity all-clear at HEAD. Criterion 3 cannot see the
    # Claude comment (wrong SHA). Criterion 4 used to take the global latest
    # and report clean. The per-reviewer scan must still fail.
    claude_not_clean_earlier = {
        "createdAt": "2026-08-07T21:56:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "**Claude finished** review\n\n### Verdict\n\n"
            "**Needs more work** -- two findings remain.\n\n"
            "(reviewed at `oldsha00`)"
        ),
    }
    agy_clean_at_head = {
        "createdAt": "2026-08-07T23:05:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "### \U0001f916 Antigravity Agent Report (Code-Review)\n\n"
            "Reviewed HEAD sha123.\n\n"
            "All findings are addressed.\n\nVerdict: Clean / Ready for merge."
        ),
    }
    mock_disagree = json.dumps({
        "comments": [claude_not_clean_earlier, agy_clean_at_head],
        "reviews": [],
    })
    with patch.object(checker, "run_cmd", return_value=mock_disagree):
        d_ok, d_issues = checker.check_review_comments("2274", "sha123", TEST_REPO)
        check(
            "check_review_comments: later Antigravity all-clear does not clear "
            "an earlier Claude not-clean (#2274)",
            (not d_ok)
            and any("different reviewer" in i for i in d_issues)
            and any("Claude" in i for i in d_issues),
        )

    nits_at_head = {
        "createdAt": "2026-08-26T01:00:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "**Claude finished** review\n\n"
            "## Nits\n\n1. Rename the helper.\n\n"
            "### Verdict\n\n**Ready for merge**\n\n"
            "(reviewed at `sha123`)"
        ),
    }
    mock_nits = json.dumps({"comments": [nits_at_head], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_nits):
        nit_ok, nit_issues = checker.check_review_comments("2274", "sha123", TEST_REPO)
        check(
            "check_review_comments: a ## Nits heading at HEAD is a finding (#2274)",
            (not nit_ok) and any("Nits" in i for i in nit_issues),
        )

    nits_none_at_head = {
        "createdAt": "2026-08-26T01:00:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "**Claude finished** review\n\n"
            "## Nits\n\nnone identified\n\n"
            "### Verdict\n\n**Ready for merge**\n\n"
            "(reviewed at `sha123`)"
        ),
    }
    mock_nits_none = json.dumps({"comments": [nits_none_at_head], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_nits_none):
        nn_ok, nn_issues = checker.check_review_comments("2274", "sha123", TEST_REPO)
        check(
            "check_review_comments: '## Nits none identified' is not a finding",
            nn_ok and nn_issues == [],
        )

    # Bold-wrapped negations: '**None.**' under an empty section heading is the
    # commonest AI-reviewer phrasing for "nothing here", so the negation suffix
    # must see through leading emphasis markers (review finding on #2298).
    for label, section in (
        ("'## Nits' + '**None.**'", "## Nits\n\n**None.**\n\n"),
        ("'## Nits' + '**None identified.**'", "## Nits\n\n**None identified.**\n\n"),
        ("'## Non-blocking' + '**None.**'", "## Non-blocking\n\n**None.**\n\n"),
        # Plain-text clean forms the #2359 contrast guard must leave alone.
        ("'## Nits' + 'Nothing.'", "## Nits\n\nNothing.\n\n"),
        ("'## Nits' + 'No issues found.'", "## Nits\n\nNo issues found.\n\n"),
        ("'## Nits' + '0 findings.'", "## Nits\n\n0 findings.\n\n"),
        ("'## Nits' + 'No new issues.'", "## Nits\n\nNo new issues.\n\n"),
        # The guard stops at a paragraph break, so a contrast in the next
        # paragraph does not re-flag the empty section, with LF or CRLF.
        ("'None.' then a 'but' paragraph",
         "## Nits\n\nNone.\n\nSee the thread, but fine.\n\n"),
        ("'None.' then a 'but' paragraph, CRLF",
         "## Nits\r\n\r\nNone.\r\n\r\nSee the thread, but fine.\r\n\r\n"),
        # A sentence-final "yet" is not a contrast.
        ("'## Nits' + 'None yet.'", "## Nits\n\nNone yet.\n\n"),
    ):
        bold_none_at_head = {
            "createdAt": "2026-08-26T01:00:00Z",
            "author": {"login": "github-actions"},
            "body": (
                "**Claude finished** review\n\n"
                + section
                + "### Verdict\n\n**Ready for merge**\n\n"
                "(reviewed at `sha123`)"
            ),
        }
        mock_bold_none = json.dumps({"comments": [bold_none_at_head], "reviews": []})
        with patch.object(checker, "run_cmd", return_value=mock_bold_none):
            bn_ok, bn_issues = checker.check_review_comments("2298", "sha123", TEST_REPO)
            check(
                f"check_review_comments: {label} is not a finding (#2298)",
                bn_ok and bn_issues == [],
            )

    # Negative controls for the emphasis tolerance above: a bold span that
    # merely OPENS with a negator while carrying a real finding must still be
    # flagged. Only the whole-negation alternatives (none/n-slash-a) tolerate
    # emphasis; nothing/0/no-... deliberately do not (review finding on #2298).
    for label, section in (
        ("bold 'Nothing major, but...' real finding",
         "## Nits\n\n**Nothing major, but the retry loop leaks a file handle on timeout.**\n\n"),
        ("bold '0-day exploit...' real finding",
         "## Nits\n\n**0-day exploit possible in the auth handler.**\n\n"),
        ("bold 'No issues, however...' real finding",
         "## Nits\n\n**No issues, however the login flow is broken.**\n\n"),
        ("bold 'None of the tests...' real finding",
         "## Nits\n\n**None of the tests cover this path.**\n\n"),
        # The same three in plain text (ai-config#2359).
        ("plain 'Nothing major, but...' real finding",
         "## Nits\n\nNothing major, but the retry loop leaks a file handle on timeout.\n\n"),
        ("plain '0-day exploit...' real finding",
         "## Nits\n\n0-day exploit possible in the auth handler.\n\n"),
        ("plain 'No issues, however...' real finding",
         "## Nits\n\nNo issues, however the login flow is broken.\n\n"),
        # Guard boundaries from the #2359 adversarial review.
        ("contrast after a hard line wrap",
         "## Nits\n\nNo issues\nbut the login flow is broken.\n\n"),
        ("contrast after a dotted token",
         "## Nits\n\nNo issues in v1.2 but the login flow is broken.\n\n"),
        ("plain 'None, but...' real finding",
         "## Nits\n\nNone, but the retry loop leaks a handle.\n\n"),
        ("plain 'N/A, except...' real finding",
         "## Nits\n\nN/A, except the retry loop leaks.\n\n"),
        ("'0' joined by a non-breaking hyphen",
         "## Nits\n\n0\u2011day exploit possible in the auth handler.\n\n"),
        ("'yet' at a hard wrap",
         "## Nits\n\nNo issues, yet\nthe cache leaks.\n\n"),
        ("'0.5s' is not a zero count",
         "## Nits\n\n0.5s slowdown on startup.\n\n"),
        ("'0/5' is not a zero count",
         "## Nits\n\n0/5 new branches are tested.\n\n"),
        ("contrast inside a CRLF paragraph",
         "## Nits\r\n\r\nNo issues\r\nbut the login flow is broken.\r\n\r\n"),
    ):
        bold_finding_at_head = {
            "createdAt": "2026-08-26T01:00:00Z",
            "author": {"login": "github-actions"},
            "body": (
                "**Claude finished** review\n\n"
                + section
                + "### Verdict\n\n**Ready for merge**\n\n"
                "(reviewed at `sha123`)"
            ),
        }
        mock_bold_finding = json.dumps(
            {"comments": [bold_finding_at_head], "reviews": []}
        )
        with patch.object(checker, "run_cmd", return_value=mock_bold_finding):
            bf_ok, bf_issues = checker.check_review_comments(
                "2298", "sha123", TEST_REPO
            )
            check(
                f"check_review_comments: {label} IS a finding (#2298)",
                (not bf_ok) and any("Nits" in i for i in bf_issues),
            )

    nits_bold_at_head = {
        "createdAt": "2026-08-26T01:00:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "**Claude finished** review\n\n"
            "**Nits**\n\n1. Rename the helper.\n\n"
            "### Verdict\n\n**Ready for merge**\n\n"
            "(reviewed at `sha123`)"
        ),
    }
    mock_nits_bold = json.dumps({"comments": [nits_bold_at_head], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_nits_bold):
        nb_ok, nb_issues = checker.check_review_comments("2274", "sha123", TEST_REPO)
        check(
            "check_review_comments: a **Nits** heading at HEAD is a finding (#2274)",
            (not nb_ok) and any("Nits" in i for i in nb_issues),
        )

    nonblocking_at_head = {
        "createdAt": "2026-08-26T01:00:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "**Claude finished** review\n\n"
            "## Non-blocking\n\n1. Rename the helper.\n\n"
            "### Verdict\n\n**Ready for merge**\n\n"
            "(reviewed at `sha123`)"
        ),
    }
    mock_nbh = json.dumps({"comments": [nonblocking_at_head], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_nbh):
        nbl_ok, nbl_issues = checker.check_review_comments("2274", "sha123", TEST_REPO)
        check(
            "check_review_comments: a ## Non-blocking heading at HEAD is a "
            "finding (#2274)",
            (not nbl_ok) and any("Non-blocking" in i for i in nbl_issues),
        )

    nonblocking_bold_at_head = {
        "createdAt": "2026-08-26T01:00:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "**Claude finished** review\n\n"
            "**Non-blocking**\n\n1. Rename the helper.\n\n"
            "### Verdict\n\n**Ready for merge**\n\n"
            "(reviewed at `sha123`)"
        ),
    }
    mock_nbb = json.dumps({"comments": [nonblocking_bold_at_head], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_nbb):
        nbb_ok, nbb_issues = checker.check_review_comments("2274", "sha123", TEST_REPO)
        check(
            "check_review_comments: a **Non-blocking** heading at HEAD is a "
            "finding (#2274)",
            (not nbb_ok) and any("Non-blocking" in i for i in nbb_issues),
        )

    inline_nit_at_head = {
        "createdAt": "2026-08-26T01:00:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "**Claude finished** review\n\n"
            "The leftover item is a **nit** and does not block merge.\n\n"
            "This is **non-blocking**.\n\n"
            "### Verdict\n\n**Ready for merge**\n\n"
            "(reviewed at `sha123`)"
        ),
    }
    mock_inline = json.dumps({"comments": [inline_nit_at_head], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_inline):
        il_ok, il_issues = checker.check_review_comments("2274", "sha123", TEST_REPO)
        check(
            "check_review_comments: inline **nit** / **non-blocking** prose "
            "is not a finding heading",
            il_ok and il_issues == [],
        )

    # ai-config#2369: the non- compound must not read as the Blocking signal.
    check("classify_verdict: 'non-blocking' inside a clean verdict stays clean",
          checker.classify_verdict(
              "### Verdict\n**Ready for merge** (one nit -- non-blocking prose polish).\n", "")
          == "clean")
    import re as _re
    check("_BARE_REJECTION no longer matches inside 'non-blocking'",
          not _re.search(checker._BARE_REJECTION,
                         "one nit -- non-blocking prose polish", _re.I))
    check("_BARE_REJECTION no longer matches inside 'non blocking'",
          not _re.search(checker._BARE_REJECTION,
                         "a non blocking suggestion", _re.I))
    # 'previously blocking' is deliberately NOT exempted: the same words
    # appear in genuinely open statements, and missing a not-clean is the
    # dangerous direction. Both directions locked:
    check("classify_verdict: 'previously-blocking finding remains open' stays not-clean",
          checker.classify_verdict(
              "### Verdict\nThe previously-blocking finding remains open; do not merge.\n", "")
          == "not-clean")
    check("classify_verdict: 'previously blocking crash NOT fixed' stays not-clean",
          checker.classify_verdict(
              "### Verdict\nNits below, plus the previously blocking crash which is NOT fixed.\n", "")
          == "not-clean")

    # ai-config#3487: the #2369 fix above only exempted the "non-"/"non "
    # compounds from the bare `_BARE_REJECTION` pattern itself. "not
    # blocking" and "no blocking findings remain" say the exact same thing
    # with a different negator immediately in front of the word, and the
    # bare pattern matched both with no guard at all -- confirmed by
    # reverting the `(?<!not\s)(?<!no\s)` lookbehinds and re-running these
    # two checks, which then fail (match found instead of none).
    #
    # These two are asserted at the bare-pattern level, not through
    # classify_verdict/`_unresolved_finding_pattern`: both of those already
    # route every `_BARE_REJECTION` match through `NOT_CLEAN_NEGATION_PREFIX`
    # (below), whose word list already includes "no"/"not" with a plain
    # space -- so a classify_verdict-level check of the same two phrases
    # passes identically with or without this fix and would not actually
    # exercise it. The bare pattern is still worth guarding directly: other
    # code (and this test file's own #2369 checks) matches `_BARE_REJECTION`
    # standalone, with no downstream negation guard at all.
    check("_BARE_REJECTION no longer matches inside 'not blocking'",
          not _re.search(checker._BARE_REJECTION,
                         "this is not blocking the merge", _re.I))
    check("_BARE_REJECTION no longer matches inside 'no blocking findings remain'",
          not _re.search(checker._BARE_REJECTION,
                         "no blocking findings remain", _re.I))

    # #3497 review: the hyphen branch of NOT_CLEAN_NEGATION_PREFIX was first
    # written as `(?:no|not|nothing|none|never)(?:-|\s+...)`, which exempted
    # `not-blocking` / `no-blocking` / `not-rejected` through the FULL
    # pipeline -- undoing one layer up the narrowness the lookbehinds above
    # preserve, in the dangerous direction. `non-X` is a negating compound;
    # `not-X` is two words someone hyphenated.
    #
    # These are asserted through classify_verdict on purpose. The comment
    # above explains why the bare level is the right place for the SPACE
    # forms; it does not carry to the hyphen forms, whose whole failure mode
    # lived in the generic guard rather than in the bare pattern. That gap is
    # why the first version of this fix passed 797 tests with the regression
    # in it.
    # All five negators, including `no`. An earlier round exempted `no-`
    # in the generic prefix guard to keep `no-changes requested` clean, and
    # that swallowed `no-blocking` with it. The hyphen now lives on the
    # `Changes\s+requested` alternative itself, so the generic guard stays
    # space-only and every hyphenated negator before a not-clean phrase
    # stays flagged.
    for _neg in ("not", "no", "never", "nothing", "none"):
        check(f"classify_verdict: '{_neg}-blocking' stays not-clean",
              checker.classify_verdict(
                  f"### Verdict\nReady for merge. {_neg}-blocking nit noted.\n",
                  "") == "not-clean")
    check("classify_verdict: 'not-rejected' stays not-clean",
          checker.classify_verdict(
              "### Verdict\nReady for merge. not-rejected nit noted.\n", "")
          == "not-clean")
    check("_unresolved_finding_pattern: 'not-blocking' still reports a finding",
          checker._unresolved_finding_pattern(
              "### Verdict\nReady for merge. not-blocking nit noted.\n")
          is not None)
    # The case the fix exists for must still pass, through the same pipeline.
    # The five phrases the generic hyphen exemption silently swallowed
    # before it was withdrawn (#3497 review): every alternative of
    # `_BARE_REJECTION`, not just the one the fix was written for.
    for _phrase in ("rejected", "unapproved", "impasse", "deadlock"):
        check(f"classify_verdict: 'non-{_phrase}' stays not-clean",
              checker.classify_verdict(
                  f"### Verdict\nReady for merge. non-{_phrase} nit noted.\n",
                  "") == "not-clean")
    check("classify_verdict: 'no-rejected' stays not-clean",
          checker.classify_verdict(
              "### Verdict\nReady for merge. no-rejected nit noted.\n", "")
          == "not-clean")
    # #3497 review round 4: the lookbehinds had no word boundary, so any
    # longer word ending in "no"/"not" swallowed the phrase after it.
    for _word in ("volcano", "casino", "domino"):
        check(f"classify_verdict: '{_word}-changes requested' stays not-clean",
              checker.classify_verdict(
                  f"### Verdict\n{_word.capitalize()}-changes requested.\n",
                  "") == "not-clean")
        check(f"classify_verdict: '{_word} blocking' stays not-clean",
              checker.classify_verdict(
                  f"### Verdict\nReady for merge. {_word} blocking issue "
                  "remains.\n", "") == "not-clean")
    check("classify_verdict: 'no-changes requested' stays exempt (#2369)",
          checker.classify_verdict(
              "### Verdict\nNo-changes requested.\n", "") != "not-clean")
    check("classify_verdict: 'non-blocking' is still exempt",
          checker.classify_verdict(
              "### Verdict\nReady for merge. non-blocking nit noted.\n", "")
          == "clean")
    # The dangerous direction stays covered: a negator that is NOT
    # immediately adjacent to "blocking" must still read as a live finding,
    # because the fixed-width lookbehind only ever looks at the three or
    # four characters right before the word. "it is not a nit -- it is
    # blocking" and "there is no doubt this is blocking" both put other
    # words between the negator and "blocking", so neither is swallowed --
    # this is the guard against the "blanket negation window" anti-pattern
    # the issue explicitly warns against. Checked at both the bare-pattern
    # level and through the full classify_verdict pipeline.
    check("_BARE_REJECTION still matches 'not a nit -- it is blocking' (negator not adjacent)",
          bool(_re.search(checker._BARE_REJECTION,
                          "this is not a nit -- it is blocking", _re.I)))
    check("_BARE_REJECTION still matches 'no doubt this is blocking' (negator not adjacent)",
          bool(_re.search(checker._BARE_REJECTION,
                          "there is no doubt this is blocking", _re.I)))
    check("classify_verdict: 'not a nit -- it is blocking' stays not-clean",
          checker.classify_verdict(
              "### Verdict\nThis is not a nit -- it is blocking.\n", "")
          == "not-clean")
    check("classify_verdict: 'no doubt this is blocking' stays not-clean",
          checker.classify_verdict(
              "### Verdict\nThere is no doubt this is blocking merge.\n", "")
          == "not-clean")

    # ai-config#3487: NOT_CLEAN_NEGATION_PREFIX's negator-to-phrase gap used
    # a bare `\s`, so a hyphenated negation ("No-changes requested.") was
    # NOT exempted even though the word-spaced form ("No changes
    # requested.") already was -- the same hyphen-vs-space gap "non-blocking"
    # hit, one guard over. Mutation check: reverting the hyphen branch back
    # to a bare `\s` in NOT_CLEAN_NEGATION_PREFIX makes this fail (returns
    # "not-clean" instead of "").
    check("classify_verdict: 'No-changes requested.' (hyphenated) is not a verdict",
          checker.classify_verdict("### Verdict\nNo-changes requested.\n", "") == "")
    # Round-2 adversarial review of #3487: the FIRST attempt at the check
    # above widened `\s` to `[\s-]` everywhere in NOT_CLEAN_NEGATION_PREFIX,
    # including inside the `\w+\s+` filler -- which let a hyphen stand in
    # for a space between the negator and an intervening word, not just
    # between the negator and the phrase itself. That swallowed any
    # hyphenated compound ADJECTIVE that happens to open with a negator
    # word, which has nothing to do with negating what follows: reverting
    # to that blanket `[\s-]` version makes every check below fail (each
    # returns "" or None instead of "not-clean"/a real finding).
    for phrase in (
        "Not-negligible changes requested.",
        "No-nonsense changes requested here.",
        "Not-yet-addressed changes requested below.",
        "Never-resolved changes requested.",
    ):
        check(
            f"classify_verdict: hyphenated compound adjective before a real "
            f"not-clean phrase still reads not-clean -- {phrase!r}",
            checker.classify_verdict(f"### Verdict\n{phrase}\n", "") == "not-clean",
        )
    check("a previously blocking failure explicitly fixed is not an active finding",
          checker._unresolved_finding_pattern(
              "### Verdict\n**Ready for merge.** The previously blocking "
              "line-break failure is fixed and confirmed passing.\n")
          is None)
    check("an explicit clean verdict survives a resolved blocking mention",
          checker.classify_verdict(
              "### Verdict\n**Ready for merge.** The previously blocking "
              "line-break failure is fixed and confirmed passing.\n", "")
          == "clean")
    # ai-config#2957: "fixed and verified by <method>" is a fourth
    # continuation, and a `;` clause after it is admitted only when benign.
    # The clean case is the wai#187 round-4 verdict line verbatim.
    _wai187_verdict = (
        "### Verdict\n\n**Ready for merge** \u2014 both previously blocking "
        "issues are fixed and verified by actually executing the spellcheck "
        "script against the current checkout (clean exit, \"No spelling "
        "errors found\"); the one new commit since the last round is a "
        "small, accurate documentation correction.\n"
    )
    check("'fixed and verified by <method>; <benign clause>' reads as clean (#2957)",
          checker.classify_verdict(_wai187_verdict, "") == "clean")
    check("'fixed and verified by <method>' with no ';' clause reads as clean",
          checker.classify_verdict(
              "### Verdict\n**Ready for merge.** The previously blocking "
              "failure is fixed and verified by re-running the suite.\n", "")
          == "clean")
    check("'fixed and verified by disabling the failing test' stays not-clean",
          checker.classify_verdict(
              "### Verdict\n**Ready for merge.** The previously blocking "
              "failure is fixed and verified by disabling the failing test.\n", "")
          == "not-clean")
    check("a ';' clause that leaves a finding open stays not-clean",
          checker.classify_verdict(
              "### Verdict\n**Ready for merge.** The previously blocking "
              "crash is fixed and verified by running the suite; the second "
              "finding remains open.\n", "")
          == "not-clean")
    check("a ';' clause outside the whitelist stays not-clean (fails safe)",
          checker.classify_verdict(
              "### Verdict\n**Ready for merge.** The previously blocking "
              "crash is fixed and verified by running the suite; nothing else "
              "was checked.\n", "")
          == "not-clean")
    # The adversarial review of #2958 showed a blacklist failing open on
    # ordinary finding vocabulary; the whitelist must refuse these.
    for _clause in (
        "a critical error in the login flow",
        "a serious concern about the auth flow",
        "a security vulnerability in login",
        "a data race was spotted separately",
        "still worth a look",
    ):
        check(f"a ';' clause naming an open finding stays not-clean: {_clause!r}",
              checker.classify_verdict(
                  "### Verdict\n**Ready for merge.** The previously blocking "
                  "crash is fixed and verified by running the suite; "
                  + _clause + ".\n", "")
              == "not-clean")
    # Round-2 adversarial review of #2958: a parenthesized aside inside the
    # method phrase was consumed whole, so a forbidden word inside it was
    # never seen. Both the bare "by" site and the verified continuation.
    check("a finding inside parens after 'verified by' stays not-clean",
          checker.classify_verdict(
              "### Verdict\n**Ready for merge.** The previously blocking "
              "crash is fixed and verified by running the suite (but a "
              "critical bug remains).\n", "")
          == "not-clean")
    check("a finding inside parens after 'fixed by' stays not-clean",
          checker.classify_verdict(
              "### Verdict\n**Ready for merge.** The previously blocking "
              "crash is fixed by a rebase (the test still fails).\n", "")
          == "not-clean")
    check("a harmless parenthesized aside after the method still reads as clean",
          checker.classify_verdict(
              "### Verdict\n**Ready for merge.** The previously blocking "
              "crash is fixed and verified by running the suite (clean exit).\n", "")
          == "clean")
    check("an open-finding clause between the mention and the verb stays not-clean",
          checker.classify_verdict(
              "### Verdict\n**Ready for merge.** The previously blocking "
              "crash which remains open is resolved.\n", "")
          == "not-clean")
    check("an open-finding aside between the mention and the verb stays not-clean",
          checker.classify_verdict(
              "### Verdict\n**Ready for merge.** The previously blocking "
              "crash (still open) is resolved.\n", "")
          == "not-clean")
    check("a whitelisted 'no new issues introduced' ';' clause reads as clean",
          checker.classify_verdict(
              "### Verdict\n**Ready for merge.** The previously blocking "
              "crash is fixed and verified by running the suite; no new "
              "issues introduced.\n", "")
          == "clean")
    check("a resolved prior verdict blocking issue is not an active finding",
          checker.classify_verdict(
              "### Verdict\n**Ready for merge.** The prior verdict's blocking "
              "issue is resolved.\n", "")
          == "clean")
    check("a curly-apostrophe prior verdict blocking issue can resolve",
          checker.classify_verdict(
              "### Verdict\n**Ready for merge.** The prior verdict\u2019s blocking "
              "issue is resolved.\n", "")
          == "clean")
    check("a resolved prior issue with a second resolved item stays clean",
          checker.classify_verdict(
              "### Verdict\n**Ready for merge.** The prior verdict's blocking "
              "issue is resolved, and the two follow-up nitpicks are also resolved.\n", "")
          == "clean")
    check("an explicit no-new-issues close preserves the resolution",
          checker.classify_verdict(
              "### Verdict\n**Ready for merge.** The prior verdict's blocking "
              "issue is resolved. I found no new issues in this review.\n", "")
          == "clean")
    for resolution_suffix, label in (
        ("was resolved by the latest commit", "resolution explained by commit"),
        ("was resolved by adding tests", "resolution explained by adding tests"),
        ("was resolved in PR #123", "resolution explained by PR reference"),
        ("was resolved via commit abc1234", "resolution explained by commit sha"),
        ("was resolved with the changes in main.py", "resolution explained by filename changes"),
        ("was resolved as requested", "resolution explained by adverbial as-requested"),
        ("was resolved per review comments", "resolution explained by per-suggestion"),
        ("was resolved by removing the deprecated function", "removing non-detector object"),
        ("was resolved by disabling the deprecated feature flag", "disabling non-detector object"),
        ("was resolved by muting a noisy third-party dependency log", "muting non-detector object"),
        ("was resolved by weakening the coupling between the two modules", "weakening non-detector object"),
        ("was resolved by bypassing the cache to always fetch fresh data", "bypassing non-detector object"),
        ("was resolved", "bare resolved phrase"),
        ("has already been fixed", "adverb already before fixed"),
        ("has since been addressed", "adverb since before addressed"),
    ):
        check(
            f"classify_verdict: prior blocking finding {label} stays clean (#2774)",
            checker.classify_verdict(
                f"### Verdict\n**Ready for merge.** The prior blocking finding {resolution_suffix}.\n",
                "",
            )
            == "clean",
        )
        check(
            f"_unresolved_finding_pattern: prior blocking finding {label} has no finding (#2774)",
            checker._unresolved_finding_pattern(
                f"### Verdict\n**Ready for merge.** The prior blocking finding {resolution_suffix}.\n"
            )
            is None,
        )
    check(
        "classify_verdict: bare 'prior blocking finding was resolved' stays clean (#2774)",
        checker.classify_verdict(
            "### Verdict\n**Ready for merge.** Prior blocking finding was resolved.\n",
            "",
        )
        == "clean",
    )
    check(
        "classify_verdict: possessive finding's blocking issue is resolved stays clean (#2774)",
        checker.classify_verdict(
            "### Verdict\n**Ready for merge.** The prior finding's blocking issue is resolved.\n",
            "",
        )
        == "clean",
    )
    check(
        "classify_verdict: possessive issue's blocking problem is resolved stays clean (#2774)",
        checker.classify_verdict(
            "### Verdict\n**Ready for merge.** The prior issue's blocking problem is resolved.\n",
            "",
        )
        == "clean",
    )
    for hedged_suffix in (
        "was resolved by ignoring it entirely without actually fixing anything",
        "was resolved by a partial patch that does not cover the edge case",
        "was resolved without fixing the bug",
        "was resolved except for the edge cases",
        "was resolved by a patch that fails under load",
        "was resolved by not doing anything",
        "was resolved by skipping tests",
        "was resolved by a patch that remains open",
        "was resolved by code that is broken",
        "was resolved by removing the test that caught it",
        "was resolved by deleting the assertion",
        "was resolved by muting the linter warning",
        "was resolved by reverting the check that flagged it",
        "was resolved by suppressing the error",
        "was resolved by disabling the test",
        "was resolved by commenting out the check",
        "was resolved by weakening the assertion",
        "was resolved by bypassing the check",
        "was resolved by deleting tests",
        "was resolved by removing tests",
        "was resolved by disabling checks",
        "was resolved by commenting out tests",
        "was resolved by muting warnings",
        "was resolved by suppressing errors",
        "was resolved by disabling all checks",
        "was resolved by deleting these tests",
        "was resolved by deleting unit tests",
        "was resolved by a patch that ignores tests",
        "was resolved by code that skips the assertion",
        "was resolved by silencing the test",
    ):
        check(
            f"classify_verdict: hedged resolution '{hedged_suffix}' stays not-clean (#2774)",
            checker.classify_verdict(
                f"### Verdict\n**Ready for merge.** The prior blocking finding {hedged_suffix}.\n",
                "",
            )
            == "not-clean",
        )
        check(
            f"_unresolved_finding_pattern: hedged resolution '{hedged_suffix}' returns finding (#2774)",
            checker._unresolved_finding_pattern(
                f"### Verdict\n**Ready for merge.** The prior blocking finding {hedged_suffix}.\n"
            )
            is not None,
        )

    check(
        "classify_verdict: '### Findings (non-blocking)' heading in clean review stays clean",
        checker.classify_verdict(
            "### Findings (non-blocking)\nNo new issues.\n\n### Verdict\n**Ready for merge.**\n",
            "",
        )
        == "clean",
    )
    check(
        "_unresolved_finding_pattern: '### Findings (non-blocking)' with no new issues produces no finding",
        checker._unresolved_finding_pattern(
            "### Findings (non-blocking)\nNo new issues.\n\n### Verdict\n**Ready for merge.**\n"
        )
        is None,
    )
    check(
        "_unresolved_finding_pattern: '### Findings (non-blocking)' with real finding item blocks",
        checker._unresolved_finding_pattern(
            "### Findings (non-blocking)\n- **scripts/foo.py:42** SQL concatenation bug\n\n### Verdict\n**Ready for merge.**\n"
        )
        is not None,
    )
    check(
        "_unresolved_finding_pattern: '### Nits' with non-blocking item stays not-clean",
        checker._unresolved_finding_pattern(
            "### Nits\nnon-blocking: rename variable x for clarity.\n\n### Verdict\n**Ready for merge.**\n"
        )
        is not None,
    )
    check(
        "_unresolved_finding_pattern: '### Issues' with non-blocking item stays not-clean",
        checker._unresolved_finding_pattern(
            "### Issues\nnon-blocking: there is an off-by-one bug in the loop.\n\n### Verdict\n**Ready for merge.**\n"
        )
        is not None,
    )
    check(
        "classify_verdict: 'Needs more work' with non-blocking trailer stays not-clean",
        checker.classify_verdict(
            "### Verdict\nNeeds more work: non-blocking issue, please rename variable x.\n",
            "",
            "copilot"
        )
        == "not-clean",
    )
    check("unrelated unresolved wording in a later paragraph does not poison resolution",
          checker.classify_verdict(
              "### Verdict\n**Ready for merge.** The prior verdict's blocking "
              "issue is resolved.\n\n### Other notes\n" + "x" * 200 + "\n"
              "Unrelated: something else has not been fixed yet, but it is not blocking.\n",
              "")
          == "clean")
    check("a contrasting next sentence can reverse the resolution",
          checker.classify_verdict(
              "### Verdict\n**Ready for merge.** The prior verdict's blocking "
              "issue is fixed. However, it may recur under load.\n", "")
          == "not-clean")
    check("unrecognized next-sentence commentary fails closed",
          checker.classify_verdict(
              "### Verdict\n**Ready for merge.** The prior verdict's blocking "
              "issue is fixed. The full suite also passes.\n", "")
          == "not-clean")
    check("a later reversal in the same paragraph stays a finding",
          checker.classify_verdict(
              "### Verdict\n**Ready for merge.** The prior verdict's blocking "
              "issue is fixed. Great news. However, testing later showed it "
              "still remains open.\n", "")
          == "not-clean")
    for reversal in (
        "Yet it remains open.",
        "Nevertheless it remains unresolved.",
        "Still, it has not been fixed.",
        "Actually it still needs to be fixed.",
        "On second thought, it has not been fixed.",
    ):
        check(f"a next-sentence reversal stays a finding: {reversal}",
              checker.classify_verdict(
                  "### Verdict\n**Ready for merge.** The prior verdict's blocking "
                  f"issue is fixed. {reversal}\n", "")
              == "not-clean")
    check("an unresolved prior verdict blocking issue stays a finding",
          checker.classify_verdict(
              "### Verdict\nThe prior verdict's blocking issue remains open.\n", "")
          == "not-clean")
    check("a prior verdict blocking issue not yet fixed stays a finding",
          checker.classify_verdict(
              "### Verdict\n**Ready for merge.** The prior verdict's blocking "
              "issue has not been fixed.\n", "")
          == "not-clean")
    check("a prior verdict blocking issue requiring a fix stays a finding",
          checker.classify_verdict(
              "### Verdict\n**Ready for merge.** The prior verdict's blocking "
              "issue must be fixed.\n", "")
          == "not-clean")
    check("a prior verdict blocking issue still open stays a finding",
          checker.classify_verdict(
              "### Verdict\n**Ready for merge.** The prior verdict's blocking "
              "issue is still open and must be resolved.\n", "")
          == "not-clean")
    check("an incorrectly addressed prior blocker stays a finding",
          checker.classify_verdict(
              "### Verdict\n**Ready for merge.** The prior verdict's blocking "
              "issue was addressed incorrectly; it remains a blocker.\n", "")
          == "not-clean")
    for separator in (";", ",", ":", " and"):
        check(f"resolution after {separator!r} cannot apply to the prior blocker",
              checker.classify_verdict(
                  "### Verdict\n**Ready for merge.** The prior verdict's blocking "
                  f"issue still reproduces{separator} the unrelated typo was fixed.\n", "")
              == "not-clean")
    for unresolved in (
        "hasn\u2019t been fixed",
        "isn\u2019t fixed",
        "has not actually been fixed",
        "has yet to be fixed",
        "cannot be fixed",
    ):
        check(f"a partly resolved prior blocking issue that {unresolved} stays a finding",
              checker.classify_verdict(
                  "### Verdict\n**Ready for merge.** The prior verdict's blocking "
                  f"issue is now fixed, but {unresolved}.\n", "")
              == "not-clean")
    check("a bold resolved blocking mention is not an active finding",
          checker.classify_verdict(
              "### Verdict\n**Ready for merge.** The previously **blocking** "
              "line-break failure is fixed and confirmed passing.\n", "")
          == "clean")
    check("a resolved blocking mention can cross a semantic line break",
          checker.classify_verdict(
              "### Verdict\n**Ready for merge.** The previously blocking\n"
              "line-break failure is fixed and confirmed passing.\n", "")
          == "clean")
    check("a previously blocking failure that remains open stays a finding",
          checker._unresolved_finding_pattern(
              "### Verdict\nThe previously blocking line-break failure "
              "remains open and must be fixed.\n")
          is not None)
    check("a previously blocking failure that is not fixed stays a finding",
          checker._unresolved_finding_pattern(
              "### Verdict\nThe previously blocking line-break failure is not fixed.\n")
          is not None)
    check("_BARE_REJECTION still matches a bare 'merge-blocking' compound",
          bool(_re.search(checker._BARE_REJECTION, "Two merge-blocking issues remain.", _re.I)))
    check("_BARE_REJECTION still matches plain 'Blocking:'",
          bool(_re.search(checker._BARE_REJECTION, "Blocking: the API change.", _re.I)))

    # ai-config#2370: a findings section that resolves to a whole-line
    # no-findings statement is not an open finding, even when verification
    # prose precedes the closing line.
    # A resolving line reached only AFTER other content never exempts:
    # prose findings are lexically indistinguishable from verification
    # prose, so this shape is a deliberate safe-direction re-flag.
    check("verification prose before the closing line stays a (safe-direction) flag",
          checker._unresolved_finding_pattern(
              "### Findings\n\nVerification performed: traced all call sites.\n\n"
              "No actionable findings identified.\n\n### Verdict: Ready for merge\n")
          is not None)
    check("an untagged PROSE finding above a resolving line stays a finding",
          checker._unresolved_finding_pattern(
              "### Findings\n\n`foo()` returns None on empty input, crashing "
              "the caller.\n\nNo other findings.\n")
          is not None)
    check("a resolving first line with a trailing summary sentence resolves empty",
          checker._unresolved_finding_pattern(
              "### Findings\n\nNone.\n\nThe change is well-scoped and the "
              "tests pass.\n")
          is None)
    check("+ bullet and 1) numbered items veto the exemption",
          all(checker._unresolved_finding_pattern(
                  f"### Findings\n\nNo new issues.\n\n{m} `foo()` crashes.\n")
              is not None for m in ("+", "1)")))
    check("the composite: a bullet-resolving first line no longer covers a "
          "prose finding ('1. None.' does not resolve)",
          checker._unresolved_finding_pattern(
              "### Findings\n\n1. None.\n\nThe lease check is silently "
              "skipped and must be fixed before merge.\n")
          is not None)
    check("a bold-lead line after a resolving first line vetoes the exemption",
          checker._unresolved_finding_pattern(
              "### Findings\n\nNo new issues.\n\n**`_scan()` regression:** "
              "drops rows.\n")
          is not None)
    check("'* No new issues.' stays flagged (exact base vocabulary parity)",
          checker._unresolved_finding_pattern("### Findings\n\n* No new issues.\n")
          is not None)
    check("'- No new issues.' resolves (base's own class accepts the dash)",
          checker._unresolved_finding_pattern("### Findings\n\n- No new issues.\n")
          is None)
    check("a **None.** resolving first line still resolves",
          checker._unresolved_finding_pattern("### Findings\n\n**None.**\n")
          is None)
    check("a **Non-blocking:** tagged line vetoes the exemption",
          checker._unresolved_finding_pattern(
              "### Findings\n\nNo new issues.\n\n**Non-blocking:** naming "
              "could be tidier.\n")
          is not None)
    # Veto tests. The first three bodies carry NOTHING that any other
    # pattern matches, so each stays flagged only through the section logic
    # itself -- neutering _SECTION_FINDING_ITEM flips the veto-dependent
    # cases to exempt, and the resolving-first cases pin the first-line
    # resolution requirement.
    check("tagged item above a resolving last line stays a finding",
          checker._unresolved_finding_pattern(
              "### Findings\n\n1. **[Convention]** scripts/x.py:1 is oddly "
              "wrapped.\n\nNo actionable findings identified.\n")
          is not None)
    check("a resolving first line with a tagged item after it stays a finding",
          checker._unresolved_finding_pattern(
              "### Findings\n\nNone identified so far.\n\n"
              "1. **[Defect]** scripts/x.py:1 broken.\n")
          is not None)
    check("UNTAGGED numbered item above a resolving last line stays a finding",
          checker._unresolved_finding_pattern(
              "### Findings\n\n1. `foo()` returns None on empty input, "
              "crashing the caller.\n\nNo blocking issues.\n")
          is not None)
    check("resolving line FIRST with an item after it stays a finding",
          checker._unresolved_finding_pattern(
              "### Findings\n\nNo new issues.\n\n1. `foo()` returns None.\n")
          is not None)
    check("a **Location:** line above a resolving last line vetoes the exemption",
          not checker._findings_section_resolves_empty(
              "### Findings\n\n**Location:** scripts/x.py:1\n\nNone identified.\n",
              len("### Findings"), bytearray(200)))
    check("a bulleted '- None.' body still resolves empty (no self-veto)",
          checker._unresolved_finding_pattern(
              "### Findings\n\n- None.\n\n### Verdict: Ready for merge\n")
          is None)
    # ai-config#2459: trailing heading text remains part of the heading line;
    # the empty-section scan begins with the first non-empty body line.
    check("a descriptive Findings heading now re-flags (option (a))",
          checker._unresolved_finding_pattern(
              "## Findings on the diff content\n\nNone.\n")
          is not None)
    check("a plain Findings heading with an empty body still resolves empty",
          checker._unresolved_finding_pattern("## Findings\n\nNone.\n")
          is None)
    check("a plain Findings heading with a real item stays a finding",
          checker._unresolved_finding_pattern(
              "## Findings\n\n1. A real finding\n")
          is not None)
    check("a descriptive Findings heading with a real item stays a finding",
          checker._unresolved_finding_pattern(
              "## Findings on the diff content\n\n1. A real finding\n")
          is not None)
    # ai-config#1233: the exact reported false-positive shapes. Each was
    # confirmed to misfire before #2488/#2506/#2515 landed the resolving-
    # first-line logic above; these pin the fix against the precise wording
    # reported live rather than only the generic "None." cases already
    # covered, since #1233's own shape (multi-line prose trailing the
    # resolving word) had no dedicated regression test.
    check("#1233's own reprex: 'None.' plus multi-line prose resolves",
          checker._unresolved_finding_pattern(
              "### Findings\n\nNone. No CLAUDE.md/lab-manual violations, "
              "no hallucinated symbols/APIs/citations,\nno logic errors, "
              "no duplication of existing corpus content.\n\n"
              "### Verdict\n\n**Ready for merge.**\n")
          is None)
    check("#1233 comment: 'None. <same-line prose>' resolves",
          checker._unresolved_finding_pattern(
              "### Findings\n\nNone. This commit is a well-reasoned, "
              "focused fix.\n\n### Verdict\n\nReady for merge\n")
          is None)
    check("#1233 comment: bare 'None.' with an unbolded verdict resolves",
          checker._unresolved_finding_pattern(
              "### Findings\n\nNone.\n\n### Verdict\n\nReady for merge\n")
          is None)
    # #2488 review round: colon/dash-led trailing text is the section's
    # first content line (a one-line finding written on the heading must
    # not be swallowed); bare descriptive trailing stays decoration.
    check("a colon-led resolving phrase on the heading line exempts",
          checker._unresolved_finding_pattern("## Findings: none\n")
          is None)
    check("a colon-led one-line finding on the heading line is NOT "
          "swallowed by a stray resolving body",
          checker._unresolved_finding_pattern(
              "## Findings: `crash()` is missing a null check\n\nNone.\n")
          is not None)
    check("a dash-led one-line finding on the heading line stays a finding",
          checker._unresolved_finding_pattern(
              "## Findings - missing null check\n")
          is not None)
    # Second #2488-round pass: the separator may appear ANYWHERE in the
    # trailer, in Unicode dash or parenthetical form -- a position-zero
    # ASCII gate left these three swallows.
    check("an em-dash one-line finding is not swallowed",
          checker._unresolved_finding_pattern(
              "## Findings \u2014 crash() is missing a null check"
              "\n\nNone.\n")
          is not None)
    check("a parenthetical one-line finding is not swallowed",
          checker._unresolved_finding_pattern(
              "## Findings (crash() is missing a null check)\n\nNone.\n")
          is not None)
    check("a descriptive prefix before a colon-led finding is not swallowed",
          checker._unresolved_finding_pattern(
              "## Findings on the diff content: crash() missing"
              "\n\nNone.\n")
          is not None)
    check("an em-dash resolving phrase on the heading line exempts",
          checker._unresolved_finding_pattern(
              "## Findings \u2014 none\n")
          is None)
    # Fourth #2488-round pass: a bare space-separated finding on the
    # heading line has no separator at all, so the gate now enumerates
    # DECORATIONS (function-word leads) and fails unknown shapes toward
    # flagging.
    check("a bare clause-shaped heading trailer is not swallowed",
          checker._unresolved_finding_pattern(
              "## Findings the diff has a null pointer bug\n\nNone.\n")
          is not None)
    check("another bare clause-shaped trailer stays a finding",
          checker._unresolved_finding_pattern(
              "## Findings crash breaks on null input\n\nNone.\n")
          is not None)
    # Fifth #2488-round pass: a function-word LEAD alone is not
    # decoration -- the trailer must also be short and free of
    # finding-signal vocabulary.
    check("a function-word-led finding clause with signal vocab flags",
          checker._unresolved_finding_pattern(
              "## Findings regarding null pointer dereference"
              "\n\nNone.\n")
          is not None)
    check("a long function-word-led finding clause flags",
          checker._unresolved_finding_pattern(
              "## Findings on the return value ordering being swapped"
              "\n\nNone.\n")
          is not None)
    check("a signal word beyond the lead still flags",
          checker._unresolved_finding_pattern(
              "## Findings for real this time it is broken\n\nNone.\n")
          is not None)
    # #2499 option (a): ANY heading trailer is content, so decorative
    # suffixes now re-flag -- the recoverable direction, after five
    # rounds showed every decoration enumeration leaves a swallow.
    check("decorative Findings suffixes re-flag under option (a)",
          all(checker._unresolved_finding_pattern(
                  f"## Findings{suffix}\n\nNone.\n") is not None
              for suffix in (" on the diff content", " and notes")))
    # A parenthetical suffix lands on the flag side since the second
    # #2488-round pass: a paren can carry a real finding, and the gate
    # cannot tell "(blocking)" from "(crash() is missing a null check)"
    # without swallowing the latter -- over-flagging is the recoverable
    # direction.
    check("a parenthetical Findings suffix re-flags (safe direction)",
          checker._unresolved_finding_pattern(
              "## Findings (blocking)\n\nNone.\n")
          is not None)
    check("free-prose resolution stays a safe-direction flag (out of #2370 scope)",
          checker._unresolved_finding_pattern(
              "### Findings\n\nI traced everything and found no remaining bugs in the diff.\n")
          is not None)

    # --- Issue #2781: exempt non-blocking or resolved findings headings ---
    check("### Findings (non-blocking) is exempt from unresolved findings (#2781)",
          checker._unresolved_finding_pattern(
              "### Findings (non-blocking)\n\n- [Nit] Variable could be renamed.\n\n"
              "### Verdict\nReady for merge\n")
          is None)
    check("### Findings (Non-blocking) with None resolves (#2781)",
          checker._unresolved_finding_pattern(
              "### Findings (Non-blocking)\n\nNone.\n\n"
              "### Verdict\nReady for merge\n")
          is None)
    check("### Findings (non blocking) without hyphen resolves (#2781)",
          checker._unresolved_finding_pattern(
              "### Findings (non blocking)\n\nNone.\n\n"
              "### Verdict\nReady for merge\n")
          is None)
    check("### Non-blocking Findings resolves (#2781)",
          checker._unresolved_finding_pattern(
              "### Non-blocking Findings\n\nNone.\n\n"
              "### Verdict\nReady for merge\n")
          is None)
    check("### Findings: non-blocking resolves (#2781)",
          checker._unresolved_finding_pattern(
              "### Findings: non-blocking\n\n- Suggestion: rename foo to bar\n\n"
              "### Verdict\nReady for merge\n")
          is None)
    check("### Findings --- non-blocking resolves (#2781)",
          checker._unresolved_finding_pattern(
              "### Findings \u2014 non-blocking\n\n- Minor formatting note.\n\n"
              "### Verdict\nReady for merge\n")
          is None)
    # ai-config#2945, a NEGATIVE result pinned as tests -- WITHOUT a
    # same-comment payload. A resolution log whose items read "**Previously:
    # X.** Now fixed --- <explanation>" under a resolved Findings heading
    # scores as open findings, because no lexical rule can tell "Now fixed;
    # the pathspec is quoted" from "Now fixed; the query leaks memory on
    # every call". The reviewer-side format that reads clean today (with no
    # payload) is asserted below: resolved prior findings under a heading
    # that is not a Findings heading, with `### Findings` reporting none.
    prior_status_log = (
        "### Findings \u2014 all three from the prior rounds are now resolved\n\n"
        "1. **Previously: `LIST_PRS` omitted `assignees`.** Now fixed \u2014 "
        "`skills/ardia/SKILL.md:25` includes `assignees` in the `--json` field list.\n"
        "2. **Previously: duplicated scope bullet.** The old bullet has been fully removed "
        "(confirmed via `grep`, zero hits).\n\n"
        "### Verdict\n\nReady for merge\n"
    )
    check("a resolution log with free-prose explanations under a resolved Findings heading stays open by design (#2945)",
          checker._unresolved_finding_pattern(prior_status_log) is not None)
    # ai-config#3054 REVERSES the companion #2945 case, by name: a
    # schema_version-carrying CLEAN payload with confirmed-empty findings now
    # decides directly and the prose scan above never runs, even for this
    # exact resolution-log shape. #2950 withdrew a "payload gate" for this
    # case reasoning that the payload was "the same author's verdict line in
    # JSON" and so no more trustworthy than the prose it was contradicting;
    # #3054's issue thread names #2945 explicitly as one of the false
    # positives the new payload-first rule is meant to subsume, so this test
    # now pins the OPPOSITE result on the same input. See
    # shared/workflow/fully-clean.md's updated "reverses that call" section.
    check("a same-comment schema_version CLEAN payload now decides directly, superseding the #2945 resolution-log ambiguity (#3054)",
          checker._unresolved_finding_pattern(
              prior_status_log
              + "\n<!-- review-data:\n"
              + '{"schema_version": "1.0", "reviewer": "claude", "verdict": "CLEAN", "findings": []}\n-->\n'
          ) is None)
    check("the reviewer-side format resolves: prior findings under a non-Findings heading, Findings reporting none (#2945)",
          checker._unresolved_finding_pattern(
              "### Resolved since the last round\n\n"
              "1. **Previously: `LIST_PRS` omitted `assignees`.** Now fixed \u2014 "
              "`skills/ardia/SKILL.md:25` includes `assignees` in the `--json` field list.\n"
              "2. **Previously: duplicated scope bullet.** The old bullet has been fully removed.\n\n"
              "### Findings\n\nNone.\n\n### Verdict\n\nReady for merge\n"
          ) is None)
    check("a Previously: item whose resolution closes the line resolves under a resolved Findings heading (#2945)",
          checker._unresolved_finding_pattern(
              "### Findings \u2014 all resolved\n\n"
              "1. **Previously: X.** Now fixed in abc1234.\n\n### Verdict\n\nReady for merge\n"
          ) is None)
    check("a closing-line Previously: item under a BARE Findings heading stays open: the heading admits the item test (#2945)",
          checker._unresolved_finding_pattern(
              "### Findings\n\n1. **Previously: X.** Now fixed in abc1234.\n\n### Verdict\n\nReady for merge\n"
          ) is not None)
    check("a Previously: item whose explanation names a new defect stays open (#2945)",
          checker._unresolved_finding_pattern(
              "### Findings \u2014 all resolved\n\n"
              "1. **Previously: X.** Now fixed; the query now leaks memory on every call.\n\n"
              "### Verdict\n\nReady for merge\n"
          ) is not None)
    check("### Findings from prior rounds --- now resolved resolves (#2781)",
          checker._unresolved_finding_pattern(
              "### Findings from prior rounds \u2014 now resolved\n\n"
              "- `foo()` crash was fixed in commit abc1234.\n\n"
              "### Verdict\nReady for merge\n")
          is None)
    check("### Findings from prior rounds -- now resolved resolves (#2781)",
          checker._unresolved_finding_pattern(
              "### Findings from prior rounds -- now resolved\n\n"
              "- Fixed in abc1234\n\n"
              "### Verdict\nReady for merge\n")
          is None)
    check("### Findings from prior rounds - now resolved resolves (#2781)",
          checker._unresolved_finding_pattern(
              "### Findings from prior rounds - now resolved\n\n"
              "- Fixed in abc1234\n\n"
              "### Verdict\nReady for merge\n")
          is None)
    check("### Findings from previous rounds --- now resolved resolves (#2781)",
          checker._unresolved_finding_pattern(
              "### Findings from previous rounds \u2014 now resolved\n\n"
              "- Resolved.\n\n"
              "### Verdict\nReady for merge\n")
          is None)
    check("### Findings (resolved) resolves (#2781)",
          checker._unresolved_finding_pattern(
              "### Findings (resolved)\n\n"
              "- All items fixed.\n\n"
              "### Verdict\nReady for merge\n")
          is None)
    check("### Findings (addressed) resolves (#2781)",
          checker._unresolved_finding_pattern(
              "### Findings (addressed)\n\n"
              "- All feedback addressed.\n\n"
              "### Verdict\nReady for merge\n")
          is None)
    check("### Findings (now resolved) resolves (#2781)",
          checker._unresolved_finding_pattern(
              "### Findings (now resolved)\n\n"
              "- Item fixed.\n\n"
              "### Verdict\nReady for merge\n")
          is None)
    check("### Findings (all addressed) resolves (#2781)",
          checker._unresolved_finding_pattern(
              "### Findings (all addressed)\n\n"
              "- Items addressed.\n\n"
              "### Verdict\nReady for merge\n")
          is None)
    check("### Findings: resolved resolves (#2781)",
          checker._unresolved_finding_pattern(
              "### Findings: resolved\n\n"
              "- Resolved.\n\n"
              "### Verdict\nReady for merge\n")
          is None)
    check("### Resolved Findings resolves (#2781)",
          checker._unresolved_finding_pattern(
              "### Resolved Findings\n\n"
              "- Fixed.\n\n"
              "### Verdict\nReady for merge\n")
          is None)
    check("### Addressed Findings resolves (#2781)",
          checker._unresolved_finding_pattern(
              "### Addressed Findings\n\n"
              "- Fixed.\n\n"
              "### Verdict\nReady for merge\n")
          is None)
    check("### Actionable Findings (resolved) resolves (#2781)",
          checker._unresolved_finding_pattern(
              "### Actionable Findings (resolved)\n\n"
              "- Fixed in abc1234.\n\n"
              "### Verdict\nReady for merge\n")
          is None)
    check("### Detailed Findings (non-blocking) resolves (#2781)",
          checker._unresolved_finding_pattern(
              "### Detailed Findings (non-blocking)\n\n"
              "- Nit: style.\n\n"
              "### Verdict\nReady for merge\n")
          is None)
    check("full review with Findings (non-blocking) and structured CLEAN payload is clean (#2781)",
          checker.classify_verdict(
              "### Summary\nChecked all files.\n\n"
              "### Findings (non-blocking)\n- Optional nit on naming.\n\n"
              "### Verdict: Ready for merge\n\n"
              "<!-- review-data: {\"schema_version\": \"1.0\", \"verdict\": \"CLEAN\", \"findings\": []} -->\n")
          == "clean")
    check("review with Findings (non-blocking) and structured CLEAN payload has no unresolved findings (#2781)",
          checker._unresolved_finding_pattern(
              "### Summary\nChecked all files.\n\n"
              "### Findings (non-blocking)\n- Optional nit on naming.\n\n"
              "### Verdict: Ready for merge\n\n"
              "<!-- review-data: {\"schema_version\": \"1.0\", \"verdict\": \"CLEAN\", \"findings\": []} -->\n")
          is None)
    check("Findings (blocking) still flags as an unresolved finding (#2781 control)",
          checker._unresolved_finding_pattern(
              "### Findings (blocking)\n\n1. Real crash bug.\n\n"
              "### Verdict\nNeeds work\n")
          is not None)
    check("Findings (unresolved) still flags as an unresolved finding (#2781 control)",
          checker._unresolved_finding_pattern(
              "### Findings (unresolved)\n\n1. Real bug.\n\n"
              "### Verdict\nNeeds work\n")
          is not None)
    check("Findings (not addressed) still flags as an unresolved finding (#2781 control)",
          checker._unresolved_finding_pattern(
              "### Findings (not addressed)\n\n1. Real bug.\n\n"
              "### Verdict\nNeeds work\n")
          is not None)
    check("Findings (non-blocking) beside a real Actionable Findings heading still flags (#2781 control)",
          checker._unresolved_finding_pattern(
              "### Findings (non-blocking)\n- Nit: style.\n\n"
              "### Actionable Findings\n1. Critical vulnerability.\n\n"
              "### Verdict\nNeeds work\n")
          is not None)
    check("Findings (non-blocking) followed by **Critical** item is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (non-blocking)\n\n"
              "- **[Critical]** scripts/auth.py:12 authentication bypass vulnerability!\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (non-blocking) followed by **[Defect]** item is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (non-blocking)\n\n"
              "- **[Defect]** scripts/x.py:10 crashes on empty input.\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (non-blocking) followed by **Location:** item is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (non-blocking)\n\n"
              "- **Location:** scripts/foo.py:10\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (resolved) followed by unresolved defect item is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (resolved)\n\n"
              "- **[Defect]** scripts/x.py:10 is still failing and unresolved.\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings from prior rounds --- now resolved citing resolved defect item resolves (#2781)",
          checker._unresolved_finding_pattern(
              "### Findings from prior rounds \u2014 now resolved\n\n"
              "- **[Defect]** `foo()` crash was fixed in commit abc1234.\n\n"
              "### Verdict\nReady for merge\n")
          is None)
    check("Findings from prior rounds --- now resolved with still broken defect flags (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings from prior rounds \u2014 now resolved\n\n"
              "- **[Defect]** `foo()` crash is still broken.\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (non-blocking) with 'must be fixed before merge' item is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (non-blocking)\n\n"
              "- **Critical**: security flaw must be fixed before merge.\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (non-blocking) with 'needs to be addressed' item is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (non-blocking)\n\n"
              "- **[Defect]**: memory leak needs to be addressed.\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (non-blocking) with 'will be fixed' item is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (non-blocking)\n\n"
              "- **[Major]**: crash will be fixed in a later PR.\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (non-blocking) with 'to be resolved' item is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (non-blocking)\n\n"
              "- **[Warning]**: missing validation to be resolved.\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (non-blocking) with 'should be fixed' item is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (non-blocking)\n\n"
              "- **[Defect]**: race condition should be fixed.\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings from prior rounds --- now resolved with 'has been fixed' resolves (#2781)",
          checker._unresolved_finding_pattern(
              "### Findings from prior rounds \u2014 now resolved\n\n"
              "- **[Defect]** `foo()` crash has been fixed in commit abc1234.\n\n"
              "### Verdict\nReady for merge\n")
          is None)
    check("Findings from prior rounds --- now resolved with 'is now resolved' resolves (#2781)",
          checker._unresolved_finding_pattern(
              "### Findings from prior rounds \u2014 now resolved\n\n"
              "- **[Critical]** auth bypass is now resolved.\n\n"
              "### Verdict\nReady for merge\n")
          is None)
    check("Findings (non-blocking) with 'is being fixed in a follow-up PR' is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (non-blocking)\n\n"
              "- **[Critical]** auth bypass is being fixed in a follow-up PR\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (non-blocking) with 'fixed only in happy path; error path still leaks' is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (non-blocking)\n\n"
              "- **[Defect]** the leak is fixed only in the happy path; error path still leaks\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (resolved) with 'was fixed in abc1234 but was later reverted' is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (resolved)\n\n"
              "- **[Defect]** was fixed in abc1234 but the fix was later reverted\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (non-blocking) with generic identifier 'fixed in some_function' is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (non-blocking)\n\n"
              "- **[Major]** bug fixed in some_function\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (non-blocking) with untagged bullet describing bug is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (non-blocking)\n\n"
              "- SQL injection in query builder\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (non-blocking) with untagged numbered item is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (non-blocking)\n\n"
              "1. Crash occurs when payload is null.\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (resolved) with untagged unresolved bullet is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (resolved)\n\n"
              "- Untagged finding still present.\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (non-blocking) with explicit Nit bullet resolves cleanly (#2781)",
          checker._unresolved_finding_pattern(
              "### Findings (non-blocking)\n\n"
              "- Nit: variable naming could be cleaner.\n\n"
              "### Verdict\nReady for merge\n")
          is None)
    check("Findings (non-blocking) with explicit Suggestion bullet resolves cleanly (#2781)",
          checker._unresolved_finding_pattern(
              "### Findings (non-blocking)\n\n"
              "- Suggestion: add type hints.\n\n"
              "### Verdict\nReady for merge\n")
          is None)
    check("Findings (resolved) with modal-perfect 'should have been fixed' is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (resolved)\n\n"
              "- this should have been fixed already\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (resolved) with conditional 'would have been fixed had...' is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (resolved)\n\n"
              "- this would have been fixed had the patch applied\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (resolved) with attribution 'the author says this is fixed' is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (resolved)\n\n"
              "- the author says this is fixed\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (resolved) with contrasting clause 'was fixed, though...' is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (resolved)\n\n"
              "- was fixed, though the underlying design flaw remains\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (resolved) with 'vulnerable PR was closed without a fix' is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (resolved)\n\n"
              "- the vulnerable PR was closed without a fix; bug remains in main\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (resolved) with 'fix was removed during a later rebase' is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (resolved)\n\n"
              "- the fix was removed during a later rebase, bug is back\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings -- not fully resolved yet heading is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings -- not fully resolved yet\n\n"
              "- **[Critical]** crash was fixed in commit abc1234.\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (resolved) with 'it seems this is fixed' is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (resolved)\n\n"
              "- it seems this is fixed\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (resolved) with 'it looks like this is fixed' is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (resolved)\n\n"
              "- it looks like this is fixed\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (resolved) with 'this seems to have been fixed' is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (resolved)\n\n"
              "- this seems to have been fixed\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (resolved) with 'I hope this is fixed' is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (resolved)\n\n"
              "- I hope this is fixed\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (resolved) with 'in theory this is fixed' is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (resolved)\n\n"
              "- in theory this is fixed\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (resolved) with 'in my opinion this is fixed' is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (resolved)\n\n"
              "- in my opinion this is fixed\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (resolved) with 'in my view this is fixed' is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (resolved)\n\n"
              "- in my view this is fixed\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (resolved) with 'as far as I know this is fixed' is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (resolved)\n\n"
              "- as far as I know this is fixed\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (resolved) with 'to my knowledge this is fixed' is NOT swallowed (#2781 regression)",
          checker._unresolved_finding_pattern(
              "### Findings (resolved)\n\n"
              "- to my knowledge this is fixed\n\n"
              "### Verdict\nReady for merge\n")
          is not None)
    check("Findings (resolved) with 'It is fixed in commit abc1234' resolves (#2781 positive)",
          checker._unresolved_finding_pattern(
              "### Findings (resolved)\n\n"
              "- It is fixed in commit abc1234.\n\n"
              "### Verdict\nReady for merge\n")
          is None)
    check("Findings (resolved) with 'We fixed this in commit abc1234' resolves (#2781 positive)",
          checker._unresolved_finding_pattern(
              "### Findings (resolved)\n\n"
              "- We fixed this in commit abc1234.\n\n"
              "### Verdict\nReady for merge\n")
          is None)
    check("Findings (resolved) with 'The crash they reported is fixed in commit abc1234' resolves (#2781 positive)",
          checker._unresolved_finding_pattern(
              "### Findings (resolved)\n\n"
              "- The crash they reported is fixed in commit abc1234.\n\n"
              "### Verdict\nReady for merge\n")
          is None)

    # --- ai-config#2402: a structured non-bot clean supersedes that same
    # identity's earlier not-clean, and never counts toward quorum. ---------
    human_notclean_round = {
        "createdAt": "2026-08-27T06:44:16Z",
        "author": {"login": "d-morrison"},
        "authorAssociation": "OWNER",
        "body": (
            "### Summary Verdict\nVerdict: Needs more work\n\n"
            "### Critical Findings\n1. The parser drops rows.\n\n"
            "Reviewed-Commit: sha12345678\n"
        ),
    }
    human_clean_round = {
        "createdAt": "2026-08-27T06:53:57Z",
        "author": {"login": "d-morrison"},
        "authorAssociation": "OWNER",
        "body": (
            "### Summary Verdict\nVerdict: Ready for merge\n\n"
            "### Critical Findings\nNone.\n\n"
            "### Observations\nNone.\n\n### Verification Steps\n- suite passes\n\n"
            "Reviewed-Commit: sha12345678\n"
        ),
    }
    bot_clean_round = {
        "createdAt": "2026-08-27T07:00:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "**Claude finished review**\n\n### Verdict\n**Ready for merge**\n\n"
            "Reviewed commit: sha123\n"
        ),
    }
    mock_seq = json.dumps({"comments": [human_notclean_round, human_clean_round,
                                        bot_clean_round], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_seq):
        sup_ok, sup_issues = checker.check_review_comments("2229", "sha123", TEST_REPO)
        check(
            "a structured non-bot clean supersedes the same identity's "
            "earlier not-clean (#2402)",
            sup_ok and sup_issues == [],
        )

    # Without the structured clean round, the human identity's not-clean
    # stands and blocks -- the supersession is what the fix adds.
    mock_stuck = json.dumps({"comments": [human_notclean_round, bot_clean_round],
                             "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_stuck):
        stuck_ok, stuck_issues = checker.check_review_comments("2229", "sha123", TEST_REPO)
        check(
            "the same sequence WITHOUT the clean round still blocks "
            "(negative control)",
            (not stuck_ok) and any("d-morrison" in i for i in stuck_issues),
        )

    # --- epi202#4 (2026-11-02): an agent posting through the maintainer's
    # login writes `Independent review of head <sha>`; a clean that names the
    # CURRENT head supersedes that login's earlier not-clean, one naming an
    # older head does not, and it never counts toward quorum. -----------------
    indep_head = "bdb97ca1137358895e59f10cc88007b365fa6df7"
    indep_notclean = {
        "createdAt": "2026-10-31T15:18:24Z",
        "author": {"login": "d-morrison"},
        "authorAssociation": "OWNER",
        "body": ("Independent review of head 12658fd (separate agent):\n\n"
                 "Blocking:\n- The workflow runs PR code unguarded.\n\n"
                 "Verdict: not clean\n"),
    }
    indep_clean = {
        "createdAt": "2026-11-02T07:09:20Z",
        "author": {"login": "d-morrison"},
        "authorAssociation": "OWNER",
        "body": ("Independent review of head bdb97ca (separate agent):\n\n"
                 "- The guard is valid.\n\nVerdict: clean\n"),
    }
    indep_clean_old = dict(indep_clean, body=indep_clean["body"].replace(
        "bdb97ca", "79f3373"))
    indep_bot = {
        "createdAt": "2026-11-02T06:54:42Z",
        "author": {"login": "github-actions[bot]"},
        "body": ("**Claude finished review**\n\n### Verdict\n"
                 "**Ready for merge**\n\nReviewed commit: bdb97ca\n"),
    }
    for label, rounds, expect_ok in (
        ("a clean `Independent review of head` naming the current head "
         "supersedes the login's earlier not-clean (epi202#4)",
         [indep_notclean, indep_clean, indep_bot], True),
        ("a clean naming an OLDER head does not supersede (negative control)",
         [indep_notclean, indep_clean_old, indep_bot], False),
        ("the earlier not-clean alone still blocks (negative control)",
         [indep_notclean, indep_bot], False),
    ):
        mock_indep = json.dumps({"comments": rounds, "reviews": []})
        with patch.object(checker, "run_cmd", return_value=mock_indep):
            indep_ok, indep_issues = checker.check_review_comments(
                "4", indep_head, TEST_REPO)
            check(label, indep_ok == expect_ok and
                  (indep_issues == [] or not expect_ok))
    mock_indep_solo = json.dumps({"comments": [indep_clean], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_indep_solo):
        indep_solo_ok, _ = checker.check_review_comments(
            "4", indep_head, TEST_REPO)
        check("an `Independent review of head` clean alone does NOT meet "
              "quorum (#2308 invariant)", not indep_solo_ok)

    # --- ai-config#6366 (#6355, 2026-12-02): an agent posts a free-model
    # read under its own login, titled "... read ..., head `<sha>`" and ending
    # in the agent footer. The NOT CLEAN read of an older head was kept, but
    # the disclosed-reply skip dropped the same model's CLEAN read of the
    # current head, so the PR could never clear. -----------------------------
    fm_footer = ("\n_Posted by Claude Code (AI agent) --- not written by a human._\n"
                 "\n\n---\n_Generated by [Claude Code](https://claude.ai/code)_\n")
    fm_head = "27b98a09cc18b249549d7dc5982488971a79c52d"
    fm_notclean = {
        "createdAt": "2026-12-02T10:44:46Z",
        "author": {"login": "dem-extra1"},
        "authorAssociation": "CONTRIBUTOR",
        "body": ("### Free-model read (OpenCode `iceman-contributor-free`), head `936cb7ec`\n\n"
                 "**VERDICT: NOT CLEAN**, with one finding.\n"
                 "- **Finding:** the mechanisms bullet is stale.\n" + fm_footer),
    }
    fm_clean = dict(fm_notclean, createdAt="2026-12-02T10:54:07Z", body=(
        "### Free-model read (OpenCode `iceman-contributor-free`), head `27b98a09`\n\n"
        "**VERDICT: CLEAN**. No findings.\n" + fm_footer))
    fm_clean_old = dict(fm_clean, body=fm_clean["body"].replace("27b98a09", "4621bed6"))
    fm_status = dict(fm_notclean, createdAt="2026-12-02T13:42:38Z", body=(
        "Annotation dispositions for head 27b98a0:\n\nNone is a defect.\n" + fm_footer))
    fm_bot = {
        "createdAt": "2026-12-02T13:39:46Z",
        "author": {"login": "github-actions[bot]"},
        "body": ("**Claude finished review**\n\n### Verdict\n"
                 "**Ready for merge**\n\nReviewed commit: 27b98a09\n"),
    }
    check("a review title naming `head <sha>` is read as the reviewed head (#6366)",
          checker._named_review_head(fm_clean["body"]) == "27b98a09")
    check("a status line naming a head without 'review' or 'read' names no "
          "reviewed head (negative control)",
          checker._named_review_head(fm_status["body"]) is None)
    for label, rounds, expect_ok in (
        ("an agent-posted CLEAN free read of the current head supersedes the same "
         "login's earlier NOT CLEAN read (#6366)",
         [fm_notclean, fm_clean, fm_status, fm_bot], True),
        ("a CLEAN free read naming an OLDER head does not supersede (negative control)",
         [fm_notclean, fm_clean_old, fm_status, fm_bot], False),
        ("the NOT CLEAN free read alone still blocks (negative control)",
         [fm_notclean, fm_status, fm_bot], False),
    ):
        mock_fm = json.dumps({"comments": rounds, "reviews": []})
        with patch.object(checker, "run_cmd", return_value=mock_fm):
            fm_ok, fm_issues = checker.check_review_comments("6355", fm_head, TEST_REPO)
            check(label, fm_ok == expect_ok and (fm_issues == [] or not expect_ok))
    mock_fm_solo = json.dumps({"comments": [fm_clean], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_fm_solo):
        fm_solo_ok, _ = checker.check_review_comments("6355", fm_head, TEST_REPO)
        check("an agent-posted CLEAN free read alone does NOT meet quorum "
              "(#2308 invariant)", not fm_solo_ok)

    # --- ai-config#4826 (mds#599, 2026-11-03): an agent's rebuttal under the
    # maintainer's login quotes the reviewer's "Blocking" label. With the
    # disclosure marker it is a reply, not a verdict; without it, the same
    # text is the maintainer's and still blocks. A relayed review that names
    # its head keeps its verdict even with the marker. ------------------------
    footer = "\n\n_Posted by Claude Code (AI agent) --- not written by a human._\n"
    reply_text = ("Re the round-2 review:\n\n- **Blocking, `_thm-x.qmd:21`** "
                  "-- rebutted. The line already breaks after the comma.\n")
    agent_reply = {
        "createdAt": "2026-11-03T17:48:09Z",
        "author": {"login": "d-morrison"},
        "authorAssociation": "OWNER",
        "body": reply_text + footer,
    }
    human_reply = dict(agent_reply, body=reply_text)
    relayed_notclean = dict(agent_reply, body=indep_notclean["body"] + footer)
    reply_bot = dict(indep_bot, createdAt="2026-11-03T18:41:49Z")
    for label, rounds, expect_ok in (
        ("an agent-disclosed reply quoting `Blocking` is not a verdict "
         "(ai-config#4826)", [agent_reply, reply_bot], True),
        ("the reply is still skipped with the harness's Generated-by trailer",
         [dict(agent_reply, body=reply_text + footer + "\n---\n_Generated by "
               "[Claude Code](https://claude.ai/code)_\n"), reply_bot], True),
        ("the same reply WITHOUT the marker still blocks (negative control)",
         [human_reply, reply_bot], False),
        ("an agent-disclosed relay naming its head still blocks "
         "(negative control)", [relayed_notclean, reply_bot], False),
        ("an unstructured relay with the footer and no disposition still "
         "blocks (negative control)",
         [dict(agent_reply, body="Needs more work. Blocking: foo.py:3 "
               "drops the guard." + footer), reply_bot], False),
        ("a relayed `### Verdict` / Needs more work still blocks "
         "(negative control)",
         [dict(agent_reply, body="### Verdict\nNeeds more work\n"
               "- **Blocking** foo.py:3" + footer), reply_bot], False),
        ("a robot emoji is not the disclosure footer (negative control)",
         [dict(agent_reply, body="\U0001f916 Blocking: this breaks the "
               "gate. Needs more work."), reply_bot], False),
        ("a footer quoted mid-body is not the disclosure footer "
         "(negative control)",
         [dict(agent_reply, body="Blocking: fix X, rebutted? No." + footer
               + "\nNeeds more work.\n"), reply_bot], False),
        ("a quoted Blocking label marked still open keeps blocking "
         "(negative control)",
         [dict(agent_reply, body="- **Blocking, `x.qmd:3`** -- not "
               "addressed yet." + footer), reply_bot], False),
        ("an 'Addressing the blocking finding' reply that states no open "
         "claim is not a verdict",
         [dict(agent_reply, body="Addressing the blocking finding: the "
               "link resolves once #596 merges." + footer), reply_bot], True),
        ("a bare 'fixed in <sha>' disposition is not a verdict",
         [dict(agent_reply, body="- **Blocking, `x.qmd:3`** -- fixed in "
               "`d8f5fe4`." + footer), reply_bot], True),
        ("'Deferring the blocking finding.' is not a verdict",
         [dict(agent_reply, body="Deferring the blocking finding." + footer),
          reply_bot], True),
        *[(f"an unlisted open claim after the disposition keeps blocking: "
           f"{tail!r} (negative control)",
           [dict(agent_reply, body="- **Blocking, foo.py:3** -- " + tail
                 + footer), reply_bot], False)
          for tail in (
              "fixed. The test crashes on CI.",
              "done. The merge should wait for bar.py to land.",
              "fixed. It doesn't compile.",
              "resolved. The gate rejects valid input.",
              "fixed. Remains unaddressed in baz.py.",
              "rebutted. Reviewer is right that foo.py:3 leaks the token.",
              "fixed. Unaddressed items remain.",
              "rebutted. It never handles empty input.",
              "declined. This must be fixed later.",
              "deferred. See issue 12.",
              "rebutted. Persists on the head.",
              "rebutted. Agree with the reviewer.",
              "declined. Merge now.",
              "rebutted. The line already breaks. Separately, the merge "
              "is unsafe.",
              "rebutted. The finding is already valid.",
              "rebutted. The finding is already confirmed on the head.",
              "rebutted. The reviewer missed a second issue.",
              "rebutted. The reviewer missed a security hole.",
              "declined. The check already lets bad input through.",
              "declined. The claim is already true.",
              "rebutted. The line already breaks after the comma and then "
              "the reviewer saw it differently.",
              "rebutted. The check handles nothing.",
              "rebutted. The code handles bad input incorrectly.",
              "rebutted. The code handles it badly.",
              "rebutted. The check already handles it poorly.",
              "rebutted. The reviewer misread the diff, which hides a leak.",
          )],
        ("'The reviewer misread the diff.' after rebutted is not a verdict",
         [dict(agent_reply, body="- **Blocking, `x.qmd:3`** -- rebutted. "
               "The reviewer misread the diff." + footer), reply_bot], True),
        ("'fixed, but a new blocking defect' keeps blocking "
         "(negative control)",
         [dict(agent_reply, body="Needs more work: the earlier issue was "
               "fixed, but a new blocking defect is in foo.py:3." + footer),
          reply_bot], False),
        ("'Done with round 2; blocking issue' keeps blocking "
         "(negative control)",
         [dict(agent_reply, body="Needs more work. Done with round 2; "
               "blocking issue in bar.py." + footer), reply_bot], False),
        ("'still broken after the fix was addressed' keeps blocking "
         "(negative control)",
         [dict(agent_reply, body="Blocking: the gate is still broken after "
               "the fix was addressed." + footer), reply_bot], False),
        ("a second finding after a disposition keeps blocking "
         "(negative control)",
         [dict(agent_reply, body="- **Blocking, `x.qmd:3`** -- rebutted. "
               "Needs more work: a new blocking defect is in y.qmd." + footer),
          reply_bot], False),
        ("a multi-line NOT_CLEAN payload with the footer keeps blocking "
         "(negative control)",
         [dict(agent_reply, body="<!-- review-data:\n{\n  \"verdict\":\n"
               "  \"NOT_CLEAN\"\n}\n-->" + footer), reply_bot], False),
        ("a bold verdict label is not a finding label (negative control)",
         [dict(agent_reply, body="**Needs more work** -- done reviewing; "
               "see foo.py." + footer), reply_bot], False),
        ("a bold 'Verdict: Needs more work' label keeps blocking "
         "(negative control)",
         [dict(agent_reply, body="**Verdict: Needs more work**: resolved? "
               "No." + footer), reply_bot], False),
        ("'declined by the author; still a defect' keeps blocking "
         "(negative control)",
         [dict(agent_reply, body="- **Blocking, foo.py:3** -- declined by "
               "the author; still a defect." + footer), reply_bot], False),
        ("'**Changes requested** -- addressed only in part' keeps blocking "
         "(negative control)",
         [dict(agent_reply, body="**Changes requested** -- addressed only "
               "in part." + footer), reply_bot], False),
        *[(f"an open claim after the disposition keeps blocking: {tail!r} "
           "(negative control)",
           [dict(agent_reply, body=tail + footer), reply_bot], False)
          for tail in (
              "- **Blocking, foo.py:3** -- resolved: no, the gate still "
              "fails open there.",
              "- **Blocking, foo.py:3** -- fixed; but the merge is blocked "
              "by bar.py:9 failing.",
              "- **Blocking** -- fixed: this still needs changes in baz.py.",
              "- **Blocking, a.py:2** -- fixed. A new blocking defect is in "
              "b.py.",
          )],
        ("'Verdict:' then 'Needs more work' on the next line keeps blocking "
         "(negative control)",
         [dict(agent_reply, body="Verdict:\nNeeds more work\n" + footer),
          reply_bot], False),
    ):
        mock_reply = json.dumps({"comments": rounds, "reviews": []})
        with patch.object(checker, "run_cmd", return_value=mock_reply):
            reply_ok, reply_issues = checker.check_review_comments(
                "599", indep_head, TEST_REPO)
            check(label, reply_ok == expect_ok and
                  (reply_issues == [] or not expect_ok))

    # --- ai-config#5848 (gha#2115, 2026-11-18): a session relays a
    # cross-model reviewer's verdicts under the maintainer's login, with the
    # disclosure footer followed by the harness's Generated-by footer. The
    # relayed reviewer's later CLEAN supersedes its own earlier NOT CLEAN;
    # the relay never counts toward quorum. -----------------------------------
    relay_head = "d917514469d61b1c245d14f3a610bdab2d0de19b"
    relay_footer = ("\n\n---\n_Posted by Claude Code (AI agent) --- not "
                    "written by a human._\n\n---\n_Generated by "
                    "[Claude Code](https://claude.ai/code)_")
    relay_notclean = {
        "createdAt": "2026-11-19T04:57:53Z",
        "author": {"login": "d-morrison"},
        "authorAssociation": "MEMBER",
        "body": ("Cross-model review by OpenCode Go, model `kimi-k3`, of head "
                 "6870174 (the Claude review hit its 5-hour limit). Verdict "
                 "quoted verbatim:\n\n> **Verdict: NOT CLEAN**\n>\n> **1. "
                 "(Medium)** The docs overstate the invariant.\n\nAddressed "
                 "in d917514: finding 1." + relay_footer),
    }
    relay_clean = {
        "createdAt": "2026-11-19T05:01:33Z",
        "author": {"login": "d-morrison"},
        "authorAssociation": "MEMBER",
        "body": ("Cross-model re-review by OpenCode Go, model `kimi-k3`, of "
                 "head d917514. Verdict quoted verbatim:\n\n> **CLEAN**\n>\n"
                 "> ## Prior issue: resolved\n>\n> The overstatement is gone."
                 + relay_footer),
    }
    relay_clean_nits = dict(relay_clean, body=relay_clean["body"].replace(
        relay_footer, "\n>\n> ## Non-blocking observations (not bugs)\n>\n"
        "> 1. **Fixture verification:** the diff doesn't show "
        "`finished_review`." + relay_footer))
    # gha#2115 05:38Z and 06:20Z: later relays open "Fresh cross-model
    # re-review by ...". The header must still match, or the older relay
    # above stays the model's latest verdict.
    relay_fresh_clean = dict(
        relay_clean, createdAt="2026-11-19T05:38:44Z",
        body=relay_clean["body"].replace("Cross-model re-review",
                                         "Fresh cross-model re-review"))
    # ai-config#5858 (Ezra's card, 2026-11-19: "Pass only reviewer-labelled
    # no-action"): the reviewer's own "no action needed" on the heading line
    # passes; anything less, or an item marked blocking, does not.
    relay_noaction = dict(
        relay_clean_nits, createdAt="2026-11-19T05:38:44Z",
        body=relay_clean_nits["body"].replace(
            "(not bugs)", "(no action needed)"))
    relay_noaction_blocking = dict(
        relay_noaction, body=relay_noaction["body"].replace(
            "**Fixture verification:**",
            "**Fixture verification (blocking):**"))
    relay_noaction_unrelayed = dict(
        relay_noaction, author={"login": "github-actions[bot]"},
        authorAssociation="CONTRIBUTOR",
        body=relay_noaction["body"].replace(relay_footer, ""))
    relay_other_model = dict(relay_clean, body=relay_clean["body"].replace(
        "`kimi-k3`", "`glm-5.3`"))
    relay_no_footer = dict(relay_clean, body=relay_clean["body"].replace(
        relay_footer, ""))
    relay_bot = {
        "createdAt": "2026-11-19T05:03:50Z",
        "author": {"login": "github-actions[bot]"},
        "body": ("**Claude finished review**\n\n### Verdict\n"
                 "**Ready for merge**\n\nReviewed commit: " + relay_head + "\n"),
    }
    # lds#4268: the head came before the reviewer, so the relay read as the
    # login's own verdict and no later relay could clear it (ai-config#7199).
    relay_head_first = dict(relay_notclean, body=relay_notclean["body"].replace(
        "review by OpenCode Go, model `kimi-k3`, of head 6870174 (the",
        "review of head 6870174 by Antigravity (agy 1.6.3), model `kimi-k3` as "
        "selected with `--model` (the"))
    relay_two_models = dict(relay_head_first, body=relay_head_first["body"].replace(
        "`kimi-k3` as", "`kimi-k3` and `glm-5.3` as"))
    check("the head-first relay names its model", "of head 6870174 by" in relay_head_first["body"]
          and checker._reviewer_identity(relay_head_first["body"], "d-morrison") == "relay:kimi-k3")
    for label, rounds, expect_ok in (
        ("a relayed CLEAN supersedes the same model's head-first NOT CLEAN "
         "(ai-config#7199)", [relay_head_first, relay_clean, relay_bot], True),
        ("the head-first NOT CLEAN alone still blocks",
         [relay_head_first, relay_bot], False),
        ("another model's CLEAN does not clear a head-first NOT CLEAN",
         [relay_head_first, relay_other_model, relay_bot], False),
        ("a head-first NOT CLEAN that names two models is not cleared by one",
         [relay_two_models, relay_clean, relay_bot], False),
        ("a relayed CLEAN supersedes the same model's relayed NOT CLEAN "
         "(ai-config#5848)", [relay_notclean, relay_clean, relay_bot], True),
        ("the relayed NOT CLEAN alone still blocks (negative control)",
         [relay_notclean, relay_bot], False),
        ("a CLEAN relayed from a DIFFERENT model does not supersede "
         "(negative control)", [relay_notclean, relay_other_model, relay_bot],
         False),
        ("a relay CLEAN without the disclosure footer does not supersede "
         "(negative control)", [relay_notclean, relay_no_footer, relay_bot],
         False),
        ("a relayed CLEAN that quotes non-blocking observations still has "
         "findings (findings win; negative control)",
         [relay_notclean, relay_clean_nits, relay_bot], False),
        ("a 'Fresh cross-model re-review' CLEAN supersedes the same model's "
         "earlier relay with findings (gha#2115)",
         [relay_notclean, relay_clean_nits, relay_fresh_clean, relay_bot],
         True),
        ("a relayed CLEAN whose non-blocking heading says 'no action needed' "
         "passes (ai-config#5858)",
         [relay_notclean, relay_noaction, relay_bot], True),
        ("a 'no action needed' section that marks an item blocking still "
         "fails (negative control)",
         [relay_notclean, relay_noaction_blocking, relay_bot], False),
    ):
        mock_relay = json.dumps({"comments": rounds, "reviews": []})
        with patch.object(checker, "run_cmd", return_value=mock_relay):
            relay_ok, relay_issues = checker.check_review_comments(
                "2115", relay_head, TEST_REPO)
            check(label, relay_ok == expect_ok and
                  (relay_issues == [] or not expect_ok))
    # --- ai-config#7178 (Morrison-Lab/data571#24, 2026-12-23): agy relays
    # that name the head first and the reviewer in bold. ---------------------
    def agy(minute, first_line, verdict):
        return {
            "createdAt": f"2026-11-19T05:{minute}:00Z",
            "author": {"login": "d-morrison"}, "authorAssociation": "MEMBER",
            "body": (first_line + " (Antigravity CLI, `agy -p`, its default "
                     "model), run on the diff `origin/main...pull/24/head`. "
                     "Quoted verbatim below.\n\n> Read the diff.\n>\n> "
                     "Verdict: " + verdict + relay_footer),
        }
    agy_old = agy("00", "Cross-model review of head d1d96131e66da5e1be205a63354"
                  "a6620f2dee212 by **agy**", "not clean")
    agy_new = agy("01", f"Third and last cross-model review, of head {relay_head}"
                  ", by **agy**", "clean")
    for label, rounds, expect_ok in (
        ("agy's later clean relay supersedes its not-clean one",
         [agy_old, agy_new, relay_bot], True),
        ("agy's not-clean relay alone blocks", [agy_old, relay_bot], False),
        ("agy's not-clean relay blocks after its clean one",
         [dict(agy_old, createdAt="2026-11-19T05:02:00Z"), agy_new, relay_bot],
         False),
        ("another reviewer's clean relay does not supersede agy's",
         [agy_old, dict(agy_new, body=agy_new["body"].replace(
             "**agy**", "**codex**")), relay_bot], False),
        ("a clean relay naming a model does not supersede one naming none",
         [agy_old, dict(agy_new, body=agy_new["body"].replace(
             "**agy**", "**agy**, model `kimi-k3`")), relay_bot], False),
        ("a clean relay naming no model and no default does not supersede",
         [agy_old, dict(agy_new, body=agy_new["body"].replace(
             "its default model", "gemini-3-pro")), relay_bot], False),
        ("two unbackticked models under one reviewer stay separate",
         [dict(agy_old, body=agy_old["body"].replace(
             "its default model", "model gemini-3-pro")),
          dict(agy_new, body=agy_new["body"].replace(
              "its default model", "model claude-x")), relay_bot], False),
        ("one of two named models does not supersede both",
         [dict(agy_old, body=agy_old["body"].replace(
             "its default model", "model `a1` and model `b1`")),
          dict(agy_new, body=agy_new["body"].replace(
              "its default model", "model `a1`")), relay_bot], False),
        ("a clean relay with no disclosure footer does not supersede",
         [agy_old, dict(agy_new, body=agy_new["body"].replace(
             relay_footer, "")), relay_bot], False),
        ("a clean relay alone is not a review for the quorum",
         [agy_new], False),
    ):
        with patch.object(checker, "run_cmd", return_value=json.dumps(
                {"comments": rounds, "reviews": []})):
            relay_ok, _ = checker.check_review_comments(
                "24", relay_head, TEST_REPO)
        check(f"{label} (ai-config#7178)", relay_ok == expect_ok)

    def agy_line(minute, sha, after_name, verdict, opening=""):
        return {
            "createdAt": f"2026-11-19T05:{minute}:00Z",
            "author": {"login": "d-morrison"}, "authorAssociation": "MEMBER",
            "body": (f"{opening}Cross-model review of head {sha} by **agy**{after_name}"
                     f"\n\n> Verdict: {verdict}{relay_footer}"),
        }
    old_sha, plain = "d1d96131e66da5e1be205a63354a6620f2dee212", ", its default model"
    for before, after, expect_ok in (
        ("", "", True),
        (plain, "", True),
        (" (its default model)", plain + ".", True),
        (" (gemini-3-pro, not its default model)", plain, False),
        (" (gemini-3-pro instead of its default model)", plain, False),
        (" (gemini-3-pro, not its default model)",
         " (claude-x, not its default model)", False),
        (" (its default model, gemini-3-pro)",
         " (its default model, claude-x)", False),
        (" and **kimi**, each on its default model", plain, False),
        (" (gemini-3-pro)", "", False),
    ):
        rounds = [agy_line("00", old_sha, before, "not clean"),
                  agy_line("01", relay_head, after, "clean"), relay_bot]
        with patch.object(checker, "run_cmd", return_value=json.dumps(
                {"comments": rounds, "reviews": []})):
            relay_ok, _ = checker.check_review_comments(
                "24", relay_head, TEST_REPO)
        check(f"agy{before!r} then agy{after!r}: superseded is {expect_ok} "
              "(ai-config#7178)", relay_ok == expect_ok)

    for opening, expect_ok in (("Third and last ", True),
                               ("Gemini ", False), ("Opus and Codex ", False)):
        rounds = [agy_line("00", old_sha, "", "not clean", opening),
                  agy_line("01", relay_head, "", "clean"), relay_bot]
        with patch.object(checker, "run_cmd", return_value=json.dumps(
                {"comments": rounds, "reviews": []})):
            relay_ok, _ = checker.check_review_comments(
                "24", relay_head, TEST_REPO)
        check(f"a not-clean opening {opening!r} then agy's clean: superseded "
              f"is {expect_ok} (ai-config#7178)", relay_ok == expect_ok)

    # --- ai-config#6281 (ai-config#6271, 2026-12-01): OpenCode Go relays
    # printed `VERDICT: NOT_CLEAN` as one word, and one relay covered two
    # models under a plural header. Neither was scanned, so the PR read as
    # clean on the Claude review alone. ------------------------------------
    relay_underscore = dict(relay_notclean, body=relay_notclean["body"].replace(
        "**Verdict: NOT CLEAN**", "**VERDICT: NOT_CLEAN**"))
    relay_plural = dict(relay_notclean, body=(
        "Cross-model reviews by OpenCode Go of head d917514, from models "
        "`iceman-contributor-free` and `beam-contributor`, relayed by an agent."
        "\n\n`iceman-contributor-free`, quoted in short:\n\n> Finding A.\n\n"
        "> **VERDICT: NOT_CLEAN**\n\n`beam-contributor`, quoted in short:\n\n"
        "> Finding 1.\n\n> **VERDICT: NOT_CLEAN**" + relay_footer))
    relay_unnamed = dict(relay_plural, body=relay_plural["body"].replace(
        ", from models `iceman-contributor-free` and `beam-contributor`", ""))
    relay_plural_clean_one = dict(relay_clean, createdAt="2026-11-19T05:02:00Z",
                                  body=relay_clean["body"].replace(
                                      "`kimi-k3`", "`beam-contributor`"))
    for label, rounds, expect_ok in (
        ("a relayed `VERDICT: NOT_CLEAN` blocks (ai-config#6281)",
         [relay_underscore, relay_bot], False),
        ("a relayed `NOT_CLEAN` is superseded by the same model's CLEAN "
         "(ai-config#6281)", [relay_underscore, relay_clean, relay_bot], True),
        ("a plural two-model relay of NOT_CLEAN verdicts blocks "
         "(ai-config#6281)", [relay_plural, relay_bot], False),
        ("a plural relay naming no model still blocks (ai-config#6281)",
         [relay_unnamed, relay_bot], False),
        ("one model's later CLEAN does not release a two-model relay "
         "(fails closed, ai-config#6281)",
         [relay_plural, relay_plural_clean_one, relay_bot], False),
    ):
        mock_relay = json.dumps({"comments": rounds, "reviews": []})
        with patch.object(checker, "run_cmd", return_value=mock_relay):
            relay_ok, relay_issues = checker.check_review_comments(
                "6271", relay_head, TEST_REPO)
            check(label, relay_ok == expect_ok and
                  (relay_issues == [] or not expect_ok))
    check("a plural relay's identity names both models, sorted (ai-config#6281)",
          checker._relayed_reviewer_identity(relay_plural["body"])
          == "relay:beam-contributor+iceman-contributor-free")
    unnamed_id = checker._relayed_reviewer_identity(relay_unnamed["body"])
    check("a relay naming no model gets an identity unique to its body "
          "(ai-config#6281)",
          unnamed_id.startswith("relay:unidentified-")
          and unnamed_id != checker._relayed_reviewer_identity(
              relay_unnamed["body"].replace("Finding A.", "Finding B.")))
    relay_unnamed_clean = dict(relay_unnamed, createdAt="2026-11-19T05:02:00Z",
                               body=relay_unnamed["body"].replace(
                                   "**VERDICT: NOT_CLEAN**", "**CLEAN**"))
    with patch.object(checker, "run_cmd", return_value=json.dumps(
            {"comments": [relay_unnamed, relay_unnamed_clean, relay_bot],
             "reviews": []})):
        two_unnamed_ok, _ = checker.check_review_comments("6271", relay_head, TEST_REPO)
    check("a later unnamed CLEAN relay does not supersede an unnamed NOT_CLEAN "
          "(ai-config#6281 review)", not two_unnamed_ok)
    check("'Independent review by ...' outside the single-model header is not "
          "a relay (ai-config#6281 review)",
          checker._relayed_reviewer_identity(
              "Independent review by the adversarial-reviewer subagent of head "
              "abc: Verdict: Ready for merge" + relay_footer) is None)
    check("backticked names before 'models' are not model names "
          "(ai-config#6281 review)",
          checker._relayed_reviewer_identity(
              "Cross-model reviews by OpenCode Go of `foo.py`, from models `a` "
              "and `b`" + relay_footer) == "relay:a+b")
    for prose in ("The earlier round returned NOT_CLEAN; both findings are fixed.",
                  "Previous NOT_CLEAN finding resolved.",
                  "Round 1 was NOT_CLEAN, now Ready.",
                  "The docs say a verdict of NOT-CLEAN blocks."):
        bot_mention = dict(relay_bot, body=relay_bot["body"].replace(
            "**Ready for merge**", prose + "\n\n### Verdict\n**Ready for merge**"))
        with patch.object(checker, "run_cmd", return_value=json.dumps(
                {"comments": [bot_mention], "reviews": []})):
            mention_ok, mention_issues = checker.check_review_comments(
                "6271", relay_head, TEST_REPO)
        check(f"a clean review mentioning an earlier NOT_CLEAN stays clean: "
              f"{prose!r} (ai-config#6281 review)", mention_ok)
    # --- ai-config#6046 (Ezra's card, 2026-11-20, "Second free model breaks
    # ties"): a relayed NOT CLEAN stops vetoing once a rebuttal record for
    # that model names the head and a different model's later CLEAN does too.
    tie_rebuttal = {
        "createdAt": "2026-11-19T05:00:00Z",
        "author": {"login": "d-morrison"},
        "authorAssociation": "MEMBER",
        "body": ("Rebuttals for model `kimi-k3` on head d917514:\n\n"
                 "- **Finding 1** -- rebutted. The reviewer misread the diff."
                 + relay_footer),
    }
    tie_other = dict(relay_other_model, createdAt="2026-11-19T05:02:00Z")
    tie_other_early = dict(relay_other_model, createdAt="2026-11-19T04:59:00Z")
    tie_other_free = dict(tie_other, body=tie_other["body"].replace(
        "`glm-5.3`", "`kimi-k3-free`"))
    tie_other_stale = dict(tie_other, body=tie_other["body"].replace(
        "head d917514", "head 6870174"))
    tie_rebuttal_stale = dict(tie_rebuttal, body=tie_rebuttal["body"].replace(
        "d917514", "6870174"))
    tie_rebuttal_wrong = dict(tie_rebuttal, body=tie_rebuttal["body"].replace(
        "`kimi-k3`", "`glm-5.3`"))
    tie_rebuttal_early = dict(tie_rebuttal, createdAt="2026-11-19T04:50:00Z")
    tie_rebuttal_nofooter = dict(tie_rebuttal, body=tie_rebuttal[
        "body"].replace(relay_footer, ""))
    tie_rebuttal_contrib = dict(tie_rebuttal, authorAssociation="CONTRIBUTOR")
    tie_person = dict(tie_other, author={"login": "someone-else"}, body=(
        "Verdict: Clean. I read head d917514 and found nothing.\n"))
    tie_other_colon_free = dict(tie_other, body=tie_other["body"].replace(
        "`glm-5.3`", "`Kimi-K3:free`"))
    tie_rebuttal_colon_free = dict(tie_rebuttal, body=tie_rebuttal[
        "body"].replace("`kimi-k3`", "`kimi-k3:free`"))
    tie_rebuttal_caps = dict(tie_rebuttal, body=tie_rebuttal["body"].replace(
        "`kimi-k3`", "`KIMI-K3`"))
    tie_notclean_caps = dict(relay_notclean, body=relay_notclean[
        "body"].replace("`kimi-k3`", "`Kimi-K3`"))
    check("the tie fixtures with another model id differ from their base",
          tie_other_colon_free != tie_other
          and tie_notclean_caps != relay_notclean)
    for label, rounds, expect_ok in (
        ("a rebuttal record and a different model's later CLEAN on the head "
         "break the tie (ai-config#6046)",
         [relay_notclean, tie_rebuttal, tie_other, relay_bot], True),
        ("without the rebuttal record, the other model's CLEAN does not "
         "supersede (negative control)",
         [relay_notclean, tie_other, relay_bot], False),
        ("a CLEAN posted before the rebuttal does not break the tie",
         [relay_notclean, tie_rebuttal, tie_other_early, relay_bot], False),
        ("the same model under a free-tier suffix does not break the tie",
         [relay_notclean, tie_rebuttal, tie_other_free, relay_bot], False),
        ("a CLEAN naming an older head does not break the tie",
         [relay_notclean, tie_rebuttal, tie_other_stale, relay_bot], False),
        ("a later CLEAN from a reviewer naming no model does not break the "
         "tie (ai-config#7178)",
         [relay_notclean, tie_rebuttal, agy_new, relay_bot], False),
        ("a later CLEAN naming the same model under a reviewer does not break "
         "the tie (ai-config#7178)",
         [relay_notclean, tie_rebuttal, dict(agy_new, body=agy_new[
             "body"].replace("**agy**", "**agy**, model `kimi-k3`")),
          relay_bot], False),
        ("a rebuttal naming an older head does not count",
         [relay_notclean, tie_rebuttal_stale, tie_other, relay_bot], False),
        ("a rebuttal for another model does not count",
         [relay_notclean, tie_rebuttal_wrong, tie_other, relay_bot], False),
        ("a rebuttal posted before the NOT CLEAN does not count",
         [tie_rebuttal_early, relay_notclean, tie_other, relay_bot], False),
        ("a rebuttal without the disclosure footer does not count",
         [relay_notclean, tie_rebuttal_nofooter, tie_other, relay_bot], False),
        ("a rebuttal from a non-member does not count",
         [relay_notclean, tie_rebuttal_contrib, tie_other, relay_bot], False),
        ("a later CLEAN from a person, not a relay, does not break the tie "
         "(ai-config#6049)",
         [relay_notclean, tie_rebuttal, tie_person, relay_bot], False),
        ("capitals in the model id on either side still match "
         "(ai-config#6049)",
         [tie_notclean_caps, tie_rebuttal_caps, tie_other, relay_bot], True),
        ("the same model under a `:free` suffix and capitals does not break "
         "the tie (ai-config#6049)",
         [relay_notclean, tie_rebuttal, tie_other_colon_free, relay_bot],
         False),
        ("a rebuttal naming the model's `:free` id counts (ai-config#6049)",
         [relay_notclean, tie_rebuttal_colon_free, tie_other, relay_bot],
         True),
    ):
        mock_tie = json.dumps({"comments": rounds, "reviews": []})
        with patch.object(checker, "run_cmd", return_value=mock_tie):
            tie_ok, tie_issues = checker.check_review_comments(
                "2115", relay_head, TEST_REPO)
            tie_pass = tie_ok == expect_ok and (
                not expect_ok or all(i.startswith("NOTE: ") for i in tie_issues))
            check(label, tie_pass)
            if not tie_pass:
                print(f"    issues: {tie_issues}")
    check("a rebuttal record parses to its relay identity and sha",
          checker.relay_rebuttal_record(tie_rebuttal["body"])
          == ("relay:kimi-k3", "d917514"))
    check("a rebuttal header split over two lines does not parse",
          checker.relay_rebuttal_record(tie_rebuttal["body"].replace(
              "on head", "on\nhead")) is None)
    check("a rebuttal header after a leading blank line does not parse",
          checker.relay_rebuttal_record("\n" + tie_rebuttal["body"]) is None)
    check("a rebuttal header with text after the colon does not parse",
          checker.relay_rebuttal_record(tie_rebuttal["body"].replace(
              "d917514:", "d917514: all fine")) is None)
    for label, old, new in (
            ("in lower case", "Rebuttals for", "rebuttals for"),
            ("with two spaces", "for model", "for  model"),
            ("with a tab", "on head", "on\thead"),
            ("with a space before the colon", "d917514:", "d917514 :")):
        check(f"a rebuttal header {label} does not parse (ai-config#6049)",
              checker.relay_rebuttal_record(
                  tie_rebuttal["body"].replace(old, new, 1)) is None)
    check("a rebuttal header without backticks on the model does not parse",
          checker.relay_rebuttal_record(tie_rebuttal["body"].replace(
              "`kimi-k3`", "kimi-k3")) is None)
    check("a rebuttal record with no rebuttal line does not parse",
          checker.relay_rebuttal_record(tie_rebuttal["body"].replace(
              "- **Finding 1** -- rebutted. The reviewer misread the diff.",
              "Nothing to add.")) is None)
    check("a record whose only disposition is 'fixed' does not parse",
          checker.relay_rebuttal_record(tie_rebuttal["body"].replace(
              "rebutted. The reviewer misread the diff.", "fixed.")) is None)
    check("a footer quoted mid-body is not the record's footer",
          checker.relay_rebuttal_record(tie_rebuttal["body"].replace(
              relay_footer, "") + relay_footer + "\n\nMore text.") is None)
    # Only a relayed model breaks the tie: Claude's clean on the head, with
    # a rebuttal record, does not release a relay's NOT CLEAN.
    tie_claude_only = [relay_notclean, tie_rebuttal,
                       dict(relay_bot, createdAt="2026-11-19T05:05:00Z")]
    with patch.object(checker, "run_cmd", return_value=json.dumps(
            {"comments": tie_claude_only, "reviews": []})):
        claude_ok, _ = checker.check_review_comments("2115", relay_head, TEST_REPO)
        check("a Claude clean after the rebuttal does not break the tie "
              "(only a relayed model does)", not claude_ok)
    with patch.object(checker, "run_cmd", return_value=json.dumps(
            {"comments": [relay_notclean, tie_rebuttal, tie_other, relay_bot],
             "reviews": []})):
        _, tie_notes = checker.check_review_comments("2115", relay_head, TEST_REPO)
        # The head's own scan drops the released identity by the key it gives
        # each reviewer, so a release under any other key would drop nothing.
        released = set()
        real_latest = checker.check_latest_verdict

        def rekeyed(*args, **kwargs):
            result = real_latest(*args, **kwargs)
            released.update(kwargs["tie_released"])
            kwargs["tie_released"].clear()
            return result
        with patch.object(checker, "check_latest_verdict", rekeyed):
            undropped_ok, _ = checker.check_review_comments(
                "2115", relay_head, TEST_REPO)
        check("the released identity is keyed as the head scan keys it "
              "(ai-config#6049)",
              released == {checker._reviewer_identity(
                  relay_notclean["body"], "d-morrison")})
        check("without the drop, the released relay's findings still block "
              "the head (ai-config#6049)", not undropped_ok)
        check("the tie-break release is reported as a NOTE",
              any("second free model breaks the tie" in n for n in tie_notes))
    mock_relay_solo = json.dumps({"comments": [relay_clean], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_relay_solo):
        relay_solo_ok, _ = checker.check_review_comments(
            "2115", relay_head, TEST_REPO)
        check("a relayed CLEAN alone does NOT meet quorum (#2308 invariant)",
              not relay_solo_ok)
    check("relay identity is keyed on the model",
          checker._reviewer_identity(relay_clean["body"], "d-morrison")
          == "relay:kimi-k3")
    check("the no-action exemption is relay-only: the same body outside a "
          "relay is still a finding (negative control)",
          checker._unresolved_finding_pattern(relay_noaction_unrelayed["body"])
          is not None
          and checker._unresolved_finding_pattern(relay_noaction["body"])
          is None)
    check("relay identity reads a header with a leading word ('Fresh')",
          checker._reviewer_identity(relay_fresh_clean["body"], "d-morrison")
          == "relay:kimi-k3")

    # --- ai-config#5283 (gha#1826, 2026-11-10): an agent's rebuttal that
    # labels the finding in its own words ("Rebuttal of the blocking
    # finding", "**Blocking (wiring missing): ...**") matches no disposition
    # shape and reads as not-clean. A later disclosed comment from the same
    # login that names the current head and reads as clean supersedes it;
    # nothing else does. ------------------------------------------------------
    rebuttal = dict(agent_reply, createdAt="2026-11-03T17:50:00Z", body=(
        "Rebuttal of the blocking finding on 12658fd, and what happens to "
        "the suggestions.\n\n**Blocking (wiring missing): this PR is part 2 "
        "of a 4-part stack, by design.** Adding them here would put this PR "
        "over the cap.\n" + footer))
    status_clean = dict(agent_reply, createdAt="2026-11-03T18:50:00Z", body=(
        "Status of every review finding on this PR, as of head bdb97ca.\n\n"
        "- Wiring missing: answered in the earlier reply.\n\n"
        "Verdict: Clean. Every finding is addressed or answered.\n" + footer))
    status_clean_old = dict(status_clean, body=status_clean["body"].replace(
        "bdb97ca", "79f3373"))
    status_clean_undisclosed = dict(status_clean, body=status_clean[
        "body"].replace(footer, "\n"))
    status_clean_early = dict(status_clean, createdAt="2026-11-03T17:00:00Z")
    status_clean_other = dict(status_clean, author={"login": "someone-else"})
    human_notclean = dict(agent_reply, createdAt="2026-11-03T17:50:00Z",
                          body="Needs more work: foo.py:3 drops the guard.\n")
    relayed_named = dict(relayed_notclean, createdAt="2026-11-03T17:50:00Z")
    for label, rounds, expect_ok in (
        ("a rebuttal labelling the finding 'Blocking' still blocks alone "
         "(ai-config#5283 baseline)", [rebuttal, reply_bot], False),
        ("a later disclosed clean naming the head supersedes the rebuttal "
         "(ai-config#5283)", [rebuttal, status_clean, reply_bot], True),
        ("the supersession holds whatever order the payload lists them in",
         [status_clean, reply_bot, rebuttal], True),
        ("a later disclosed clean naming an OLDER head does not supersede "
         "(negative control)", [rebuttal, status_clean_old, reply_bot], False),
        ("a later clean WITHOUT the footer does not supersede (negative "
         "control)", [rebuttal, status_clean_undisclosed, reply_bot], False),
        ("an EARLIER disclosed clean does not supersede (negative control)",
         [status_clean_early, rebuttal, reply_bot], False),
        ("a disclosed clean from another login does not supersede "
         "(negative control)", [rebuttal, status_clean_other, reply_bot],
         False),
        ("the maintainer's own not-clean is not superseded by a disclosed "
         "clean (negative control)",
         [human_notclean, status_clean, reply_bot], False),
        ("a relayed review naming its head is not superseded by a disclosed "
         "clean (negative control)",
         [relayed_named, status_clean, reply_bot], False),
        ("a disclosed clean alone never meets quorum (#2308 invariant)",
         [rebuttal, status_clean], False),
        ("an unnamed relay of another reviewer's not-clean is not "
         "superseded (negative control)",
         [dict(rebuttal, body="Needs more work. Blocking: foo.py:3 drops "
               "the guard, per Copilot; not answered yet." + footer),
          status_clean, reply_bot], False),
        ("the unnamed relay blocks on its own (baseline for the control "
         "above)",
         [dict(rebuttal, body="Needs more work. Blocking: foo.py:3 drops "
               "the guard, per Copilot; not answered yet." + footer),
          reply_bot], False),
        ("a reply with no readable timestamp blocks on its own (baseline "
         "for the control below)",
         [dict(rebuttal, createdAt="not a time"), reply_bot], False),
        ("a disclosed not-clean with no disposition word is not superseded "
         "(negative control)",
         [dict(rebuttal, body="Needs more work. Blocking: foo.py:3 drops "
               "the guard." + footer), status_clean, reply_bot], False),
        ("a relay that only says 'please address' is not superseded "
         "(negative control)",
         [dict(rebuttal, body="Needs more work: please address the blocking "
               "finding in foo.py:3." + footer), status_clean, reply_bot],
         False),
        ("a reply with no readable timestamp is not superseded (negative "
         "control)", [dict(rebuttal, createdAt="not a time"), status_clean, reply_bot],
         False),
        *[(f"a status that is not a clean head status does not supersede: "
           f"{text!r} (negative control)",
           [rebuttal, dict(status_clean, body=text + footer), reply_bot], False)
          for text in (
              "Status as of head bdb97ca.\nBlocking: the guard is missing.\n"
              "Verdict: Clean",
              "head bdb97ca. Blocking: the guard is missing in foo.py:3. "
              "Verdict: Clean on everything else.",
              "Status as of head bdb97ca.\nVerdict: Clean\n\nCopilot says: "
              "Blocking: data loss at x.py:9",
              "Status of the findings.\nCI passed on bdb97ca.\nVerdict: Clean",
              "Status as of head bdb97ca. Blocking: the guard is missing in "
              "foo.py:3.\nVerdict: Clean",
              "Status as of head bdb97ca.\n- x: answered; the gate is still "
              "broken in y.py.\nVerdict: Clean",
              "Status as of head bdb97ca.\n- x: answered.\nVerdict: Clean, "
              "except the blocking finding in foo.py:3 stands.",
              "Status as of head bdb97ca.\n- x: answered.\nVerdict: Clean, "
              "but there is a bug in foo.py:3.",
              "Status as of head bdb97ca: every finding is answered.",
          )],
    ):
        mock_sup = json.dumps({"comments": rounds, "reviews": []})
        with patch.object(checker, "run_cmd", return_value=mock_sup):
            sup_ok, sup_issues = checker.check_review_comments(
                "1826", indep_head, TEST_REPO)
            check(label, sup_ok == expect_ok and
                  (sup_issues == [] or not expect_ok))

    # --- lds#2635 (2026-11-17): an agent's reply quoting the reviewer's
    # "Blocking line break" label, in a shape no disposition regex matches,
    # stood as the maintainer's not-clean after the Claude bot posted a clean
    # review of the head. A later bot clean whose review-data names the head
    # now supersedes the reply; nothing weaker does. --------------------------
    def bot_payload(sha, verdict):
        return ("<!-- review-data:\n{\n  \"schema_version\": \"1.1\",\n"
                "  \"reviewer\": \"claude\",\n  \"commit_sha\": \"" + sha
                + "\",\n  \"verdict\": \"" + verdict + "\",\n"
                "  \"findings\": []\n}\n-->\n")
    reply_2635 = dict(agent_reply, createdAt="2026-11-17T03:11:52Z", body=(
        "Replies to the latest Claude review, pushed in 11ed3725:\n\n"
        "- **Blocking line break** in `_exr-estimate-risk.qmd`: fixed. The "
        "line now breaks after \"cannot be evaluated,\". Local checks pass, "
        "and `chapters/generalization.qmd` renders to HTML with exit 0.\n"
        "- **Old links rely on the JavaScript redirect**: deferred.\n"
        + footer + "\n---\n_Generated by [Claude Code](https://claude.ai/code)_\n"))
    bot_clean_head = {
        "createdAt": "2026-11-17T06:47:39Z",
        "author": {"login": "github-actions[bot]"},
        "body": ("**Claude finished review**\n\n### Verdict\n\n**Ready for "
                 "merge.**\n\n" + bot_payload(indep_head, "CLEAN")
                 + "\nReviewed commit: " + indep_head + "\n"),
    }
    bot_clean_old = dict(bot_clean_head, body=bot_clean_head["body"].replace(
        indep_head, "79f3373aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"))
    bot_clean_early = dict(bot_clean_head, createdAt="2026-11-17T03:00:00Z")
    bot_clean_human = dict(bot_clean_head, author={"login": "someone-else"},
                           authorAssociation="CONTRIBUTOR")
    for label, rounds, expect_ok in (
        ("the lds#2635 reply blocks while no later bot clean exists "
         "(baseline)", [reply_2635, bot_clean_early], False),
        ("a later bot clean naming the head supersedes the reply (lds#2635)",
         [reply_2635, bot_clean_head], True),
        ("the bot-clean supersession holds whatever order the payload "
         "lists them in", [bot_clean_head, reply_2635], True),
        ("a later bot clean naming an OLDER head does not supersede "
         "(negative control)", [reply_2635, bot_clean_old, bot_clean_early],
         False),
        ("a non-bot clean naming the head does not supersede (negative "
         "control)", [reply_2635, bot_clean_human, bot_clean_early], False),
        ("a relay naming another reviewer is not superseded by a bot clean "
         "(negative control)",
         [dict(reply_2635, body="Needs more work: agy says foo.py:3 drops "
               "the guard; fixed nothing yet." + footer), bot_clean_head],
         False),
        # ai-config#5819 (lds#3628, 2026-12-03): a multi-finding reply that
        # cites `.github/copilot-instructions.md` read as a relay of
        # Copilot's verdict, so the bot's later clean on the head never
        # superseded it.
        ("a reply citing a file named after a reviewer is superseded by a "
         "bot clean (ai-config#5819)",
         [dict(reply_2635, body=(
             "Replies to the review of de7bcc5:\n\n"
             "- **Blocking (local copy rule): rebutted.** #3626 rewrites "
             "the rule in `.github/copilot-instructions.md`, `AUTHORING.md` "
             "and `CLAUDE.md` to match.\n"
             "- **`ISLP` citation: deferred.** Filed as #3635.\n"
             + footer + "\n---\n_Generated by [Claude Code]"
             "(https://claude.ai/code)_\n")), bot_clean_head], True),
        ("the same file name outside a code span is still a file, not a "
         "reviewer (ai-config#5819)",
         [dict(reply_2635, body=(
             "- **Blocking (local copy rule): rebutted.** See "
             ".github/copilot-instructions.md and copilot-setup.yml.\n"
             + footer)), bot_clean_head], True),
        ("a reviewer named in prose beside a code-span file name still "
         "blocks (negative control)",
         [dict(reply_2635, body=(
             "- **Blocking: rebutted.** Copilot says `foo.py` still drops "
             "the guard.\n" + footer)), bot_clean_head], False),
        ("file names that are a reviewer's name plus an extension are "
         "files (ai-config#5819)",
         [dict(reply_2635, body=(
             "- **Blocking (copy rule): rebutted.** See agy.md and "
             "Copilot.yml.\n" + footer)), bot_clean_head], True),
        ("a slash-joined pair of reviewers still blocks (negative control)",
         [dict(reply_2635, body=(
             "Needs more work: Copilot/Codex both say foo.py drops the "
             "guard. Fixed nothing yet.\n" + footer)),
          bot_clean_head], False),
        ("a reviewer name in a code span still blocks (negative control)",
         [dict(reply_2635, body=(
             "Needs more work: per `codex review`, the guard is still "
             "missing. Fixed nothing yet.\n"
             + footer)), bot_clean_head], False),
        ("a reviewer name after an ellipsis or a lone slash still blocks "
         "(negative control)",
         [dict(reply_2635, body=(
             "Needs more work: ...Copilot says the guard is missing, as "
             "does /Codex. Fixed nothing yet.\n" + footer)),
          bot_clean_head], False),
        ("a hyphenated reviewer name still blocks (negative control)",
         [dict(reply_2635, body=(
             "Needs more work: the agy-review still flags the guard. "
             "Fixed nothing yet.\n"
             + footer)), bot_clean_head], False),
        ("a reviewer named at a sentence end still blocks (negative "
         "control)",
         [dict(reply_2635, body=(
             "Blocking finding fixed, but this relays a verdict from "
             "agy.\n" + footer)), bot_clean_head], False),
        ("the maintainer's own undisclosed not-clean is not superseded by a "
         "bot clean (negative control)",
         [dict(human_notclean, createdAt="2026-11-17T03:11:52Z"),
          bot_clean_head], False),
    ):
        mock_2635 = json.dumps({"comments": rounds, "reviews": []})
        with patch.object(checker, "run_cmd", return_value=mock_2635):
            ok_2635, issues_2635 = checker.check_review_comments(
                "2635", indep_head, TEST_REPO)
            blocking_2635 = [i for i in issues_2635 if not i.startswith("NOTE")]
            check(label, ok_2635 == expect_ok and
                  (blocking_2635 == [] or not expect_ok))

    # --- ai-config#5783 (sparta#1991, 2026-12-03): an agent's reply titled
    # "Corrected dispositions for the agy review" names agy, so it stood as a
    # possible relay of agy's verdict; agy's own later clean on the head
    # (relayed as "Cross-model review (agy) ... at <head>") and the agent's
    # own clean review "... review ... at <head>" were both dropped as
    # disclosed replies. The reply now leaves once agy's clean on the head
    # follows it, and the agent's own clean review of the head counts as the
    # login's latest verdict. A relay of agy's verdict still stands. ---------
    old_head = "39a91036ee0000000000000000000000000000aa"
    disp_agy = dict(agent_reply, createdAt="2026-12-03T15:11:04Z", body=(
        "## Corrected dispositions for the agy review of 39a91036\n\n"
        "## 1. Alternate rank next to rock stalls: tracked in #2011\n\n"
        "**Blocking** in agy's words; shipped per the owner's decision.\n\n"
        "## 2. `REFORM_SETTLE_EPS` as `reach`: real, fixed\n\n"
        "## 3. A man freed from waiting: rebutted with the run\n"
        + footer))
    agy_clean_head = dict(agent_reply, createdAt="2026-12-03T15:27:43Z", body=(
        "## Cross-model review (agy) of #1991 at " + indep_head[:8] + "\n\n"
        "The review covered the full code diff. It found no defects.\n\n"
        "VERDICT: CLEAN at " + indep_head + ".\n" + footer))
    agy_clean_old = dict(agy_clean_head, body=agy_clean_head["body"].replace(
        indep_head[:8], old_head[:8]).replace(indep_head, old_head))
    agy_clean_early = dict(agy_clean_head, createdAt="2026-12-03T15:00:00Z")
    own_clean_head = dict(agent_reply, createdAt="2026-12-03T23:33:09Z", body=(
        "### Claude review (opus subagent, read-only) at " + indep_head
        + "\n\nThe reviewer's own report, relayed verbatim:\n\n"
        "> No actionable findings identified.\n>\n> VERDICT: CLEAN\n>\n"
        "> Reviewed-Commit: " + indep_head + "\n" + footer))
    own_summary_notclean = dict(agent_reply, createdAt="2026-12-02T17:08:08Z",
                                body=("## Adversarial review: PR #1991 at "
                                      + old_head[:8] + "\n\n- **Blocking:** "
                                      "the touch read was order-dependent, "
                                      "fixed in cbc24e6a.\n" + footer))
    for label, rounds, expect_ok in (
        ("a disposition reply to agy blocks while agy posts no later clean "
         "(ai-config#5783 baseline)", [disp_agy], False),
        ("agy's later clean on the head supersedes a disposition reply to "
         "agy (ai-config#5783)", [disp_agy, agy_clean_head], True),
        ("agy's clean supersedes whatever order the payload lists them in",
         [agy_clean_head, disp_agy], True),
        ("agy's clean naming an OLDER head does not supersede (negative "
         "control)", [disp_agy, agy_clean_old], False),
        ("agy's clean posted BEFORE the reply does not supersede (negative "
         "control)", [disp_agy, agy_clean_early], False),
        ("a bot clean on the head supersedes a disposition reply to agy "
         "(ai-config#5783)",
         [disp_agy, dict(bot_clean_head, createdAt="2026-12-03T15:15:18Z")],
         True),
        ("a reply naming agy and Codex needs both cleans (negative control)",
         [dict(disp_agy, body=disp_agy["body"].replace(
             "the agy review", "the agy and Codex reviews")),
          agy_clean_head], False),
        ("a relay titled 'dispositions' that states a verdict line is not "
         "superseded by a bot clean (negative control)",
         [dict(disp_agy, body=(
             "## agy review of 39a91036: dispositions\n\n"
             "> **Blocking**: the guard is missing; fixed nothing yet.\n\n"
             "VERDICT: NOT CLEAN\n" + footer)),
          dict(bot_clean_head, createdAt="2026-12-03T15:15:18Z")], False),
        ("a reviewer's clean naming only agy does not supersede the "
         "login's own not-clean (negative control)",
         [dict(human_notclean, createdAt="2026-12-03T15:00:00Z"),
          agy_clean_head], False),
        ("the agent's own clean review titled 'review ... at <head>' "
         "supersedes the login's earlier not-clean (ai-config#5783)",
         [own_summary_notclean, own_clean_head], True),
        ("the agent's own clean review naming an OLDER head does not "
         "supersede (negative control)",
         [own_summary_notclean, dict(own_clean_head, body=own_clean_head[
             "body"].replace(indep_head, old_head))], False),
        ("a clean verdict line with a condition after it does not count "
         "(negative control)",
         [own_summary_notclean, dict(own_clean_head, body=own_clean_head[
             "body"].replace("VERDICT: CLEAN\n", "VERDICT: CLEAN, except "
                             "the guard in foo.py stands.\n"))], False),
        ("the agent's own clean review without the disclosure footer is not "
         "read this way (negative control)",
         [own_summary_notclean, dict(own_clean_head, body=own_clean_head[
             "body"].replace(footer, "\n"))], False),
        ("the agent's own clean review without a Reviewed-Commit line does "
         "not count (negative control)",
         [own_summary_notclean, dict(own_clean_head, body=own_clean_head[
             "body"].replace("> Reviewed-Commit: " + indep_head + "\n",
                             ""))], False),
        ("the agent's own clean review naming another reviewer in its body "
         "does not count (negative control)",
         [own_summary_notclean, dict(own_clean_head, body=own_clean_head[
             "body"].replace("> No actionable", "> Codex still says the "
                             "guard is gone. No actionable"))], False),
        ("the agent's own clean review saying a defect still stands does not "
         "count (negative control)",
         [own_summary_notclean, dict(own_clean_head, body=own_clean_head[
             "body"].replace("> No actionable findings identified.",
                             "> The guard in foo.py is still missing and "
                             "must be restored before merge."))], False),
        ("a relay of an unlisted model's clean is not the login's own clean "
         "(negative control)",
         [dict(disp_agy, body=("## agy review of #1991 at " + indep_head[:8]
                               + "\n\n> Blocking: guard missing.\n\n"
                               "VERDICT: NOT CLEAN\n" + footer)),
          dict(agy_clean_head, body=agy_clean_head["body"].replace(
              "(agy)", "(Grok)"))], False),
        ("an agent's own 'reply to the agy review' clean is not agy's clean "
         "(negative control)",
         [disp_agy, dict(agy_clean_head, body=(
             "## Reply to the agy review at " + indep_head[:8] + "\n\n"
             "Everything agy raised is addressed.\n\nVERDICT: CLEAN\n"
             + footer))], False),
    ) + tuple(
        ("a disposition reply carrying a verdict as '" + variant + "' is not "
         "superseded by a bot clean (negative control)",
         [dict(disp_agy, body=(
             "## Corrected dispositions for the agy review of 39a91036\n\n"
             + variant + "\n\n- **Blocking** guard in foo.py: deferred.\n"
             + footer)),
          dict(bot_clean_head, createdAt="2026-12-03T15:15:18Z")], False)
        for variant in (
            "- VERDICT: NOT CLEAN", "1. VERDICT: NOT CLEAN",
            "agy: NOT CLEAN", "agy's verdict: NOT CLEAN",
            "Verdict (agy): NOT CLEAN", "**agy verdict: NOT CLEAN**",
            "NOT CLEAN at 39a91036", "Status: NOT CLEAN",
            "Overall: needs more work", "> agy: **Needs more work**",
            "> **NOT CLEAN** -- guard missing", "Result: Changes requested",
            "Request changes.", "VERDICT -- NOT CLEAN",
            "Verdict = NOT CLEAN", "| agy | NOT CLEAN |",
            "`VERDICT: NOT CLEAN`", "<b>NOT CLEAN</b>",
            "&gt; VERDICT: NOT CLEAN",
        )
    ):
        mock_5783 = json.dumps({"comments": rounds, "reviews": []})
        with patch.object(checker, "run_cmd", return_value=mock_5783):
            ok_5783, issues_5783 = checker.check_review_comments(
                "1991", indep_head, TEST_REPO)
            blocking_5783 = [i for i in issues_5783 if not i.startswith("NOTE")]
            # The rows that pass have no bot review, so only the verdict
            # issue may stand between them and clean: "no review" is fine.
            verdict_5783 = [i for i in blocking_5783 if "verdict-bearing" in i]
            check(label, (verdict_5783 == []) == expect_ok)

    # ai-config#5783: a spaced reviewer name keys the same as its joined form,
    # and the clean-verdict line stays linear on a long padding run.
    check("'Open Code' and 'opencode' name the same reviewer "
          "(ai-config#5783)",
          checker._named_reviewers("Open Code said so.")
          == checker._named_reviewers("opencode said so.") == {"opencode"})
    t0 = time.monotonic()
    checker._RELAYED_CLEAN_VERDICT_LINE_RE.search(
        "verdict: clean" + " " * 60000 + "x")
    check("the clean-verdict line regex is linear on a 60k padding run "
          "(ai-config#5783)", time.monotonic() - t0 < 1.0)

    # ai-config#5417: one line that repeats a findings heading. Before the fix
    # the `Findings` form took 9.6 s of CPU at 2000 repeats.
    for heading_5417 in ("### Findings: none, ", "### Issues: None, "):
        t0 = time.process_time()
        checker._unresolved_finding_pattern(heading_5417 * 2000)
        check("the findings-heading scan is linear on 2000 repeats of "
              f"{heading_5417.strip()!r} (ai-config#5417)",
              time.process_time() - t0 < 2.0)
    # The exemption still reads what follows a second "findings".
    for line_5417, expect_5417 in (
            ("### Findings and more findings (resolved)", True),
            ("### Findings, findings: non-blocking", True),
            ("### Old resolved findings", True),
            ("### Findings and more findings", False)):
        check(f"ai-config#5417: exempt heading {line_5417!r} is {expect_5417}",
              checker._is_exempt_findings_heading(line_5417, 0, len(line_5417))
              is expect_5417)

    # ai-config#5819: the reviewer-name scan stays linear on a long run of
    # path characters (a regex anchored with \Z took 23 s on 60k).
    t0 = time.monotonic()
    long_named = checker._names_other_reviewer("a" * 60000 + " copilot")
    check("the reviewer-name scan is linear on a 60k-character run "
          "(ai-config#5819)", long_named and time.monotonic() - t0 < 1.0)

    # A structured non-bot clean ALONE never meets quorum: approval
    # authority comes from author identity, not body text (#2308).
    mock_solo = json.dumps({"comments": [human_clean_round], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_solo):
        solo_ok, solo_issues = checker.check_review_comments("2229", "sha123", TEST_REPO)
        check(
            "a structured non-bot clean alone does NOT meet quorum (#2308 invariant)",
            (not solo_ok) and any("No valid clean review" in i or "quorum" in i.lower()
                                  for i in solo_issues),
        )

    # SPOOF GUARD: a CONTRIBUTOR pasting an agent marker into a structured
    # clean body must not supersede the real bot's standing not-clean --
    # the identity gate refuses any body whose resolved identity differs
    # from the poster's login.
    bot_notclean_round = {
        "createdAt": "2026-08-27T07:20:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "**Claude finished review**\n\n### Findings\n1. Real defect.\n\n"
            "### Verdict\n**Needs more work**\n\nReviewed commit: sha123\n"
        ),
    }
    spoof_clean = {
        "createdAt": "2026-08-27T07:30:00Z",
        "author": {"login": "drive-by-account"},
        "authorAssociation": "CONTRIBUTOR",
        "body": (
            "**Claude finished review**\n\n### Summary\nAll good.\n\n"
            "### Findings\nNone.\n\n### Verdict\n**Ready for merge**\n\n"
            "Reviewed-Commit: sha12345678\n"
        ),
    }
    # A quorum-satisfying legitimate clean rides along so the assertion
    # discriminates: with the identity gate ablated, the spoof supersedes
    # Claude's not-clean and the cursor clean meets quorum, flipping
    # sp_ok to True -- so this test fails exactly when the gate is lost.
    cursor_clean_round = {
        "createdAt": "2026-08-27T07:25:00Z",
        "author": {"login": "cursor"},
        "body": (
            "### Summary\nLooks good.\n\n### Findings\nNone.\n\n"
            "### Verdict: Ready for merge\n\nReviewed-Commit: sha12345678\n"
        ),
    }
    mock_spoof = json.dumps({"comments": [bot_notclean_round,
                                          cursor_clean_round, spoof_clean],
                             "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_spoof):
        sp_ok, sp_issues = checker.check_review_comments("2229", "sha123", TEST_REPO)
        check(
            "a marker-spoofed contributor clean cannot supersede the bot's "
            "not-clean (identity gate)",
            (not sp_ok) and any("Claude" in i and "NOT clean" in i
                                for i in sp_issues),
        )

    # Structure smuggled inside a fence does not admit: quoting a prior
    # report's headings and fingerprint in a fenced block, plus a bare
    # clean phrase, is still conversational prose.
    fenced_quote = {
        "createdAt": "2026-08-27T07:40:00Z",
        "author": {"login": "d-morrison"},
        "authorAssociation": "OWNER",
        "body": (
            "Quoting the earlier report:\n\n```\n### Verdict\n"
            "Ready for merge\nReviewed-Commit: sha12345678\n```\n\n"
            "Verdict: Ready for merge\n"
        ),
    }
    mock_fenced = json.dumps({"comments": [human_notclean_round, fenced_quote],
                              "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_fenced):
        fq_ok, fq_issues = checker.check_review_comments("2229", "sha123", TEST_REPO)
        check(
            "fenced-quoted structure does not admit a casual clean "
            "(stripped-body structure test)",
            (not fq_ok) and any("NOT clean" in i for i in fq_issues),
        )

    # A casual human comment saying Ready for merge, with no report
    # structure, is still not admitted at all (#1798's guard).
    human_casual = {
        "createdAt": "2026-08-27T07:10:00Z",
        "author": {"login": "d-morrison"},
        "authorAssociation": "OWNER",
        "body": "Looks good to me -- Ready for merge whenever.",
    }
    mock_casual = json.dumps({"comments": [human_notclean_round, human_casual,
                                           bot_clean_round], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_casual):
        cas_ok, cas_issues = checker.check_review_comments("2229", "sha123", TEST_REPO)
        check(
            "a casual unstructured human clean does not supersede (#1798 guard)",
            (not cas_ok) and any("d-morrison" in i for i in cas_issues),
        )

    # ai-config#4425: an unedited agy review posted under a human login with
    # numbered headings and header commit reference (e.g. ## Cross-harness
    # review ... of <sha>) supersedes that same identity's earlier not-clean.
    human_agy_notclean = {
        "createdAt": "2026-10-08T20:43:42Z",
        "author": {"login": "d-morrison"},
        "authorAssociation": "OWNER",
        "body": (
            "## Cross-harness re-review of cbcf19c2\n\n"
            "### 1. Blocking defects\n1. Issue\n\n"
            "Verdict: Needs more work\n"
        ),
    }
    agy_clean_round = {
        "createdAt": "2026-10-08T20:46:12Z",
        "author": {"login": "d-morrison"},
        "authorAssociation": "OWNER",
        "body": (
            "## Cross-harness review (Antigravity agy CLI 1.2.15, default model --- not reported in output) of efbd6130\n\n"
            "Run headless (`agy --print`, no tools), given the full hook and test files at `efbd6130`; 58 s. Output verbatim:\n\n"
            "---\n\n"
            "### 1. Confirmation of Top-Level `systemMessage` Key\n\n"
            "Inspection confirms the hook sets top-level systemMessage.\n\n"
            "---\n\n"
            "### 2. Blocking Defects\n\n"
            "**No blocking defects remain.**\n\n"
            "---\n\n"
            "### 3. Non-Blocking Findings\n\n"
            "1. Minor suggestion on variable naming.\n\n"
            "---\n\n"
            "Verdict: Ready for merge\n"
        ),
    }
    bot_clean_efbd = {
        "createdAt": "2026-10-08T20:57:30Z",
        "author": {"login": "github-actions"},
        "body": (
            "**Claude finished review**\n\n### Verdict\n**Ready for merge**\n\n"
            "Reviewed commit: efbd6130\n"
        ),
    }
    mock_agy_seq = json.dumps({"comments": [human_agy_notclean, agy_clean_round,
                                            bot_clean_efbd], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_agy_seq):
        agy_ok, agy_issues = checker.check_review_comments("4419", "efbd6130", TEST_REPO)
        check(
            "an unedited agy review with numbered headings and header commit ref "
            "supersedes the same identity's earlier not-clean (#4425)",
            agy_ok and agy_issues == [],
        )

    claude_nits_earlier = {
        "createdAt": "2026-08-07T21:56:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "**Claude finished** review\n\n"
            "## Nits\n\n1. Rename the helper.\n\n"
            "### Verdict\n\n**Ready for merge**\n\n"
            "(reviewed at `oldsha00`)"
        ),
    }
    mock_nits_cross = json.dumps({
        "comments": [claude_nits_earlier, agy_clean_at_head],
        "reviews": [],
    })
    with patch.object(checker, "run_cmd", return_value=mock_nits_cross):
        nc_ok, nc_issues = checker.check_review_comments("2274", "sha123", TEST_REPO)
        check(
            "check_review_comments: earlier Claude ## Nits is not cleared by a "
            "later Antigravity all-clear (#2274)",
            (not nc_ok) and any("Claude" in i for i in nc_issues),
        )

    claude_nits_no_verdict = {
        "createdAt": "2026-08-07T21:56:00Z",
        "author": {"login": "github-actions"},
        "body": (
            "**Claude finished** review\n\n"
            "## Nits\n\n1. Rename the helper.\n\n"
            "(reviewed at `oldsha00`)"
        ),
    }
    mock_unread_nits = json.dumps({
        "comments": [claude_nits_no_verdict, agy_clean_at_head],
        "reviews": [],
    })
    with patch.object(checker, "run_cmd", return_value=mock_unread_nits):
        un_ok, un_issues = checker.check_review_comments("2274", "sha123", TEST_REPO)
        check(
            "check_review_comments: earlier Claude ## Nits without a verdict "
            "line is not cleared by a later Antigravity all-clear (#2274)",
            (not un_ok) and any("Claude" in i for i in un_issues),
        )

    # Ordering, not payload order: the chronology must come from the timestamps,
    # so a clean verdict listed first but dated EARLIER still loses to a later
    # not-clean one.
    mock_out_of_order = json.dumps({
        "comments": [clean_verdict_at_head, {
            "createdAt": "2026-08-07T23:30:00Z",
            "author": {"login": "github-actions"},
            "body": "### \ud83e\udd16 Report\n\nReviewed HEAD sha123.\n\nVerdict: Needs more work.",
        }],
        "reviews": [],
    })
    with patch.object(checker, "run_cmd", return_value=mock_out_of_order):
        o_ok, o_issues = checker.check_review_comments("1267", "sha123", TEST_REPO)
        check(
            "latest verdict is chosen by timestamp, not by payload order",
            (not o_ok) and any("Latest verdict-bearing" in i for i in o_issues),
        )

    # REAL-INPUT CONTROL -- the fixtures above all carry a "\ud83e\udd16" marker, which
    # enters the pipeline downstream of the admission gate and so proves nothing
    # about it. These reproduce #1267's ACTUAL comment shapes: posted under a
    # human login, no robot glyph, the verdict carried under a "### Verdict"
    # heading. Against the pre-fix marker list all four were rejected, all_items
    # was empty, and criterion 4 could never fire on the very PR it was built
    # for. See algorithmatize-checks.md, "A negative control must enter at the
    # real input".
    real_round1 = {
        "createdAt": "2026-08-07T21:56:09Z",
        "author": {"login": "github-actions"},
        "body": (
            "**Claude finished** --- adversarial review of the whole diff.\n\n"
            "### Verdict\n\n**Needs more work** --- 8 findings below."
        ),
    }
    real_round2 = {
        "createdAt": "2026-08-07T22:49:12Z",
        "author": {"login": "github-actions"},
        "body": (
            "**Round-2 verification** --- adversarial re-check of all eight findings.\n\n"
            "### Verdict\n\n**Needs more work** --- the two items above are the only "
            "outstanding ones. I am correcting both in the next push."
        ),
    }
    real_round3_no_verdict = {
        "createdAt": "2026-08-07T23:05:32Z",
        "author": {"login": "github-actions"},
        "body": (
            "## Round 3 --- two corrections, three new learnings\n\n"
            "Head is now sha123.\n\n"
            "### Verification\n\nEvery figure re-derived against the source; the "
            "counts agree.\n\nNot merging."
        ),
    }
    mock_real = json.dumps({
        "comments": [real_round1, real_round2, real_round3_no_verdict],
        "reviews": [],
    })
    with patch.object(checker, "run_cmd", return_value=mock_real):
        r_ok, r_issues = checker.check_review_comments("1267", "sha123", TEST_REPO)
        check(
            "REAL-INPUT CONTROL: #1267's actual comment shapes are admitted and "
            "criterion 4 fires on them",
            (not r_ok) and any("Latest verdict-bearing" in i for i in r_issues),
        )


    # Test for #2696 (Option 2): A bot review that states a clean verdict and has NO findings heading,
    # but contains a machine-readable findings count > 0, should be classified as not-clean.
    # This prevents prose-only findings from failing open.
    bot_machine_readable_findings = {
        "createdAt": "2026-08-01T00:00:00Z",
        "author": {"login": "claude"},
        "state": "COMMENT",
        "body": "In response to a prior round, the bug is present.\n\n### Verdict\n**Ready for merge**\n\n[FINDINGS_COUNT: 1]\n\nReviewed-Commit: sha12345678"
    }
    mock_machine_readable = json.dumps({"comments": [bot_machine_readable_findings], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_machine_readable):
        mr_ok, mr_issues = checker.check_review_comments("2696", "sha12345678", TEST_REPO)
    check("a clean verdict with a machine-readable finding count > 0 is not-clean (#2696)",
          not mr_ok and mr_issues and "NOT clean" in mr_issues[0])

    # Control: same thing but count is 0
    bot_machine_readable_zero = {
        "createdAt": "2026-08-01T00:00:00Z",
        "author": {"login": "claude"},
        "state": "COMMENT",
        "body": "In response to a prior round, the bug is fixed.\n\n### Verdict\n**Ready for merge**\n\n[FINDINGS_COUNT: 0]\n\nReviewed-Commit: sha12345678"
    }
    mock_machine_readable_zero = json.dumps({"comments": [bot_machine_readable_zero], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_machine_readable_zero):
        mrz_ok, mrz_issues = checker.check_review_comments("2696", "sha12345678", TEST_REPO)
    check("a clean verdict with [FINDINGS_COUNT: 0] is clean (#2696)",
          mrz_ok and mrz_issues == [])

    # Test 6: CI check runs filtering
    mock_ci_success = json.dumps({
        "check_runs": [
            {"name": "build", "status": "completed", "conclusion": "success"},
            {"name": "test", "status": "completed", "conclusion": "skipped"}
        ]
    })
    with patch.object(checker, "run_cmd", return_value=mock_ci_success):
        ci_ok, ci_issues = checker.check_ci_runs("sha123", TEST_REPO)
        check("completed success/skipped CI check runs pass", ci_ok and ci_issues == [])

    mock_ci_failure = json.dumps({
        "check_runs": [
            {"name": "build", "status": "completed", "conclusion": "failure"}
        ]
    })
    with patch.object(checker, "run_cmd", return_value=mock_ci_failure):
        ci_ok_fail, ci_issues_fail = checker.check_ci_runs("sha123", TEST_REPO)
        check("failed CI check run fails check_ci_runs", not ci_ok_fail and len(ci_issues_fail) == 1)

    mock_ci_cancel_superseded = json.dumps({
        "check_runs": [
            {"name": "review / claude-review", "status": "completed",
             "conclusion": "cancelled",
             "html_url": "https://github.com/o/r/actions/runs/1/job/1"},
            {"name": "review / claude-review", "status": "completed",
             "conclusion": "success",
             "html_url": "https://github.com/o/r/actions/runs/2/job/2"},
        ]
    })

    def cancel_superseded_router(cmd):
        joined = " ".join(cmd)
        if "check-runs" in joined:
            return mock_ci_cancel_superseded
        if "/actions/runs/" in joined:
            run_id = cmd[-1].rsplit("/", 1)[-1]
            return json.dumps({
                "path": ".github/workflows/claude-review.yml",
                "event": "pull_request",
            })
        return "{}"

    with patch.object(checker, "run_cmd", side_effect=cancel_superseded_router):
        cancel_ok, cancel_issues = checker.check_ci_runs("sha123", TEST_REPO)
        check(
            "cancelled check run is ignored when same workflow later succeeded",
            cancel_ok and cancel_issues == [],
        )

    mock_ci_cancel_collision = json.dumps({
        "check_runs": [
            {"name": "ubuntu-latest (release)", "status": "completed",
             "conclusion": "cancelled",
             "html_url": "https://github.com/o/r/actions/runs/1/job/1"},
            {"name": "ubuntu-latest (release)", "status": "completed",
             "conclusion": "success",
             "html_url": "https://github.com/o/r/actions/runs/2/job/2"},
        ]
    })

    def cancel_collision_router(cmd):
        joined = " ".join(cmd)
        if "check-runs" in joined:
            return mock_ci_cancel_collision
        if "/actions/runs/" in joined:
            run_id = cmd[-1].rsplit("/", 1)[-1]
            paths = {
                "1": ".github/workflows/R-CMD-check.yaml",
                "2": ".github/workflows/check-readme.yaml",
            }
            return json.dumps({"path": paths.get(run_id, "")})
        return "{}"

    with patch.object(checker, "run_cmd", side_effect=cancel_collision_router):
        collision_ok, collision_issues = checker.check_ci_runs("sha123", TEST_REPO)
        check(
            "cancelled run is not ignored when success is from a different workflow",
            (not collision_ok)
            and any("cancelled" in i for i in collision_issues),
        )

    # A non-passing run is superseded by a LATER run of the same job, workflow
    # and event on the same head SHA (#3343), and by nothing else.
    GATE = "review / require-clean-verdict"

    def gate_run(conclusion, run_id, at="2026-10-15T08:00:00Z"):
        return {"name": GATE, "status": "completed", "conclusion": conclusion,
                "completed_at": at,
                "html_url": f"https://github.com/o/r/actions/runs/{run_id}/job/{run_id}"}

    def gate_router(runs, paths=None, events=None):
        paths = paths or {}
        events = events or {}

        def router(cmd):
            joined = " ".join(cmd)
            if "check-runs" in joined:
                return json.dumps({"check_runs": runs})
            if "/actions/runs/" in joined:
                run_id = cmd[-1].rsplit("/", 1)[-1]
                return json.dumps({
                    "path": paths.get(run_id, ".github/workflows/claude-review.yml"),
                    "event": events.get(run_id, "pull_request"),
                })
            return "{}"
        return router

    cases = [
        ("failed run is ignored when a later run of the same job succeeded",
         [gate_run("failure", 1), gate_run("success", 2)], {}, {}, True),
        ("failed run still blocks when the success is from an older run",
         [gate_run("success", 1), gate_run("failure", 2)], {}, {}, False),
        ("failed run still blocks when the success is from another workflow",
         [gate_run("failure", 1), gate_run("success", 2)],
         {"2": ".github/workflows/other.yml"}, {}, False),
        ("failed old run re-run after a newer run passed is still superseded",
         [gate_run("failure", 1, "2026-10-15T09:03:57Z"),
          gate_run("success", 2, "2026-10-15T09:03:30Z")], {}, {}, True),
        ("failed run with no run id still blocks",
         [{"name": GATE, "status": "completed", "conclusion": "failure",
           "html_url": ""}, gate_run("success", 2)], {}, {}, False),
        ("same run id: a failure then a later success is superseded",
         [gate_run("failure", 1, "2026-10-15T08:00:00Z"),
          gate_run("success", 1, "2026-10-15T08:30:00Z")], {}, {}, True),
        ("same run id: a success then a later failure blocks",
         [gate_run("success", 1, "2026-10-15T08:00:00Z"),
          gate_run("failure", 1, "2026-10-15T08:30:00Z")], {}, {}, False),
        ("same run id: equal timestamps block",
         [gate_run("failure", 1), gate_run("success", 1)], {}, {}, False),
        ("same run id: a missing completed_at blocks",
         [gate_run("failure", 1, ""), gate_run("success", 1)], {}, {}, False),
        ("same run id: an unparseable completed_at blocks",
         [gate_run("failure", 1, "soon"), gate_run("success", 1)], {}, {}, False),
        ("a passing push run does not excuse a failing pull_request run",
         [gate_run("failure", 1), gate_run("success", 2)], {},
         {"1": "pull_request", "2": "push"}, False),
        ("a naive completed_at (no offset) blocks instead of raising",
         [gate_run("failure", 1, "2026-10-15T08:00:00"),
          gate_run("success", 1, "2026-10-15T08:30:00Z")], {}, {}, False),
        ("a run whose event is unknown blocks",
         [gate_run("failure", 1), gate_run("success", 2)], {},
         {"1": "", "2": ""}, False),
        ("a cancelled run after an older success is excused (preempted dispatch)",
         [gate_run("success", 1), gate_run("cancelled", 2)], {}, {}, True),
        ("a failed run after an older success still blocks",
         [gate_run("success", 1), gate_run("failure", 2)], {}, {}, False),
        ("a cancelled run with no success of the job still blocks",
         [gate_run("cancelled", 2)], {}, {}, False),
        ("a passing workflow_dispatch run excuses a cancelled pull_request run (#4647)",
         [gate_run("cancelled", 1), gate_run("success", 2)], {},
         {"1": "pull_request", "2": "workflow_dispatch"}, True),
        ("a passing workflow_dispatch run excuses a failed pull_request run (#4647)",
         [gate_run("failure", 1), gate_run("success", 2)], {},
         {"1": "pull_request", "2": "workflow_dispatch"}, True),
        ("a passing pull_request run excuses a failed workflow_dispatch run (#4647)",
         [gate_run("failure", 1), gate_run("success", 2)], {},
         {"1": "workflow_dispatch", "2": "pull_request"}, True),
        ("a passing push run does not excuse a failing workflow_dispatch run (#4647)",
         [gate_run("failure", 1), gate_run("success", 2)], {},
         {"1": "workflow_dispatch", "2": "push"}, False),
        ("a passing workflow_dispatch run does not excuse a failing push run (#4647)",
         [gate_run("failure", 1), gate_run("success", 2)], {},
         {"1": "push", "2": "workflow_dispatch"}, False),
        ("a passing pull_request_target run excuses a failed pull_request run (#4647)",
         [gate_run("failure", 1), gate_run("success", 2)], {},
         {"1": "pull_request", "2": "pull_request_target"}, True),
        ("a passing workflow_dispatch run excuses a failed pull_request_target run (#4647)",
         [gate_run("failure", 1), gate_run("success", 2)], {},
         {"1": "pull_request_target", "2": "workflow_dispatch"}, True),
        ("a passing push run does not excuse a failing pull_request_target run (#4647)",
         [gate_run("failure", 1), gate_run("success", 2)], {},
         {"1": "pull_request_target", "2": "push"}, False),
        ("a passing pull_request_target run does not excuse a failing push run (#4647)",
         [gate_run("failure", 1), gate_run("success", 2)], {},
         {"1": "push", "2": "pull_request_target"}, False),
    ]
    for label, runs, paths, events, expect_ok in cases:
        with patch.object(checker, "run_cmd",
                          side_effect=gate_router(runs, paths, events)):
            ok_, issues_ = checker.check_ci_runs("sha123", TEST_REPO)
            check(label, ok_ == expect_ok)

    # A job name is not unique across workflows (#1869). The live case:
    # ucdavis/bcs has `ubuntu-latest (release)` in BOTH R-CMD-check.yaml and
    # check-readme, and a passing check-readme job was nearly read as the
    # R CMD check having passed while its matrix had not started.
    mock_ci_dupe = json.dumps({
        "check_runs": [
            {"name": "ubuntu-latest (release)", "status": "completed",
             "conclusion": "success",
             "html_url": "https://github.com/o/r/actions/runs/1/job/1"},
            {"name": "ubuntu-latest (release)", "status": "in_progress",
             "conclusion": None,
             "html_url": "https://github.com/o/r/actions/runs/2/job/2"},
            {"name": "unique-job", "status": "in_progress", "conclusion": None,
             "html_url": "https://github.com/o/r/actions/runs/3/job/3"},
        ]
    })
    with patch.object(checker, "run_cmd", return_value=mock_ci_dupe):
        dupe_ok, dupe_issues = checker.check_ci_runs("sha123", TEST_REPO)
    joined = " | ".join(dupe_issues)
    check(
        "a duplicated check-run name is disambiguated by its run URL",
        not dupe_ok
        and "runs/2/job/2" in joined
        and "ubuntu-latest (release)" in joined,
    )
    # A duplicated name with no usable URL must degrade to no annotation, not
    # crash. `check_suite` is documented as `object or null`, and an unhandled
    # AttributeError here would exit 1 -- the status reserved for "not clean" --
    # so a payload quirk would read as a PR regression (#1870 review round 1).
    mock_ci_nourl = json.dumps({
        "check_runs": [
            {"name": "dupe", "status": "in_progress", "conclusion": None,
             "html_url": None, "check_suite": None},
            {"name": "dupe", "status": "completed", "conclusion": "success",
             "html_url": None, "check_suite": None},
        ]
    })
    with patch.object(checker, "run_cmd", return_value=mock_ci_nourl):
        nourl_ok, nourl_issues = checker.check_ci_runs("sha123", TEST_REPO)
    check(
        "a duplicated name with a null html_url and null check_suite does not crash",
        not nourl_ok and nourl_issues == ["Check run 'dupe' is still in status 'in_progress'"],
    )

    check(
        "a unique check-run name is left unannotated",
        any(i.startswith("Check run 'unique-job' is still") for i in dupe_issues),
    )

    _test_own_actions_job()
    _test_stale_in_progress_check_run()

    # Test 7: the repository is threaded, not hardcoded (#1243, #1338, #1346, #1391)
    #
    # Every case below asserts on the argv the script BUILDS, because that is
    # where the defect lived: the return values were fine, and the commands
    # named the wrong repository.

    rec = CmdRecorder(json.dumps({"check_runs": [
        {"name": "build", "status": "completed", "conclusion": "success"}]}))
    with patch.object(checker, "run_cmd", rec):
        checker.check_ci_runs("sha123", TEST_REPO)
    check(
        "check_ci_runs queries the repo it was given, not a literal",
        f"repos/{TEST_REPO}/commits/sha123" in rec.flat and HARDCODED not in rec.flat,
    )

    rec = CmdRecorder(json.dumps({
        "headRefOid": "sha123", "headRefName": "b", "state": "OPEN",
        "commits": [{"committedDate": "2026-08-14T00:00:00Z"}], "reviewDecision": "",
    }))
    with patch.object(checker, "run_cmd", rec):
        checker.get_pr_info("445", TEST_REPO)
    check(
        "get_pr_info names the repo explicitly rather than relying on the cwd",
        ["--repo", TEST_REPO] == rec.calls[0][rec.calls[0].index("--repo"):][:2]
        if "--repo" in rec.calls[0] else False,
    )

    rec = CmdRecorder(json.dumps({"comments": [clean_comment], "reviews": []}))
    with patch.object(checker, "run_cmd", rec):
        checker.check_review_comments("445", "sha123", TEST_REPO)
    check(
        "check_review_comments names the repo explicitly too",
        "--repo" in rec.calls[0] and TEST_REPO in rec.calls[0],
    )

    # The discrimination case #1391 asks for: one PR number, two repos, two
    # different answers. Pre-fix, check_ci_runs ignored its repo entirely, so
    # both calls returned whatever the hardcoded repo held and this failed.
    per_repo = {
        "owner/green": json.dumps({"check_runs": [
            {"name": "ci", "status": "completed", "conclusion": "success"}]}),
        "owner/red": json.dumps({"check_runs": [
            {"name": "ci", "status": "completed", "conclusion": "failure"}]}),
    }

    def fake_by_repo(cmd):
        joined = " ".join(cmd)
        for name, payload in per_repo.items():
            if f"repos/{name}/" in joined:
                return payload
        # A command naming neither repo (the pre-fix hardcoded path) returns an
        # empty result rather than raising, so this case FAILS its own
        # assertion instead of aborting the suite. A mutation that crashes the
        # run hides every test after it, which makes the rest of the matrix
        # unreadable.
        return json.dumps({"check_runs": []})

    with patch.object(checker, "run_cmd", fake_by_repo):
        green_ok, _ = checker.check_ci_runs("shaX", "owner/green")
        red_ok, red_issues = checker.check_ci_runs("shaX", "owner/red")
    check(
        "the same PR SHA yields per-repo verdicts, not one shared answer",
        green_ok and not red_ok and len(red_issues) == 1,
    )

    # Test 8: resolve_repo defaults, overrides, and fails loudly
    with patch.object(checker, "run_cmd", CmdRecorder("owner/from-cwd")):
        check("resolve_repo defaults to the current checkout",
              checker.resolve_repo() == "owner/from-cwd")
        check("an explicit --repo wins over the checkout",
              checker.resolve_repo("owner/explicit") == "owner/explicit")

    def boom(cmd):
        raise RuntimeError("not a git repository")

    def exit_code_of(fn):
        """The SystemExit code a call raises, or None if it did not exit.

        The code is asserted rather than the mere fact of exiting, because
        `raise SystemExit("msg")` exits 1 -- this script's "not clean" code --
        so an unchecked exit would report a usage error as a verdict about the
        PR. That distinction is stated in the module docstring, and this is
        what keeps the statement true.
        """
        try:
            fn()
        except SystemExit as exc:
            return exc.code
        except BaseException as exc:
            # Returned rather than propagated, so a guard that stops converting
            # an exception into an exit code FAILS this assertion instead of
            # aborting the suite and hiding every test after it.
            return exc
        return None

    with patch.object(checker, "run_cmd", boom):
        check("an unresolvable repo exits 2, not 1 ('not clean')",
              exit_code_of(checker.resolve_repo) == 2)

    with patch.object(checker, "run_cmd", CmdRecorder("owner/from-cwd")):
        # Accepted by `gh pr view --repo`, rejected by the check-runs API path
        # -- the shape mismatch that lets the two halves disagree.
        check("a URL is refused rather than interpolated into the API path",
              exit_code_of(lambda: checker.resolve_repo("https://github.com/owner/name")) == 2)

    # A missing `gh` must exit 2 from EVERY call site, not just the one
    # resolve_repo happens to make. Measured live: with -R supplied,
    # resolve_repo succeeded without needing `gh` at all, and the next call
    # raised a raw FileNotFoundError traceback and exited 1 -- "not clean".
    # Guarding one sibling path and leaving the others is the partial guard
    # fail-fast.md describes, so this asserts the guard where it was absent
    # rather than where it already existed.
    with patch.object(checker.github_rate_limit, "subprocess") as fake_sub:
        fake_sub.run.side_effect = FileNotFoundError(2, "No such file or directory", "gh")
        check("a missing gh exits 2 from get_pr_info, not 1 ('not clean')",
              exit_code_of(lambda: checker.get_pr_info("445", TEST_REPO)) == 2)
        check("a missing gh exits 2 from check_ci_runs too",
              exit_code_of(lambda: checker.check_ci_runs("sha123", TEST_REPO)) == 2)

    # Exiting 2 is only half of it: the message a stranded session reads must
    # name the remedy, not only the dependency (ai-config#3113). Asserted on
    # stderr rather than on the source text, so a message assembled correctly
    # but never reached would still fail.
    def stderr_of_missing_binary(argv):
        buf = io.StringIO()
        with patch.object(checker.github_rate_limit, "subprocess") as missing:
            missing.run.side_effect = FileNotFoundError(
                2, "No such file or directory", argv[0]
            )
            with contextlib.redirect_stderr(buf):
                exit_code_of(lambda: checker.run_cmd(argv))
        return buf.getvalue()

    gh_message = stderr_of_missing_binary(["gh", "pr", "view", "445"])
    check("a missing gh names build-pr-payload.py as the remedy",
          "build-pr-payload.py" in gh_message)
    check("a missing gh names --from-json, the flag that consumes the payload",
          "--from-json" in gh_message)
    check("a missing gh names the token build-pr-payload.py requires",
          "GITHUB_TOKEN" in gh_message)

    # A GraphQL 403 (cloud session proxy) is an environment failure too: exit 2
    # with the same recipe, never exit 1 "not clean" (ai-config#4220, #4722).
    def stderr_of_graphql_refusal():
        buf = io.StringIO()
        with patch.object(checker.github_rate_limit, "subprocess") as refused:
            refused.run.return_value = types.SimpleNamespace(
                returncode=1, stdout="",
                stderr="HTTP 403: GitHub GraphQL is not available from Claude Code sessions",
            )
            with contextlib.redirect_stderr(buf):
                code = exit_code_of(lambda: checker.run_cmd(["gh", "pr", "view", "445", "--json", "x"]))
        return code, buf.getvalue()

    graphql_code, graphql_message = stderr_of_graphql_refusal()
    check("a GraphQL 403 from gh exits 2, not 1 ('not clean')", graphql_code == 2)
    check("a GraphQL 403 names build-pr-payload.py and --from-json as the remedy",
          "build-pr-payload.py" in graphql_message and "--from-json" in graphql_message)

    # Any other refused read (a 403 on check runs) reaches no verdict either,
    # so the script exits 2 and says so (ai-config#6810).
    def run_main_when(failure):
        buf = io.StringIO()
        with patch.object(checker, "main", side_effect=failure):
            with contextlib.redirect_stderr(buf):
                return exit_code_of(checker.run_main), buf.getvalue()

    def refused_check_runs():
        with patch.object(checker.github_rate_limit, "subprocess") as refused:
            refused.run.return_value = types.SimpleNamespace(
                returncode=1, stdout="",
                stderr="gh: Resource not accessible by integration (HTTP 403)",
            )
            checker.run_cmd(["gh", "api", "repos/o/r/commits/abc/check-runs"])

    refused_code, refused_message = run_main_when(refused_check_runs)
    check("a 403 on a REST read exits 2, not 1 ('not clean')", refused_code == 2)
    check("a 403 on a REST read is reported as not verifiable, with the reason",
          "Not verifiable" in refused_message and "HTTP 403" in refused_message)
    defect = KeyError("a bug in the script")
    check("a defect in the script itself still propagates with its traceback",
          run_main_when(defect)[0] is defect)

    # The two GraphQL substring checks above establish only that the message was
    # reached and carries the strings. They cannot see a rename of the sibling
    # script, of `--from-json`, or of the builder's positional order, each of
    # which would leave the printed recipe pointing at nothing while the suite
    # stayed green. The checks below are what actually pin the recipe to the
    # artifacts it names: they take the commands back OFF the emitted message
    # and run them through the real parsers (ai-config#3113).
    def recipe_of(message):
        return [
            shlex.split(line.strip())
            for line in message.splitlines()
            if line.startswith("  python3 ")
        ]

    recipe = recipe_of(gh_message)
    check("the message prints a two-command recipe", len(recipe) == 2)
    builder_argv, scorer_argv = recipe[0], recipe[1]

    # `N` is the recipe's placeholder for a PR number; the builder's parser
    # types that positional as an int, so it has to be filled before parsing.
    def filled(argv):
        return ["445" if token == "N" else token for token in argv[2:]]

    def parsed(parse_args, argv):
        """Run *argv* through *parse_args*, answering None when it is rejected.

        argparse answers a bad argv by printing usage and raising SystemExit,
        which would tear down the whole suite at whichever rot this block is
        meant to REPORT -- a renamed flag or a reordered positional. Catching
        it turns that into one FAIL beside the others. stderr is swallowed for
        the same reason: a usage block printed mid-run reads as a crash.
        """
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                return parse_args(argv)
        except SystemExit:
            return None

    builder_path = Path(builder_argv[1])
    check("the script the recipe names exists at the path it prints",
          builder_path.is_file())
    check("the recipe invokes this very script for the scoring half",
          Path(scorer_argv[1]) == Path(checker.__file__).resolve())

    if builder_path.is_file():
        builder_spec = importlib.util.spec_from_file_location(
            "recipe_payload_builder", builder_path
        )
        builder = importlib.util.module_from_spec(builder_spec)
        builder_spec.loader.exec_module(builder)
        built = parsed(builder.parse_args, filled(builder_argv))
        check("the recipe's positional order matches the builder's own parser",
              built is not None
              and (built.owner_repo, built.pr_number, built.out_file)
              == ("OWNER/REPO", 445, "/tmp/pr.json"))

        # The token sentence is a claim about the builder's behaviour, so it is
        # checked against the builder rather than against the message alone.
        with patch.dict(os.environ, {}, clear=True):
            try:
                builder._token()
                token_required = False
            except builder.PayloadBuildError:
                token_required = True
        check("the token precondition the message names is one the builder has",
              token_required)

    scored = parsed(checker.parse_args, filled(scorer_argv))
    check("the recipe's scoring command parses, and feeds --from-json the "
          "file the builder wrote",
          scored is not None
          and (scored.pr_number, scored.repo, scored.from_json)
          == ("445", "OWNER/REPO", "/tmp/pr.json"))

    # Both paths are interpolated into the recipe, so a checkout path
    # containing a space has to survive a shell parser too.
    spaced_file = "/tmp/ai-config recipe probe/check-pr-fully-clean.py"
    with patch.object(checker, "__file__", spaced_file):
        spaced_message = stderr_of_missing_binary(["gh", "pr", "view", "445"])
    spaced_recipe = recipe_of(spaced_message)
    spaced_here = Path(spaced_file).resolve()
    check("a checkout path containing a space still prints a runnable recipe",
          len(spaced_recipe) == 2
          and spaced_recipe[0][1] == str(spaced_here.parent / "build-pr-payload.py")
          and spaced_recipe[1][1] == str(spaced_here))

    # The same `die` serves every command `run_cmd` is handed, and neither the
    # payload recipe nor anything about the GitHub CLI answers a missing `git`
    # -- so both are gated on the binary rather than emitted unconditionally.
    other_message = stderr_of_missing_binary(["git", "rev-parse", "HEAD"])
    check("a missing non-gh binary still reports which binary is absent",
          "`git`" in other_message)
    check("a missing non-gh binary is not offered the --from-json recipe",
          "--from-json" not in other_message)
    check("a missing non-gh binary is not told the GitHub CLI is the dependency",
          "GitHub CLI" not in other_message)

    # Test 9: -R is parsed rather than silently ignored (#1391's repro)
    args = checker.parse_args(["445", "-R", "Morrison-Lab/gha"])
    check("-R is parsed, not silently ignored",
          args.pr_number == "445" and args.repo == "Morrison-Lab/gha")
    check("a bare PR number still works, with no repo override",
          checker.parse_args(["445"]).repo == "")

    check("--help exits 0 instead of being read as a PR number",
          exit_code_of(lambda: checker.parse_args(["--help"])) == 0)
    check("a missing PR number exits 2, distinct from 'not clean'",
          exit_code_of(lambda: checker.parse_args([])) == 2)

    # --- workflow status notices are not reviews (ai-config#1719) -----------
    #
    # Measured on ai-config#1841 (2026-08-21): its review quota-skipped four
    # times, and the checker reported FULLY CLEAN because a skip notice was
    # admitted as a review, matched HEAD through its own `View run` link, and
    # carried no finding vocabulary. Five of the six distinct bot comment
    # shapes on that PR and its siblings are notices rather than reviews.
    notices = {
        "dispatch": "\U0001f440 **Claude Review Dispatched** -- [run](https://x) reviewing PR #1.",
        "quota skip": "> [!WARNING]\n> **Claude review skipped -- API credential or quota unavailable.** [View run](https://x)",
        "did not finish": "> [!CAUTION]\n> **Claude review did not finish: no verdict, and the denial count was too high to retry.**",
        "cost": "\U0001f4b0 **Cost:** $2.5898 ([review](https://x)) -- [run](https://x)",
        "pr preview": "[PR Preview Action](https://github.com/rossjrw/pr-preview-action) v1.8.1 :---: Preview removed.",
    }
    for label, body in notices.items():
        check(f"{label} notice is not admitted as a review",
              checker.is_non_review_notice(body))

    real_review = (
        "**Claude finished review** -- [View run](https://x)\n\n"
        "## Code review\n\nAll good.\n\n### Verdict\n\n**Ready for merge**"
    )
    check("negative control: a real review is NOT excluded",
          not checker.is_non_review_notice(real_review))

    # The precedence case. A review of THIS corpus routinely quotes the notices,
    # because the notices are what these checks are about -- so a prefix-window
    # match alone would turn a false clean into a false "no review at HEAD".
    review_quoting_notices = (
        "**Claude finished review** -- [View run](https://x)\n\n"
        "The run posted a \U0001f440 **Claude Review Dispatched** notice and then a "
        "**Claude review skipped** warning.\n\n### Verdict\n\n**Ready for merge**"
    )
    check("a real review that QUOTES a notice stays a review",
          not checker.is_non_review_notice(review_quoting_notices))
    check("negative control: that body really does contain a notice marker",
          "claude review dispatched" in review_quoting_notices.lower())

    # A notice marker far into a non-agent body is a mention, not a notice, so
    # the window has to bound the match rather than the whole body.
    late_mention = ("Some analysis.\n\n" + ("x" * 300)
                    + "\n\n\U0001f440 **Claude Review Dispatched**")
    check("a notice marker beyond the prefix window is a mention, not a notice",
          not checker.is_non_review_notice(late_mention))
    check("negative control: the late mention really is past the window",
          late_mention.lower().index("claude review dispatched")
          > checker.NOTICE_PREFIX_WINDOW)

    # End-to-end: the #1841 scenario driven through check_review_comments, not
    # just through the helper. This is the shape that reported FULLY CLEAN --
    # a skip notice citing the head SHA, and nothing else.
    skip_at_head = {
        "createdAt": "2026-08-21T21:13:36Z",
        "author": {"login": "github-actions"},
        "body": ("> [!WARNING]\n> **Claude review skipped -- API credential or "
                 "quota unavailable.** Re-trigger by pushing. Reviewed sha123. "
                 "[View run](https://x)"),
    }
    mock_skip_only = json.dumps({"comments": [skip_at_head], "reviews": []})
    with patch.object(checker, "run_cmd", return_value=mock_skip_only):
        skip_ok, skip_issues = checker.check_review_comments("1841", "sha123", TEST_REPO)
    check("a skip notice alone does NOT report clean",
          not skip_ok and len(skip_issues) > 0)
    check("and it is reported as no review, not as a clean one",
          any("No automated review" in i or "No review comment" in i
              for i in skip_issues))

    # Negative control, MINIMAL: the identical body with only the marker phrase
    # deleted. It will still not read clean (because it lacks an explicit
    # verdict), but it proves the marker's effect because it is now treated as
    # a review rather than being skipped, producing a different failure reason.
    #
    # The earlier version of this control substituted a whole different body (an
    # Antigravity report with an explicit `Verdict: Clean`), so it routed through
    # the precedence branch and never exercised the marker window at all. A
    # mutation check found it inert: with NON_REVIEW_NOTICE_MARKERS replaced by
    # absurd values it still passed. Caught by review on ai-config#1862, and it
    # is the reason this control now differs from the fixture by one phrase.
    control = dict(skip_at_head,
                   body=skip_at_head["body"].replace("Claude review skipped", "Status"))
    check("negative control differs from the fixture by only the marker phrase",
          "claude review skipped" not in control["body"].lower()
          and len(control["body"]) > 0.8 * len(skip_at_head["body"]))
    with patch.object(checker, "run_cmd",
                      return_value=json.dumps({"comments": [control], "reviews": []})):
        ctrl_ok, ctrl_issues = checker.check_review_comments("1841", "sha123", TEST_REPO)
    check("negative control: the same body without the marker NO LONGER reads clean (quorum requires explicit verdict)",
          not ctrl_ok)
    check("negative control: is NOT skipped as a notice (different failure reason)",
          not any("No automated review" in i or "No review comment" in i
                  for i in ctrl_issues))

    # --- review findings on #1862 ------------------------------------------
    #
    # Finding 1. self-review-fallback.md tells a session to post a fallback
    # self-review when the reviewer quota-skips, and the natural opening names
    # the notice it stands in for. The precedence guard used the 3 narrow agent
    # markers while ADMISSION used a wider body-marker set, so such a review was
    # dropped entirely -- verdict and all. A dropped `Needs more work` is worse
    # than the false clean this PR exists to fix, since it also erases the
    # verdict from check_latest_verdict's history.
    fallback_self_review = (
        "The reviewer posted `Claude review skipped -- API quota exhausted`, so "
        "I am posting a fallback self-review.\n\n### Verdict: Needs more work"
    )
    check("a self-review QUOTING the skip notice is not excluded",
          not checker.is_non_review_notice(fallback_self_review))
    check("negative control: it carries no known agent marker, so the wide "
          "body-marker predicate is what saves it",
          checker._detect_review_agent(fallback_self_review) is None
          and checker.has_review_body_marker(fallback_self_review))
    check("and it still classifies as not-clean",
          checker.classify_verdict(fallback_self_review) == "not-clean")

    # Every agent comment ends in this line, so reading it as a review would
    # make each of those comments count as one.
    disclosure = "_Posted by Claude Code (AI agent) --- not written by a human._"
    check("the agent disclosure line alone is not read as a review",
          checker._detect_review_agent(disclosure) is None
          and not checker.has_review_body_marker(disclosure))

    # The two predicates must not drift apart again: anything wide enough to be
    # ADMITTED as a review must be wide enough to be PROTECTED from exclusion.
    for marker in checker.REVIEW_BODY_MARKERS:
        body = f"\U0001f440 **Claude Review Dispatched** and {marker} here"
        check(f"a body carrying the admission marker {marker!r} is not excluded",
              not checker.is_non_review_notice(body))

    # Finding 2. The AGENT workflow's quota notice, a distinct shape from the
    # review workflow's, documented in the same fragment.
    spend_limit = {
        "createdAt": "2026-08-21T21:00:00Z",
        "author": {"login": "github-actions"},
        "body": "You've hit your org's monthly spend limit. Reviewed sha123. [View run](https://x)",
    }
    check("the spend-limit notice is not admitted as a review",
          checker.is_non_review_notice(spend_limit["body"]))
    with patch.object(checker, "run_cmd",
                      return_value=json.dumps({"comments": [spend_limit], "reviews": []})):
        spend_ok, spend_issues = checker.check_review_comments("1841", "sha123", TEST_REPO)
    check("a spend-limit notice alone does NOT report clean",
          not spend_ok and len(spend_issues) > 0)

    # Every KNOWN REVIEW AGENT must be protected from notice exclusion too.
    # Review on #1862 observed that the `_detect_review_agent(body) or` clause is
    # redundant today, since each agent marker happens to contain a body marker.
    # That is a coincidence of the current tables rather than an invariant, so
    # this pins the property the clause exists for: it passes today through
    # either branch, and keeps passing if an agent marker is added that no body
    # marker covers.
    for agent_marker in checker.REVIEW_AGENT_MARKERS:
        body = f"\U0001f440 **Claude Review Dispatched**\n\n{agent_marker} ..."
        check(f"a body carrying the agent marker {agent_marker!r} is not excluded",
              not checker.is_non_review_notice(body))

    # `run_cmd` must decode as UTF-8 explicitly. On Windows `text=True` alone
    # decodes with cp1252, and a `gh` payload carrying any non-cp1252 byte kills
    # subprocess's reader thread -- leaving returncode 0 and stdout None, so the
    # returncode guard passes and the caller sees an AttributeError instead of a
    # decode error. Asserting on the kwarg rather than on behaviour because the
    # failure only reproduces under a cp1252 locale, which CI does not run.
    run, recorded_kwargs = recording_run(make_proc(stdout="{}"))
    with patch.object(checker.subprocess, "run", run):
        checker.run_cmd(["gh", "api", "whatever"])
    check("run_cmd decodes subprocess output as UTF-8 explicitly",
          recorded_kwargs.get("encoding") == "utf-8")
    check("negative control: it still captures output",
          recorded_kwargs.get("capture_output") is True)
    # `text` must NOT be pinned: subprocess's docs say text mode is triggered by
    # any of text/encoding/errors/universal_newlines, so `encoding` already
    # selects it. Asserting text=True would turn a redundant kwarg into a tested
    # contract and fail whoever later simplifies the call correctly.
    check("run_cmd does not also pass a redundant text= kwarg",
          "text" not in recorded_kwargs)

    # When stdout IS None despite a zero exit, it must exit 2 rather than raise
    # RuntimeError. Two things depend on that, and a RuntimeError breaks both:
    # `_resolve_run_head_sha` catches RuntimeError and returns None, which would
    # convert this environment failure into a plausible-looking finding bullet;
    # and exit 1 is this script's "not clean" code.
    with patch.object(checker.subprocess, "run", lambda cmd, **kw: make_proc(stdout=None)):
        try:
            checker.run_cmd(["gh", "api", "whatever"])
            outcome = "returned normally"
        except SystemExit as exc:
            outcome = f"SystemExit:{exc.code}"
        except RuntimeError:
            outcome = "RuntimeError"
        except AttributeError:
            outcome = "AttributeError"
    check("run_cmd exits 2 (not 1) when stdout is None, so it is not a verdict",
          outcome == f"SystemExit:{checker.USAGE_EXIT}")
    check("negative control: and it is neither RuntimeError nor AttributeError",
          outcome not in ("RuntimeError", "AttributeError", "returned normally"))

    # The regression that made `die` mandatory rather than merely tidier: a
    # RuntimeError from run_cmd is swallowed by _resolve_run_head_sha, so the
    # environment failure would surface as an ordinary "no review at this HEAD"
    # finding. Pin that it escapes instead.
    with patch.object(checker.subprocess, "run", lambda cmd, **kw: make_proc(stdout=None)):
        try:
            checker._resolve_run_head_sha(
                "See the run: https://github.com/o/r/actions/runs/123", "o/r"
            )
            escaped = False
        except SystemExit:
            escaped = True
        except Exception:
            escaped = False
    check("a None-stdout failure escapes _resolve_run_head_sha's RuntimeError catch",
          escaped)

    # stderr is exposed to the same reader-thread decode failure as stdout, so a
    # non-zero exit whose stderr came back None must still report the real
    # failure (the command failed) rather than crashing on the diagnostic or
    # interpolating a bare "None" as the reason.
    with patch.object(checker.subprocess, "run", lambda cmd, **kw: make_proc(1, stderr=None)):
        try:
            checker.run_cmd(["gh", "api", "whatever"])
            outcome = "returned normally"
        except SystemExit as exc:
            outcome = f"SystemExit:{exc.code}"
        except RuntimeError:
            outcome = "RuntimeError"
        except AttributeError:
            outcome = "AttributeError"
    # A non-zero exit whose stderr could not be decoded is an ENVIRONMENT
    # failure, so it must exit 2 rather than raise RuntimeError. RuntimeError
    # would be caught by `_resolve_run_head_sha`'s `except RuntimeError: return
    # None` and laundered into an ordinary "no review at this HEAD" finding --
    # exit 1 with a bullet, the shape fully-clean.md's crash test cannot see.
    check("a non-zero exit with undecodable stderr exits 2, not RuntimeError",
          outcome == f"SystemExit:{checker.USAGE_EXIT}")

    # Supporting assertion: a non-zero exit WITH readable stderr must still
    # raise RuntimeError, so the fix above did not simply convert every command
    # failure into a hard exit. Without this the assertion above passes for a
    # script that dies on all failures, which would break callers entitled to
    # degrade gracefully on a genuine 404.
    not_found = make_proc(1, stderr="gh: Not Found (HTTP 404)\n")
    with patch.object(checker.subprocess, "run", lambda cmd, **kw: not_found):
        try:
            checker.run_cmd(["gh", "api", "whatever"])
            outcome2 = "returned normally"
        except SystemExit:
            outcome2 = "SystemExit"
        except RuntimeError as exc:
            outcome2 = f"RuntimeError:{exc}"
    check("negative control: a readable-stderr failure still raises RuntimeError",
          outcome2.startswith("RuntimeError:") and "404" in outcome2)

    # Test multi-provider quorum logic.
    round_a = {
        "author": {"login": "github-actions[bot]"},
        "createdAt": "2026-08-25T11:00:00Z",
        "body": "**Claude finished** review\n\n### Verdict\n\n**Ready for merge**\n\n(reviewed at `sha123`)",
        "url": "https://github.com/Morrison-Lab/ai-config/pull/2256#issuecomment-1"
    }
    round_b = {
        "author": {"login": "github-actions[bot]"},
        "createdAt": "2026-08-25T12:00:00Z",
        "body": "Verdict: Ready for merge\n\n(reviewed at `sha123`)",
        "url": "https://github.com/Morrison-Lab/ai-config/pull/2256#issuecomment-2"
    }
    with patch.object(checker, "run_cmd", return_value=json.dumps({"comments": [round_a, round_b], "reviews": []})):
        q1_ok, q1_issues = checker.check_review_comments("2256", "sha123", TEST_REPO, quorum=2)
    check("two comments from the same shared-login provider (one marked, one unmarked) do NOT masquerade as two distinct providers",
          not q1_ok and len(q1_issues) > 0)

    round_c = {
        "author": {"login": "d-morrison"},
        "authorAssociation": "MEMBER",
        "createdAt": "2026-08-25T13:00:00Z",
        "body": "Verdict: Ready for merge\n\n(reviewed at `sha123`)\n\n_Posted by Codex (AI agent) --- not written by a human._",
        "url": "https://github.com/Morrison-Lab/ai-config/pull/2256#issuecomment-3"
    }
    with patch.object(checker, "run_cmd", return_value=json.dumps({"comments": [round_a, round_c], "reviews": []})):
        q2_ok, q2_issues = checker.check_review_comments("2256", "sha123", TEST_REPO, quorum=2)
    check("two comments from different providers DO satisfy a quorum of 2",
          q2_ok and len(q2_issues) == 0)


    round_cursor = {
        "author": {"login": "cursor"},
        "authorAssociation": "CONTRIBUTOR",
        "createdAt": "2026-08-25T14:00:00Z",
        "body": "Verdict: Ready for merge\n\n(reviewed at `sha123`)",
        "url": "https://github.com/Morrison-Lab/ai-config/pull/2256#issuecomment-4"
    }
    with patch.object(checker, "run_cmd", return_value=json.dumps({"comments": [round_a, round_cursor], "reviews": []})):
        q3_ok, q3_issues = checker.check_review_comments("2256", "sha123", TEST_REPO, quorum=2)
    check("a cursor-authored clean review counts toward quorum",
          q3_ok and len(q3_issues) == 0)

    # --- ai-config#2449: multi-backtick code spans are citation, too ---------
    # The fix does NOT change the scan text. It builds a parallel mask marking
    # which offsets came from inside a code span of 2+ backticks, and the
    # finding scans ignore a match lying WHOLLY inside it. Four earlier designs
    # blanked more text instead, and each broke a different downstream pass
    # that keys on characters or offsets (ai-config#2515, review rounds 1-4).

    # The line as it appears in the claude-review verdict on #2431.
    real_2431_citation = (
        "## Verdict: Ready for merge\n\nReviewed-Commit: abc1234\n\n"
        "- The exact quoted string @@ Addressed GitHub Claude of @9508454e@ "
        "(Needs more work) @@ matches the real comment verbatim.\n"
    ).replace("@", B)
    check(
        "the measured #2431 double-backtick citation is not read as a verdict (#2449)",
        checker.classify_verdict(real_2431_citation) == "clean",
    )

    single_span_citation = (
        "Verdict: Ready for merge\n\nCited as @Needs more work@ above.\n"
    ).replace("@", B)
    check(
        "single-backtick citation stays blanked (#1202 regression guard)",
        checker.classify_verdict(single_span_citation) == "clean",
    )

    # THE load-bearing invariant, checked against origin/main's ACTUAL
    # function rather than against this module's own. An earlier version of
    # this block compared `scan` to `strip_cited_finding_vocab(probe)`, which
    # is defined as `strip_cited_finding_vocab_with_mask(probe)[0]` -- so it
    # compared f(x)[0] with f(x)[0] and asserted nothing. Reintroducing one of
    # the four rejected designs changed the scan on hundreds of bodies and
    # still passed the whole suite.
    # Stated two ways, because each catches what the other cannot.
    #
    # (a) Directly, with no git dependency, so it also runs in a shallow CI
    #     checkout: the cited phrase must still be PRESENT in the scan and
    #     merely masked. Any design that blanks the span fails this.
    SPAN_PROBES = (
        ("Cited as @@a @x@ (Needs more work) @y@ @@ above.", "(Needs more work)"),
        ("The phrase @@Changes requested@@ is quoted.", "Changes requested"),
        ("See @@**Location:** a.py:1@@ in the template.", "**Location:** a.py:1"),
    )
    for probe, phrase in SPAN_PROBES:
        probe = probe.replace("@", B)
        scan, mask = checker.strip_cited_finding_vocab_with_mask(probe)
        start = scan.find(phrase)
        check(
            f"cited text survives in the scan and is masked, not blanked: {phrase!r}",
            start != -1
            and len(mask) == len(scan)
            and checker.match_is_cited(mask, start, start + len(phrase)),
        )

    # (b) By its exact output on probes chosen to hit every downstream consumer a
    #     blanking design broke. The outputs are written out rather than taken
    #     from main's copy of the checker: that copy's imports need not exist on
    #     a branch behind main (ai-config#7731).
    for probe, expected in (
        ("Cited as @@a @x@ (Needs more work) @y@ @@ above.",
         "Cited as  a   (Needs more work)     above."),
        ("A stray @@@ opener in @a.md; Needs more work in @b.md@.",
         "A stray   a.md; Needs more work in  ."),
        ("@@-@@ Rejected", " -  Rejected"),
        ("The previously-blocking bug in @@a.py@@ is still there; nothing fixed.",
         "The previously-blocking bug in  a.py  is still there; nothing fixed."),
        ("Needs @@more@@ work on the guard.", "Needs  more  work on the guard."),
        ('Says "the @@**Location:**@@ marker" but Needs more work.',
         'Says "the  **Location:**  marker" but Needs more work.'),
        ('"@@"@@ Needs more work "', '   Needs more work "'),
        ("Needs more work in a.py.", "Needs more work in a.py."),
        ("A stray @@ opener here.\n@@Needs more work@@ is my verdict.",
         "A stray   opener here.\n Needs more work  is my verdict."),
        ("```\n@@Needs more work@@\n```\nAll good.", " \n \n \nAll good."),
    ):
        got = checker.strip_cited_finding_vocab(probe.replace("@", B))
        check(f"the scan text of a probe is unchanged (#2449): {probe!r}", got == expected)

    for label, probe in (
        ("a 2+ span", "Cited as @@a @x@ (Needs more work) @y@ @@ above."),
        ("no spans at all", "Needs more work in a.py."),
    ):
        probe = probe.replace("@", B)
        scan, mask = checker.strip_cited_finding_vocab_with_mask(probe)
        check(f"mask length tracks scan length: {label}", len(mask) == len(scan))

    # Containment is the discriminator: a phrase wholly inside a span is a
    # citation, one that straddles the boundary is the author's own words.
    straddling = (
        "## Verdict: Ready for merge\n\nNeeds @@more@@ work on the guard.\n"
    ).replace("@", B)
    check(
        "a finding phrase straddling a span boundary still counts (#2449)",
        checker.classify_verdict(straddling) == "not-clean",
    )

    contained = (
        "## Verdict: Ready for merge\n\nThe phrase @@a @x@ Needs more work@@ is quoted.\n"
    ).replace("@", B)
    check(
        "a finding phrase wholly inside a 2+ span does not count (#2449)",
        checker.classify_verdict(contained) == "clean",
    )

    posted_verdict_citation = (
        "This is in response to finding [round 3](https://x) "
        "(posted 2026-08-30T05:22:14Z, verdict **Needs more work**).\n\n"
        "### Verdict\n**Ready for merge**"
    )
    check(
        "a posted timestamp verdict citation does not count as a finding or block clean verdict",
        checker.classify_verdict(posted_verdict_citation) == "clean"
        and checker._unresolved_finding_pattern(posted_verdict_citation) is None,
    )
    # ... and the SAME sentence without a round-naming link is kept. A
    # bare "in response to" filler was accepted as attribution, which
    # made any unrelated link or phrase into a licence to delete a live
    # verdict.
    unattributed_citation = (
        "This is in response to finding "
        "(posted 2026-08-30T05:22:14Z, verdict **Needs more work**).\n\n"
        "### Verdict\n**Ready for merge**"
    )
    check(
        "a citation with no round-naming link is NOT stripped",
        checker.classify_verdict(unattributed_citation) == "not-clean",
    )

    # The strip requires a positive attribution signal, and a markdown
    # link naming the round is the only one accepted -- an "in response
    # to" phrase was once accepted in its place and was removed, because
    # it matched any prose containing those words. So the link-attributed
    # narration from ai-config#2662 is stripped even though no resolution
    # wording follows it.
    linked_citation = (
        "This is the author's direct response to "
        "[round 6's finding](https://github.com/x/y/pull/1#issuecomment-2) "
        "(posted 2026-08-30T05:22:14Z, verdict **Needs more work**), "
        "per the ARD protocol.\n\n### Verdict\n**Ready for merge**"
    )
    check(
        "a link-attributed posted-verdict citation is stripped",
        checker.classify_verdict(linked_citation) == "clean"
        and checker._unresolved_finding_pattern(linked_citation) is None,
    )
    # Without a round-naming link, the same parenthesized shape is
    # NOT stripped -- an unattributed cited verdict may be a live one.
    bare_paren_citation = (
        "The finding (posted 2026-08-25T10:00:00Z, verdict "
        "**Needs more work**) was noted.\n\n"
        "### Verdict\n**Ready for merge**"
    )
    check(
        "an unattributed parenthesized posted-verdict is NOT stripped",
        checker.classify_verdict(bare_paren_citation) == "not-clean",
    )
    # The veto window crosses a semantic line break: the re-raise clause on
    # the next line still refuses the strip.
    linebreak_reraise = (
        "In response to [round 2](https://x) "
        "(posted 2026-08-25T10:00:00Z, verdict **Needs more work**)\n"
        "which remains unaddressed.\n\n### Verdict\n**Ready for merge**"
    )
    check(
        "a re-raise across a semantic line break refuses the strip",
        checker.classify_verdict(linebreak_reraise) == "not-clean",
    )
    # The veto window also crosses a dot glued to a following character
    # (a filename), and catches re-raise verbs the first veto list missed.
    glued_dot_reraise = (
        "This is in response to the finding "
        "(posted 2026-08-25T10:00:00Z, verdict **Needs more work**) "
        "which in utils.py still applies.\n\n"
        "### Verdict\n**Ready for merge**"
    )
    check(
        "a re-raise past a glued filename dot refuses the strip",
        checker.classify_verdict(glued_dot_reraise) == "not-clean",
    )
    imperative_reraise = (
        "In response to [round 3](https://x) "
        "(posted 2026-08-25T10:00:00Z, verdict **Needs more work**) "
        "must be fixed before merge.\n\n### Verdict\n**Ready for merge**"
    )
    check(
        "an imperative re-raise (must be fixed) refuses the strip",
        checker.classify_verdict(imperative_reraise) == "not-clean",
    )
    not_been_addressed = (
        "In response to [round 4](https://x) "
        "(posted 2026-08-25T10:00:00Z, verdict **Needs more work**) "
        "has not been addressed.\n\n### Verdict\n**Ready for merge**"
    )
    check(
        "a 'not been addressed' re-raise refuses the strip",
        checker.classify_verdict(not_been_addressed) == "not-clean",
    )
    # The veto scans the containing and adjoining paragraphs around the citation:
    # a re-raise stated before the attribution (even in a preceding sentence) refuses
    # the strip, and one in a following paragraph within the section does too.
    backward_reraise = (
        "The finding remains unaddressed in [round 2](https://x) "
        "(posted 2026-08-25T10:00:00Z, verdict **Needs more work**).\n\n"
        "### Verdict\n**Ready for merge**"
    )
    check(
        "a re-raise BEFORE the citation refuses the strip",
        checker.classify_verdict(backward_reraise) == "not-clean",
    )
    preceding_sentence_reraise = (
        "The blocking issue is still open. [round 2's finding](https://x) "
        "(posted 2026-08-25T10:00:00Z, verdict **Needs more work**).\n\n"
        "### Verdict\n**Ready for merge**"
    )
    check(
        "a re-raise in the preceding sentence refuses the strip",
        checker.classify_verdict(preceding_sentence_reraise) == "not-clean",
    )
    following_paragraph_reraise = (
        "[round 2's finding](https://x) "
        "(posted 2026-08-25T10:00:00Z, verdict **Needs more work**).\n\n"
        "This is still unresolved.\n\n"
        "### Verdict\n**Ready for merge**"
    )
    check(
        "a re-raise in the following paragraph refuses the strip",
        checker.classify_verdict(following_paragraph_reraise) == "not-clean",
    )
    fenced_code_comment_forward_reraise = (
        "In response to [round 2](https://x) "
        "(posted 2026-08-25T10:00:00Z, verdict **Needs more work**), "
        "this was noted in the thread.\n"
        "```\n### not a real heading, just quoted\n```\n"
        "and still remains open.\n\n"
        "### Verdict\n**Ready for merge**"
    )
    check(
        "a forward re-raise past a fenced code block with # comments refuses the strip",
        checker.classify_verdict(fenced_code_comment_forward_reraise) == "not-clean",
    )
    fenced_code_comment_backward_reraise = (
        "This is still unresolved.\n"
        "```python\n# a plain code comment\n```\n"
        "In response to [round 2](https://x) "
        "(posted 2026-08-25T10:00:00Z, verdict **Needs more work**), thanks.\n\n"
        "### Verdict\n**Ready for merge**"
    )
    check(
        "a backward re-raise before a fenced code block with # comments refuses the strip",
        checker.classify_verdict(fenced_code_comment_backward_reraise) == "not-clean",
    )
    fenced_blank_line_forward_reraise = (
        "In response to [round 2](https://x) "
        "(posted 2026-08-25T10:00:00Z, verdict **Needs more work**), noted.\n"
        "```\ncode line 1\n\ncode line 2\n```\n\n"
        "and still remains open.\n\n"
        "### Verdict\n**Ready for merge**"
    )
    check(
        "a forward re-raise past a fenced code block with blank lines refuses the strip",
        checker.classify_verdict(fenced_blank_line_forward_reraise) == "not-clean",
    )
    fenced_blank_line_backward_reraise = (
        "This is still unresolved.\n\n"
        "```\ncode line 1\n\ncode line 2\n```\n"
        "In response to [round 2](https://x) "
        "(posted 2026-08-25T10:00:00Z, verdict **Needs more work**), thanks.\n\n"
        "### Verdict\n**Ready for merge**"
    )
    check(
        "a backward re-raise before a fenced code block with blank lines refuses the strip",
        checker.classify_verdict(fenced_blank_line_backward_reraise) == "not-clean",
    )
    multi_paragraph_forward_reraise = (
        "In response to [round 2](https://x) "
        "(posted 2026-08-25T10:00:00Z, verdict **Needs more work**), noted.\n\n"
        "Just an intervening paragraph with nothing special in it.\n\n"
        "and still remains open.\n\n"
        "### Verdict\n**Ready for merge**"
    )
    check(
        "a forward re-raise across multiple intervening paragraphs refuses the strip",
        checker.classify_verdict(multi_paragraph_forward_reraise) == "not-clean",
    )
    multi_paragraph_backward_reraise = (
        "This is still unresolved.\n\n"
        "Just an intervening paragraph with nothing special in it.\n\n"
        "In response to [round 2](https://x) "
        "(posted 2026-08-25T10:00:00Z, verdict **Needs more work**), thanks.\n\n"
        "### Verdict\n**Ready for merge**"
    )
    check(
        "a backward re-raise across multiple intervening paragraphs refuses the strip",
        checker.classify_verdict(multi_paragraph_backward_reraise) == "not-clean",
    )
    fenced_paragraph_forward_reraise = (
        "In response to [round 2](https://x) "
        "(posted 2026-08-25T10:00:00Z, verdict **Needs more work**), noted.\n\n"
        "```\ncode\n```\n\n"
        "and still remains open.\n\n"
        "### Verdict\n**Ready for merge**"
    )
    check(
        "a forward re-raise separated by a standalone fenced block paragraph refuses the strip",
        checker.classify_verdict(fenced_paragraph_forward_reraise) == "not-clean",
    )
    fenced_paragraph_backward_reraise = (
        "This is still unresolved.\n\n"
        "```\ncode\n```\n\n"
        "In response to [round 2](https://x) "
        "(posted 2026-08-25T10:00:00Z, verdict **Needs more work**), thanks.\n\n"
        "### Verdict\n**Ready for merge**"
    )
    check(
        "a backward re-raise separated by a standalone fenced block paragraph refuses the strip",
        checker.classify_verdict(fenced_paragraph_backward_reraise) == "not-clean",
    )
    long_sentence_reraise = (
        "In response to [round 2](https://x) "
        "(posted 2026-08-25T10:00:00Z, verdict **Needs more work**) "
        "which, given the considerations enumerated at painful length in "
        "the paragraphs above concerning the overall shape of this change "
        "and its history, still stands as a blocker.\n\n"
        "### Verdict\n**Ready for merge**"
    )
    check(
        "a re-raise far along the same sentence refuses the strip",
        checker.classify_verdict(long_sentence_reraise) == "not-clean",
    )
    for phrase in ("was ignored in this push",
                   "needs to be fixed",
                   "applies unchanged in this diff"):
        vocab_reraise = (
            "In response to [round 2](https://x) "
            "(posted 2026-08-25T10:00:00Z, verdict **Needs more work**) "
            "which " + phrase + ".\n\n### Verdict\n**Ready for merge**"
        )
        check(
            "the re-raise vocabulary covers '" + phrase + "'",
            checker.classify_verdict(vocab_reraise) == "not-clean",
        )
    # The gate recognizes the round-naming link in its several written
    # forms, including a semantic line break after the link tail.
    for label, narration in (
        ("a possessive round reference",
         "This comment responds to [round 6's review](https://x/pull/1#c-2) "
         "(posted 2026-08-30T05:22:14Z, verdict **Needs more work**), "
         "which has since been addressed."),
        ("a hyphenated round reference",
         "I replied to [round-6 review](https://x/pull/1#c-2) "
         "(posted 2026-08-30T05:22:14Z, verdict **Needs more work**)."),
        ("a line break after the link",
         "This is the author's direct response to\n"
         "[round 6's finding](https://x/pull/1#c-2)\n"
         "(posted 2026-08-30T05:22:14Z, verdict **Needs more work**),\n"
         "per the ARD protocol."),
    ):
        body = narration + "\n\n### Verdict\n**Ready for merge**"
        check(
            "narration with " + label + " is stripped",
            checker.classify_verdict(body) == "clean",
        )
    # The strip is gated on the body stating a verdict of its own: it
    # exists to stop a CITED verdict from overriding the reviewer's own,
    # so with none to protect it must not fire. This bounds the strip
    # structurally rather than by vocabulary, which matters because the
    # veto is a closed word list and this file says elsewhere that such
    # a list cannot enumerate every re-raise phrasing. Each body below
    # is a live rejection whose re-raise is phrased outside that list,
    # or sits in the next sentence entirely.
    for label, unstated in (
        ("a re-raise in the next sentence",
         "In response to [round 2](https://x) "
         "(posted 2026-08-30T05:22:14Z, verdict **Needs more work**). "
         "This must be fixed before merge."),
        ("'the bug is present'",
         "In response to [round 2](https://x) "
         "(posted 2026-08-30T05:22:14Z, verdict **Needs more work**), "
         "the bug is present."),
        ("\"hasn't been fixed\"",
         "In response to [round 2](https://x) "
         "(posted 2026-08-30T05:22:14Z, verdict **Needs more work**), "
         "it hasn't been fixed."),
        ("'requires a fix'",
         "In response to [round 2](https://x) "
         "(posted 2026-08-30T05:22:14Z, verdict **Needs more work**), "
         "it requires a fix."),
    ):
        check(
            "no verdict section, so " + label + " is NOT stripped",
            checker.classify_verdict(unstated) == "not-clean",
        )
    # These four reach _RERAISE_VOCAB and the ones above it do not.
    # The citation regex requires its closing paren to be followed
    # IMMEDIATELY by clause punctuation, so a body continuing ") which
    # must ..." never matches the regex at all and is refused before the
    # veto is consulted. Those tests are still correct, but they pass on
    # the lookahead rather than on the vocabulary -- verified by
    # mutation: replacing _RERAISE_VOCAB with a never-matching pattern
    # leaves them green, and flips every case below to clean.
    for label, veto_shape in (
        ("comma then 'still remains'",
         "In response to [round 2](https://x) "
         "(posted 2026-08-30T05:22:14Z, verdict **Needs more work**), "
         "it still remains a blocker."),
        ("comma then 'must be fixed'",
         "In response to [round 2](https://x) "
         "(posted 2026-08-30T05:22:14Z, verdict **Needs more work**), "
         "which must be fixed before merge."),
        ("semicolon then 'not been addressed'",
         "In response to [round 2](https://x) "
         "(posted 2026-08-30T05:22:14Z, verdict **Needs more work**); "
         "it has not been addressed."),
        # The veto scans the paragraph, so a re-raise in the NEXT
        # sentence is seen; a sentence-bounded scan cleared this one.
        ("a period then 'remains open' in the next sentence",
         "In response to [round 2](https://x) "
         "(posted 2026-08-30T05:22:14Z, verdict **Needs more work**). "
         "It remains open."),
    ):
        body = veto_shape + "\n\n### Verdict\n**Ready for merge**"
        check(
            "the veto refuses the strip on " + label,
            checker.classify_verdict(body) == "not-clean",
        )
    # The veto's regions are found by bisect over positions computed
    # once, not by slicing the tail per citation. Slicing re-scanned the
    # rest of the body every time: 400 citations took 1.26s and each
    # doubling quadrupled it, so a cap-sized body of them ran for
    # seconds inside a checker that runs this per review item.
    _cite_unit = (
        "In response to [round 2](https://example.com/x) "
        "(posted 2026-08-25T10:00:00Z, verdict **Needs more work**), "
        "resolved. "
    )
    _cite_body = "### Verdict\n**Ready for merge.** " + _cite_unit * 555
    _cite_secs, _cite_verdict = best_of_three(
        checker.classify_verdict, _cite_body)
    check(
        "a body packed with citations scans linearly",
        _cite_verdict == "clean" and _cite_secs < 1,
    )
    # Both citation kinds in one body. _SHA_CITATION.sub runs first and
    # replaces a variable-length match with a single space, shifting
    # every position after it -- so the veto's precomputed positions must
    # be built from the post-substitution text. Built from the raw
    # argument, they described a string that no longer existed, and the
    # veto looked for "Still"/"remains unresolved" at the wrong offsets
    # and missed them, stripping a live not-clean.
    both_citations = (
        "**Round 5 review**\n\n"
        "**[Defect] Retry loop does not release the connection-pool lock "
        "on timeout, so a stuck request starves every later request** "
        "reviewed at `a1b2c3d4e5f6789012345678901234567890abcd` is now "
        "Addressed.\n\n"
        "Still, per [round 6's finding](https://x/pull/1#c-2) "
        "(posted 2026-08-30T05:22:14Z, verdict **Needs more work**), the "
        "race condition in the retry loop remains unresolved.\n\n"
        "### Verdict\n**Ready for merge**"
    )
    check(
        "a sha citation before a posted citation does not shift the veto",
        checker.classify_verdict(both_citations) == "not-clean",
    )
    # The gap width is swept rather than assumed. A paragraph-hop
    # window read a four-newline gap as two boundaries with an empty
    # phantom paragraph between them and hopped onto the phantom,
    # restoring the fail-open for one extra blank line. The section
    # scan has no paragraph arithmetic left to get this wrong, so the
    # sweep is now a guard against reintroducing any.
    _gap_failures = []
    _gap_citation = (
        "[round 2's finding](https://x) "
        "(posted 2026-08-25T10:00:00Z, verdict **Needs more work**)."
    )
    for _n in range(2, 9):
        _gap = "\n" * _n
        for _side, _gap_body in (
            ("before", "This remains open." + _gap + _gap_citation),
            ("after", _gap_citation + _gap + "This is still unresolved."),
        ):
            if checker.classify_verdict(
                _gap_body + "\n\n### Verdict\n**Ready for merge**"
            ) != "not-clean":
                _gap_failures.append(_side + ":" + str(_n))
    check(
        "no blank-line gap width hides a re-raise (%d checked)" % (7 * 2),
        not _gap_failures,
    )
    # A "#" comment inside a fence is not a section heading, and
    # treating one as a heading clips the veto region short and strips a
    # live re-raise. The body is kept to one paragraph because that was
    # what isolated the bug from the paragraph-hop window this scan
    # replaced; under the section scan the multi-paragraph form works
    # too, and the single-paragraph shape is retained as the tighter
    # case.
    fenced_hash = (
        "This remains open.\n```\n# c\n```\n"
        "[round 2's finding](https://x) "
        "(posted 2026-08-25T10:00:00Z, verdict **Needs more work**)."
        "\n\n### Verdict\n**Ready for merge**"
    )
    check(
        "a '#' comment inside a fence does not clip the veto window",
        checker.classify_verdict(fenced_hash) == "not-clean",
    )
    # Including an UNCLOSED fence, whose interior lines the safe default
    # leaves outside fenced_lines -- reachable by a typo, or by GitHub
    # truncating a long comment mid-block.
    # The indented case keeps its "#" at column 0: the heading regex is
    # anchored there, so an indented "#" never matches it fenced or not,
    # and a body using one would pass with fence-awareness entirely
    # broken. What it tests is that an INDENTED FENCE still counts as a
    # fence.
    for _label, _fence in (("unclosed", "```\n# c\n"),
                           ("tilde", "~~~\n# c\n~~~\n"),
                           ("indented", "  ```\n# c\n  ```\n")):
        _body = (
            "This remains open.\n" + _fence
            + "[round 2's finding](https://x) "
            "(posted 2026-08-25T10:00:00Z, verdict **Needs more work**)."
            "\n\n### Verdict\n**Ready for merge**"
        )
        check(
            "a '#' inside a " + _label + " fence does not clip the window",
            checker.classify_verdict(_body) == "not-clean",
        )
    # A real heading DOES clip it, which is the intended boundary.
    real_heading = (
        "This remains open.\n## Section\n"
        "[round 2's finding](https://x) "
        "(posted 2026-08-25T10:00:00Z, verdict **Needs more work**)."
        "\n\n### Verdict\n**Ready for merge**"
    )
    check(
        "a real heading still clips the veto window (control)",
        checker.classify_verdict(real_heading) == "clean",
    )
    # A verdict heading inside a FENCE does not license the strip. The
    # gate runs before fences are removed, and a review of this file
    # quotes that heading in a code block.
    fenced_heading = (
        "In response to [round 2](https://x) "
        "(posted 2026-08-30T05:22:14Z, verdict **Needs more work**), "
        "the bug is present.\n\n```\n### Verdict\n```\n"
    )
    check(
        "a verdict heading inside a fence does not license the strip",
        checker.classify_verdict(fenced_heading) == "not-clean",
    )
    # The residual this gate does NOT close, asserted so it is visible
    # rather than discovered: a body stating its own clean verdict, whose
    # only live signal is prose the checker cannot detect as a finding,
    # reads clean once the cited verdict is stripped. That is not a lost
    # detection -- with the citation removed, this same body reads clean
    # on origin/main too, because neither version detects "the bug is
    # present" as a finding. The block origin/main produces here comes
    # entirely from the citation false positive this PR removes, so the
    # two are inseparable. Tracked as ai-config#2696.
    undetectable_prose = (
        "In response to [round 2](https://x) "
        "(posted 2026-08-30T05:22:14Z, verdict **Needs more work**), "
        "the bug is present.\n\n### Verdict\n**Ready for merge**"
    )
    check(
        "a stated clean verdict stands over prose the checker cannot read",
        checker.classify_verdict(undetectable_prose) == "clean",
    )
    control_no_citation = (
        "In response to a prior round, the bug is present."
        "\n\n### Verdict\n**Ready for merge**"
    )
    check(
        "control: the same prose without a citation is already clean",
        checker.classify_verdict(control_no_citation) == "clean",
    )
    # The adversarial direction for the same gate: a real citation with
    # a live requirement riding behind it, and an unrelated link standing
    # in for the attribution. Both classified clean while origin/main
    # classified them not-clean, which is the fail-open this mechanism
    # must never produce.
    for label, live in (
        ("a requirement clause after a real citation",
         "In response to [round 2](https://x) "
         "(posted 2026-08-25T10:00:00Z, verdict **Needs more work**) "
         "which should be fixed before merge."),
        ("a blocker clause after a real citation",
         "In response to [round 2](https://x) "
         "(posted 2026-08-25T10:00:00Z, verdict **Needs more work**) "
         "which is a blocker."),
        ("an unrelated link as the attribution",
         "Confirmed this violates the style guide "
         "[docs](https://example.com/guide) "
         "(posted 2026-08-30T05:22:14Z, verdict **Needs more work**) "
         "so please fix it before merging."),
    ):
        body = live + "\n\n### Verdict\n**Ready for merge**"
        check(
            "a live verdict behind " + label + " is NOT stripped",
            checker.classify_verdict(body) == "not-clean",
        )

    # A LIVE verdict phrased with the same "posted <ts>, verdict **X**"
    # vocabulary, outside parens, is NOT erased -- the same adversarial
    # direction as the #1762 round-1/round-2 regression tests for
    # _SHA_CITATION above.
    live_posted_verdict = (
        "This review was posted 2026-08-30T05:22:14Z, verdict "
        "**Needs more work** because the null check is still missing."
    )
    check(
        "an unparenthesized live 'posted <ts>, verdict' statement is NOT erased",
        checker.classify_verdict(live_posted_verdict) == "not-clean",
    )
    reraised_posted_verdict = (
        "The finding from round 1 was posted 2026-08-25T10:00:00Z, verdict "
        "**Needs more work** and is still present and unaddressed in this "
        "diff.\n\n### Verdict\n**Ready for merge**"
    )
    check(
        "a finding re-raised with 'posted <ts>, verdict' wording is NOT erased",
        checker.classify_verdict(reraised_posted_verdict) == "not-clean",
    )
    # Even a parenthesized citation is kept when the rest of the sentence
    # re-raises the cited verdict as still open.
    still_standing_citation = (
        "The prior verdict (posted 2026-08-30T05:22:14Z, verdict "
        "**Needs more work**) still stands.\n\n"
        "### Verdict\n**Ready for merge**"
    )
    check(
        "a parenthesized verdict citation re-raised as still standing is NOT erased",
        checker.classify_verdict(still_standing_citation) == "not-clean",
    )

    # A negated resolution is a live not-clean statement: the negator sits
    # before the past-state marker, where the suffix scan cannot see it.
    negated_resolution = (
        "### Verdict\nNone of the earlier blocking findings were resolved."
        "\n\nDo not merge."
    )
    check(
        "a negated resolution of earlier blocking findings stays not-clean",
        checker.classify_verdict(negated_resolution) == "not-clean",
    )
    negated_prior = (
        "### Verdict\nNone of the prior blocking findings were resolved."
        "\n\nDo not merge."
    )
    check(
        "a negated resolution of prior blocking findings stays not-clean",
        checker.classify_verdict(negated_prior) == "not-clean",
    )
    for past_word in ("prior", "earlier", "previously", "round-1"):
        negated_short = (
            f"### Verdict\nNo {past_word} blocking findings were resolved.\n\nDo not merge."
        )
        check(
            f"short negated resolution 'No {past_word} blocking... resolved' stays not-clean (#2688)",
            checker.classify_verdict(negated_short) == "not-clean"
            and checker._unresolved_finding_pattern(negated_short) is not None,
        )

    # Negative controls for #2688: non-resolution "No <past-state> blocking findings"
    # must still be exempted by NOT_CLEAN_NEGATION_PREFIX.
    for no_findings_body in (
        "### Verdict\nNo prior blocking findings remain.",
        "### Verdict\nNo prior blocking findings exist.",
        "### Verdict\nNo earlier blocking findings were found.",
        "### Verdict\nNo previously blocking findings.",
    ):
        check(
            f"non-resolution negator exempts: {no_findings_body!r} (#2688 control)",
            checker.classify_verdict(no_findings_body) == ""
            and checker._unresolved_finding_pattern(no_findings_body) is None,
        )
    # A negator anywhere earlier in the sentence blocks the resolved
    # reading, including a fronted clause that negates something else.
    # This is the deliberate over-flag the blunt rule costs: judging what
    # a negator scopes over is a parsing problem, and each lexical proxy
    # tried for it admitted a fresh FALSE CLEAN. A false not-clean stalls
    # a merge until a human looks; a false clean merges over a live
    # rejection.
    fronted_negator = (
        "### Verdict\n**Ready for merge** \u2014 with no new issues, both "
        "round-2 blocking findings (demo caption overclaim, missing "
        "tactics.qmd companion video) are resolved by this round's diff."
    )
    check(
        "a fronted negated clause over-flags, the safe direction",
        checker.classify_verdict(fronted_negator) == "not-clean",
    )
    # The same sentence with the negated clause TRAILING the mention is
    # unaffected, which is the common shape and the one this PR is for.
    trailing_negator = (
        "### Verdict\n**Ready for merge** \u2014 both round-2 blocking "
        "findings (demo caption overclaim, missing tactics.qmd companion "
        "video) are resolved by this round's diff, with no new issues "
        "introduced."
    )
    check(
        "a trailing no-new-issues clause still reads as resolved",
        checker.classify_verdict(trailing_negator) == "clean",
    )
    # A negator in a PRECEDING sentence is out of scope.
    prior_sentence_negator = (
        "### Verdict\n**Ready for merge.** No new issues were found. "
        "The previously blocking findings were resolved by this "
        "round's diff."
    )
    check(
        "a negator in a preceding sentence does not block the resolution",
        checker.classify_verdict(prior_sentence_negator) == "clean",
    )
    # The guard varies what sits BETWEEN the negator and the past-state
    # marker, not just two literal phrasings: a fixed glue whitelist
    # ("of the ...") let a count or modifier through, and a bounded word
    # run then let both a longer run and punctuation inside the negated
    # noun phrase through -- each classifying a negated resolution as
    # clean, the dangerous direction.
    for negation in ("None of the two earlier",
                     "None of the identified earlier",
                     "Not one of the prior",
                     "Neither of the prior",
                     "None of these previously",
                     "None of the several very recently identified earlier",
                     "Not even a single one of the earlier",
                     "Zero of the earlier",
                     "Hardly any of the earlier",
                     "None of the many previously-identified, "
                     "still-outstanding earlier",
                     "None of the (per the last review) earlier",
                     "None of the -- as flagged before -- earlier"):
        varied = (
            "### Verdict\n**Ready for merge.** " + negation
            + " blocking findings were resolved by this round's diff."
        )
        check(
            "a negated resolution reading '" + negation + "' stays not-clean",
            checker.classify_verdict(varied) == "not-clean",
        )
    # A preceding preposition does not exempt a negator. Testing the
    # negator's apparent grammatical role let a governor word prepended
    # to the guard's target phrasing through as clean, for every governor
    # tried -- and adding a required clause boundary did not close it,
    # since the boundary can sit inside the negated noun phrase.
    for governor in ("With", "Without", "Despite", "Besides", "Barring",
                     "Assuming", "Aside from", "Apart from", "Other than"):
        for tail in ("the previously",
                     "the recently reported, previously",
                     "the recently reported; previously",
                     "the following: previously",
                     "the reviewers' concerns, previously"):
            governed = (
                "### Verdict\n**Ready for merge.** " + governor
                + " none of " + tail
                + " blocking findings were resolved by this round's diff."
            )
            check(
                "a governed negator ('" + governor + "' / '" + tail
                + "') stays not-clean",
                checker.classify_verdict(governed) == "not-clean",
            )
    # Nor does a dot that is part of an ellipsis, a URL, or a path:
    # each would otherwise restart the sentence mid-clause and hide the
    # negator before it. The mention's own sentence is what the guard
    # scans, so anything that fakes a sentence end is a fail-open.
    # The whitespace-separated forms matter separately: locating the
    # preceding token by the nearest whitespace alone yields an EMPTY
    # token there, which passes the URL check and accepts the faked
    # sentence end.
    for interrupter in ("the...",
                        "the http://x.io/a.",
                        "the src/a.py.",
                        "the www.example.com.",
                        "the http://x.io/a .",
                        "the /etc/passwd .",
                        "the www.example.com .",
                        "the http://x.io/a\r.",
                        # An exotic whitespace INSIDE the URL must not
                        # end the token early and leave a bare word whose
                        # dot then reads as a real sentence end.
                        "the http://x.io/a\rx.",
                        "the http://x.io/a\vx.",
                        "the http://x.io/a\fx.",
                        "the http://x.io/a\xa0x."):
        faked_end = (
            "### Verdict\n**Ready for merge.** None of " + interrupter
            + " previously blocking finding is resolved."
        )
        check(
            "a faked sentence end ('" + interrupter
            + "') does not hide the negator",
            checker.classify_verdict(faked_end) == "not-clean",
        )
    # The sentence scan runs once per comment body, so it has to stay
    # linear in the body. Finding each candidate's preceding token by
    # slicing and splitting the whole prefix was quadratic, and a body at
    # GitHub's 65536-character comment cap took over five seconds.
    _cap_prefix = "### Verdict\n**Ready for merge.** "
    _cap_suffix = "None of the previously blocking finding is resolved."
    _cap_unit = "x. "
    _cap_body = _cap_prefix + _cap_unit * (
        (65536 - len(_cap_prefix) - len(_cap_suffix)) // len(_cap_unit)
    ) + _cap_suffix
    _cap_secs, _cap_verdict = best_of_three(
        checker.classify_verdict, _cap_body)
    # 2s, not 5s: the quadratic this guards against measured 4.4-4.8s on
    # this exact body, so a 5s bar caught it by 5-12% and would stop
    # catching it on a faster machine. The linear implementation
    # measures under 0.1s, so 2s still leaves more than an order of
    # magnitude of headroom.
    check(
        "a max-length many-sentence body scans linearly and correctly",
        _cap_verdict == "not-clean" and _cap_secs < 2,
    )
    # A faked sentence end was reintroduced twice by fixing one
    # whitespace shape and breaking another, so the shapes are swept
    # rather than enumerated one at a time: each URL-like token, each
    # exotic whitespace character, and each way of arranging them
    # against the punctuation, on BOTH routes that share the scan.
    _faked_end_failures = []
    # Includes characters str.isspace does NOT report (zero-width space,
    # joiners, BOM), which a tool inserts into a long URL to let it
    # soft-wrap, and which were neither skipped nor a token break.
    _gaps = [chr(_x) for _x in (0x0d, 0x0b, 0x0c, 0xa0, 0x200b, 0x200c,
                                0x200d, 0xfeff, 0x180e, 0x2028, 0x2029,
                                0x3000, 0x2000, 0x2009, 0x202f, 0x205f,
                                0x2060, 0xad, 0x200e, 0x200f)]
    for _token in ("http://x.io/a", "/etc/passwd", "www.example.com"):
        for _ws in _gaps:
            for _sep in ("", " ", _ws, " " + _ws, _ws + " ", _ws + "x",
                         " " + _ws + _ws, _ws + " " + _ws):
                _guard = (
                    "### Verdict\n**Ready for merge.** None of the "
                    + _token + _sep
                    + ". previously blocking finding is resolved."
                )
                _veto = (
                    "### Verdict\nThe finding remains unresolved "
                    + _token + _sep
                    + ". in response to it (posted "
                    "2026-08-30T12:00:00Z, verdict **Needs more work**)."
                )
                for _label, _body in (("guard", _guard), ("veto", _veto)):
                    if checker.classify_verdict(_body) != "not-clean":
                        _faked_end_failures.append(
                            _label + ":" + repr(_token + _sep)
                        )
    check(
        "no whitespace arrangement fakes a sentence end (%d checked)"
        % (3 * len(_gaps) * 8 * 2),
        not _faked_end_failures,
    )
    # The marker test must not read past the token's end: startswith
    # runs against the whole text, so a token ending in "www" glued to
    # the sentence's own period otherwise matched on that period and the
    # real sentence end was discarded as a URL.
    check(
        "a token ending in 'www' does not swallow the sentence's period",
        checker._sentence_start_before("a www. b") == 6,
    )
    www_boundary = (
        "### Verdict\n**Ready for merge.** No other findings remain in "
        "www. The previously blocking finding is resolved and confirmed "
        "passing."
    )
    check(
        "a bare 'www' before a sentence end does not force a not-clean",
        checker.classify_verdict(www_boundary) == "clean",
    )
    # The scan must stay linear when NO ascii break is present, since
    # both the backward per-candidate walk and the token slice extend to
    # the start of the text and grow with each candidate. Measured at
    # 5.4s for this body before the two forward pointers replaced them.
    _nbsp = chr(0xa0)
    _dense = ("word" + _nbsp) * 40000 + "." + _nbsp
    _dense_secs, _ = best_of_three(checker._sentence_start_before, _dense)
    check(
        "the sentence scan stays linear with no ascii break present",
        _dense_secs < 1,
    )
    # The citation veto shares the same sentence scan, so a faked
    # sentence end there hides a re-raise instead of a negator, and
    # strips a live not-clean citation into a body stating no verdict
    # at all.
    veto_faked_end = (
        "### Verdict\nThe finding remains unresolved http://x.io/a\rx. "
        "in response to it (posted 2026-08-30T12:00:00Z, verdict "
        "**Needs more work**)."
    )
    check(
        "a faked sentence end does not hide a re-raise from the veto",
        checker.classify_verdict(veto_faked_end) == "not-clean",
    )
    # An abbreviation dot does not restart the sentence, so a negator
    # before it stays in scope rather than being hidden.
    abbreviation_scope = (
        "### Verdict\n**Ready for merge.** None of the round-2 issues "
        "were addressed, e.g. the previously blocking findings were "
        "resolved by this round's diff."
    )
    check(
        "an abbreviation dot does not hide an earlier negator",
        checker.classify_verdict(abbreviation_scope) == "not-clean",
    )

    # Issue #2689: negators inside code spans or quotes must not be hidden
    # from the negated-resolution check by span blanking.
    for quote_label, span_str in (
        ("inline single backtick", "`None of the`"),
        ("inline double backtick", "``None of the``"),
        ("straight double quotes", '"None of the"'),
        ("curly double quotes", "\u201cNone of the\u201d"),
    ):
        masked_negation = (
            f"### Verdict\n**Ready for merge.** {span_str} previously blocking finding is resolved."
        )
        check(
            f"negator in {quote_label} prevents resolved exemption (#2689)",
            checker.classify_verdict(masked_negation) == "not-clean"
            and checker._unresolved_finding_pattern(masked_negation) is not None,
        )

    # Negative control for #2689: affirmative resolutions with unmasked or suffix-masked elements classify clean.
    for clean_label, clean_body in (
        ("unmasked resolution", "### Verdict\n**Ready for merge.** The previously blocking finding is resolved."),
        ("quoted filename in suffix", '### Verdict\n**Ready for merge.** The previously blocking finding in "foo.py" is resolved.'),
        ("code-span filename in suffix", "### Verdict\n**Ready for merge.** The previously blocking finding in `main.py` is resolved."),
        ("parenthesized code span in suffix", "### Verdict\n**Ready for merge.** Both round-2 blocking findings (`auth.py`, `token.py`) are resolved."),
    ):
        check(
            f"{clean_label} classifies clean (#2689 control)",
            checker.classify_verdict(clean_body) == "clean"
            and checker._unresolved_finding_pattern(clean_body) is None,
        )
    # Issue #2960: parenthesized asides in lead-in or method phrase that name
    # in-progress work or defect investigations must not classify clean.
    for label, aside_body in (
        ("investigation in lead-in aside", "### Verdict\n**Ready for merge.** The prior blocking crash (root cause under investigation) is resolved."),
        ("investigation in method aside", "### Verdict\n**Ready for merge.** The prior blocking finding is resolved by (patch applied, root cause still under investigation)."),
        ("in-progress in method aside", "### Verdict\n**Ready for merge.** The prior blocking finding is resolved by (a fix is in progress)."),
        ("critical error in method aside", "### Verdict\n**Ready for merge.** The prior blocking finding is resolved by (a critical error in the login flow)."),
        ("no fix in aside", "### Verdict\n**Ready for merge.** The prior blocking finding is resolved by (no fix merged)."),
        ("ignored in aside", "### Verdict\n**Ready for merge.** The prior blocking finding is resolved by (edge case ignored)."),
        ("omitted in aside", "### Verdict\n**Ready for merge.** The prior blocking finding is resolved by (some inputs omitted)."),
        ("skipped in aside", "### Verdict\n**Ready for merge.** The prior blocking finding is resolved by (validation skipped for now)."),
        ("zero in aside", "### Verdict\n**Ready for merge.** The prior blocking finding is resolved by (zero test coverage)."),
    ):
        check(
            f"{label} stays not-clean (#2960)",
            checker.classify_verdict(aside_body) == "not-clean"
            and checker._unresolved_finding_pattern(aside_body) is not None,
        )

    # disjoint: an overlapping `(` was exponential backtracking (51s) on a
    # failing enumeration. Probed on _is_resolved_blocking_mention directly:
    # classify_verdict short-circuits on the leading "Needs more work"
    # before reaching this path, so a whole-body probe passes even on the
    # buggy pattern.
    enumeration_scan = (
        "### Verdict\nNeeds more work: the previously blocking items "
        + "(1) " * 24
        + "are still broken"
    )
    _blocking = re.search(r"\bblocking\b", enumeration_scan, re.IGNORECASE)
    _t0 = time.time()
    _exempted = checker._is_resolved_blocking_mention(
        enumeration_scan, _blocking
    )
    check(
        "a failing enumeration aside neither hangs nor exempts the mention",
        _exempted is False and time.time() - _t0 < 5,
    )

    # The filter guards THREE match loops, and two of them had no test at all:
    # deleting the guard in classify_verdict's clean loop, or in
    # _unresolved_finding_pattern, left the suite green. Both are reachable and
    # both change behaviour, so each gets its own body and its own control
    # (memories/mistake-patterns.md Pattern 15).
    quoted_clean_verdict = (
        "The reviewer wrote @@Verdict: Ready for merge@@ in the template.\n"
    ).replace("@", B)
    check(
        "a quoted clean verdict does not count as stating one (#2449)",
        checker.classify_verdict(quoted_clean_verdict) == "",
    )

    quoted_finding_label = (
        "## Verdict: Ready for merge\n\n"
        "The template line @@**Location:** a.py:1@@ is quoted.\n"
    ).replace("@", B)
    check(
        "a quoted finding label is not an unresolved finding (#2449)",
        checker._unresolved_finding_pattern(quoted_finding_label) is None,
    )

    # An oversized line is left unmasked, so the checker behaves exactly as
    # origin/main does on it -- over-flagging, the safe direction. Guarded
    # because the alternative (masking it) is the fail-open direction, and
    # because the bound exists for a measured quadratic cost.
    over = (
        "## Verdict: Ready for merge\n\n"
        + "x" * (checker._MAX_MASKED_LINE + 1)
        + " @@Needs more work@@\n"
    ).replace("@", B)
    under = (
        "## Verdict: Ready for merge\n\n"
        + "x" * (checker._MAX_MASKED_LINE - 40)
        + " @@Needs more work@@\n"
    ).replace("@", B)
    check(
        "a line over the mask bound is not masked, so it still counts (#2449)",
        checker.classify_verdict(over) == "not-clean",
    )
    check(
        "the same line under the bound is masked (the bound discriminates)",
        checker.classify_verdict(under) == "clean",
    )

    # Test resolved blocking mentions in verdict sections
    resolved_round2 = (
        "### Verdict\n"
        "**Ready for merge** \u2014 both round-2 blocking findings "
        "(demo caption overclaim, missing tactics.qmd companion video) "
        "are resolved by this round's diff, with no new issues introduced."
    )
    check(
        "resolved round-N blocking findings in verdict section classifies clean",
        checker.classify_verdict(resolved_round2) == "clean",
    )
    check(
        "resolved round-N blocking findings does not trigger unresolved finding pattern",
        checker._unresolved_finding_pattern(resolved_round2) is None,
    )

    # match_is_cited is the whole filter, so it is tested directly.
    check("match_is_cited: empty range is never cited",
          not checker.match_is_cited(bytearray(b"\x01\x01"), 1, 1))
    check("match_is_cited: fully covered range is cited",
          checker.match_is_cited(bytearray(b"\x01\x01\x01"), 0, 3))
    check("match_is_cited: partly covered range is NOT cited",
          not checker.match_is_cited(bytearray(b"\x01\x00\x01"), 0, 3))

    # Neutering control. The filter is the only behaviour change, so disabling
    # it must flip the fix and nothing else; a test that still passes with the
    # guarded branch gone guards nothing (memories/mistake-patterns.md #15).
    _real_filter = checker.match_is_cited
    try:
        checker.match_is_cited = lambda mask, start, end: False
        neutered_fix = checker.classify_verdict(real_2431_citation)
        neutered_straddle = checker.classify_verdict(straddling)
    finally:
        checker.match_is_cited = _real_filter
    check(
        "control: disabling the citation filter flips the fix (discriminates)",
        neutered_fix == "not-clean",
    )
    check(
        "control: disabling it does NOT change the straddling case (isolates)",
        neutered_straddle == "not-clean",
    )
    _real_filter2 = checker.match_is_cited
    try:
        checker.match_is_cited = lambda mask, start, end: False
        neutered_clean_loop = checker.classify_verdict(quoted_clean_verdict)
        neutered_finding = checker._unresolved_finding_pattern(quoted_finding_label)
    finally:
        checker.match_is_cited = _real_filter2
    check(
        "control: the clean loop's guard discriminates (#2449)",
        neutered_clean_loop == "clean",
    )
    check(
        "control: _unresolved_finding_pattern's guard discriminates (#2449)",
        neutered_finding is not None,
    )

    # Structured Review JSON parsing tests
    struct_clean = """
## Review Summary
Looks great!

Reviewed-Commit: 3a7b9c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b

<!-- review-data:
{
  "schema_version": "1.0",
  "reviewer": "Claude",
  "commit_sha": "3a7b9c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b",
  "verdict": "CLEAN",
  "findings": []
}
-->
"""
    data = checker.extract_structured_review(struct_clean)
    check("extract_structured_review: extracts valid comment payload", data is not None and data.get("verdict") == "CLEAN")
    check("classify_verdict: structured clean review returns clean", checker.classify_verdict(struct_clean) == "clean")
    # The payload's self-declared `reviewer` must NOT confer identity: it is
    # body text the reviewer writes about itself, and two comments from the one
    # `github-actions[bot]` login naming different reviewers otherwise satisfied
    # `--quorum 2`, which shared/workflow/fully-clean.md makes the normal
    # invocation. #2308: approval authority comes from author identity.
    check("_reviewer_identity: a payload's reviewer field does not override the login", checker._reviewer_identity(struct_clean, author="github-actions[bot]") == "github-actions[bot]")
    check("_reviewer_identity: does not escalate unauthenticated member comment to bot identity", checker._reviewer_identity(struct_clean, author="human_member") == "human_member")
    check("_reviewer_identity: agent marker takes precedence over structured reviewer field", checker._reviewer_identity("**claude finished review**\n" + struct_clean.replace('"Claude"', '"adversarial-reviewer"'), author="github-actions[bot]") == "Claude")
    check("_unresolved_finding_pattern: clean structured review has no findings", checker._unresolved_finding_pattern(struct_clean) is None)
    check("_is_structured_review_body: structured review is recognized as structured body", checker._is_structured_review_body(struct_clean))
    check("_is_structured_review_body: casual mention of JSON without heading/fingerprint is NOT structured body", not checker._is_structured_review_body("Here is the JSON format:\n<!-- review-data: {\"verdict\":\"CLEAN\"} -->"))
    check(
        "_is_structured_review_body: single-line double-backtick span quoting report headings is NOT structured body (#2525)",
        not checker._is_structured_review_body(
            "Discussion of format:\n``## Verdict``\n``Reviewed-Commit: 3a7b9c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b``\nCasual prose."
        ),
    )
    check(
        "_is_structured_review_body: standard fenced block quoting report headings is NOT structured body (#2525)",
        not checker._is_structured_review_body(
            "Discussion of format:\n```\n## Verdict\nReviewed-Commit: 3a7b9c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b\n```\nCasual prose."
        ),
    )
    check(
        "_is_structured_review_body: multi-line double-backtick span quoting report headings is NOT structured body (#2525)",
        not checker._is_structured_review_body(
            "Ready for merge -- this all looks good to me, thanks!\n\n"
            "For reference, our report template looks like this:\n\n"
            "`` \n"
            "### Verdict\n"
            "All clear\n"
            "Reviewed-Commit: 3a7b9c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b\n"
            "``\n"
        ),
    )
    check(
        "_is_structured_review_body: stray unclosed backtick in prose does NOT hide genuine headings (#2525)",
        checker._is_structured_review_body(
            "Here is some commentary with a stray ` backtick.\nMore prose.\n\n## Verdict\n\nReviewed-Commit: 3a7b9c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b\nClean"
        ),
    )
    check(
        "_is_structured_review_body: stray unclosed backtick without blank line does NOT hide genuine headings (#2525)",
        checker._is_structured_review_body(
            "Commentary with stray ` single backtick on line 1\n### Verdict\nClean\nReviewed-Commit: 3a7b9c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b\nClosing ` on line 4"
        ),
    )
    check(
        "_is_structured_review_body: stray unclosed double-backtick in prose does NOT hide genuine headings (#2525)",
        checker._is_structured_review_body(
            "Here is some commentary with a stray `` double backtick.\nMore prose.\n\n## Verdict\n\nReviewed-Commit: 3a7b9c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b\nClean"
        ),
    )
    check(
        "_is_structured_review_body: stray unclosed double-backtick without blank line does NOT hide genuine headings (#2525)",
        checker._is_structured_review_body(
            "Commentary with stray `` double backtick on line 1\n### Verdict\nClean\nReviewed-Commit: 3a7b9c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b\nMore prose"
        ),
    )
    check(
        "_is_structured_review_body: stray unclosed double-backtick across fence does NOT hide genuine headings (#2525)",
        checker._is_structured_review_body(
            "Commentary with stray `` double backtick on line 1\n```python\ndef foo(): pass\n```\n### Verdict\nClean\nReviewed-Commit: 3a7b9c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b\nClosing `` on line 6"
        ),
    )
    check(
        "_is_structured_review_body: fenced block preceding heading does NOT shift containment offsets (#2525)",
        checker._is_structured_review_body(
            "```\nthis is a seventy character fenced block that takes up some space in body\n```\nSome prose with ``two backtick span`` here.\n\n### Verdict\nClean\n\nReviewed-Commit: 3a7b9c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b\n"
        ),
    )
    check(
        "_is_structured_review_body: agy numbered headings with header commit ref is structured body (#4425)",
        checker._is_structured_review_body(
            "## Cross-harness review of efbd6130\n\n"
            "### 2. Blocking Defects\nNo blocking defects remain.\n\n"
            "### 3. Non-Blocking Findings\n1. Note.\n\n"
            "Verdict: Ready for merge\n"
        ),
    )
    check(
        "_is_structured_review_body: numbered headings with (1) / [2] and Reviewed-Commit is structured body (#4425)",
        checker._is_structured_review_body(
            "### (1) Blocking findings\nNone.\n\n"
            "### [2] Non-blocking findings\nNone.\n\n"
            "Verdict: Ready for merge\n\n"
            "Reviewed-Commit: 3a7b9c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b\n"
        ),
    )
    check(
        "_is_structured_review_body: Actionable Defects and Critical Findings are recognized (#4425)",
        checker._is_structured_review_body(
            "### 2. Actionable Defects\nNone.\n\n"
            "Verdict: Ready for merge\n\n"
            "Reviewed-Commit: 3a7b9c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b\n"
        ) and checker._is_structured_review_body(
            "### 1. Critical Findings\nNone.\n\n"
            "Verdict: Ready for merge\n\n"
            "Reviewed-Commit: 3a7b9c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b\n"
        ) and checker._is_structured_review_body(
            "### 3. Detailed Defects\nNone.\n\n"
            "Verdict: Ready for merge\n\n"
            "Reviewed-Commit: 3a7b9c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b\n"
        ),
    )
    check(
        "_is_structured_review_body: non-review headers with numbers or prepositions do not qualify as commit fingerprints (#4425 control)",
        not checker._is_structured_review_body(
            "## Discussion of 1234567\n\n"
            "### Summary\nI looked at this.\n\n"
            "Verdict: Ready for merge\n"
        ) and not checker._is_structured_review_body(
            "### 1 of 1000000\n\n"
            "### Summary\nAll good.\n\n"
            "Verdict: Ready for merge\n"
        ) and not checker._is_structured_review_body(
            "## End of 2026101\n\n"
            "### Summary\nDone.\n\n"
            "Verdict: Ready for merge\n"
        ) and not checker._HEADER_COMMIT_RE.search("## Discussion of 1234567")
        and not checker._HEADER_COMMIT_RE.search("### 1 of 1000000")
        and not checker._HEADER_COMMIT_RE.search("## End of 2026101"),
    )
    check(
        "_is_structured_review_body: numbered headings without any fingerprint is NOT structured body (#4425 control)",
        not checker._is_structured_review_body(
            "### 2. Blocking Defects\nNo blocking defects remain.\n\n"
            "### 3. Non-Blocking Findings\n1. Note.\n\n"
            "Verdict: Ready for merge\n"
        ),
    )

    # Conflicting representations: prose says Needs work with findings, but JSON says CLEAN.
    conflicting_body = """
### Findings
1. [Defect] SQL injection in auth handler.

### Verdict: Needs more work

<!-- review-data:
{
  "schema_version": "1.0",
  "reviewer": "Claude",
  "verdict": "CLEAN",
  "findings": []
}
-->
"""
    #
    # Both `classify_verdict` and `_unresolved_finding_pattern` now trust a
    # schema_version-carrying CLEAN payload with confirmed-empty `findings`
    # directly, and skip their respective prose scans for the comment
    # entirely (ai-config#3054's payload-first classification). This body's
    # payload IS exactly that shape, so both now read clean/no-finding --
    # a deliberate change from the pre-#3054 behaviour pinned below, made
    # because the #3054 issue thread names this exact "well-formed CLEAN
    # payload contradicted by informal prose" shape (there via #2945, #2736,
    # #3307, #2452, #1690, #2523) as the false positive the new rule exists
    # to subsume. A well-formed CLEAN payload contradicted by its own
    # comment's prose is trusted at face value now (the payload itself is
    # internally consistent: CLEAN with empty findings); the trust boundary moved to
    # "is the payload well-formed" rather than "does the prose agree with
    # it".
    check("classify_verdict: a schema_version CLEAN payload with empty findings decides directly, even over contradicting prose (#3054)",
          checker.classify_verdict(conflicting_body) == "clean")
    check("_unresolved_finding_pattern: a schema_version CLEAN payload with empty findings decides directly too, even over contradicting prose (#3054)",
          checker._unresolved_finding_pattern(conflicting_body) is None)

    # --- ai-config#3054: payload-first classification, six required cases ---
    #
    # A well-formed review-data payload (schema_version present) with an
    # exact CLEAN or NOT_CLEAN verdict decides directly, and the prose
    # phrase scan never runs for that comment. CLEAN with a non-empty
    # findings list is NOT trusted and is treated as blocking by payload_is_blocking.

    # (1) CLEAN payload + prose mentioning a retrospectively-resolved
    # "blocking" phrase -> clean. This is the live shape measured on
    # Lacaedemon/sparta#1553's 2026-09-08T23:13:27Z review: the phrase scan
    # matched "blocking" inside "the one blocking finding from the prior
    # review round ... has been fixed", a purely retrospective mention.
    sparta_1553_shaped = (
        "**Claude finished review**\n\n"
        "No new findings. The prior round's sole blocking finding has been "
        "fixed by this commit, and no other issue surfaces in the changed "
        "lines.\n\n"
        "### Verdict\n"
        "**Ready for merge** -- the one blocking finding from the prior "
        "review round has been fixed exactly as requested.\n\n"
        "<!-- review-data:\n"
        '{"schema_version": "1.1", "reviewer": "claude", "verdict": "CLEAN", '
        '"findings": []}\n'
        "-->\n"
    )
    check("(1) classify_verdict: CLEAN payload + retrospective 'blocking' prose reads clean (sparta#1553 shape)",
          checker.classify_verdict(sparta_1553_shaped) == "clean")
    check("(1) _unresolved_finding_pattern: CLEAN payload + retrospective 'blocking' prose reads no-finding (sparta#1553 shape)",
          checker._unresolved_finding_pattern(sparta_1553_shaped) is None)

    # (2) NOT_CLEAN payload + prose that would otherwise phrase-clear
    # ("Ready for merge") -> not clean. The payload's own NOT_CLEAN wins even
    # though the prose alone would have scored clean.
    not_clean_payload_clean_prose = (
        "### Verdict\nReady for merge\n\n"
        "<!-- review-data:\n"
        '{"schema_version": "1.0", "reviewer": "claude", "verdict": '
        '"NOT_CLEAN", "findings": [{"file": "a.py", "message": "real bug"}]}\n'
        "-->\n"
    )
    check("(2) classify_verdict: NOT_CLEAN payload overrides clean-reading prose",
          checker.classify_verdict(not_clean_payload_clean_prose) == "not-clean")
    check("(2) _unresolved_finding_pattern: NOT_CLEAN payload's own finding is reported despite clean-reading prose",
          checker._unresolved_finding_pattern(not_clean_payload_clean_prose) is not None)

    # (3) A payload inside a blockquote (e.g. a GitHub "Quote reply") sits
    # behind a `> ` marker, is not read as authoritative, and the REAL
    # verdict -- an actual "Needs more work" heading -- decides instead.
    blockquoted_payload = (
        "### Verdict\nNeeds more work\n\n"
        "> Quoting an earlier round for reference:\n"
        "> <!-- review-data: "
        '{"schema_version": "1.0", "verdict": "CLEAN", "findings": []} -->\n'
    )
    check("(3) extract_structured_review: a blockquoted payload is not read",
          checker.extract_structured_review(blockquoted_payload) is None)
    check("(3) classify_verdict: blockquoted payload ignored, real 'Needs more work' verdict decides -> not clean",
          checker.classify_verdict(blockquoted_payload) == "not-clean")

    # (4) A payload inside a fenced code block is ignored (already covered by
    # extract_structured_review's own fence masking); the real verdict below
    # the fence decides.
    fenced_payload = (
        "Example of the format:\n```\n<!-- review-data: "
        '{"schema_version": "1.0", "verdict": "CLEAN", "findings": []} -->\n'
        "```\n\n### Verdict\nNeeds more work\n"
    )
    check("(4) extract_structured_review: a fenced payload is ignored",
          checker.extract_structured_review(fenced_payload) is None)
    check("(4) classify_verdict: fenced payload ignored, real 'Needs more work' verdict decides -> not clean",
          checker.classify_verdict(fenced_payload) == "not-clean")

    # (5) CLEAN with a non-empty findings list is not trusted: it must not
    # simply read "clean" -- it falls through to the pre-#3054 behaviour
    # (payload_is_blocking already treats a non-empty findings list as
    # blocking regardless of the stated verdict), so it stays not-clean even
    # though the prose alone reads as a clean sign-off.
    clean_verdict_nonempty_findings = (
        "### Verdict\nReady for merge\n\n"
        "<!-- review-data:\n"
        '{"schema_version": "1.0", "reviewer": "claude", "verdict": "CLEAN", '
        '"findings": [{"file": "a.py", "message": "still broken"}]}\n'
        "-->\n"
    )
    check("(5) classify_verdict: CLEAN with non-empty findings is not trusted, stays not-clean",
          checker.classify_verdict(clean_verdict_nonempty_findings) == "not-clean")
    check("(5) _unresolved_finding_pattern: CLEAN with non-empty findings still reports the finding",
          checker._unresolved_finding_pattern(clean_verdict_nonempty_findings) is not None)

    # (6) A `-->` inside a JSON string value must not truncate the payload.
    # The old single-regex capture (`\{[\s\S]*?\}\s*-->`) stopped at the
    # FIRST `} -->` substring found anywhere, including inside a quoted
    # string -- json.JSONDecoder().raw_decode respects string escaping the
    # whole way through, so this parses as one well-formed object.
    arrow_in_string_payload = (
        "### Verdict\nReady for merge\n\n"
        "<!-- review-data: "
        '{"schema_version": "1.0", "reviewer": "claude", "verdict": "CLEAN", '
        '"findings": [], "note": "see the diagram: a } --> b"} -->\n'
    )
    parsed_arrow_payload = checker.extract_structured_review(arrow_in_string_payload)
    check("(6) extract_structured_review: a literal '} -->' inside a JSON string does not truncate the payload",
          parsed_arrow_payload is not None
          and parsed_arrow_payload.get("verdict") == "CLEAN"
          and parsed_arrow_payload.get("note") == "see the diagram: a } --> b")
    check("(6) classify_verdict: the correctly-parsed payload (not a truncated fragment) decides clean",
          checker.classify_verdict(arrow_in_string_payload) == "clean")

    # The exact real-world body from Lacaedemon/sparta#1553's
    # 2026-09-08T23:13:27Z review (fetched verbatim via the GitHub API),
    # reproducing the live false positive end to end: the OLD checker
    # (pre-#3054, pinned as a plain string here since the module itself has
    # since changed) matched the bare-rejection alternation on "blocking" in
    # "the one blocking finding from the prior review round ... has been
    # fixed", scoring this comment not-clean despite its
    # `"verdict": "CLEAN", "findings": []` payload. The fix trusts the
    # payload instead.
    sparta_1553_real_body = (
        "**Claude finished review** -- [View run]"
        "(https://github.com/Lacaedemon/sparta/actions/runs/34289512907)\n\n"
        "---\n\n"
        "Everything checks out. The fix is exactly what the prior round "
        "requested, correctly formatted, and consistent with the "
        "already-reviewed `defect_exemptions` content.\n\n"
        "No new findings. The prior round's sole blocking finding is "
        "resolved by this commit, and no other issue surfaces in the "
        "changed lines.\n\n"
        "### Verdict\n"
        "**Ready for merge** -- the one blocking finding from the prior "
        "review round (https://github.com/Lacaedemon/sparta/pull/1553, "
        "summary posted 2026-09-08T22:57:15Z, commit "
        "`bbfc7ebaa38d68c3dbb203ac0b0108b0eb91346d`) has been fixed exactly "
        "as requested: `demos/demo.1544.json` now uses `input` instead of "
        "`skip`, so CI will compute and print its own defect-scan verdicts "
        "for the clip this PR's argument depends on. No new issues "
        "found.\n\n"
        "<details>\n<summary>Structured Review Data (JSON)</summary>\n\n"
        "<!-- review-data:\n"
        "{\n"
        '  "schema_version": "1.1",\n'
        '  "reviewer": "claude",\n'
        '  "commit_sha": "b98e3ddf2c64abebadfc71addb27a43f603b97a8",\n'
        '  "verdict": "CLEAN",\n'
        '  "findings": []\n'
        "}\n"
        "-->\n\n"
        "</details>\n\n"
        "Reviewed commit: e099d5a20804da170652c5b9a5b4c8ef3c0ef460\n"
    )
    check("sparta#1553 real body: classify_verdict reads clean (measured live false positive, fixed)",
          checker.classify_verdict(sparta_1553_real_body) == "clean")
    check("sparta#1553 real body: _unresolved_finding_pattern reports no finding (measured live false positive, fixed)",
          checker._unresolved_finding_pattern(sparta_1553_real_body) is None)

    # check_latest_verdict adds a NOTE line when the payload -- not the prose
    # scan -- decided an item's verdict, so a reader can see the phrase scan
    # never ran rather than inferring it from a clean scan line.
    # ai-config#3285: three refused commits ask whether the loop can end.
    def _refused(sha, when, verdict="NOT_CLEAN"):
        return ("COMMENT", when, "## OpenCode review\n\n<!-- review-data:\n" + json.dumps(
            {"schema_version": "1.1", "reviewer": "opencode", "commit_sha": sha, "verdict": verdict,
             "findings": [] if verdict == "CLEAN" else [{"file": "a.py", "line": 1, "message": "m"}]})
            + "\n-->", "", "", "github-actions[bot]")

    _rounds = [_refused(c * 40, f"2026-12-2{i}T00:00:00Z") for i, c in enumerate("abc")]
    for _label, _items, _want in (
        ("three refused commits", _rounds, True),
        ("two refused commits", _rounds[:2], False),
        ("one commit refused three times", [_refused("a" * 40, f"2026-12-2{i}T00:00:00Z") for i in range(3)], False),
        # No verdict line, so only the listed finding refuses the round.
        ("three reviews with findings and no verdict",
         [("REVIEW", w, "**Claude finished review**\n\n### Findings\n\n- **[a.py:3](x)** drops the last row.",
           c * 40, "COMMENTED", "claude[bot]") for c, (_, w, *_rest) in zip("abc", _rounds)], True),
        ("three refused, then a clean one", _rounds + [_refused("d" * 40, "2026-12-27T00:00:00Z", "CLEAN")], False),
    ):
        _notes = checker.check_latest_verdict(_items)[1]
        check(f"rounds note (#3285): {_label}: {_want}",
              any("NOTE: reviews refused 3 commits" in n and "aaaaaaa, bbbbbbb, ccccccc" in n for n in _notes) == _want
              and (_want or not any("reviews refused" in n for n in _notes)))
    payload_decided_items = [
        ("comment", "2026-09-08T23:13:27Z", sparta_1553_shaped, "", "COMMENT", "claude[bot]"),
    ]
    ok, notes = checker.check_latest_verdict(payload_decided_items)
    check("check_latest_verdict: reports a NOTE when the verdict came from the payload (#3054)",
          ok and any("came from its review-data payload" in n for n in notes))

    # The NOT_CLEAN half of the same NOTE. This was the case that used to be
    # silently dropped: a blocking payload makes _unresolved_finding_pattern
    # return its "structured blocking verdict" string, and the NOTE block was
    # gated on that pattern being empty (review finding, PR #3359).
    not_clean_payload_body = (
        "**Claude finished review**\n\n"
        "### Verdict\n**Needs more work**\n\n"
        "<!-- review-data:\n"
        "{\n"
        '  "schema_version": "1.1",\n'
        '  "reviewer": "claude",\n'
        '  "commit_sha": "0123456789abcdef0123456789abcdef01234567",\n'
        '  "verdict": "NOT_CLEAN",\n'
        '  "findings": [{"severity": "blocker", "title": "x"}]\n'
        "}\n"
        "-->\n"
    )
    not_clean_items = [
        ("comment", "2026-09-09T00:00:00Z", not_clean_payload_body, "", "COMMENT", "claude[bot]"),
    ]
    ok_nc, notes_nc = checker.check_latest_verdict(not_clean_items)
    check("check_latest_verdict: reports the payload NOTE for a NOT_CLEAN payload too, and stays not clean (#3359)",
          (not ok_nc) and any("came from its review-data payload" in n for n in notes_nc))

    # Review finding on PR #3359: the payload-first fast path must recognize
    # every CLEAN_VERDICTS/NOT_CLEAN_VERDICTS synonym this file already
    # treats as equivalent (READY_FOR_MERGE, APPROVED, NEEDS_WORK, BLOCKED,
    # ...), not just the literal strings "CLEAN"/"NOT_CLEAN" -- reusing
    # payload_is_clean/payload_is_blocking rather than a hand-rolled string
    # comparison is what buys this for free. Reproduces the reviewer's
    # concrete repro: a schema_version payload spelled "READY_FOR_MERGE"
    # combined with retrospective "blocking" prose.
    synonym_verdict_shaped = (
        "### Verdict\n"
        "**Ready for merge** -- the one blocking finding from the prior "
        "review round has been fixed.\n\n"
        "<!-- review-data:\n"
        '{"schema_version": "1.0", "verdict": "READY_FOR_MERGE", '
        '"findings": []}\n'
        "-->\n"
    )
    check("classify_verdict: a CLEAN_VERDICTS synonym (READY_FOR_MERGE) fast-paths too, not just the literal 'CLEAN' string (PR #3359 finding)",
          checker.classify_verdict(synonym_verdict_shaped) == "clean")
    check("_unresolved_finding_pattern: a CLEAN_VERDICTS synonym (READY_FOR_MERGE) fast-paths too (PR #3359 finding)",
          checker._unresolved_finding_pattern(synonym_verdict_shaped) is None)

    struct_not_clean = """
## Review Summary
Found defects.

<!-- review-data:
{
  "schema_version": "1.0",
  "reviewer": "Codex",
  "commit_sha": "3a7b9c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b",
  "verdict": "NOT_CLEAN",
  "findings": [
    {
      "file": "scripts/check-pr-fully-clean.py",
      "line": 42,
      "message": "Null pointer on empty input"
    }
  ]
}
-->
"""
    check("classify_verdict: structured not-clean review returns not-clean", checker.classify_verdict(struct_not_clean) == "not-clean")
    check("_reviewer_identity: a not-clean payload's reviewer field does not override the login", checker._reviewer_identity(struct_not_clean, author="github-actions[bot]") == "github-actions[bot]")
    check("_unresolved_finding_pattern: not-clean structured review returns finding pattern", checker._unresolved_finding_pattern(struct_not_clean) is not None)

    # Findings override clean verdict in structured JSON
    struct_clean_with_findings = """
<!-- review-data:
{
  "verdict": "CLEAN",
  "findings": [{"file": "foo.py", "message": "Bug"}]
}
-->
"""
    check("classify_verdict: structured review with findings classifies not-clean despite CLEAN verdict", checker.classify_verdict(struct_clean_with_findings) == "not-clean")

    # Details tag format
    struct_details = """
<details>
<summary>Structured Review Data</summary>

```json
{
  "schema_version": "1.0",
  "reviewer": "OpenCode",
  "commit_sha": "abc1234567890abcdef1234567890abcdef12345",
  "verdict": "Ready for merge",
  "findings": []
}
```
</details>
"""
    # The <details>-plus-JSON-fence form is deliberately NOT read. The pattern
    # that reached it spanned arbitrary distance and skipped the fence mask, so
    # a reviewer collapsing an earlier round's payload for reference minted a
    # blocking finding no ARD round could discharge (the #2482 class).
    check("extract_structured_review: ignores JSON inside a <details> block", checker.extract_structured_review(struct_details) is None)
    check("classify_verdict: <details> JSON does not supply a clean verdict", checker.classify_verdict(struct_details) != "clean")
    check("_reviewer_identity: <details> JSON does not supply reviewer identity", checker._reviewer_identity(struct_details, author="github-actions[bot]") != "OpenCode")

    struct_details_quoted_blocker = """
<details><summary>Previous round, for reference</summary>

```json
{"verdict": "NOT_CLEAN", "findings": [{"file": "a.py", "message": "example"}]}
```

</details>

### Verdict: Ready for merge
"""
    check("classify_verdict: collapsed earlier payload does not veto a clean verdict", checker.classify_verdict(struct_details_quoted_blocker) == "clean")
    check("_unresolved_finding_pattern: collapsed earlier payload mints no finding", checker._unresolved_finding_pattern(struct_details_quoted_blocker) is None)

    # --- Regression tests for the post-merge adversarial review of #2736 ---

    # F1: the mandated Claude Code disclosure footer must NOT confer reviewer
    # identity. CLAUDE.md requires it on EVERY agent-posted comment -- claims,
    # status updates, replies -- so admitting it made each of those a
    # quorum-eligible automated review, superseding a real bot verdict and
    # satisfying quorum on a PR with no automated review at all. #2308's
    # invariant: approval authority comes from author identity, never body text.
    disclosure_footer = "_Posted by Claude Code (AI agent) --- not written by a human._"
    owner_comment = "- Ready for merge.\n\n" + disclosure_footer
    check("_detect_review_agent: Claude disclosure footer is not an agent marker",
          checker._detect_review_agent(owner_comment) is None)
    check("_reviewer_identity: disclosure footer falls back to the login",
          checker._reviewer_identity(owner_comment, author="d-morrison") == "d-morrison")
    check("is_non_review_notice: a skip notice carrying the footer is still excluded",
          checker.is_non_review_notice(
              "Claude Review Dispatched: usage limit reached.\n\n" + disclosure_footer) is True)
    check("REVIEW_AGENT_MARKERS: every entry still contains a REVIEW_BODY_MARKERS entry",
          all(any(b in k for b in checker.REVIEW_BODY_MARKERS)
              for k in checker.REVIEW_AGENT_MARKERS))

    # F2: the LAST valid payload wins. The persona template a reviewer may quote
    # hardcodes "verdict": "CLEAN", and the authoritative payload comes last --
    # so first-match-wins let a NOT_CLEAN review score clean.
    struct_template_then_real = (
        '**Claude finished** review\n\n'
        'The template reads <!-- review-data: {"verdict": "CLEAN", "findings": []} --> '
        'and you append your own.\n\n'
        '### Verdict: Needs more work\n\n'
        'Reviewed-Commit: 3a7b9c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b\n\n'
        '<!-- review-data: {"verdict": "NOT_CLEAN", '
        '"findings": [{"file": "a.py", "message": "real"}]} -->'
    )
    check("extract_structured_review: the last valid payload wins over a quoted template",
          (checker.extract_structured_review(struct_template_then_real) or {}).get("verdict")
          == "NOT_CLEAN")
    check("classify_verdict: a quoted CLEAN template cannot mask the real NOT_CLEAN payload",
          checker.classify_verdict(struct_template_then_real) == "not-clean")
    check("_unresolved_finding_pattern: reports the real payload's finding",
          checker._unresolved_finding_pattern(struct_template_then_real)
          == "structured finding in a.py: real")

    # F3: fences were masked, code spans and indented blocks were not -- so a
    # comment merely mentioning the format scored as a clean review at HEAD.
    span_struct = ('Re 3a7b9c1d: the schema is `<!-- review-data: '
                   '{"verdict": "CLEAN", "findings": []} -->` appended after the fingerprint.')
    check("extract_structured_review: ignores a payload inside an inline code span",
          checker.extract_structured_review(span_struct) is None)
    indented_struct = ('Example:\n\n    <!-- review-data: '
                       '{"verdict": "CLEAN", "findings": []} -->\n\ndone.')
    check("extract_structured_review: ignores a payload inside an indented code block",
          checker.extract_structured_review(indented_struct) is None)

    # The structured `commit_sha` term IS present in `is_sha_match`, and is
    # live -- see the escaped-sha case below, which is the ONLY test that
    # catches its deletion.  These three do not: each payload's sha appears
    # verbatim in the body, so `sha_short in body_lower` decides them and they
    # stay green with the structured term removed.  They pin the ordinary
    # behaviour (a prefix of HEAD matches, a different sha does not, and fewer
    # than 7 characters does not); the escaped case pins the term itself.
    prefix_sha = "3a7b9c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b"

    def _prefix_payload(sha_value):
        return {
            "comments": [
                {
                    "author": {"login": "claude[bot]"},
                    "createdAt": "2026-08-30T20:00:00Z",
                    "authorAssociation": "NONE",
                    "body": ('### Verdict: Ready for merge\n\n'
                             '<!-- review-data: {"schema_version": "1.0", '
                             '"verdict": "CLEAN", "findings": [], '
                             f'"commit_sha": "{sha_value}"}} -->\n'),
                }
            ],
            "reviews": [],
        }

    with patch.object(checker, "run_cmd", return_value=json.dumps(_prefix_payload("3a7b9c1"))):
        ok, _ = wrapped_check_review_comments("123", prefix_sha, "octocat/example", quorum=1)
        check("check_review_comments: a payload naming a 7-character prefix of HEAD matches", ok)

    with patch.object(checker, "run_cmd", return_value=json.dumps(_prefix_payload("deadbeef1234"))):
        ok, _ = wrapped_check_review_comments("123", prefix_sha, "octocat/example", quorum=1)
        check("check_review_comments: a payload naming a different sha does not match", not ok)

    with patch.object(checker, "run_cmd", return_value=json.dumps(_prefix_payload("3a7b9"))):
        ok, _ = wrapped_check_review_comments("123", prefix_sha, "octocat/example", quorum=1)
        check("check_review_comments: a payload naming fewer than 7 characters does not match", not ok)

    # The structured term is NOT subsumed by the body-substring disjuncts, and
    # this is the input that proves it: `json.loads` resolves escapes, so a
    # payload whose `commit_sha` DECODES to a prefix of HEAD need not contain
    # that prefix as literal body text. An earlier cut deleted the term calling
    # it "provably" inert; this case failed closed under that deletion.
    escaped_prefix = "3a7b9c1" .replace("1", chr(92) + "u0031")
    escaped_payload = {
        "comments": [
            {
                "author": {"login": "claude[bot]"},
                "createdAt": "2026-08-30T20:00:00Z",
                "authorAssociation": "NONE",
                "body": ('### Verdict: Ready for merge\n\n'
                         '<!-- review-data: {"schema_version": "1.0", '
                         '"verdict": "CLEAN", "findings": [], '
                         f'"commit_sha": "{escaped_prefix}"}} -->\n'),
            }
        ],
        "reviews": [],
    }
    escaped_body = escaped_payload["comments"][0]["body"]
    check("test fixture: the escaped commit_sha does NOT appear verbatim in the body",
          "3a7b9c1" not in escaped_body.lower())
    check("test fixture: it decodes to a prefix of the target sha",
          (checker.extract_structured_review(escaped_body) or {}).get("commit_sha") == "3a7b9c1")
    with patch.object(checker, "run_cmd", return_value=json.dumps(escaped_payload)):
        ok, _ = wrapped_check_review_comments("123", prefix_sha, "octocat/example", quorum=1)
        check("check_review_comments: a JSON-escaped commit_sha still matches HEAD", ok)

    # A finding object using the persona's own ReportFindings key (`summary`)
    # rather than `message` must still name what it found.
    summary_key_payload = ('### Verdict: Needs more work\n\n'
                           '<!-- review-data: {"verdict": "NOT_CLEAN", "findings": '
                           '[{"file": "b.py", "summary": "off-by-one"}]} -->')
    check("_unresolved_finding_pattern: falls back to a finding's `summary` key",
          checker._unresolved_finding_pattern(summary_key_payload)
          == "structured finding in b.py: off-by-one")

    # --- Regression tests for review round 2 of #2736 ---

    payload_clean = '<!-- review-data: {"verdict": "CLEAN", "findings": []} -->'
    payload_block = ('<!-- review-data: {"verdict": "NOT_CLEAN", "findings": '
                     '[{"file": "a.py", "message": "old"}]} -->')

    # F2: find_fence_spans defaults to swallow_unclosed=False, which records
    # only an UNCLOSED fence's opener line and leaves its interior live. That
    # broke the mask in both directions.
    unclosed_clean = ("**Claude finished** review\n\nReviewers must append:\n\n```json\n"
                      + payload_clean)
    check("extract_structured_review: an unclosed fence's interior is masked too",
          checker.extract_structured_review(unclosed_clean) is None)
    check("classify_verdict: a truncated review quoting a CLEAN template is not clean",
          checker.classify_verdict(unclosed_clean) != "clean")
    unclosed_block = ("### Verdict: Ready for merge\n\n"
                      "Reviewed-Commit: 3a7b9c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b\n\n"
                      "Prior round, for reference:\n\n```json\n" + payload_block)
    check("classify_verdict: a payload in an unclosed fence mints no veto and no clean",
          checker.classify_verdict(unclosed_block) == "unreadable")
    check("_unresolved_finding_pattern: a payload quoted in an unclosed fence mints no finding",
          checker._unresolved_finding_pattern(unclosed_block) is None)

    # F6: `review-json` was a second accepted spelling with no producer.
    check("extract_structured_review: the review-json spelling is not accepted",
          checker.extract_structured_review(
              '<!-- review-json: {"verdict": "CLEAN", "findings": []} -->') is None)
    check("REVIEW_BODY_MARKERS: carries no review-json entry",
          "review-json:" not in checker.REVIEW_BODY_MARKERS)

    # A real trailing payload must still be read -- the guards above must not
    # have cost the feature they guard.
    real_block = ("### Verdict: Needs more work\n\n"
                  "Reviewed-Commit: 3a7b9c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b\n\n"
                  + payload_block)
    check("classify_verdict: an unfenced trailing payload is still authoritative",
          checker.classify_verdict(real_block) == "not-clean")

    # `review-data:` as a REVIEW_BODY_MARKERS entry survived deletion with
    # every suite green. It is what stops a payload-only comment from being
    # excluded as a non-review notice.
    payload_only = ('<!-- review-data: {"verdict": "CLEAN", "findings": []} -->')
    check("REVIEW_BODY_MARKERS: carries a review-data entry",
          "review-data:" in checker.REVIEW_BODY_MARKERS)
    check("REVIEW_BODY_MARKERS: carries ## verdict entry",
          "## verdict" in checker.REVIEW_BODY_MARKERS)
    check("has_review_body_marker: recognizes ## verdict",
          checker.has_review_body_marker("## Verdict\n\nReady for merge"))
    check("has_review_body_marker: a payload-only body is a review body",
          checker.has_review_body_marker(payload_only))
    check("is_non_review_notice: a dispatch notice carrying a payload is not excluded",
          checker.is_non_review_notice("Claude Review Dispatched\n\n" + payload_only) is False)

    # A malformed `findings` field must block AND say why. `payload_findings`
    # folds it to `[]`, so the verdict branch would otherwise print the
    # payload's own CLEAN string as the reason it blocked.
    malformed_payload = ('### Verdict: Ready for merge\n\n'
                         '<!-- review-data: {"verdict": "CLEAN", "findings": '
                         '"3 defects listed above"} -->')
    check("classify_verdict: a malformed findings field blocks",
          checker.classify_verdict(malformed_payload) == "not-clean")
    malformed_reason = checker._unresolved_finding_pattern(malformed_payload) or ""
    check("_unresolved_finding_pattern: names the malformed findings field as the cause",
          "not a list" in malformed_reason)
    check("_unresolved_finding_pattern: does not report the payload's CLEAN verdict as the cause",
          "verdict (CLEAN)" not in malformed_reason)

    # Code fence citation guard (quoted structured review in markdown fence is ignored)
    quoted_struct = """
Here is an example of structured review format:
```markdown
<!-- review-data:
{
  "verdict": "CLEAN",
  "findings": []
}
-->
```

Actual review:
### Verdict: Needs more work
"""
    check("extract_structured_review: ignores structured review inside code fence", checker.extract_structured_review(quoted_struct) is None)
    check("classify_verdict: code-fenced structured review does not override real verdict", checker.classify_verdict(quoted_struct) == "not-clean")

    # Malformed JSON safely falls back
    malformed_struct = """
### Verdict: Ready for merge

Reviewed-Commit: 3a7b9c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b

<!-- review-data:
{
  "verdict": "CLEAN", invalid json here
}
-->
"""
    check("extract_structured_review: malformed JSON returns None", checker.extract_structured_review(malformed_struct) is None)
    check("classify_verdict: malformed structured JSON falls back to regex classification", checker.classify_verdict(malformed_struct) == "clean")

    # Structured NOT_CLEAN with empty findings returns unresolved finding
    struct_not_clean_empty_findings = """
<!-- review-data:
{
  "verdict": "NOT_CLEAN",
  "findings": []
}
-->
"""
    check("_unresolved_finding_pattern: NOT_CLEAN with empty findings returns blocking finding", checker._unresolved_finding_pattern(struct_not_clean_empty_findings) is not None)

    # Structured commit_sha matching in check_review_comments
    target_sha = "3a7b9c1d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b"
    mismatched_sha = "ffffffffffffffffffffffffffffffffffffffff"
    
    clean_struct_payload = {
        "comments": [
            {
                "author": {"login": "claude[bot]"},
                "createdAt": "2026-08-30T20:00:00Z",
                "authorAssociation": "NONE",
                "body": f"""
<!-- review-data:
{{
  "schema_version": "1.0",
  "reviewer": "Claude",
  "commit_sha": "{target_sha}",
  "verdict": "CLEAN",
  "findings": []
}}
-->
""",
            }
        ],
        "reviews": [],
    }
    with patch.object(checker, "run_cmd", return_value=json.dumps(clean_struct_payload)):
        ok, issues = wrapped_check_review_comments("123", target_sha, "octocat/example", quorum=1)
        check("check_review_comments: matches structured commit_sha matching target HEAD", ok and not any(i for i in issues if not i.startswith("NOTE: ")))

    mismatched_struct_payload = {
        "comments": [
            {
                "author": {"login": "claude[bot]"},
                "createdAt": "2026-08-30T20:00:00Z",
                "authorAssociation": "NONE",
                "body": f"""
<!-- review-data:
{{
  "schema_version": "1.0",
  "reviewer": "Claude",
  "commit_sha": "{mismatched_sha}",
  "verdict": "CLEAN",
  "findings": []
}}
-->
""",
            }
        ],
        "reviews": [],
    }
    with patch.object(checker, "run_cmd", return_value=json.dumps(mismatched_struct_payload)):
        ok, issues = wrapped_check_review_comments("123", target_sha, "octocat/example", quorum=1)
        check("check_review_comments: does not match mismatched structured commit_sha", not ok)

    # Partial reviews / truncated diffs must classify as not-clean (#note_14109)
    truncated_review_sample = (
        "🔍 **Auto-review by primary (databricks-gpt-5-6-sol) of MR !50** (75 commit(s), latest: 2ce64536)\n\n"
        "**Partial review:** the supplied MR diff was truncated by 31,743 bytes. This review covers only the provided diff and post-change file contents; the omitted region was not assessed, so this is not approval of the MR as a whole.\n\n"
        "Within the available scope, I found no new actionable defects."
    )
    check("classify_verdict: partial review with truncated diff classifies as not-clean",
          checker.classify_verdict(truncated_review_sample) == "not-clean")
    check("_unresolved_finding_pattern: partial review triggers finding pattern",
          checker._unresolved_finding_pattern(truncated_review_sample) is not None)

    # Timing regression tests on many small fenced blocks (#2719).
    # Multiline \s* backtracking across thousands of stripped blank lines and
    # redundant fence parsing caused quadratic scaling (over 8s at comment cap).
    _small_fence_unit = "```\nx\n```\n"
    _fenced_no_verdict = "Some prose\n" + _small_fence_unit * 6500
    _fnv_secs, _fnv_verdict = best_of_three(
        checker.classify_verdict, _fenced_no_verdict
    )
    check(
        "classify_verdict on max-length body of small fenced blocks scales linearly (< 1s)",
        _fnv_verdict == "" and _fnv_secs < 1.0,
    )

    _fenced_clean = "### Verdict\n**Ready for merge.**\n" + _small_fence_unit * 4000
    _fc_secs, _fc_verdict = best_of_three(
        checker.classify_verdict, _fenced_clean
    )
    check(
        "classify_verdict clean on many small fenced blocks scales linearly (< 1s)",
        _fc_verdict == "clean" and _fc_secs < 1.0,
    )

    _uf_secs, _uf_res = best_of_three(
        checker._unresolved_finding_pattern, _fenced_no_verdict
    )
    check(
        "_unresolved_finding_pattern on many small fenced blocks scales linearly (< 1s)",
        _uf_res is None and _uf_secs < 1.0,
    )

    _double_backtick_unit = "Some text with unclosed `` delimiter\n"
    _double_backtick_body = _double_backtick_unit * 3000
    _db_secs, _ = best_of_three(
        checker._blank_fences_and_spans, _double_backtick_body
    )
    check(
        "_blank_fences_and_spans on max-length body of double backticks scales linearly (< 1s)",
        _db_secs < 1.0,
    )

    # ai-config#3066: a current-head Copilot formal review is the authentic
    # clean external verdict, and its heading vocabulary was unreadable to
    # every scan in this file, so it counted neither way.
    #
    # Fixture provenance, per shared/workflow/fixtures-are-not-evidence.md: a
    # fixture is not evidence about the system it imitates, so these bodies are
    # transcribed from real Copilot reviews rather than invented. The issue
    # cites ucdavis/rampp#161 review 5096969112, which is not readable from
    # this repo; the wording below is taken from Copilot's reviews on
    # Morrison-Lab/ai-config#3166, fetched on 2026-09-09 -- review 5108199716
    # for the affirmative shape and 5108139399 / 5108171770 / 5108621306 for
    # the three negative ones.
    copilot_details = (
        "<details>\n<summary>Review details</summary>\n\n"
        "- **Files reviewed:** 4/4 changed files\n"
        "- **Comments generated:** 0 new\n"
        "- **Review effort level:** Lite\n"
        "</details>"
    )
    copilot_clean_body = (
        "### \U0001f7e2 Approval recommended\n\n"
        "The changes are documentation-only, internally consistent within the "
        "updated sections, and appear to correctly scope and qualify the "
        "measured claims.\n\n" + copilot_details
    )
    copilot_changes_body = (
        "### \U0001f7e1 Changes recommended\n\n"
        "The new section title currently omits the required remote argument.\n\n"
        "<details>\n<summary>Review details</summary>\n\n"
        "- **Files reviewed:** 4/4 changed files\n"
        "- **Comments generated:** 2\n"
        "- **Review effort level:** Lite\n"
        "</details>"
    )
    copilot_closer_look_body = (
        "### \U0001f535 Needs a closer look\n\n"
        "The new section uses a command that will not emit patches.\n\n"
        "<details>\n<summary>Review details</summary>\n\n"
        "### Suppressed comments (1)\n\n"
        "**Previously missed (1)** in code that hasn't changed since the last "
        "review.\n\n"
        "**memories/git-diffing.md:179**\n"
        "* Without the patch flag the output is just commit messages.\n\n"
        "- **Files reviewed:** 4/4 changed files\n"
        "- **Comments generated:** 0 new\n"
        "- **Review effort level:** Lite\n"
        "</details>"
    )
    copilot_suppressed_body = copilot_clean_body.replace(
        "- **Files reviewed:** 4/4 changed files",
        "### Suppressed comments (1)\n\n"
        "**memories/git.md:152**\n"
        "* This file still contains non-ASCII em dashes.\n\n"
        "- **Files reviewed:** 4/4 changed files",
    )
    copilot_nonzero_body = copilot_clean_body.replace(
        "Comments generated:** 0 new", "Comments generated:** 2"
    )
    copilot_countless_body = copilot_clean_body.split("<details>")[0].rstrip()

    check(
        "copilot_verdict: affirmative heading with zero comments and no "
        "suppression block is clean",
        checker.copilot_verdict(copilot_clean_body) == "clean",
    )
    check(
        "copilot_verdict: 'Changes recommended' heading is not clean",
        checker.copilot_verdict(copilot_changes_body) == "not-clean",
    )
    check(
        "copilot_verdict: 'Needs a closer look' heading is not clean",
        checker.copilot_verdict(copilot_closer_look_body) == "not-clean",
    )
    check(
        "copilot_verdict: affirmative heading over a suppression block is "
        "not clean",
        checker.copilot_verdict(copilot_suppressed_body) == "not-clean",
    )
    check(
        "copilot_verdict: affirmative heading with a nonzero comment count is "
        "not clean",
        checker.copilot_verdict(copilot_nonzero_body) == "not-clean",
    )
    check(
        "copilot_verdict: affirmative heading with no comment count states no "
        "verdict rather than a clean one",
        checker.copilot_verdict(copilot_countless_body) == "",
    )
    check(
        "copilot_verdict: a body carrying no Copilot heading states no verdict",
        checker.copilot_verdict("### Verdict\n\n**Ready for merge**") == "",
    )
    check(
        "copilot_verdict: 'Approval recommended' in prose is not a heading "
        "verdict",
        checker.copilot_verdict(
            "The reviewer wrote that Approval recommended was its earlier "
            "verdict.\n\n- **Comments generated:** 0\n"
        )
        == "",
    )

    # ai-config#6275: Copilot's newer marker-first ccr-overview-v2 body has
    # no `## Copilot review overview` heading, states its count as
    # `**No open issues**`, and its effort as `<sub>Review effort: X</sub>`.
    # Verbatim body of Morrison-Lab/ai-config#6266's review 6130026925
    # (commit 6283b942), fetched 2026-12-01 with
    # `gh api repos/Morrison-Lab/ai-config/pulls/6266/reviews --jq '.[].body'`.
    copilot_marker_first_empty_balanced = (
        "<!-- ccr-overview-v2 -->\n\n"
        "### \U0001f535 Needs a closer look\n\n"
        "Human assessment is needed to weigh unpublished findings about "
        "helper organization and issue-link conventions before approval.\n\n"
        "**No open issues** \U0001f389\n\n"
        "<sub>Review effort: Balanced</sub>"
    )
    _resolved_details = (
        "<details>\n<summary><strong>1 resolved since last review</strong>"
        "</summary>\n\n- x\n</details>"
    )
    check(
        "copilot_verdict: marker-first empty Balanced 'Needs a closer look' "
        "states no verdict (ai-config#6275)",
        checker.copilot_verdict(copilot_marker_first_empty_balanced) == ""
        and checker.is_copilot_empty_balanced_closer_look(
            copilot_marker_first_empty_balanced
        ),
    )
    check(
        "copilot_verdict: marker-first empty Balanced with a resolved-since-"
        "last-review list still states no verdict",
        checker.copilot_verdict(
            copilot_marker_first_empty_balanced.replace(
                "\n\n<sub>", "\n\n" + _resolved_details + "\n\n<sub>"
            )
        ) == "",
    )
    for _label, _body in (
        ("Lite effort", copilot_marker_first_empty_balanced.replace(
            "Balanced</sub>", "Lite</sub>")),
        ("no effort line", copilot_marker_first_empty_balanced.replace(
            "\n\n<sub>Review effort: Balanced</sub>", "")),
        ("mixed effort lines", copilot_marker_first_empty_balanced
            + "\n\n<sub>Review effort: Lite</sub>"),
        ("effort line only inside a comment", copilot_marker_first_empty_balanced.replace(
            "<sub>Review effort: Balanced</sub>",
            "<!--\n<sub>Review effort: Balanced</sub>\n-->")),
        ("effort line only inside details", copilot_marker_first_empty_balanced.replace(
            "<sub>Review effort: Balanced</sub>",
            "<details>\n<summary>x</summary>\n\n"
            "<sub>Review effort: Balanced</sub>\n</details>")),
        ("a Lite effort line hidden in a comment", copilot_marker_first_empty_balanced
            + "\n\n<!--\n<sub>Review effort: Lite</sub>\n-->"),
        ("a Lite effort line hidden in details", copilot_marker_first_empty_balanced
            + "\n\n<details>\n<summary>x</summary>\n\n"
            "<sub>Review effort: Lite</sub>\n</details>"),
        ("its only effort line in a code fence", copilot_marker_first_empty_balanced.replace(
            "<sub>Review effort: Balanced</sub>",
            "```\n<sub>Review effort: Balanced</sub>\n```")),
        ("a nonzero count hidden in a comment", copilot_marker_first_empty_balanced
            + "\n\n<!-- <strong>2 open issues</strong> -->"),
        ("a nonzero count in details", copilot_marker_first_empty_balanced
            + "\n\n<details>\n<summary><strong>2 open issues</strong></summary>"
            "\n\nx\n</details>"),
        ("a bare '### Open (1)' heading", copilot_marker_first_empty_balanced
            + "\n\n### Open (1)\n\n- x"),
        ("comments suppressed due to low confidence", copilot_marker_first_empty_balanced
            + "\n\n<details>\n<summary>Comments suppressed due to low confidence (1)"
            "</summary>\n\nx\n</details>"),
        ("one open issue", copilot_marker_first_empty_balanced.replace(
            "**No open issues** \U0001f389",
            "<details open>\n<summary><strong>1 open issue</strong></summary>"
            "\n\n- x\n</details>")),
        ("no-open-issues line only inside details",
            copilot_marker_first_empty_balanced.replace(
                "**No open issues** \U0001f389",
                "<details>\n<summary>x</summary>\n\n**No open issues**\n</details>")),
        ("previously missed issues", copilot_marker_first_empty_balanced.replace(
            "\n\n<sub>",
            "\n\n<details>\n<summary><strong>2 previously missed issues</strong>"
            "</summary>\n\nx\n</details>\n\n<sub>")),
        ("a Findings line beside it", copilot_marker_first_empty_balanced.replace(
            "\n\n<sub>", "\n\n**Findings:** None\n\n<sub>")),
        ("a live 'Comments generated: 2'", copilot_marker_first_empty_balanced
            + "\n\n- **Comments generated:** 2"),
        ("a live 'Comments generated: 0'", copilot_marker_first_empty_balanced
            + "\n\n- **Comments generated:** 0"),
        ("a malformed 'Comments generated' count", copilot_marker_first_empty_balanced
            + "\n\nComments generated: 2x"),
        ("a 'Comments generated' count hidden in a comment",
            copilot_marker_first_empty_balanced
            + "\n\n<!-- - **Comments generated:** 2 -->"),
        ("suppressed comments in the prose", copilot_marker_first_empty_balanced.replace(
            "Human assessment is needed", "Suppressed comments: one finding remains. Human")),
        ("a suffixed heading", copilot_marker_first_empty_balanced.replace(
            "Needs a closer look\n", "Needs a closer look: 1 unresolved issue\n")),
        ("a Lite effort inline in a comment", copilot_marker_first_empty_balanced.replace(
            "Human assessment is needed",
            "<!-- <sub>Review effort: Lite</sub> --> Human assessment is needed")),
        ("a Lite effort field mid-line", copilot_marker_first_empty_balanced.replace(
            "Human assessment is needed", "Note **Review effort:** Lite. Human assessment is needed")),
        ("text after 'No open issues'", copilot_marker_first_empty_balanced.replace(
            "**No open issues** \U0001f389", "**No open issues** except 1 open issue")),
        ("marker not first", "Intro.\n\n" + copilot_marker_first_empty_balanced),
        ("marker cited", copilot_marker_first_empty_balanced.replace(
            "<!-- ccr-overview-v2 -->", "``<!-- ccr-overview-v2 -->``")),
    ):
        check(
            f"copilot_verdict: marker-first 'Needs a closer look' with "
            f"{_label} is not clean (ai-config#6275)",
            checker.copilot_verdict(_body) == "not-clean"
            and not checker.is_copilot_empty_balanced_closer_look(_body),
        )

    check(
        "classify_verdict: Copilot affirmative review classifies clean",
        checker.classify_verdict(copilot_clean_body, "COMMENTED", "copilot") == "clean",
    )
    for _label, _body in (
        ("changes recommended", copilot_changes_body),
        ("needs a closer look", copilot_closer_look_body),
        ("suppressed findings", copilot_suppressed_body),
        ("nonzero comment count", copilot_nonzero_body),
    ):
        check(
            f"classify_verdict: Copilot {_label} review classifies not-clean",
            checker.classify_verdict(_body, "COMMENTED", "copilot") == "not-clean",
        )
    check(
        "classify_verdict: a finding stated in a Copilot body's prose beats "
        "its affirmative heading",
        checker.classify_verdict(
            copilot_clean_body.replace(
                "The changes are documentation-only",
                "### Verdict\n\n**Needs work**\n\nThe changes are "
                "documentation-only",
            ),
            "COMMENTED",
            "copilot"
        )
        == "not-clean",
    )

    check(
        "classify_verdict: a non-Copilot body with that heading and an explicit clean verdict stays clean",
        checker.classify_verdict("### \U0001f7e2 Approval recommended\n\n### Verdict\n\n**Ready for merge**", "COMMENTED", "someone-else") == "clean",
    )
    check(
        "copilot_verdict: fenced example of Copilot heading is ignored",
        checker.copilot_verdict('```\n### \U0001f7e1 Changes recommended\n```\n### \U0001f7e2 Approval recommended\n\n- **Comments generated:** 0') == "clean",
    )
    check(
        "copilot_verdict: negated heading is not affirmative",
        checker.copilot_verdict("### Not Approval recommended\n\n- **Comments generated:** 0") == "",
    )
    check(
        "copilot_verdict: quoted heading is not affirmative",
        checker.copilot_verdict("## \"Approval recommended\"? No.\n\n- **Comments generated:** 0") == "",
    )
    # PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906) Copilot review, fifteenth round: `COPILOT_AFFIRMATIVE_HEADER`
    # was word-bounded, accepting suffixed text on the same heading line
    # ("### Approval recommended was the previous verdict").
    check(
        "copilot_verdict: a suffixed affirmative heading ('### Approval recommended was the previous verdict') "
        "is not an affirmative heading (states no verdict)",
        checker.copilot_verdict(
            "### \U0001f7e2 Approval recommended was the previous verdict\n\n- **Comments generated:** 0"
        ) == "",
    )
    check(
        "copilot_verdict: a suffixed affirmative heading with v2 findings line states no verdict",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended was the previous verdict\n\n**Findings:** None\n"
        ) == "",
    )

    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899): Copilot's `ccr-overview-v2` body format drops the
    # `Comments generated:` field the checks above rely on in favor of a
    # `**Findings:**` line -- `None`, or one or more `<n> <severity-badge>`
    # pairs. Fixture provenance, per fixtures-are-not-evidence.md:
    # `v2_approval_none_body` and `v2_approval_nonzero_body` below are
    # transcribed, INCLUDING their trailing `<details>` blocks ("Resolved
    # since last review" / "Open (1)"), from Copilot's real reviews on
    # [Lacaedemon/sparta#1635](https://github.com/Lacaedemon/sparta/pull/1635), fetched 2026-09-23 -- reviews 5295055730 (the
    # `None` approval) and 5294462601 (the single-finding approval). Only the
    # repeated severity-badge markup inside each `<picture>` element is
    # replaced with the `_v2_picture` placeholder, so the classifier is
    # exercised against the real surrounding shape rather than a stripped-down
    # approximation of it. No real review combining a negative v2 heading with
    # `**Findings:** None` (or a mixed-severity `**Findings:**` line) was
    # available at fetch time, so `v2_changes_none_body`,
    # `v2_closer_look_none_body`, and `v2_approval_mixed_severity_body` are
    # constructed from the same overview shape rather than transcribed.
    _v2_picture = (
        "<picture><source media=\"(prefers-color-scheme: dark)\" "
        "srcset=\"low-v2-dark.svg\"><source media=\"(prefers-color-scheme: light)\" "
        "srcset=\"low-v2-light.svg\"><img src=\"low-v2-light.png\" "
        "alt=\"Low severity\" width=\"62\" height=\"18\" align=\"texttop\"></picture>"
    )
    v2_approval_none_body = (
        "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
        "### \U0001f7e2 Approval recommended\n\n"
        "No unresolved review issues remain.\n\n"
        "**Review effort:** Lite  \n**Findings:** None\n\n"
        "<details>\n<summary><strong>Resolved since last review (1)</strong></summary>\n\n"
        f"- {_v2_picture} [Break documentation line after mid-line colon]"
        "(#discussion_r4085342719)\n</details>"
    )
    v2_approval_nonzero_body = (
        "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
        "### \U0001f7e2 Approval recommended\n\n"
        "No blocking issues were identified; the remaining comment is a minor "
        "documentation-style nit.\n\n"
        f"**Review effort:** Lite  \n**Findings:** 1 {_v2_picture}\n\n"
        "<details open>\n<summary><strong>Open (1)</strong></summary>\n\n"
        f"- {_v2_picture} [Break documentation line after mid-line colon]"
        "(#discussion_r4085342719) · New\n</details>\n\n"
        "<details>\n<summary><strong>Resolved since last review (2)</strong></summary>\n\n"
        f"- {_v2_picture} [Add new fog behavior to permanent demo catalog]"
        "(#discussion_r4083921526)\n"
        f"- {_v2_picture} [Update fog guidance to document the new visibility exception]"
        "(#discussion_r4083921456)\n</details>"
    )
    v2_approval_mixed_severity_body = (
        "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
        "### \U0001f7e2 Approval recommended\n\n"
        "Mixed-severity findings remain.\n\n"
        f"**Review effort:** Lite  \n**Findings:** 2 {_v2_picture} · 1 {_v2_picture}"
    )
    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding: a bare `\d{1,4}` still matches inside a
    # longer digit run by taking only its last 1-4 digits, so `10000` was
    # misread as `0000` (sums to 0, the unsafe fail-open direction) and
    # `12345` as `2345`. A five-digit finding count is not realistic Copilot
    # output, but the parser must not silently misparse one into a wrong
    # small number -- it has to fail closed instead. Constructed, since no
    # real review reports five-digit findings.
    v2_approval_five_digit_body = (
        "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
        "### \U0001f7e2 Approval recommended\n\n"
        "A five-digit finding count is not realistic, but must not parse as 0.\n\n"
        f"**Review effort:** Lite  \n**Findings:** 10000 {_v2_picture}"
    )
    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, second round: a digit-boundary lookaround
    # alone still let a thousands or decimal separator reset the boundary --
    # `1,000 <picture>` and `10,000 <picture>` both parsed as their trailing
    # `000` (three digits, since `,`/`.` are not `\d`), summing to 0 exactly
    # as the unbounded five-digit case did. Constructed, since no real review
    # reports a comma- or decimal-separated finding count.
    _v2_comma_thousand_rest = f"1,000 {_v2_picture}"
    _v2_comma_ten_thousand_rest = f"10,000 {_v2_picture}"
    _v2_decimal_rest = f"1.000 {_v2_picture}"
    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, third round: `_copilot_v2_findings_count`
    # committed to the FIRST uncited `**Findings:**` match, so a body quoting
    # an earlier round's `**Findings:** None` ahead of its own current
    # `**Findings:** 5 <picture...>` -- or the reverse order -- let the
    # zero-reading line win regardless of position. Constructed (transcribed
    # bodies never carry two uncited Findings lines), covering both orders
    # since the fix must not merely favor whichever line comes first.
    v2_none_then_five_body = (
        "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
        "### \U0001f7e2 Approval recommended\n\n"
        "**Review effort:** Lite  \n**Findings:** None\n\n"
        f"**Findings:** 5 {_v2_picture}"
    )
    v2_five_then_none_body = (
        "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
        "### \U0001f7e2 Approval recommended\n\n"
        f"**Review effort:** Lite  \n**Findings:** 5 {_v2_picture}\n\n"
        "**Findings:** None"
    )
    v2_changes_none_body = (
        "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
        "### \U0001f7e1 Changes recommended\n\n"
        "The overview sentence carries the only complaint.\n\n"
        "**Review effort:** Lite  \n**Findings:** None"
    )
    v2_closer_look_none_body = (
        "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
        "### \U0001f535 Needs a closer look\n\n"
        "The overview sentence carries the only complaint.\n\n"
        "**Review effort:** Lite  \n**Findings:** None"
    )

    check(
        "copilot_verdict: v2 approval with 'Findings: None' is clean",
        checker.copilot_verdict(v2_approval_none_body) == "clean",
    )
    check(
        "copilot_verdict: v2 approval with a nonzero 'Findings:' count is not clean",
        checker.copilot_verdict(v2_approval_nonzero_body) == "not-clean",
    )
    check(
        "copilot_verdict: v2 'Findings:' line sums counts across several severity badges",
        checker.copilot_verdict(v2_approval_mixed_severity_body) == "not-clean",
    )
    check(
        "_copilot_v2_line_findings_count does not read the last 4 digits of a "
        "5-digit run: '12345<picture' is not misread as 2345",
        checker._copilot_v2_line_findings_count("12345<picture>") is None,
    )
    check(
        "copilot_verdict: a 5-digit 'Findings:' count states no verdict rather "
        "than misreading it as a wrong small number",
        checker.copilot_verdict(v2_approval_five_digit_body) == "",
    )
    check(
        "_copilot_v2_line_findings_count fails closed on a comma thousands "
        "separator: '1,000 <picture' does not sum to 0",
        checker._copilot_v2_line_findings_count(_v2_comma_thousand_rest) is None,
    )
    check(
        "_copilot_v2_line_findings_count fails closed on '10,000 <picture'",
        checker._copilot_v2_line_findings_count(_v2_comma_ten_thousand_rest) is None,
    )
    check(
        "_copilot_v2_line_findings_count fails closed on a decimal separator: "
        "'1.000 <picture'",
        checker._copilot_v2_line_findings_count(_v2_decimal_rest) is None,
    )
    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, fifth round: `str.find(close_token, ...)`
    # lands on whichever close marker comes FIRST, so nested/malformed
    # `<picture>` markup lets it land on an INNER `</picture>` and silently
    # swallow whatever count sits between the two openers, undercounting
    # rather than failing closed -- the coordinator's own reprex.
    check(
        "_copilot_v2_line_findings_count fails closed on nested <picture> "
        "markup rather than swallowing the inner count: "
        "'1 <picture 2 <picture></picture></picture>'",
        checker._copilot_v2_line_findings_count(
            "1 <picture 2 <picture></picture></picture>"
        ) is None,
    )
    check(
        "copilot_verdict: nested <picture> markup in the 'Findings:' line "
        "states no verdict rather than an undercounted clean/not-clean",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n"
            "**Review effort:** Lite  \n"
            "**Findings:** 1 <picture 2 <picture></picture></picture>"
        ) == "",
    )
    # A nested `<img>` is the opposite case and must NOT trip the same
    # guard: real Copilot markup wraps a fallback `<img>` inside
    # `<picture>...</picture>` (see `_v2_picture` above), so only a nested
    # `<picture` -- never a nested `<img` -- disqualifies a badge.
    check(
        "_copilot_v2_line_findings_count still counts a badge whose "
        "<picture> legitimately wraps an <img> fallback",
        checker._copilot_v2_line_findings_count("2 <picture><img></picture>") == 2,
    )
    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, nineteenth round (PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906)
    # Copilot review, fourth round): `_consume_copilot_badge` accepted a
    # `<source>` tag unconditionally, regardless of whether an `<img>` had
    # already been seen -- `0 <picture><img><source></picture>` parsed as
    # a real zero-finding badge, even though the documented grammar says
    # `<source>` elements come before the `<img>` fallback (matching real
    # `<picture>` markup, where a `<source>` after the `<img>` is invalid
    # too). `not saw_img` now gates the `<source>` branch the same way it
    # already gated the `<img>` branch.
    check(
        "_copilot_v2_line_findings_count fails closed on a <source> "
        "appearing AFTER the <img> fallback",
        checker._copilot_v2_line_findings_count(
            "0 <picture><img><source></picture>"
        ) is None,
    )
    check(
        "_copilot_v2_line_findings_count still counts a badge whose "
        "<source> elements correctly precede the <img> fallback",
        checker._copilot_v2_line_findings_count(
            "2 <picture><source><source><img></picture>"
        ) == 2,
    )
    # Three fail-closed paths with no prior direct coverage ([ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899)
    # review finding): a badge with no leading count at all, stray text
    # between two badges that is not itself a count, and a trailing count
    # after the last badge with no badge following it.
    check(
        "_copilot_v2_line_findings_count fails closed on a badge with no "
        "leading count: '<picture></picture>'",
        checker._copilot_v2_line_findings_count("<picture></picture>") is None,
    )
    check(
        "_copilot_v2_line_findings_count fails closed on stray text between "
        "two badges: '1 <picture></picture> extra text 2 <picture></picture>'",
        checker._copilot_v2_line_findings_count(
            "1 <picture></picture> extra text 2 <picture></picture>"
        ) is None,
    )
    check(
        "_copilot_v2_line_findings_count fails closed on a trailing count "
        "after the last badge: '1 <picture></picture> 2'",
        checker._copilot_v2_line_findings_count("1 <picture></picture> 2") is None,
    )
    check(
        "copilot_verdict: a 'None' Findings line followed by a later "
        "nonzero one is not clean regardless of order",
        checker.copilot_verdict(v2_none_then_five_body) == "not-clean",
    )
    check(
        "copilot_verdict: a nonzero Findings line followed by a later "
        "'None' one is not clean regardless of order",
        checker.copilot_verdict(v2_five_then_none_body) == "not-clean",
    )
    check(
        "copilot_verdict: v2 'Changes recommended' with 'Findings: None' is not clean",
        checker.copilot_verdict(v2_changes_none_body) == "not-clean",
    )
    check(
        "copilot_verdict: v2 'Needs a closer look' with 'Findings: None' is not clean",
        checker.copilot_verdict(v2_closer_look_none_body) == "not-clean",
    )

    # [ai-config#4004](https://github.com/Morrison-Lab/ai-config/issues/4004): an EMPTY Balanced Copilot review under the 'Needs a
    # closer look' heading is Copilot flagging a large/ambiguous diff for
    # final human judgment with no finding of its own behind it, and must
    # neither block a merge nor count as clean. Fixture provenance, per
    # fixtures-are-not-evidence.md: transcribed VERBATIM from the review the
    # issue links (Lacaedemon/sparta#1638, review 5316721676:
    # https://github.com/Lacaedemon/sparta/pull/1638#pullrequestreview-5316721676,
    # state COMMENTED, at commit b36fe3bb) -- blank lines between each
    # section and two trailing spaces after "Balanced" (a Markdown hard line
    # break), matching the actual fetched body byte-for-byte rather than a
    # simplified single-newline paraphrase ([ai-config#4008](https://github.com/Morrison-Lab/ai-config/pull/4008) review finding: an
    # earlier version of this fixture dropped both, leaving the checker
    # untested against the exact production formatting that motivated the
    # change).
    copilot_empty_balanced_closer_look_body = (
        "<!-- ccr-overview-v2 -->\n\n"
        "## Copilot review overview\n\n"
        "### \U0001f535 Needs a closer look\n\n"
        "The broad routing, formation-geometry, and link-lifecycle changes "
        "warrant final human review despite strong regression coverage.\n\n"
        "**Review effort:** Balanced  \n"
        "**Findings:** None"
    )
    check(
        "copilot_verdict: an empty Balanced 'Needs a closer look' review "
        "states no verdict rather than blocking",
        checker.copilot_verdict(copilot_empty_balanced_closer_look_body) == "",
    )
    check(
        "classify_verdict: an empty Balanced 'Needs a closer look' review "
        "states no verdict -- neither clean nor not-clean",
        checker.classify_verdict(
            copilot_empty_balanced_closer_look_body, "COMMENTED", "copilot"
        )
        == "",
    )

    copilot_empty_lite_closer_look_body = copilot_empty_balanced_closer_look_body.replace(
        "**Review effort:** Balanced", "**Review effort:** Lite"
    )
    check(
        "copilot_verdict: the identical empty review at Lite effort still "
        "blocks -- an empty Lite review still needs a Balanced re-request",
        checker.copilot_verdict(copilot_empty_lite_closer_look_body) == "not-clean",
    )

    copilot_balanced_previously_missed_body = (
        copilot_empty_balanced_closer_look_body
        + "\n\n<details>\n<summary>Review details</summary>\n\n"
        "### Suppressed comments (1)\n\n"
        "**Previously missed (1)** in code that hasn't changed since the "
        "last review.\n\n"
        "**scripts/lib/copilot_overview.py:1**\n"
        "* Some prior finding.\n\n"
        "</details>"
    )
    check(
        "copilot_verdict: a Balanced 'Needs a closer look' with a "
        "'Previously missed' item still blocks",
        checker.copilot_verdict(copilot_balanced_previously_missed_body) == "not-clean",
    )

    copilot_balanced_open_items_body = (
        copilot_empty_balanced_closer_look_body
        + "\n\n<details open>\n<summary><strong>Open (1)</strong></summary>\n\n"
        f"- {_v2_picture} [Some open finding](#discussion_r1) · New\n"
        "</details>"
    )
    check(
        "copilot_verdict: a Balanced 'Needs a closer look' with an "
        "'Open (N)' listing still blocks",
        checker.copilot_verdict(copilot_balanced_open_items_body) == "not-clean",
    )
    # [ai-config#4005](https://github.com/Morrison-Lab/ai-config/issues/4005):
    # `COPILOT_OPEN_ITEMS_HEADING` previously missed `<strong>Open ( 1 )</strong>` with
    # inner whitespace inside the parentheses.
    copilot_balanced_open_items_spaced_body = (
        copilot_empty_balanced_closer_look_body
        + "\n\n<details open>\n<summary><strong>Open ( 1 )</strong></summary>\n\n"
        f"- {_v2_picture} [Some open finding](#discussion_r1) · New\n"
        "</details>"
    )
    check(
        "copilot_verdict: a Balanced 'Needs a closer look' with an "
        "'Open ( 1 )' listing with inner spaces still blocks",
        checker.copilot_verdict(copilot_balanced_open_items_spaced_body) == "not-clean",
    )
    copilot_balanced_open_items_tab_spaced_body = (
        copilot_empty_balanced_closer_look_body
        + "\n\n<details open>\n<summary><strong>Open (\t1\t)</strong></summary>\n\n"
        f"- {_v2_picture} [Some open finding](#discussion_r1) · New\n"
        "</details>"
    )
    check(
        "copilot_verdict: a Balanced 'Needs a closer look' with an "
        "'Open (\\t1\\t)' listing with inner tabs still blocks",
        checker.copilot_verdict(copilot_balanced_open_items_tab_spaced_body) == "not-clean",
    )
    check(
        "COPILOT_OPEN_ITEMS_HEADING matches '<strong>Open ( 1 )</strong>'",
        bool(checker.COPILOT_OPEN_ITEMS_HEADING.search("<strong>Open ( 1 )</strong>")),
    )
    check(
        "COPILOT_OPEN_ITEMS_HEADING matches '<strong>Open (  12  )</strong>'",
        bool(checker.COPILOT_OPEN_ITEMS_HEADING.search("<strong>Open (  12  )</strong>")),
    )
    check(
        "COPILOT_OPEN_ITEMS_HEADING rejects non-digit '<strong>Open ( a )</strong>'",
        not bool(checker.COPILOT_OPEN_ITEMS_HEADING.search("<strong>Open ( a )</strong>")),
    )

    copilot_balanced_nonzero_closer_look_body = (
        copilot_empty_balanced_closer_look_body.replace(
            "**Findings:** None", f"**Findings:** 1 {_v2_picture}"
        )
    )
    check(
        "copilot_verdict: a Balanced 'Needs a closer look' with Findings >= 1 "
        "still blocks",
        checker.copilot_verdict(copilot_balanced_nonzero_closer_look_body) == "not-clean",
    )

    # [ai-config#4008](https://github.com/Morrison-Lab/ai-config/pull/4008) review finding: `copilot_v2_block_review_efforts()` did not
    # exclude an HTML-comment-hidden `**Review effort:**` line the way its
    # sibling `_copilot_v2_findings_count` excludes a comment-hidden
    # `**Findings:**` line, so a body with NO live effort statement at all
    # -- only one hidden inside a comment -- still read as "consistently
    # Balanced" and carved out.
    copilot_comment_hidden_effort_body = (
        "<!-- ccr-overview-v2 -->\n"
        "## Copilot review overview\n"
        "### \U0001f535 Needs a closer look\n"
        "Some prose about the diff needing review.\n"
        "<!--\n"
        "**Review effort:** Balanced\n"
        "-->\n"
        "**Findings:** None"
    )
    check(
        "copilot_verdict: an effort line hidden inside an HTML comment is "
        "not a live Balanced statement, so this still blocks",
        checker.copilot_verdict(copilot_comment_hidden_effort_body) == "not-clean",
    )

    # [ai-config#4008](https://github.com/Morrison-Lab/ai-config/pull/4008) review finding: a second, EMPTY live `**Review effort:**`
    # line (nothing after the colon) alongside a genuine `Balanced` one used
    # to be silently dropped by `if rest`, leaving the aggregated set at
    # `{"balanced"}` instead of `{"balanced", ""}` -- incorrectly reading a
    # malformed body as consistently Balanced.
    copilot_malformed_empty_effort_body = (
        "<!-- ccr-overview-v2 -->\n"
        "## Copilot review overview\n"
        "### \U0001f535 Needs a closer look\n"
        "Some prose about the diff needing review.\n"
        "**Review effort:** Balanced\n"
        "**Review effort:**\n"
        "**Findings:** None"
    )
    check(
        "copilot_verdict: a second, empty live 'Review effort:' line "
        "invalidates the carve-out rather than being silently dropped",
        checker.copilot_verdict(copilot_malformed_empty_effort_body) == "not-clean",
    )

    # [ai-config#4008](https://github.com/Morrison-Lab/ai-config/pull/4008) review finding: `_copilot_is_empty_balanced_closer_look`
    # used to return at the findings-count check, before ever reaching a
    # `COPILOT_SUPPRESSED_BLOCK` veto of its own -- unlike the affirmative-
    # heading path, which already checks `COPILOT_SUPPRESSED_BLOCK` (see
    # `copilot_verdict`'s own `_has_valid_match(COPILOT_SUPPRESSED_BLOCK,
    # scan)` call). A Balanced closer-look body with `Findings: None` and a
    # "Suppressed comments" block naming a real finding -- one that names
    # neither "Previously missed" nor an "Open (N)" listing, so neither of
    # the two existing guards catches it -- must still block.
    copilot_empty_balanced_suppressed_block_body = (
        copilot_empty_balanced_closer_look_body
        + "\n\n<details>\n<summary>Review details</summary>\n\n"
        "### Suppressed comments (1)\n\n"
        "**scripts/lib/copilot_overview.py:1**\n"
        "* A style nit that was suppressed as low-value noise.\n\n"
        "</details>"
    )
    check(
        "copilot_verdict: a Balanced 'Needs a closer look' with a "
        "Suppressed comments block still blocks",
        checker.copilot_verdict(copilot_empty_balanced_suppressed_block_body) == "not-clean",
    )

    copilot_prior_not_clean_review = (
        "review",
        "2026-09-20T00:00:00Z",
        "### \U0001f7e1 Changes recommended\n\nRename the helper.",
        "priorsha0",
        "COMMENTED",
        "copilot-pull-request-reviewer[bot]",
    )
    copilot_empty_balanced_review_item = (
        "review",
        "2026-09-25T10:42:37Z",
        copilot_empty_balanced_closer_look_body,
        "b36fe3bb",
        "COMMENTED",
        "copilot-pull-request-reviewer[bot]",
    )
    eb_ok, eb_issues = checker.check_latest_verdict(
        [copilot_prior_not_clean_review, copilot_empty_balanced_review_item]
    )
    check(
        "check_latest_verdict: an empty Balanced Copilot review does not "
        "supersede an earlier not-clean Copilot verdict without matching HEAD",
        (not eb_ok) and any("NOT clean" in i for i in eb_issues),
    )

    eb_head_ok, eb_head_issues = checker.check_latest_verdict(
        [copilot_prior_not_clean_review, copilot_empty_balanced_review_item],
        head_oid="b36fe3bb",
        review_comments=[],
    )
    check(
        "check_latest_verdict: an empty Balanced Copilot review on HEAD clears "
        "earlier not-clean Copilot verdict (ai-config#4318)",
        eb_head_ok and not any("NOT clean" in i for i in eb_head_issues),
    )

    eb_none_ok, eb_none_issues = checker.check_latest_verdict(
        [copilot_prior_not_clean_review, copilot_empty_balanced_review_item],
        head_oid="b36fe3bb",
        review_comments=None,
    )
    check(
        "check_latest_verdict: an empty Balanced Copilot review on HEAD does not "
        "clear when review_comments is None (fails closed) (ai-config#4318)",
        (not eb_none_ok) and any("NOT clean" in i for i in eb_none_issues),
    )
    check(
        "check_latest_verdict: unsupplied review_comments reports NOTE (ai-config#4318)",
        any("NOTE: review comments not supplied" in i for i in eb_none_issues),
    )

    def _raising_rcs():
        raise RuntimeError("network failure")

    eb_raise_ok, eb_raise_issues = checker.check_latest_verdict(
        [copilot_prior_not_clean_review, copilot_empty_balanced_review_item],
        head_oid="b36fe3bb",
        review_comments=_raising_rcs,
    )
    check(
        "check_latest_verdict: an empty Balanced Copilot review on HEAD does not "
        "clear when review_comments raises (fails closed) (ai-config#4318)",
        (not eb_raise_ok) and any("NOT clean" in i for i in eb_raise_issues),
    )
    check(
        "check_latest_verdict: review_comments fetch error reports NOTE (ai-config#4318)",
        any("NOTE: could not fetch review comments" in i and "network failure" in i for i in eb_raise_issues),
    )

    def _payload_error_rcs():
        raise checker.PayloadError("missing review_comments")

    payload_error_propagated = False
    try:
        checker.check_latest_verdict(
            [copilot_prior_not_clean_review, copilot_empty_balanced_review_item],
            head_oid="b36fe3bb",
            review_comments=_payload_error_rcs,
        )
    except checker.PayloadError:
        payload_error_propagated = True

    check(
        "check_latest_verdict: PayloadError propagates (not caught as a PR finding) (ai-config#4318)",
        payload_error_propagated,
    )

    eb_inline_ok, eb_inline_issues = checker.check_latest_verdict(
        [copilot_prior_not_clean_review, copilot_empty_balanced_review_item],
        head_oid="b36fe3bb",
        review_comments=[{
            "author": {"login": "Copilot"},
            "commit_id": "b36fe3bb",
        }],
    )
    check(
        "check_latest_verdict: an empty Balanced Copilot review on HEAD does not "
        "clear when live inline comments with REST login 'Copilot' remain on HEAD (ai-config#4318)",
        (not eb_inline_ok) and any("NOT clean" in i for i in eb_inline_issues),
    )

    eb_inline_bot_ok, eb_inline_bot_issues = checker.check_latest_verdict(
        [copilot_prior_not_clean_review, copilot_empty_balanced_review_item],
        head_oid="b36fe3bb",
        review_comments=[{
            "author": {"login": "copilot-pull-request-reviewer[bot]"},
            "commit_id": "b36fe3bb",
        }],
    )
    check(
        "check_latest_verdict: an empty Balanced Copilot review on HEAD does not "
        "clear when live inline comments with bot login remain on HEAD (ai-config#4318)",
        (not eb_inline_bot_ok) and any("NOT clean" in i for i in eb_inline_bot_issues),
    )

    # REST moves a comment's `commit_id` forward to each later head on which its
    # line still exists; `original_commit_id` keeps the commit it was made on.
    # Shape measured on ai-config#6282 at head d4560b60 (ai-config#6283).
    eb_drift_ok, eb_drift_issues = checker.check_latest_verdict(
        [copilot_prior_not_clean_review, copilot_empty_balanced_review_item],
        head_oid="b36fe3bb",
        review_comments=[{
            "user": {"login": "Copilot"},
            "commit_id": "b36fe3bb",
            "original_commit_id": "priorsha0",
        }],
    )
    check(
        "check_latest_verdict: an earlier-round Copilot comment whose REST "
        "commit_id drifted to HEAD does not block the empty Balanced clear "
        "(ai-config#6283)",
        eb_drift_ok and not any("NOT clean" in i for i in eb_drift_issues),
    )

    eb_orig_ok, eb_orig_issues = checker.check_latest_verdict(
        [copilot_prior_not_clean_review, copilot_empty_balanced_review_item],
        head_oid="b36fe3bb",
        review_comments=[{
            "user": {"login": "Copilot"},
            "commit_id": "b36fe3bb",
            "original_commit_id": "b36fe3bb",
        }],
    )
    check(
        "check_latest_verdict: a Copilot comment made on HEAD still blocks the "
        "empty Balanced clear (ai-config#6283)",
        (not eb_orig_ok) and any("NOT clean" in i for i in eb_orig_issues),
    )

    eb_diff_ok, eb_diff_issues = checker.check_latest_verdict(
        [copilot_prior_not_clean_review, copilot_empty_balanced_review_item],
        head_oid="differentsha",
    )
    check(
        "check_latest_verdict: an empty Balanced Copilot review on older commit does not "
        "clear standing not-clean on HEAD (ai-config#4318)",
        (not eb_diff_ok) and any("NOT clean" in i for i in eb_diff_issues),
    )

    check(
        "copilot_verdict: legacy 'Comments generated: 0' body is unchanged by the v2 path",
        checker.copilot_verdict(copilot_clean_body) == "clean",
    )
    check(
        "classify_verdict: v2 approval with 'Findings: None' classifies clean",
        checker.classify_verdict(v2_approval_none_body, "COMMENTED", "copilot") == "clean",
    )
    check(
        "classify_verdict: v2 approval with a nonzero 'Findings:' count classifies not-clean",
        checker.classify_verdict(v2_approval_nonzero_body, "COMMENTED", "copilot") == "not-clean",
    )

    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, seventh round (FAIL-OPEN): the legacy
    # `Comments generated: N` field and the v2 `**Findings:**` line are NOT
    # mutually exclusive, and treating the legacy field as authoritative
    # whenever present let an uncited `Comments generated: 0` phrase --
    # even plain prose quoting an earlier round -- override a real nonzero
    # v2 `**Findings:**` line and read as clean. Both present sources are
    # now combined with the same fail-closed rule the multi-line v2 scan
    # already uses: any nonzero wins, otherwise any unparseable yields no
    # verdict, zero only when every present source reads zero.
    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, sixteenth round: the v2 Findings-line
    # search is now restricted to the actual overview block (the marker
    # through the first `<details>`/next `##` heading -- see
    # scripts/lib/copilot_overview.py), so these three bodies need the
    # marker+heading and the Findings line ahead of the `<details>` block
    # that carries the legacy field, matching where a real body would put
    # each one, for the v2 side to still be found at all.
    _legacy0_v2_3_body = (
        "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
        "### \U0001f7e2 Approval recommended\n\n"
        f"**Review effort:** Lite  \n**Findings:** 3 {_v2_picture}\n\n"
        "<details>\n<summary>Review details</summary>\n\n"
        "- **Comments generated:** 0\n"
        "</details>"
    )
    _legacy3_v2_none_body = (
        "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
        "### \U0001f7e2 Approval recommended\n\n"
        "**Review effort:** Lite  \n**Findings:** None\n\n"
        "<details>\n<summary>Review details</summary>\n\n"
        "- **Comments generated:** 3\n"
        "</details>"
    )
    _legacy0_v2_none_body = (
        "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
        "### \U0001f7e2 Approval recommended\n\n"
        "**Review effort:** Lite  \n**Findings:** None\n\n"
        "<details>\n<summary>Review details</summary>\n\n"
        "- **Comments generated:** 0\n"
        "</details>"
    )
    check(
        "copilot_verdict: a legacy 'Comments generated: 0' no longer "
        "overrides a real nonzero v2 'Findings:' line",
        checker.copilot_verdict(_legacy0_v2_3_body) == "not-clean",
    )
    check(
        "copilot_verdict: a nonzero legacy count combined with a v2 "
        "'Findings: None' line is not clean",
        checker.copilot_verdict(_legacy3_v2_none_body) == "not-clean",
    )
    check(
        "copilot_verdict: legacy 0 combined with v2 'Findings: None' "
        "(both present, both zero) is clean",
        checker.copilot_verdict(_legacy0_v2_none_body) == "clean",
    )

    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, eighth round: Python's `\d` matches
    # every Unicode `Nd`-category digit, not just ASCII, contradicting the
    # grammar's own stated "1-4 ASCII digits" rule -- a full-width digit
    # (U+FF15, "5") would otherwise parse as a real count.
    check(
        "_copilot_v2_line_findings_count fails closed on a full-width "
        "Unicode digit rather than reading it as ASCII 5",
        checker._copilot_v2_line_findings_count(
            "５ " + _v2_picture
        ) is None,
    )

    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, fifteenth round (PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906)
    # Copilot review): the legacy COPILOT_COMMENT_COUNT regex's boundary
    # lookarounds were `[0-9]`-only, not `\d`, so a non-ASCII digit sitting
    # right after an ASCII digit never tripped the "not immediately
    # followed by another digit" check -- `[0-9]` genuinely does not
    # recognise it as a digit, even though it plainly is one, just not an
    # ASCII one. "Comments generated: 0" + a full-width "5" (U+FF15)
    # matched `0` as a complete legacy count and classified clean. Fixed
    # by switching the boundary lookarounds to `\d` (Unicode-aware),
    # keeping the capture group itself ASCII-only `[0-9]{1,6}`. The v2
    # count regexes (`_COPILOT_FIRST_COUNT`/`_COPILOT_SEP_COUNT`) do NOT
    # have the same shape and need no equivalent change: they are anchored
    # with `^...$` against the whole token rather than floating boundary
    # lookarounds at one position, so a trailing full-width digit already
    # broke their `$` anchor and failed the match outright (see the
    # "fails closed on a full-width Unicode digit" check just above,
    # which already covered this and passed before this round's fix).
    check(
        "copilot_verdict: a legacy 'Comments generated: 0' immediately "
        "followed by a full-width digit is not read as a complete zero "
        "count",
        checker.copilot_verdict(
            "### \U0001f7e2 Approval recommended\n\n"
            "<details>\n- **Comments generated:** 0５\n</details>"
        ) != "clean",
    )
    # ai-config#3912: a numeral outside Unicode's `Nd` category (a superscript
    # two or five, a Roman numeral) beside the count makes it unreadable, so it
    # must not be read as the zero next to it. The plain "0" is the control.
    for _count, _want in [("0", True)] + [
            (shape.replace("N", numeral), False)
            for numeral in ("\u00b2", "\u2075", "\u2160")
            for shape in ("0N", "0 N", "N0")]:
        check(
            f"copilot_verdict: legacy count {_count!a} is clean: {_want} (#3912)",
            (checker.copilot_verdict(
                "### \U0001f7e2 Approval recommended\n\n"
                f"<details>\n- **Comments generated:** {_count}\n</details>"
            ) == "clean") == _want,
        )
    check(
        "copilot_verdict: a v2 'Findings:' count immediately followed by "
        "a full-width digit is not read as a complete zero count",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n"
            f"**Review effort:** Lite  \n**Findings:** 0５ {_v2_picture}"
        ) != "clean",
    )

    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, ninth round: the tokenizer ended a tag
    # at the first '>' even inside a quoted attribute value, so
    # `<img alt="a>5">` truncated mid-attribute and a `>` hidden inside a
    # quoted value could evade the nested-tag/unterminated-tag checks
    # entirely (`5 <img alt="z> · 3 <img>` summed to 8 instead of
    # failing closed, since the quote-blind scan read the badge boundaries
    # wrong).
    check(
        "_copilot_v2_line_findings_count parses a badge whose attribute "
        "value contains a quoted '>' without truncating early",
        checker._copilot_v2_line_findings_count(
            '1 <img alt="a>5">'
        ) == 1,
    )
    check(
        "_copilot_v2_line_findings_count fails closed on an unterminated "
        "quoted attribute value rather than misreading the tag boundary",
        checker._copilot_v2_line_findings_count(
            '5 <img alt="z> · 3 <img>'
        ) is None,
    )

    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, tenth round (FAIL-OPEN, new in this
    # PR): `_COPILOT_NONE_LINE`'s predecessor was `re.match(r"[ \t]*None\b",
    # rest, ...)`, which only checked the START of the line -- the word
    # boundary after "None" is satisfied by the following space regardless
    # of what comes after it, so `**Findings:** None but actually 5
    # <picture></picture>` read as zero and classified clean.
    # `_COPILOT_NONE_LINE` now anchors both ends, so any trailing content
    # falls through to the grammar parser, which fails the line closed.
    check(
        "copilot_verdict: a 'Findings:' line reading 'None but actually N "
        "<badge>' states no verdict rather than reading as clean",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n"
            f"**Findings:** None but actually 5 {_v2_picture}"
        ) == "",
    )

    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, eleventh round: the legacy path used
    # `_has_valid_match`, which returns only the FIRST uncited match --
    # pre-existing on main, the same class of bug this PR already fixed
    # for the v2 multi-line scan. "Comments generated: 0 ... Comments
    # generated: 3" classified clean off the first match alone.
    check(
        "copilot_verdict: a second uncited legacy 'Comments generated:' "
        "occurrence is not shadowed by the first",
        checker.copilot_verdict(
            "### \U0001f7e2 Approval recommended\n\n"
            "<details>\n- **Comments generated:** 0\n</details>\n\n"
            "A later round:\n"
            "<details>\n- **Comments generated:** 3\n</details>"
        ) == "not-clean",
    )

    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, twentieth round (PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906)
    # Copilot review, fourth round): the legacy `Comments generated:` loop
    # only checked the `cited` mask (fences/quotes/code-spans), not an
    # HTML comment -- exactly the gap the v2 Findings-line path was fixed
    # for two rounds ago. `<!--\n- **Comments generated:** 0\n-->` counted
    # as a real zero. Now reuses `_find_html_comment_spans` /
    # `_position_in_spans` from copilot_overview, the same helpers the v2
    # path already uses, rather than a second detector.
    check(
        "copilot_verdict: a legacy 'Comments generated:' occurrence "
        "hidden inside an HTML comment is not read as a real zero count",
        checker.copilot_verdict(
            "### \U0001f7e2 Approval recommended\n\n"
            "<!--\n- **Comments generated:** 0\n-->\n"
        ) == "",
    )

    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, twentieth round: `_copilot_overview_
    # block_spans` trusted a marker+heading pair sitting inside an
    # already-open `<details>...</details>` region -- exactly what a
    # re-review's "Resolved since last review" listing quotes, since that
    # listing can carry a PRIOR round's complete marker+heading+Findings
    # sequence, genuine by every other check. Now excludes any pair whose
    # own start falls inside a `<details>` region (`_find_details_regions`
    # / `_position_in_spans`, reusing the same bisect-backed containment
    # check), while a genuinely later TOP-LEVEL block -- one that starts
    # AFTER a `<details>` region has already closed -- still counts.
    check(
        "copilot_verdict: a marker+heading pair nested inside an "
        "already-open <details> region is not counted as a real block",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            f"### \U0001f7e2 Approval recommended\n\n**Findings:** 5 {_v2_picture}\n\n"
            "<details>\n<summary>Resolved since last review (1)</summary>\n\n"
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n"
            "</details>\n"
        ) == "not-clean",
    )
    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, twenty-first round (PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906)
    # Copilot review, fifth round): `_find_details_regions` matched a
    # `<details` opener wherever it appeared, including inside an HTML
    # comment. A fake `<!--\n<details>\n-->` opener then paired with the
    # NEXT real `</details>` -- however far away -- producing a region
    # that engulfed everything in between, including a genuine
    # marker+heading+Findings block. That read as no block found at all
    # (fail-closed: no verdict rather than a wrong clean), but it
    # silently dropped a real not-clean finding down to no-verdict, and
    # was asymmetric with the containment check this same round already
    # added for a marker+heading pair. Now skips any `<details` opener
    # whose own start falls inside an HTML comment.
    check(
        "copilot_verdict: a fake <details> opener hidden inside an HTML "
        "comment does not pair with a later real </details> and engulf "
        "the real block between them",
        checker.copilot_verdict(
            "<!--\n<details>\n-->\n"
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            f"### \U0001f7e2 Approval recommended\n\n**Findings:** 5 {_v2_picture}\n\n"
            "<details>\nx\n</details>"
        ) == "not-clean",
    )

    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, twenty-second round (PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906)
    # Copilot review, sixth round): the CLOSER search in
    # `_find_details_regions` was asymmetric with the opener guard just
    # added -- `scan.find("</details>", ...)` accepted the FIRST literal
    # `</details>` it found, even one hidden inside a comment. A real
    # `<details>` containing a commented-out `<!-- </details> -->` before
    # its own genuine closer then truncated the region early, so content
    # still inside the real details section -- including a QUOTED
    # marker+heading+Findings sequence, exactly what a re-review's
    # "Resolved since last review" listing carries -- read as outside any
    # region and was wrongly treated as a genuine top-level block. Fixed
    # by looping the closer search past any candidate that itself falls
    # inside a comment. This is the reviewer's own reprex.
    check(
        "copilot_verdict: a real <details> containing a commented-out "
        "fake </details> before its true closer still correctly excludes "
        "a quoted marker+heading inside it",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n\n"
            "<details>\n<summary>Resolved since last review (1)</summary>\n\n"
            "<!-- </details> -->\n\n"
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            f"### \U0001f7e2 Approval recommended\n\n**Findings:** 5 {_v2_picture}\n\n"
            "</details>\n"
        ) == "clean",
    )

    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, twenty-second round: sweeping every
    # OTHER boundary search in copilot_overview.py for the same
    # comment-blindness (per the review's own instruction) found two more
    # genuine gaps, neither previously covered by any test:
    #
    # (a) The marker+heading START search itself (`_COPILOT_OVERVIEW_START`
    # in `_copilot_overview_block_spans`) never checked its own match
    # against comment spans at all. A marker whose own `<!--` got consumed
    # as the CLOSE of an EARLIER, unrelated, unclosed comment (which
    # `_find_html_comment_spans` already treats as extending to the end of
    # the string, matching every other unterminated-comment handling in
    # this module) was still trusted as a real block start.
    # The swallowed marker still opens no block. Since the orphan scan now
    # runs when no block is found (sixteenth round, r4101514487), the live
    # nonzero Findings line after the comment's close is read as an orphan,
    # and a nonzero orphan is decisive: not-clean, the fail-closed direction.
    check(
        "copilot_verdict: a marker swallowed by an earlier unclosed HTML "
        "comment is not trusted as a real block start, and its live nonzero "
        "Findings line still reads as not-clean",
        checker.copilot_verdict(
            "<!-- unterminated comment with no close\n\n"
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            f"### \U0001f7e2 Approval recommended\n\n**Findings:** 5 {_v2_picture}\n"
        ) == "not-clean",
    )
    # (b) The block-END search (`<details`/`##`, via `.search()`) also
    # never checked its own candidate against comment spans. A fake,
    # line-anchored `<details>` hidden inside a comment BETWEEN a genuine
    # marker+heading and its own real `**Findings:**` line truncated the
    # block before ever reaching that line, silently losing a real clean
    # finding down to no verdict. Both are fixed with the new
    # `_search_outside_comments` helper (the marker-start check needed a
    # STRICT containment variant, since a marker's own text IS a complete
    # HTML comment and a non-strict check would exclude every genuine
    # marker as "inside its own comment" -- see `_position_in_spans`'s own
    # docstring).
    check(
        "copilot_verdict: a fake <details> hidden inside a comment "
        "between a real marker+heading and its own real Findings line "
        "does not truncate the block before reaching that line",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n"
            "<!--\n<details>\n-->\n\n"
            "**Findings:** None\n\n"
            "<details>\nreal content\n</details>"
        ) == "clean",
    )

    # The FIRST block reads zero here, deliberately (PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906)
    # Copilot review, fifth round on this same pair of tests): the
    # previous version put the nonzero finding in the FIRST block, so the
    # test passed regardless of whether the second block was read at all
    # -- the first block's own nonzero already forces not-clean on its
    # own. Only the SECOND, later, top-level block carries the nonzero
    # finding here, so this test can only pass if that block is actually
    # recognised. Confirmed this discriminates: monkey-patched
    # `_copilot_overview_block_spans` in a scratch interpreter to return
    # only `spans[:1]` (simulating a broken later-block recognition that
    # silently discards every block after the first), re-ran this exact
    # body through `copilot_verdict`, and got 'clean' -- the wrong
    # answer, since only the first block's zero was then visible.
    # Reverting the patch and re-running produced 'not-clean' again, so
    # this check genuinely fails if the later-block path breaks.
    check(
        "copilot_verdict: a genuinely later top-level block AFTER a "
        "CLOSED <details> region still counts",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n\n"
            "<details>\n<summary>x</summary>\ny\n</details>\n\n"
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            f"### \U0001f7e2 Approval recommended\n\n**Findings:** 5 {_v2_picture}\n"
        ) == "not-clean",
    )

    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, twenty-third round: three more fail-open
    # gaps, each in a surface the twenty-second round's comment-blindness
    # sweep did not reach.
    #
    # (a) `copilot_verdict`'s AFFIRMATIVE-heading scan (`_has_valid_match`
    # over `COPILOT_AFFIRMATIVE_HEADER`) checked only the `cited`
    # backtick/quote mask, never HTML comment spans -- unlike the legacy
    # `Comments generated:` scan a few lines below it, already fixed for
    # exactly this gap. A commented-out `### Approval recommended`
    # followed by a live, uncited `Comments generated: 0` line was read
    # as a genuine affirmative heading and classified clean, with no live
    # heading anywhere in the body at all. Fixed with a new
    # comment-aware `_has_live_match`, used ONLY for the affirmative
    # heading -- see the fail-closed rationale in the comment above the
    # (deliberately unchanged) negative-heading check in
    # `copilot_verdict` for why the negative heading keeps the
    # citation-only scan: making IT comment-aware too would let a
    # commented-out `### Changes recommended` stop blocking, which is the
    # unsafe direction.
    check(
        "copilot_verdict: a commented-out affirmative heading does not "
        "pair with a live 'Comments generated: 0' to read as clean, with "
        "no live heading anywhere in the body",
        checker.copilot_verdict(
            "<!--\n### \U0001f7e2 Approval recommended\n-->\n\n"
            "Comments generated: 0\n"
        ) == "",
    )
    # The fail-closed choice from (a) stated explicitly: a commented-out
    # NEGATIVE heading must still count as blocking, alongside a live
    # affirmative heading -- reversing this (making the negative heading
    # comment-aware too) is the change this round deliberately did NOT
    # make.
    check(
        "copilot_verdict: a commented-out negative heading still blocks "
        "(fail-closed) even alongside a live affirmative heading and a "
        "live zero count",
        checker.copilot_verdict(
            "<!--\n### \U0001f534 Changes recommended\n-->\n\n"
            "### \U0001f7e2 Approval recommended\n\nComments generated: 0\n"
        ) == "not-clean",
    )
    # PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906) Copilot review, fifteenth round: `COPILOT_COMMENT_GENERATED`
    # was unanchored, treating prose ending with the phrase as a real count field
    # ("The documentation correctly describes Comments generated: 0").
    check(
        "copilot_verdict: unanchored prose ending with 'Comments generated: 0' "
        "is not a count field (states no verdict)",
        checker.copilot_verdict(
            "### \U0001f7e2 Approval recommended\n\n"
            "The documentation correctly describes Comments generated: 0\n"
        ) == "",
    )
    check(
        "copilot_verdict: real bare 'Comments generated: 0' line still classifies as clean",
        checker.copilot_verdict(
            "### \U0001f7e2 Approval recommended\n\n"
            "Comments generated: 0\n"
        ) == "clean",
    )
    check(
        "copilot_verdict: real bulleted '- **Comments generated:** 0' line still classifies as clean",
        checker.copilot_verdict(
            "### \U0001f7e2 Approval recommended\n\n"
            "- **Comments generated:** 0\n"
        ) == "clean",
    )
    #
    # (b) `_find_details_regions`'s CLOSER search (scripts/lib/
    # copilot_overview.py) was `scan.find("</details>", ...)` -- plain,
    # case-SENSITIVE -- while its own opener pattern
    # (`_COPILOT_DETAILS_OPEN`) is `re.IGNORECASE`. A real `</DETAILS>`
    # (uppercase) closer was never recognised, so that `<details>`
    # region silently extended to the end of the string, swallowing
    # every marker+heading pair AND every orphan `**Findings:**` line
    # after it -- including a genuine, live, nonzero one, which is the
    # unsafe direction (a real not-clean signal disappearing rather than
    # a real clean one appearing). Fixed with a case-insensitive closer
    # search over an ASCII-only lowercased copy (`str.translate`, always
    # length-preserving), matching the opener; the U+0130 check below
    # pins why `str.lower()` could not be used.
    check(
        "copilot_verdict: an uppercase </DETAILS> closer is still "
        "recognised, so a real nonzero orphan Findings line after it is "
        "not swallowed into 'clean'",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n"
            "**Review effort:** Lite  \n**Findings:** None\n\n"
            "<details>\n<summary>Resolved since last review</summary>\n\n"
            "- some quoted content\n</DETAILS>\n\n"
            f"**Findings:** 5 {_v2_picture}\n"
        ) == "not-clean",
    )
    # The adversarial review of the fix above found its `str.lower()`
    # length guard reachable: one U+0130 anywhere in the body changed the
    # lowered length, fell back to the case-sensitive search, and let the
    # same uppercase closer swallow a real nonzero block again.
    check(
        "copilot_verdict: a U+0130 (dotted capital I) elsewhere in the body "
        "does not disable the case-insensitive </DETAILS> closer match",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n"
            "No unresolved review issues remain (reviewer İlker).\n\n"
            "**Findings:** None\n\n"
            "<details>\n<summary>Resolved since last review (1)</summary>\n\n"
            "- item\n</DETAILS>\n\n"
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n"
            "**Findings:** 5 <picture><img></picture>\n"
        ) == "not-clean",
    )
    #
    # (c) `COPILOT_FINDINGS_LINE`'s own leading `(?:^|\n)` consumes the
    # PRECEDING newline when the match is not at the very start of the
    # string, so `m.start()` then points at that newline rather than at
    # the line's own first character. The citation mask never marks a
    # newline offset as cited (by design -- see
    # `_copilot_overview_block_spans`'s docstring), so
    # `match_is_cited(cited, m.start(), m.end())` always found an uncited
    # newline in range and reported the WHOLE line as uncited, even when
    # every real character of the line sat inside a double-backtick code
    # span: a whole `` **Findings:** None `` line, wrapped in double
    # backticks, still read as a live, uncited zero. Fixed with
    # `match_content_start` (originally `_findings_line_cite_start`,
    # generalised twenty-fourth round below), which checks citedness from
    # the line's own first CONTENT character (skipping the consumed
    # leading newline), in BOTH the block scan and the orphan scan.
    check(
        "copilot_verdict: an affirmative heading plus a double-backtick-"
        "wrapped '**Findings:** None' line (no other real field) states "
        "no verdict rather than clean",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n"
            + B + B + "**Findings:** None" + B + B + "\n"
        ) == "",
    )

    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, twenty-fourth round ("fix the class, not
    # only the three instances" directive): item (c) above fixed ONE
    # occurrence of a class that recurred through several more surfaces --
    # a citedness check reading a span that starts on a character the
    # `cited` mask never marks (a consumed newline or leading
    # indentation), or a structural tag scan that ignores citedness
    # entirely. `match_content_start` is now the ONE shared helper for
    # the first half, applied at every citedness check in both this file
    # and copilot_overview.py that touches a line-anchored pattern
    # (`_has_valid_match`/`_has_live_match` here, the VERDICT_CLEAN_
    # PATTERNS and FINDING_PATTERNS prose scans here, and
    # `COPILOT_FINDINGS_LINE`'s own two call sites in copilot_overview.py
    # -- see (c) above); `_find_details_regions`'s opener AND closer scans
    # and `_search_outside_comments`'s block-end scan now also consult the
    # `cited` mask at all, for the second half. Each check below reproduces
    # a distinct site; every one classified WRONG on `origin/main`
    # (verified against the pre-fix source directly, not inferred).

    # Site 1a: COPILOT_AFFIRMATIVE_HEADER via `_has_live_match`, the exact
    # heading-prefix counterpart to (c) above -- never fixed for the
    # heading patterns even though `_findings_line_cite_start` fixed it
    # for the Findings line two rounds ago. A double-backtick-cited
    # `### Approval recommended` heading (no other verdict field in the
    # body at all) used to read as a genuine, live affirmative heading,
    # and combined with a real, live v2 `**Findings:** None` block
    # elsewhere in the body -- with nothing that actually states approval
    # -- misclassified the whole thing clean.
    check(
        "copilot_verdict: a double-backtick-cited affirmative heading on a "
        "non-first line, with no other approval signal, states no verdict "
        "rather than clean",
        checker.copilot_verdict(
            "Some preceding narration line.\n\n"
            + B + B + "### \U0001f7e2 Approval recommended" + B + B + "\n\n"
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "**Findings:** None\n"
        ) == "",
    )

    # Site 1b: COPILOT_CHANGES_RECOMMENDED_HEADER via `_has_valid_match`, the
    # same gap on the sibling pattern `_has_valid_match` itself already covers.
    # A double-backtick-cited `### Changes recommended` used to read as a
    # genuine, live blocking heading and won over a real, live affirmative
    # heading plus a real, live zero Findings block -- misclassifying a
    # genuinely clean review as not-clean (the safe direction, but still
    # the wrong answer for a review that never said "Changes recommended"
    # at all).
    check(
        "copilot_verdict: a double-backtick-cited negative heading on a "
        "non-first line does not block a genuinely clean review",
        checker.copilot_verdict(
            "Some preceding narration line.\n\n"
            + B + B + "### \U0001f534 Changes recommended" + B + B + "\n\n"
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n"
            "**Findings:** None\n"
        ) == "clean",
    )

    # Site 2: `COPILOT_FINDINGS_LINE` itself still had a narrower gap even
    # after (c)'s fix: `_findings_line_cite_start` only skipped the
    # consumed newline, not the up-to-3 literal leading spaces the pattern
    # also permits. Two literal indentation spaces (genuinely OUTSIDE the
    # double-backtick citation) ahead of a wholly-cited
    # `` **Findings:** None `` line made `match_is_cited` check from an
    # uncited indentation offset and report the whole line uncited, live,
    # zero -- misclassifying a body with no real overview field at all as
    # clean.
    check(
        "copilot_verdict: two leading indentation spaces before a "
        "double-backtick-wrapped '**Findings:** None' line still states "
        "no verdict rather than clean",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n"
            "  " + B + B + "**Findings:** None" + B + B + "\n"
        ) == "",
    )

    # PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906) Copilot review, fourteenth round: `COPILOT_FINDINGS_LINE` consumed
    # trailing whitespace at the end of the line inside `rest` and the match,
    # so when `**Findings:** None` was cited inside double backticks with
    # trailing spaces (` ``**Findings:** None``  \n`), `m.end()` included
    # those uncited trailing spaces, causing `match_is_cited` to return False
    # and treating the cited zero as live clean evidence.
    check(
        "copilot_verdict: trailing spaces on a line with a double-backtick-wrapped "
        "'**Findings:** None' line do not cause the match to include uncited offsets",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n"
            "  " + B + B + "**Findings:** None" + B + B + "  \n"
        ) == "",
    )
    check(
        "copilot_verdict: uncited '**Findings:** None' with trailing spaces "
        "still classifies as clean",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n"
            "**Findings:** None  \n"
        ) == "clean",
    )
    check(
        "copilot_verdict: a bare '**Findings:**  ' line with no count fails closed (states no verdict)",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n"
            "**Findings:**  \n"
        ) == "",
    )

    # Site 3: `_find_details_regions`'s CLOSER scan checked comment spans
    # but never the `cited` mask at all -- a double-backtick-quoted
    # `` </details> `` sitting inside a genuinely open `<details>` region,
    # ahead of that region's own real closer, was accepted as the real
    # closer and truncated the region there. Content still nested inside
    # the real `<details>` (a full marker+heading+Findings:None sequence,
    # exactly what a re-review's "Resolved since last review" listing
    # quotes) then read as OUTSIDE any details region and was trusted as a
    # genuine, current, top-level block -- misclassifying purely
    # historical/quoted content as a real clean verdict.
    check(
        "copilot_verdict: a double-backtick-cited fake </details> closer "
        "inside a live <details> region does not expose the quoted "
        "marker+heading+Findings sequence nested past it as a real block",
        checker.copilot_verdict(
            "<details>\n<summary>Resolved since last review (1)</summary>\n\n"
            + B + B + "</details>" + B + B + "\n\n"
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n"
            "</details>\n"
        ) == "",
    )

    # Site 3, opener half: the OPENER scan had the identical gap,
    # symmetrically. A double-backtick-cited `` <details> `` used to be
    # accepted as a real opener and paired with the NEXT genuine
    # `</details>` closer, however far away, engulfing a real, live,
    # nonzero marker+heading+Findings block in between -- dropping a real
    # not-clean finding down to no-verdict, the dangerous direction (the
    # same shape PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906)'s fifth round already fixed for an opener hidden
    # inside an HTML comment).
    check(
        "copilot_verdict: a double-backtick-cited fake <details> opener "
        "does not pair with a later real </details> and engulf a real "
        "nonzero block between them",
        checker.copilot_verdict(
            B + B + "<details>" + B + B + "\n"
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            f"### \U0001f7e2 Approval recommended\n\n**Findings:** 5 {_v2_picture}\n\n"
            "<details>\nx\n</details>"
        ) == "not-clean",
    )

    # Site 4: `_search_outside_comments`, used for `_copilot_overview_
    # block_spans`'s own block-END search over `_COPILOT_DETAILS_OPEN` /
    # `_COPILOT_NEXT_HEADING`, had the same gap as the details-region scans
    # above -- it checked comment spans but never the `cited` mask. A
    # double-backtick-quoted `` <details> `` mid-body, describing the
    # format in prose rather than opening a region, was still read as a
    # live block-end marker and truncated the v2 block there, before it
    # ever reached the real `**Findings:**` line -- reading a genuinely
    # clean review as no verdict at all.
    check(
        "copilot_verdict: a double-backtick-cited <details> mention "
        "between an overview heading and its real Findings line does not "
        "truncate the block early",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n"
            + B + B + "<details>" + B + B + "\n\n"
            "**Findings:** None\n"
        ) == "clean",
    )

    # Site 5: `VERDICT_CLEAN_PATTERNS`'s Anthropic-plugin clean template is
    # `^[ \t]*(?:\*{1,3})?No\s+issues\s+found\...` under MULTILINE -- `^`
    # is zero-width so it never consumes a newline, but the match still
    # includes any literal leading `[ \t]*` indentation it permits. Two
    # literal indentation spaces (genuinely outside a double-backtick
    # citation) ahead of an otherwise wholly-cited
    # `` No issues found. Checked for bugs and CLAUDE.md compliance. ``
    # line made `match_is_cited` check from an uncited indentation offset
    # and misclassify a mere citation of the template as a real clean
    # verdict.
    check(
        "classify_verdict: two leading indentation spaces before a "
        "double-backtick-wrapped clean-template citation do not classify "
        "clean",
        checker.classify_verdict(
            "  " + B + B
            + "No issues found. Checked for bugs and CLAUDE.md compliance."
            + B + B + "\n"
        ) == "",
    )

    # Site 6: `FINDING_PATTERNS` carries two more line-anchored entries --
    # `(?:^|\n)[ \t]*\*\*Nits?\*\*` and `(?:^|\n)[ \t]*\*\*Non-blocking\*\*`
    # -- with the identical newline-consumption gap as (c) and site 1
    # above, reached through `_unresolved_finding_pattern` rather than
    # `copilot_verdict`. A double-backtick-cited `**Nits**` heading on a
    # non-first line, with nothing else in the body, used to read as a
    # real unresolved finding.
    check(
        "_unresolved_finding_pattern: a double-backtick-cited '**Nits**' "
        "heading on a non-first line is not an unresolved finding",
        checker._unresolved_finding_pattern(
            "Some preceding line of review prose.\n\n"
            + B + B + "**Nits**" + B + B + "\n"
        ) is None,
    )

    # The six snippets of ai-config#7192, each in a review that ends clean,
    # and the near misses that must keep blocking.
    tail = "\n\n[FINDINGS_COUNT: 0]\n\n### Verdict: Ready for merge\n"
    head = "| # | Part | Status |\n|---|---|---|\n"
    for name, text, want in (
        ("'block' as a noun in a quoted comment",
         "```gd\n## Alternate rank, a friendly block's flank file\n```", "clean"),
        ("'block' as a noun in a heading",
         "## Alternate rank, a friendly block's flank file\n\nMatches.", "clean"),
        ("a FIXED '3a blocking' row", head + "| 1 | 3a blocking | FIXED |", "clean"),
        ("a FIXED '3b blocking' row", head + "| 2 | 3b blocking | FIXED |", "clean"),
        ("a NOT A DEFECT '3a blocking' row",
         head + "| 3 | 3a blocking | NOT A DEFECT |", "clean"),
        ("an empty Blocking findings section",
         "### Blocking findings\n\nNo blocking findings.", "clean"),
        ("a Blocking findings section with an item",
         "### Blocking findings\n\n1. The parser drops the last row.", "not-clean"),
        ("a Blocking findings section that says none, then lists one",
         "### Blocking findings\n\nNo blocking findings.\n\n"
         "1. **Blocking**: the parser drops the last row.", "not-clean"),
        ("a Blocking findings section that says none, however one",
         "### Blocking findings\n\nNone, however the parser drops a row.",
         "not-clean"),
        ("an empty Blocking issues section saying None",
         "### Blocking issues\n\nNone.", "clean"),
        ("a Blocking findings section with a finding after None on its line",
         "### Blocking findings\n\nNone. The parser drops the last row.",
         "not-clean"),
        ("a Blocking findings section whose earlier ones are unfixed",
         "### Blocking findings\n\nNo blocking findings from round 1 were fixed.",
         "not-clean"),
        ("a Blocking findings section with a table after None",
         "### Blocking findings\n\nNone.\n\n| # | Finding |\n|---|---|\n"
         "| 1 | drops a row |", "not-clean"),
        ("a Blocking findings section with a deeper heading after None",
         "### Blocking findings\n\nNone.\n\n#### Parser drops the last row",
         "not-clean"),
        ("a Blocking findings section with a paragraph after None",
         "### Blocking findings\n\nNone.\n\nThe parser drops the last row.",
         "not-clean"),
        ("a Blocking findings section with a fenced finding after None",
         "### Blocking findings\n\nNone.\n\n```\nThe parser drops the last "
         "row.\n```", "not-clean"),
        ("a Blocking findings section with a quoted finding after None",
         "### Blocking findings\n\nNone.\n\n\"The parser drops the last "
         "row.\"", "not-clean"),
        ("a Blocking findings section with a quoted finding beside None",
         "### Blocking findings\n\nNone. \u201cThe parser drops the last "
         "row.\u201d", "not-clean"),
        ("a Blocking findings section with a code span after None",
         "### Blocking findings\n\nNone.\n\n`parse()` `last row`",
         "not-clean"),
        ("an empty Blocking section before a Non-blocking heading",
         "### Blocking findings\n\nNone.\n\n### Non-blocking findings\n\n"
         "None.", "clean"),
        ("a code span before the words of a second Blocking heading",
         "### Blocking findings\n\nNone.\n\n### `parse()` Blocking issues\n\n"
         "None.", "not-clean"),
        ("an empty Blocking findings section with CRLF line ends",
         "### Blocking findings\r\n\r\nNone.\r\n\r\n### Summary\r\n", "clean"),
        ("a Blocking findings section with CRLF line ends and a finding",
         "### Blocking findings\r\n\r\nNone.\r\n\r\nThe parser drops a row.\r\n",
         "not-clean"),
        ("a second Blocking heading after a lone carriage return",
         "### Blocking findings\n\nNone.\n\n### Summary\n\n\r"
         "### Blocking issues\n\n```\nx drops a row\n```\n", "not-clean"),
        ("a code span on the Blocking heading",
         "### Blocking findings `x`\n\nNone.", "not-clean"),
        ("an empty Blocking section beside one with a fenced finding",
         "### Blocking findings\n\nNone.\n\n### Blocking issues\n\nNone.\n\n"
         "```\nThe parser drops the last row.\n```", "not-clean"),
        ("other words on the Blocking heading",
         "### Blocking findings remain\n\nNone fixed.", "not-clean"),
    ):
        body = text + tail
        check(f"classify_verdict: {name} is {want} (ai-config#7192)",
              checker.classify_verdict(body) == want)
        check(f"_unresolved_finding_pattern: {name} is {want} (ai-config#7192)",
              (checker._unresolved_finding_pattern(body) is None) == (want == "clean"))

    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, twelfth round: COPILOT_COMMENT_COUNT's
    # `(\d+)` was unbounded, and `int()` on a run past a few thousand
    # digits raises ValueError uncaught -- pre-existing on main, crashing
    # the merge-gate classifier instead of failing closed. Now bounded to
    # 1-6 digits with a lookbehind/lookahead pair, so a longer run matches
    # nothing at all (not a truncated head or tail of itself) and is
    # treated as a present-but-unparseable source.
    check(
        "copilot_verdict: a 5000-digit legacy 'Comments generated:' count "
        "does not crash and does not classify clean",
        checker.copilot_verdict(
            "### \U0001f7e2 Approval recommended\n\n"
            "<details>\n- **Comments generated:** " + ("9" * 5000) + "\n</details>"
        ) != "clean",
    )

    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, sixteenth round (PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906)
    # Copilot review, "fix the class" directive): two more fail-open
    # shapes, one per item in the review.
    #
    # Item 1: `(?!\d)` on COPILOT_COMMENT_COUNT only guards against MORE
    # DIGITS following the count, not against arbitrary trailing text of
    # any other kind -- `Comments generated: 0oops` matched `0` as a
    # complete count, since `o` is not a digit either. Checked every
    # legacy fixture in this file for what actually follows a real count:
    # only whitespace, end of line, end of body, or the literal word
    # `new` ever appear (`0 new`, bare `2`, bare `0` at the end of the
    # body) -- never anything else -- so the fix requires the token to
    # actually END there rather than merely not be followed by one more
    # digit.
    check(
        "copilot_verdict: a legacy 'Comments generated: 0oops' does not "
        "read as a complete zero count",
        checker.copilot_verdict(
            "### \U0001f7e2 Approval recommended\n\n"
            "<details>\n- **Comments generated:** 0oops\n</details>"
        ) != "clean",
    )
    #
    # Item 2: even a correctly-anchored, correctly-unindented-per-the-old-
    # rule `**Findings:**` line can still be non-rendered content: an
    # indented CommonMark code block (4+ spaces), or hidden inside a
    # multi-line HTML comment starting at column zero -- neither of which
    # a citation mask (fences/quotes/code-spans only) or a bare line
    # anchor excludes. The fix is structural: `COPILOT_FINDINGS_LINE` is
    # now bounded to at most 3 leading spaces, and the search is further
    # restricted to the actual overview block
    # (`_copilot_overview_block_spans` in scripts/lib/copilot_overview.py)
    # with any match landing inside an HTML comment rejected outright.
    # These four constructed bodies all carry a REAL overview block (the
    # marker and heading are present and correctly formed) with the fake
    # `**Findings:** None` specifically placed to trip one of the four
    # new rules: 4-space indentation, an HTML comment, after the block's
    # own `<details>`, and in a later `##` section.
    check(
        "copilot_verdict: a 4-space-indented '**Findings:** None' (a "
        "CommonMark code block) inside a real overview block is not read "
        "as the real field",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n"
            "Real content, no genuine Findings field.\n\n"
            "    **Findings:** None\n\n"
            "<details>\n<summary>x</summary>\ny\n</details>"
        ) == "",
    )
    check(
        "copilot_verdict: a '**Findings:** None' hidden inside a "
        "multi-line HTML comment inside a real overview block is not "
        "read as the real field",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n"
            "Real content, no genuine Findings field.\n\n"
            "<!--\n**Findings:** None\n-->\n\n"
            "<details>\n<summary>x</summary>\ny\n</details>"
        ) == "",
    )
    check(
        "copilot_verdict: a '**Findings:** None' placed AFTER the block's "
        "own <details> section is not read as the real field",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n"
            "Real content.\n\n"
            "<details>\n<summary>x</summary>\ny\n</details>\n\n"
            "**Findings:** None\n"
        ) == "",
    )
    check(
        "copilot_verdict: a '**Findings:** None' in a LATER '##' section "
        "is not read as the real field",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n"
            "Real content.\n\n"
            "## Something else\n\n"
            "**Findings:** None\n"
        ) == "",
    )
    # Negative control, alongside the four rejections above: the real
    # overview block itself must still classify clean, proving the region
    # restriction excludes the fake ZERO lines without excluding the real
    # one. (A fake NONZERO line outside every block is no longer excluded;
    # see the note after this check.)
    check(
        "copilot_verdict: the real overview block's own 'Findings: None' "
        "still classifies clean alongside a LATER, fake one in a "
        "different section",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n"
            "**Findings:** None\n\n"
            "<details>\n<summary>x</summary>\ny\n</details>\n\n"
            "## Something else\n\n"
            "**Findings:** None\n"
        ) == "clean",
    )
    # The fake line above is a ZERO on purpose. An uncited top-level
    # NONZERO Findings line outside every block is decisive (see
    # _copilot_v2_findings_count's orphan scan), because it can be a real
    # block's own content orphaned by a cited marker -- the PR
    # [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906)
    # adversarial review's regression, pinned below.
    check(
        "copilot_verdict: a real block orphaned by a code-span-cited marker "
        "still counts its nonzero Findings line, even when a later clean "
        "block follows",
        checker.copilot_verdict(
            "``<!-- ccr-overview-v2 -->``\n\n## Copilot review overview\n\n"
            "### Approval recommended\n\n**Findings:** 5 <picture><img></picture>\n\n"
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n"
        ) == "not-clean",
    )
    # PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906) Copilot review, sixteenth round:
    # `_copilot_v2_findings_count` previously returned `None` early when `blocks` was empty,
    # skipping the orphan scan entirely. A cited marker followed by a live nonzero Findings line
    # with NO later block returned no verdict ("") instead of "not-clean".
    check(
        "copilot_verdict: a real block orphaned by a code-span-cited marker "
        "with no subsequent blocks still counts its nonzero Findings line as not-clean",
        checker.copilot_verdict(
            "``<!-- ccr-overview-v2 -->``\n\n## Copilot review overview\n\n"
            "### Approval recommended\n\n**Findings:** 5 <picture><img></picture>\n"
        ) == "not-clean",
    )
    check(
        "copilot_verdict: a cited marker with an uncited Findings: None line "
        "and no subsequent block yields no verdict (absent overview, cannot manufacture clean)",
        checker.copilot_verdict(
            "``<!-- ccr-overview-v2 -->``\n\n## Copilot review overview\n\n"
            "### Approval recommended\n\n**Findings:** None\n"
        ) == "",
    )
    check(
        "copilot_verdict: an uncited top-level nonzero Findings line in a "
        "LATER section is decisive, not ignored",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n"
            "**Findings:** None\n\n"
            "## Something else\n\n"
            "**Findings:** 5 <picture><img></picture>\n"
        ) != "clean",
    )
    check(
        "copilot_verdict: an uncited top-level UNPARSEABLE Findings line "
        "outside every block gives no verdict",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n"
            "**Findings:** None\n\n"
            "## Something else\n\n"
            "**Findings:** several\n"
        ) == "",
    )
    # PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906)
    # Copilot review, eleventh round: both fields are one-line constructs in
    # every real body, so a line break inside either is malformed prose and
    # must not be trusted as the real field.
    check(
        "copilot_verdict: a legacy 'Comments generated' phrase split across "
        "a line break is not a zero-count source",
        checker.copilot_verdict(
            "### \U0001f7e2 Approval recommended\n\nComments\ngenerated: 0\n"
        ) != "clean",
    )
    check(
        "copilot_verdict: a line-broken '<!--\\nccr-overview-v2\\n-->' "
        "comment does not open a v2 block",
        checker.copilot_verdict(
            "<!--\nccr-overview-v2\n-->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n"
        ) != "clean",
    )

    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, seventeenth round (PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906)
    # Copilot review, second round on `_copilot_overview_block_spans`):
    # the marker and heading were two INDEPENDENTLY optional block-start
    # signals rather than one combined requirement, and the marker had no
    # line anchor.
    check(
        "copilot_verdict: a bare marker with no heading following it "
        "opens no block",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n### \U0001f7e2 Approval recommended\n\n"
            "prose\n\n**Findings:** None\n"
        ) == "",
    )
    check(
        "copilot_verdict: a marker followed (much later, past an "
        "unrelated section) by the heading opens no block",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n### \U0001f7e2 Approval recommended\n\n"
            "prose\n\n## Some unrelated section\n\nmore prose\n\n"
            "## Copilot review overview\n\n**Findings:** None\n"
        ) == "",
    )
    check(
        "copilot_verdict: a blockquoted marker does not open a block",
        checker.copilot_verdict(
            "> <!-- ccr-overview-v2 -->\n> \n> ## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n"
        ) == "",
    )
    check(
        "copilot_verdict: a mid-line marker (quoted in prose) does not "
        "open a block",
        checker.copilot_verdict(
            "Quoting: <!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n"
        ) == "",
    )
    check(
        "copilot_verdict: a marker whose heading is separated from it by "
        "a line of prose does not open a block",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\nSome prose in between.\n"
            "## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n"
        ) == "",
    )
    check(
        "copilot_verdict: the real fixture shape (marker immediately "
        "followed by its heading, blank line between) still classifies "
        "clean",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n"
            "**Review effort:** Lite  \n**Findings:** None\n\n"
            "<details>\n<summary>x</summary>\ny\n</details>"
        ) == "clean",
    )
    check(
        "copilot_verdict: a marker directly adjacent to its heading (no "
        "blank line at all) still opens a block",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None"
        ) == "clean",
    )
    # Several marker+heading pairs: the any-nonzero-wins rule already
    # combining several Findings lines WITHIN one block extends across
    # separate blocks with no additional logic, since every block's
    # candidate lines feed the same combine loop.
    check(
        "copilot_verdict: two blocks, first 'None' then second nonzero, "
        "is not clean (order does not matter)",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n\n"
            "<details>\nx\n</details>\n\n"
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            f"### \U0001f7e2 Approval recommended\n\n**Findings:** 5 {_v2_picture}\n"
        ) == "not-clean",
    )
    check(
        "copilot_verdict: two blocks, first nonzero then second 'None', "
        "is not clean (order does not matter)",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            f"### \U0001f7e2 Approval recommended\n\n**Findings:** 5 {_v2_picture}\n\n"
            "<details>\nx\n</details>\n\n"
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n"
        ) == "not-clean",
    )
    check(
        "copilot_verdict: two blocks, both 'None', is clean",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n\n"
            "<details>\nx\n</details>\n\n"
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n"
        ) == "clean",
    )

    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, eighteenth round (PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906)
    # Copilot review, third round): the heading in `_COPILOT_OVERVIEW_START`
    # was only `\b`-bounded, so `## Copilot review overview quoted` --
    # extra text after the real heading words -- still satisfied the word
    # boundary (the space before "quoted" already is one) and opened a
    # trusted block. Anchored the heading to the end of its own line
    # instead (`[ \t]*(?=\r?\n|$)`), so any real trailing content fails
    # the match. Also fixed [ai-config#3917](https://github.com/Morrison-Lab/ai-config/issues/3917) item 2 while touching this same
    # pattern: the marker-to-heading bridge required a bare `\n`, so a
    # CRLF body's marker line (ending `\r\n`) could never satisfy it --
    # the `\r` is neither `[ \t]` nor `\n` -- and the whole body read as
    # carrying no v2 overview. Fixed to `\r?\n`, matching every other
    # line-anchor in this module, which already tolerate a `\r` for free.
    check(
        "copilot_verdict: a heading with trailing text after it "
        "('## Copilot review overview quoted') opens no block",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview quoted\n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n"
        ) == "",
    )
    check(
        "copilot_verdict: a CRLF marker-to-heading bridge still finds "
        "the block",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\r\n\r\n## Copilot review overview\r\n\r\n"
            "### \U0001f7e2 Approval recommended\r\n\r\n**Findings:** None"
        ) == "clean",
    )

    # This PR's own review, finding 1: `_COPILOT_DETAILS_OPEN` used a
    # trailing `\b`, which only asserts a transition between a word and
    # non-word character -- `<details:evil>` and `<details-evil>` both
    # satisfy that at the character right after "details" (":" and "-"
    # are equally non-word), so either malformed shape was accepted as a
    # real `<details>` opener. Since it has no matching `</details>`
    # anywhere, the (fail-closed) unterminated-opener handling then
    # extends a bogus details region all the way to the end of the
    # string, and a genuine marker+heading pair following it gets
    # wrongly excluded as "inside an already-open details region" --
    # hiding a real, uncited, would-be-clean v2 block down to no verdict.
    # Fixed with a lookahead requiring a real tag-name delimiter
    # (whitespace, `/`, or `>`), the same set `_copilot_tag_name` already
    # uses for a badge's own tag name.
    check(
        "copilot_verdict: a malformed '<details:evil>' opener does not "
        "exclude a genuine block that follows it",
        checker.copilot_verdict(
            "<details:evil>\n\n"
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n"
        ) == "clean",
    )
    check(
        "copilot_verdict: a malformed '<details-evil>' opener does not "
        "exclude a genuine block that follows it",
        checker.copilot_verdict(
            "<details-evil>\n\n"
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n"
        ) == "clean",
    )
    # A malformed `<details/evil>` opener must NOT open a details region
    # (PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906) Copilot review, eleventh round): accepting any trailing slash
    # in `_COPILOT_DETAILS_OPEN` let `<details/evil>` hide later nonzero
    # findings down to a false clean.
    check(
        "copilot_verdict: a malformed '<details/evil>' opener does not "
        "hide a later live nonzero finding inside a fake details region",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n\n"
            f"<details/evil>\n\n**Findings:** 5 {_v2_picture}\n\n"
            "</details>\n"
        ) == "not-clean",
    )
    # A genuine `<details open>`/`<details/>` opener must still match
    # (the delimiter set admits whitespace and `/`, not just `>`).
    check(
        "copilot_verdict: a marker+heading pair still nested inside a "
        "genuine '<details open>' region is still excluded",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            f"### \U0001f7e2 Approval recommended\n\n**Findings:** 5 {_v2_picture}\n\n"
            "<details open>\n<summary>Resolved since last review (1)</summary>\n\n"
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n"
            "</details>\n"
        ) == "not-clean",
    )

    # This PR's own review, finding 2: the marker+heading block-start
    # scan (`_COPILOT_OVERVIEW_START.finditer` inside
    # `_copilot_overview_block_spans`) never checked its own match
    # against the caller's `cited` mask (fences/quotes/code-spans) at
    # all -- only the details-region and HTML-comment exclusions were
    # applied there. A single-line two-backtick code span wrapping just
    # the marker (` ``<!-- ccr-overview-v2 --> `` `) or just the heading
    # (` ``## Copilot review overview`` `) on its own line is a genuine
    # citation: `strip_cited_finding_vocab_with_mask`'s inline-code pass
    # only strips the SINGLE backtick pairs (consuming each doubled
    # backtick as an empty span), leaving the quoted text itself intact
    # in `scan` with the mask correctly marking it cited -- exactly the
    # shape a body describing the ccr-overview-v2 format in prose would
    # produce. Checking the mask against the WHOLE combined multi-line
    # match would never fire (a mask's newline positions are always 0,
    # and the marker-to-heading bridge always crosses one), so the fix
    # checks the marker's own span and the heading's own span
    # separately, rejecting the block start if EITHER is wholly cited.
    check(
        "copilot_verdict: a marker cited as a single-line code span "
        "does not open a real block, even with a genuine affirmative "
        "heading and an uncited 'Findings: None' line following it",
        checker.copilot_verdict(
            "``<!-- ccr-overview-v2 -->``\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n"
        ) != "clean",
    )
    check(
        "copilot_verdict: a heading cited as a single-line code span "
        "does not open a real block, even with a genuine affirmative "
        "heading and an uncited 'Findings: None' line following it",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n``## Copilot review overview``\n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n"
        ) != "clean",
    )
    # PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906) Copilot review, fourteenth round: `_COPILOT_OVERVIEW_START`
    # capture group 2 included trailing spaces `[ \t]*`, so when the heading
    # was cited in double backticks with trailing spaces on the line
    # (` ``## Copilot review overview``  \n`), group 2's span included those
    # uncited trailing spaces, causing `match_is_cited` to return False and
    # opening a trusted block.
    check(
        "copilot_verdict: a heading cited as a single-line code span with trailing spaces "
        "does not open a real block",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n``## Copilot review overview``  \n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n"
        ) != "clean",
    )
    check(
        "copilot_verdict: a marker/heading pair BOTH cited as separate "
        "single-line code spans does not open a real block",
        checker.copilot_verdict(
            "``<!-- ccr-overview-v2 -->``\n\n``## Copilot review overview``\n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n"
        ) != "clean",
    )
    # A genuine, uncited marker+heading must still open a real block --
    # the fix must not exclude every block outright.
    check(
        "copilot_verdict: an uncited marker+heading pair still opens a "
        "real block after the citation-mask fix",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n"
        ) == "clean",
    )

    # This PR's own review, finding 3: `_find_details_regions` closed an
    # OUTER `<details>` at the FIRST `</details>` found after it, which
    # for a NESTED body is the INNER details' own closer, not the
    # outer's true one. Content between that inner closer and the
    # outer's real closer then read as OUTSIDE any details region at
    # all, so a marker+heading pair placed there -- still genuinely
    # nested inside the outer `<details>`, exactly what a re-review's
    # own "Resolved since last review" listing can quote -- was wrongly
    # treated as a real top-level block. Fixed by tracking depth across
    # a merged, position-ordered walk of every opening and closing tag,
    # so a region only closes when depth returns to 0 and a nested
    # opening never starts a region of its own. The nonzero finding
    # sits ONLY in the wrongly-included block, discriminating exactly
    # like the "twentieth round" single-level-nesting test above: if the
    # depth tracking regresses to closing on the first inner
    # `</details>` again, this reads not-clean instead of clean.
    check(
        "copilot_verdict: a marker+heading pair placed after an INNER "
        "</details> but before its OUTER </details> is still excluded "
        "as a real top-level block",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n\n"
            "<details>\n<summary>Outer</summary>\n\n"
            "<details>\n<summary>Inner (nested)</summary>\n\ninner content\n"
            "</details>\n\n"
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            f"### \U0001f7e2 Approval recommended\n\n**Findings:** 5 {_v2_picture}\n"
            "</details>\n"
        ) == "clean",
    )

    # Timing regression test for the depth-tracking merge above: a
    # single `<details>` nested ~12,000 levels deep, at a fixed 262,144
    # characters, so a future reimplementation that sorts the combined
    # open/close event list (O(m log m)) or re-scans per level (O(n^2))
    # regresses this rather than silently shipping.
    _deep_nest_header = (
        "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
        "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n\n"
    )
    _deep_nest_open = "<details>\n"
    _deep_nest_close = "</details>\n"
    _deep_nest_depth = (
        262144 - len(_deep_nest_header) - len("x\n")
    ) // (len(_deep_nest_open) + len(_deep_nest_close))
    _deep_nest_body = (
        _deep_nest_header
        + _deep_nest_open * _deep_nest_depth
        + "x\n"
        + _deep_nest_close * _deep_nest_depth
    )
    _dn_secs, _dn_verdict = best_of_three(checker.copilot_verdict, _deep_nest_body)
    check(
        "copilot_verdict on a single <details> nested ~12,000 levels "
        "deep at 262,144 characters scales linearly (< 1s)",
        _dn_verdict == "clean" and _dn_secs < 1.0,
    )

    # Timing regression tests ([ai-config#3917](https://github.com/Morrison-Lab/ai-config/issues/3917), PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906) Copilot
    # review, third round): `_position_in_spans` scanned every HTML-comment
    # span linearly for every Findings-line match, making the OVERALL cost
    # O(comments x findings) -- and since each block's own marker is
    # itself a complete HTML comment, the comment-span list grows with the
    # block count too. Measured before the fix (`bisect` over the
    # start-sorted spans instead of a linear scan) at a fixed 262,144
    # characters: 1000 blocks 0.053s, 2000 blocks 0.188s -- clearly
    # super-linear. Two adversarial shapes, both at 262,144 characters:
    # many small HTML comments interleaved with many Findings lines
    # within ONE block (stresses a large comment-span list against many
    # lookups), and many separate marker+heading blocks (the exact [#3917](https://github.com/Morrison-Lab/ai-config/issues/3917)
    # reprex shape).
    _many_comments_unit = "<!-- c -->\n**Findings:** None\n"
    _many_comments_header = (
        "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
        "### \U0001f7e2 Approval recommended\n\n"
    )
    _many_comments_reps = (262144 - len(_many_comments_header)) // len(_many_comments_unit)
    _many_comments_body = (
        _many_comments_header + _many_comments_unit * _many_comments_reps
    )
    _mc_secs, _mc_verdict = best_of_three(
        checker.copilot_verdict, _many_comments_body
    )
    check(
        "copilot_verdict on 262,144 characters of many HTML comments "
        "interleaved with many Findings lines in one block scales "
        "linearly (< 1s)",
        _mc_verdict == "clean" and _mc_secs < 1.0,
    )
    _many_blocks_unit = (
        "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
        "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n\n"
        "<details>\nx\n</details>\n\n"
    )
    _many_blocks_reps = 262144 // len(_many_blocks_unit)
    _many_blocks_body = _many_blocks_unit * _many_blocks_reps
    _mb_secs, _mb_verdict = best_of_three(
        checker.copilot_verdict, _many_blocks_body
    )
    check(
        "copilot_verdict on 262,144 characters of many separate "
        "marker+heading blocks (the [#3917](https://github.com/Morrison-Lab/ai-config/issues/3917) reprex shape) scales linearly "
        "(< 1s)",
        _mb_verdict == "clean" and _mb_secs < 1.0,
    )

    # PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906) Copilot review, eighth round: the shape above still
    # includes a `<details>...</details>` after every block, so each
    # block's own END search finds `<details` almost immediately and
    # never exercises the actual regression. A body with many
    # marker+heading blocks and NO `<details` anywhere ran that END
    # search all the way to end-of-string for EVERY block instead --
    # `_COPILOT_DETAILS_OPEN.search()` never matches, and a regex search
    # that fails to match still costs O(remaining length) to conclude
    # that, making the total cost O(blocks x body-length). Measured
    # before the fix (bounding each block's END search at the next
    # block's own start, since blocks come from one ordered `finditer`),
    # at a fixed 262,144 characters: 10 blocks 0.0002s, 100 blocks
    # 0.0076s, 500 blocks 0.1874s, ~2,570 blocks (the full 262,144-char
    # fill) 4.68s -- clearly super-linear, and this test fails at
    # ec596d5f. After the fix, the same ~2,570-block body runs in
    # ~0.01-0.1s depending on entry point.
    _many_blocks_no_details_unit = (
        "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
        "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n\n"
    )
    _many_blocks_no_details_reps = (
        262144 // len(_many_blocks_no_details_unit)
    )
    _many_blocks_no_details_body = (
        _many_blocks_no_details_unit * _many_blocks_no_details_reps
    )
    _mbnd_secs, _mbnd_verdict = best_of_three(
        checker.copilot_verdict, _many_blocks_no_details_body
    )
    check(
        "copilot_verdict on 262,144 characters of 500+ separate "
        "marker+heading blocks with NO <details anywhere scales "
        "linearly (well under 1s), not O(blocks x body-length)",
        _mbnd_verdict == "clean" and _mbnd_secs < 1.0,
    )

    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, thirteenth round (PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906)
    # Copilot review): COPILOT_FINDINGS_LINE was unanchored, matching
    # `**Findings:**` anywhere in the body -- mid-sentence prose quoting an
    # earlier round's overview, or a blockquoted copy -- and reading it as
    # the real v2 zero-count source for an affirmative review that carries
    # no genuine overview field. Anchored to the start of a Markdown line
    # (optional leading whitespace only, matching the real [#1635](https://github.com/Lacaedemon/sparta/pull/1635) fixture
    # shape), so neither case matches any more and the affirmative heading
    # states no verdict instead of clean.
    check(
        "copilot_verdict: an affirmative heading plus a mid-line prose "
        "'**Findings:** None' phrase (no real overview field) states no "
        "verdict rather than clean",
        checker.copilot_verdict(
            "### \U0001f7e2 Approval recommended\n\n"
            "Earlier output said **Findings:** None\n"
        ) == "",
    )
    check(
        "copilot_verdict: an affirmative heading plus a blockquoted copy "
        "of '**Findings:** None' (no real overview field) states no "
        "verdict rather than clean",
        checker.copilot_verdict(
            "### \U0001f7e2 Approval recommended\n\n"
            "> **Findings:** None\n"
        ) == "",
    )
    check(
        "copilot_verdict: the real overview shape ('**Findings:**' as its "
        "own line, inside the real block) still classifies clean after "
        "the anchoring fix",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n"
            "**Review effort:** Lite  \n**Findings:** None"
        ) == "clean",
    )

    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, fourteenth round: `_copilot_tag_name`
    # stopped its alnum scan at the first non-alnum character without
    # checking that character was a valid tag-name delimiter, so
    # `<img:evil>` and `<picture:evil>` -- neither a real tag -- scanned as
    # plain "img"/"picture" names and counted as real badges.
    # `0 <img:evil>` used to parse as a real zero-finding badge.
    check(
        "_copilot_v2_line_findings_count fails closed on '<img:evil>' "
        "rather than reading it as a real <img> badge",
        checker._copilot_v2_line_findings_count("0 <img:evil>") is None,
    )
    check(
        "_copilot_v2_line_findings_count fails closed on "
        "'<picture:evil>' rather than reading it as a real <picture> badge",
        checker._copilot_v2_line_findings_count(
            "0 <picture:evil></picture>"
        ) is None,
    )

    # PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906) Copilot review, twelfth round: an affirmative
    # heading nested inside `<details>` must NOT satisfy the affirmative heading
    # check -- a quoted prior-round approval inside `<details>` does not classify
    # clean when no live current-round approval exists.
    check(
        "copilot_verdict: a prior-round affirmative heading nested inside "
        "<details> with a zero legacy count is not classified as clean",
        checker.copilot_verdict(
            "<details>\n"
            "### \U0001f7e2 Approval recommended\n\n"
            "- **Comments generated:** 0\n"
            "</details>\n"
        ) == "",
    )
    # A live legacy review with an affirmative heading outside <details> and
    # a zero legacy count inside <details> remains classified as clean.
    check(
        "copilot_verdict: a live affirmative heading outside <details> with "
        "legacy count inside <details> is classified clean",
        checker.copilot_verdict(
            "### \U0001f7e2 Approval recommended\n\n"
            "<details>\n"
            "- **Comments generated:** 0\n"
            "</details>\n"
        ) == "clean",
    )

    # PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906) Copilot review, twelfth round: the closer sweep
    # must reject blockquoted ` > </details>` so nested content inside `<details>`
    # does not prematurely close the region and leak out as a top-level clean overview.
    check(
        "copilot_verdict: a blockquoted ' > </details>' does not prematurely "
        "close a details region and leak a nested overview block",
        checker.copilot_verdict(
            "<details>\n"
            " > </details>\n"
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n"
            "</details>\n"
        ) == "",
    )
    # Case-insensitive line-anchored closer still closes the details region.
    check(
        "copilot_verdict: case-insensitive '</DETAILS>' closes details region",
        checker.copilot_verdict(
            "<details>\n"
            "some details content\n"
            "</DETAILS>\n\n"
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n"
        ) == "clean",
    )

    # PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906) Copilot review, thirteenth round: in `copilot_verdict()`,
    # double-backtick code spans remain in `scan` while only the citation mask
    # marks them. `_find_html_comment_spans` without citation awareness treated
    # a cited literal `<!--` (e.g. inside ``<!--``) as a real comment opener,
    # swallowing a later live `**Findings:** 5 <img>` line up to a plain `-->`
    # as being inside an HTML comment. With an earlier live `**Findings:** None`,
    # the body was incorrectly classified clean (FAIL-OPEN). Delimiters wholly
    # inside cited text are now ignored for both openers and closers.
    check(
        "copilot_verdict: a cited literal '<!--' inside double backticks does "
        "not open an HTML comment and hide later live nonzero findings",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n"
            "**Findings:** None\n\n"
            "Here is an example: ``<!--``\n\n"
            f"**Findings:** 5 {_v2_picture}\n\n"
            "-->\n"
        ) == "not-clean",
    )
    check(
        "copilot_verdict: a cited literal '-->' inside double backticks does "
        "not close an HTML comment prematurely",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n"
            "**Findings:** None\n\n"
            "<!--\n"
            "A commented block with ``-->`` inside\n"
            f"**Findings:** 5 {_v2_picture}\n"
            "-->\n"
        ) == "clean",
    )
    # PR [ai-config#3906](https://github.com/Morrison-Lab/ai-config/pull/3906) Copilot review, eleventh round: `_copilot_tag_name` accepted
    # any slash after the tag name, so `<img/evil>` and `<picture/evil>`
    # scanned as valid tags. Requiring `/` to be followed by `>` fails them closed.
    check(
        "_copilot_v2_line_findings_count fails closed on '<img/evil>' "
        "rather than reading it as a real <img> badge",
        checker._copilot_v2_line_findings_count("0 <img/evil>") is None,
    )
    check(
        "_copilot_v2_line_findings_count fails closed on "
        "'<picture/evil>' rather than reading it as a real <picture> badge",
        checker._copilot_v2_line_findings_count(
            "0 <picture/evil></picture>"
        ) is None,
    )

    # Timing regression test ([ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding): the original
    # unbounded `\d+` counting regex backtracked quadratically on a long
    # digit run with no trailing `<picture`/`<img` -- 25s for the isolated
    # regex and 19.6s end to end through copilot_verdict() at 65,536 digits.
    # `_copilot_v2_line_findings_count`'s tokenizer-plus-grammar parser (see
    # its module comment above `_COPILOT_FIRST_COUNT`) replaced that regex
    # entirely, so this now also guards the replacement: one linear
    # tokenisation pass plus one linear grammar walk, not a scan whose cost
    # depends on the run's length or position.
    # Carries the marker+heading ([ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, sixteenth
    # round) so the v2 Findings-line search actually reaches this line's
    # scan rather than short-circuiting at "no overview block found" --
    # the timing guard needs to exercise the same linear scan a real body
    # would, not a faster-but-different code path.
    _adversarial_findings_body = (
        "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
        "### \U0001f7e2 Approval recommended\n\n" "**Findings:** " + "1" * 65536
    )
    _av_secs, _av_verdict = best_of_three(
        checker.copilot_verdict, _adversarial_findings_body
    )
    check(
        "copilot_verdict on a 65,536-digit adversarial 'Findings:' line scales linearly (< 1s)",
        _av_verdict == "" and _av_secs < 1.0,
    )

    # Timing regression test ([ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, fourth round): a
    # lazy-dot `<picture\b.*?</picture>` alternative re-scanned to the end of
    # the line at EVERY unclosed `<picture ` opener, since DOTALL's `.`
    # crosses further openers looking for a `</picture>` that never comes.
    # Measured before the str.find-based closing-marker lookup: 1.34s at
    # 64KB, 5.5s at 128KB (~4x per doubling), 1.37s end to end through
    # copilot_verdict() at 7,280 repeats of "<picture ". The fix -- fail the
    # whole line closed the moment ANY opener's close marker is missing,
    # instead of resuming past it to rescan for the next one -- means this
    # now costs one `str.find` call, not one per opener.
    _unclosed_picture_body = (
        "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
        "### \U0001f7e2 Approval recommended\n\n**Findings:** " + "<picture " * 7280
    )
    _up_secs, _up_verdict = best_of_three(
        checker.copilot_verdict, _unclosed_picture_body
    )
    check(
        "copilot_verdict on 65,520 characters of unclosed '<picture ' openers "
        "scales linearly (< 0.1s)",
        _up_verdict == "" and _up_secs < 0.1,
    )

    # Companion negative control: many CLOSED badges must stay linear too --
    # a fix that merely stops on the first unterminated opener could still
    # be quadratic on well-formed input if `pos` did not monotonically
    # advance past each completed badge.
    _closed_badges_line = " · ".join(["1 <picture></picture>"] * 8000)
    _closed_badges_body = (
        "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
        "### \U0001f7e2 Approval recommended\n\n**Findings:** " + _closed_badges_line
    )
    _cb_secs, _cb_verdict = best_of_three(
        checker.copilot_verdict, _closed_badges_body
    )
    # Budget widened from 0.1s to 0.5s ([ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding,
    # sixteenth round): the block-region and HTML-comment-span detection
    # this round added run once per call on top of the existing scan, and
    # measured 0.07-0.09s across ten runs on this machine for this ~190KB
    # body -- comfortably linear (matching the "many well-formed entries"
    # timing test's own 0.5s budget for a similarly-sized adversarial
    # shape just below), but too close to 0.1s to stay non-flaky under
    # load; this was observed to intermittently fail a full-suite run at
    # the old threshold even though the underlying scan is still linear.
    check(
        "copilot_verdict on 8000+ repeated CLOSED badges scales linearly (< 0.5s)",
        _cb_verdict == "not-clean" and _cb_secs < 0.5,
    )

    # [ai-config#3899](https://github.com/Morrison-Lab/ai-config/issues/3899) review finding, sixth round: a digit sitting INSIDE a
    # malformed tag (a second `<` opening before the first tag's own `>`)
    # was silently skipped rather than rejected, since `str.find` treated
    # the whole `<picture 5 <img>` span as one opaque tag. The coordinator's
    # own reprex: `_copilot_v2_line_findings_count` returned 0 (read as
    # clean) instead of failing closed. This is what drove the rewrite from
    # a sequence of one-off exclusions to a tokenizer plus a strict
    # grammar: `_tokenize_copilot_line` now refuses to fold a `<` that
    # opens before its enclosing tag's `>` into one token, so the `5`
    # never has a chance to be silently absorbed.
    check(
        "_copilot_v2_line_findings_count fails closed on a digit inside a "
        "malformed tag rather than skipping it: '0 <picture 5 <img></picture>'",
        checker._copilot_v2_line_findings_count(
            "0 <picture 5 <img></picture>"
        ) is None,
    )
    check(
        "copilot_verdict: a Findings line with a digit inside a malformed "
        "tag states no verdict rather than reading as clean",
        checker.copilot_verdict(
            "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
            "### \U0001f7e2 Approval recommended\n\n"
            "**Review effort:** Lite  \n"
            "**Findings:** 0 <picture 5 <img></picture>"
        ) == "",
    )
    check(
        "_copilot_v2_line_findings_count fails closed on stray non-whitespace "
        "text inside a <picture> badge: '1 <picture>x</picture>'",
        checker._copilot_v2_line_findings_count("1 <picture>x</picture>") is None,
    )

    # Timing regression test: a 262,144-character line of many well-formed
    # entries must stay linear too -- the tokenizer-plus-grammar rewrite
    # adds a second full pass over the token list on top of the earlier
    # str.find-based scan, so this confirms that second pass did not
    # reintroduce quadratic cost on legitimate, well-formed input.
    _many_entries_unit = "1 <picture><source media=\"x\"><img src=\"y\"></picture> · "
    _many_entries_reps = 262144 // len(_many_entries_unit)
    _many_entries_line = (_many_entries_unit * _many_entries_reps).rstrip(" ·")
    _many_entries_body = (
        "<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
        "### \U0001f7e2 Approval recommended\n\n**Findings:** " + _many_entries_line
    )
    _me_secs, _me_verdict = best_of_three(
        checker.copilot_verdict, _many_entries_body
    )
    check(
        "copilot_verdict on a 262,144-character line of many well-formed "
        "entries scales linearly (< 0.5s)",
        _me_verdict == "not-clean" and _me_secs < 0.5,
    )

    check(
        "_is_bot_author admits Copilot's bare login as well as the [bot] form",
        checker._is_bot_author("copilot-pull-request-reviewer")
        and checker._is_bot_author("copilot-pull-request-reviewer[bot]"),
    )
    check(
        "_reviewer_identity maps every Copilot login spelling to one identity",
        len(
            {
                checker._reviewer_identity(copilot_clean_body, login)
                for login in (
                    "Copilot",
                    "copilot-pull-request-reviewer",
                    "copilot-pull-request-reviewer[bot]",
                )
            }
        )
        == 1,
    )

    # End to end through check_review_comments: the clean shape satisfies a
    # single-provider quorum, and each negative shape blocks.
    copilot_review = {
        "submittedAt": "2026-09-09T18:14:14Z",
        "state": "COMMENTED",
        "author": {"login": "copilot-pull-request-reviewer"},
        "commit": {"oid": "sha123"},
        "body": copilot_clean_body,
    }
    mock_copilot_clean = json.dumps({"comments": [], "reviews": [copilot_review]})
    with patch.object(checker, "run_cmd", return_value=mock_copilot_clean):
        cop_ok, cop_issues = checker.check_review_comments("3066", "sha123", TEST_REPO)
    check(
        "check_review_comments: a current-head Copilot approval counts toward "
        "quorum (ai-config#3066)",
        cop_ok and cop_issues == [],
    )

    for _label, _body in (
        ("changes recommended", copilot_changes_body),
        ("needs a closer look", copilot_closer_look_body),
        ("suppressed findings", copilot_suppressed_body),
        ("nonzero comment count", copilot_nonzero_body),
    ):
        _review = dict(copilot_review, body=_body)
        _mock = json.dumps({"comments": [], "reviews": [_review]})
        with patch.object(checker, "run_cmd", return_value=_mock):
            _ok, _issues = checker.check_review_comments("3066", "sha123", TEST_REPO)
        check(
            f"check_review_comments: Copilot {_label} review blocks",
            (not _ok) and any(not i.startswith("NOTE: ") for i in _issues),
        )

    # [ai-config#4004](https://github.com/Morrison-Lab/ai-config/issues/4004): an empty Balanced 'Needs a closer look' review, end to
    # end through `check_review_comments`, must neither report the
    # "explicitly blocks" finding-pattern message NOR count toward the
    # clean-review quorum -- it is no verdict, not clean.
    _copilot_empty_balanced_review = dict(
        copilot_review, body=copilot_empty_balanced_closer_look_body
    )
    _mock_eb = json.dumps(
        {"comments": [], "reviews": [_copilot_empty_balanced_review]}
    )
    with patch.object(checker, "run_cmd", return_value=_mock_eb):
        eb_review_ok, eb_review_issues = checker.check_review_comments(
            "3066", "sha123", TEST_REPO
        )
    check(
        "check_review_comments: an empty Balanced Copilot review never "
        "reports 'explicitly blocks'",
        not any("explicitly blocks" in i for i in eb_review_issues),
    )
    check(
        "check_review_comments: an empty Balanced Copilot review alone does "
        "not count as a clean review for the head",
        not eb_review_ok,
    )

    # Quorum: two Copilot login spellings are one provider, not two.
    _copilot_bot_spelling = dict(
        copilot_review,
        submittedAt="2026-09-09T18:20:00Z",
        author={"login": "copilot-pull-request-reviewer[bot]"},
    )
    mock_two_spellings = json.dumps(
        {"comments": [], "reviews": [copilot_review, _copilot_bot_spelling]}
    )
    with patch.object(checker, "run_cmd", return_value=mock_two_spellings):
        two_ok, two_issues = checker.check_review_comments(
            "3066", "sha123", TEST_REPO, quorum=2
        )
    check(
        "check_review_comments: two Copilot login spellings do not satisfy a "
        "two-provider quorum on their own",
        (not two_ok) and any("quorum" in i.lower() for i in two_issues),
    )

    # Fetch failure on inline review comments must fail closed (propagate exception, ai-config#4318)
    class FakePRFetchFailure:
        def __init__(self):
            self.pr_num = "4318"
            self.repo = TEST_REPO
            self.head_sha = "b36fe3bb00"
            self.branch = "fix/test"
            self.state = "OPEN"
            self.review_decision = ""
            self.is_draft = False
            self.comments = []
            self.reviews = [
                Review({
                    "state": "COMMENTED",
                    "author": {"login": "copilot-pull-request-reviewer"},
                    "commit": {"oid": "b36fe3bb00"},
                    "body": copilot_closer_look_body,
                    "submittedAt": "2026-10-01T00:00:00Z",
                }),
                Review({
                    "state": "COMMENTED",
                    "author": {"login": "copilot-pull-request-reviewer"},
                    "commit": {"oid": "b36fe3bb00"},
                    "body": copilot_empty_balanced_closer_look_body,
                    "submittedAt": "2026-10-02T00:00:00Z",
                }),
            ]
            self.review_requests = []
            self.pending_review_requests = []
            self.status_checks = []

        def get_reviews(self):
            return self.reviews

        def get_comments(self):
            return self.comments

        def get_review_comments(self):
            raise RuntimeError("API rate limit exceeded")

    ok_fetch_fail, issues_fetch_fail = original_check_review_comments(FakePRFetchFailure())
    check(
        "check_review_comments: get_review_comments fetch failure fails closed without crashing (ai-config#4318)",
        (not ok_fetch_fail) and any("NOT clean" in i for i in issues_fetch_fail),
    )
    check(
        "check_review_comments: get_review_comments fetch failure includes NOTE (ai-config#4318)",
        any("could not fetch review comments" in i and "API rate limit exceeded" in i for i in issues_fetch_fail),
    )

    # --- check_review_threads tests (ai-config#3586) ---
    class FakeThread:
        def __init__(self, id, is_resolved, is_outdated, path, line):
            self.id = id
            self.is_resolved = is_resolved
            self.is_outdated = is_outdated
            self.path = path
            self.line = line

    class FakePR:
        def __init__(self, threads):
            self._threads = threads

        def get_review_threads(self):
            return self._threads

    # 1. No threads
    ok, issues = checker.check_review_threads(FakePR([]))
    check("check_review_threads: empty thread list is clean", ok and len(issues) == 0)

    # 2. All threads resolved
    t_resolved = [
        FakeThread("t1", True, False, "scripts/test.py", 10),
        FakeThread("t2", True, True, "scripts/old.py", None),
    ]
    ok, issues = checker.check_review_threads(FakePR(t_resolved))
    check("check_review_threads: all resolved threads is clean", ok and len(issues) == 0)

    # 3. Live unresolved thread blocks
    t_live_unresolved = [
        FakeThread("PRRT_123", False, False, "scripts/Battle.gd", 2608),
    ]
    ok, issues = checker.check_review_threads(FakePR(t_live_unresolved))
    check("check_review_threads: unresolved live thread blocks", not ok and len(issues) == 1)
    check("check_review_threads: unresolved live thread names path and line", len(issues) == 1 and "scripts/Battle.gd:2608" in issues[0])
    check("check_review_threads: unresolved live thread names thread id", len(issues) == 1 and "PRRT_123" in issues[0])

    # 4. Outdated unresolved thread does not block (emits NOTE)
    t_outdated_unresolved = [
        FakeThread("PRRT_456", False, True, "scripts/Unit.gd", None),
    ]
    ok, issues = checker.check_review_threads(FakePR(t_outdated_unresolved))
    check("check_review_threads: unresolved outdated thread does not block", ok)
    check("check_review_threads: unresolved outdated thread reports NOTE", any(i.startswith("NOTE: ") for i in issues))
    check("check_review_threads: unresolved outdated thread names path", len(issues) == 1 and "scripts/Unit.gd" in issues[0])

    # 5. Mixed live and outdated unresolved threads
    t_mixed = [
        FakeThread("PRRT_1", False, False, "main.py", 5),
        FakeThread("PRRT_2", False, True, "old.py", 10),
        FakeThread("PRRT_3", True, False, "ok.py", 15),
    ]
    ok, issues = checker.check_review_threads(FakePR(t_mixed))
    blocking = [i for i in issues if not i.startswith("NOTE: ")]
    notes = [i for i in issues if i.startswith("NOTE: ")]
    check("check_review_threads: mixed threads blocks overall", not ok)
    check("check_review_threads: mixed threads has exactly one blocking issue", len(blocking) == 1 and "main.py:5" in blocking[0])
    check("check_review_threads: mixed threads has exactly one note", len(notes) == 1 and "old.py:10" in notes[0])

    # --- check_review_comments in-flight review requests (ai-config#3570) ---
    class FakePRWithRequests:
        def __init__(self, review_requests):
            self.pr_num = "123"
            self.head_sha = "abc123456789"
            self.repo = "o/r"
            self.review_decision = ""
            self.branch = "feat"
            self.review_requests = review_requests

        def get_comments(self):
            return []

        def get_reviews(self):
            return []

    ok, issues = original_check_review_comments(FakePRWithRequests([{"login": "copilot-pull-request-reviewer"}]))
    check("check_review_comments: pending review request blocks clean status", not ok)
    check("check_review_comments: pending review request names in-flight reviewer", any("copilot-pull-request-reviewer" in i for i in issues))

    # ai-config#3965: a comment that asks for a review blocks until a review answers it
    def _asked(body, asked="2026-09-10T00:00:00Z", later=(), assoc="OWNER", login="d-morrison"):
        rows = [{"author": {"login": login}, "authorAssociation": assoc,
                 "createdAt": asked, "body": body}] + list(later)
        payload = json.dumps({"comments": rows, "reviews": [copilot_review]})
        with patch.object(checker, "run_cmd", return_value=payload):
            _, got = checker.check_review_comments("3965", "sha123", TEST_REPO)
        return any("ai-config#3965" in i for i in got)

    def _later(login, body, assoc="NONE"):
        return [{"author": {"login": login}, "authorAssociation": assoc,
                 "createdAt": "2026-09-10T00:09:00Z", "body": body}]

    for ask in ("@claude review", "@claude review again please", "@Claude, please re-review.",
                "/review", "Merge when you're ready.\n\n@claude review\n",
                "@claude review\r\nmerge when ready", "@claude review, please",
                "@claude review?", "@claude review again, thanks!"):
        check(f"review request {ask!r} blocks while unanswered (ai-config#3965)", _asked(ask))
    for talk in ("`@claude review`", "> @claude review", "```\n@claude review\n```",
                 "@claude review the parser and fix the test", "@claude reviewer",
                 "I will post @claude review later", "/reviews", "LGTM"):
        check(f"{talk!r} is not a review request (ai-config#3965)", not _asked(talk))
    check("a review request older than the verdict does not block (ai-config#3965)",
          not _asked("@claude review", asked="2026-09-09T18:00:00Z"))
    check("an outsider's review request does not block (ai-config#3965)",
          not _asked("@claude review", assoc="NONE", login="passerby"))
    check("an agent's review request blocks (ai-config#3965)",
          _asked("/review", assoc="NONE", login="claude"))
    claude_verdict = "**Claude finished review**\n\n### Verdict\n\nReady for merge.\n"
    check("a later verdict answers the request (ai-config#3965)",
          not _asked("@claude review", later=_later("github-actions", claude_verdict)))
    check("a later progress comment does not answer it (ai-config#3965)",
          _asked("@claude review", later=_later("github-actions", "**Claude is working...**")))
    unavailable = checker.REVIEWER_UNAVAILABLE_MARKERS[0]
    check("a later outage notice answers it (ai-config#3965)",
          not _asked("@claude review", later=_later("github-actions", unavailable)))
    check("the same notice from a person does not (ai-config#3965)",
          _asked("@claude review", later=_later("passerby", unavailable)))
    with patch.object(checker, "_WAIVED_REVIEWERS", {"claude"}):
        check("waiving Claude lifts the request (ai-config#3965)", not _asked("@claude review"))

    # ai-config#4473: pending review request on a dependency-bot PR is an informational note, not a blocker
    class FakeBotPRWithRequests:
        def __init__(self, author, review_requests):
            self.pr_num = "124"
            self.head_sha = "abc123456789"
            self.repo = "o/r"
            self.review_decision = ""
            self.branch = "feat"
            self.author = author
            self.review_requests = review_requests

        def get_comments(self):
            return []

        def get_reviews(self):
            return []

    ok_bot, issues_bot = original_check_review_comments(
        FakeBotPRWithRequests("dependabot[bot]", [{"login": "d-morrison"}]),
        quorum=0,
    )
    blocking_bot = [i for i in issues_bot if not i.startswith("NOTE: ")]
    notes_bot = [i for i in issues_bot if i.startswith("NOTE: ")]
    check("check_review_comments: pending review request on dependabot PR is NOTE", any("NOTE: pending review request" in n for n in notes_bot))
    check("check_review_comments: pending review request on dependabot PR does not block for requests", not any("PR has pending review request" in b for b in blocking_bot))

    ok_renovate, issues_renovate = original_check_review_comments(
        FakeBotPRWithRequests("app/renovate", [{"login": "d-morrison"}]),
        quorum=0,
    )
    blocking_r = [i for i in issues_renovate if not i.startswith("NOTE: ")]
    notes_r = [i for i in issues_renovate if i.startswith("NOTE: ")]
    check("check_review_comments: pending review request on renovate PR is NOTE", any("NOTE: pending review request" in n for n in notes_r))
    check("check_review_comments: pending review request on renovate PR does not block for requests", not any("PR has pending review request" in b for b in blocking_r))

    # Negative control: human PR still blocks
    ok_human, issues_human = original_check_review_comments(
        FakeBotPRWithRequests("d-morrison", [{"login": "someone"}]),
        quorum=0,
    )
    blocking_h = [i for i in issues_human if not i.startswith("NOTE: ")]
    check("check_review_comments: pending review request on human PR blocks", any("PR has pending review request" in b for b in blocking_h))

    # ai-config#3685: text inside an HTML comment is not a stated verdict.
    pre_3685 = "### Verdict\n**Content review: inconclusive, needs a human look**\n\n"
    check(
        "classify_verdict: a clean verdict inside an HTML comment does not clear (#3685)",
        checker.classify_verdict(pre_3685 + "<!-- Verdict: Ready for merge -->", "", "github-actions") == "",
    )
    check(
        "classify_verdict: an unterminated HTML comment hides a clean verdict too (#3685)",
        checker.classify_verdict(pre_3685 + "<!-- Verdict: Ready for merge", "", "github-actions") == "",
    )
    check(
        "classify_verdict: the same clean verdict in visible prose still clears (#3685 control)",
        checker.classify_verdict(pre_3685 + "Verdict: Ready for merge", "", "github-actions") == "clean",
    )
    check(
        "classify_verdict: visible clean prose beside an HTML comment still clears (#3685)",
        checker.classify_verdict(
            "### Verdict\nVerdict: Ready for merge\n\n<!-- reviewer note -->", "", "github-actions"
        ) == "clean",
    )
    check(
        "classify_verdict: a not-clean verdict inside an HTML comment still blocks (#3685, fail closed)",
        checker.classify_verdict(pre_3685 + "<!-- Verdict: Needs more work -->", "", "github-actions") == "not-clean",
    )
    check(
        "classify_verdict: a stray mid-line <!-- does not hide a later visible verdict (#3685)",
        checker.classify_verdict(
            "### Summary\nI saw a stray <!-- in the file.\n\n### Verdict: Ready for merge\n", "", "github-actions"
        ) == "clean",
    )
    check(
        "classify_verdict: an indented closed comment hides only its own interior (#3685)",
        checker.classify_verdict(
            "### Verdict\n  <!-- note -->\nVerdict: Ready for merge\n", "", "github-actions"
        ) == "clean",
    )
    check(
        "classify_verdict: a known agent's comment-only verdict reads as unreadable (#3685)",
        checker.classify_verdict(
            "**Claude finished** review\n\n<!-- Verdict: Ready for merge -->", "", "github-actions"
        ) == "unreadable",
    )
    check(
        "classify_verdict: a closed comment then a stray <!-- on one line hides nothing after (#3685)",
        checker.classify_verdict(
            "### Verdict\n<!-- a --> x <!-- stray\nVerdict: Ready for merge\n", "", "github-actions"
        ) == "clean",
    )
    check(
        "classify_verdict: a stray <!-- does not pair with a trailing review-data comment (#3685)",
        checker.classify_verdict(
            "### Summary\nI saw a stray <!-- in the file.\n\n### Verdict: Ready for merge\n\n<!-- footer -->",
            "", "github-actions",
        ) == "clean",
    )
    check(
        "classify_verdict: a CRLF blank line ends a stray <!--'s paragraph (#3685)",
        checker.classify_verdict(
            "### Summary\r\nstray <!-- x\r\n\r\n### Verdict: Ready for merge\r\n\r\n<!-- footer -->",
            "", "github-actions",
        ) == "clean",
    )
    check(
        "classify_verdict: a line-opening footer ends a stray <!--'s paragraph (#3685)",
        checker.classify_verdict(
            "### Summary\nI saw a stray <!-- here\n### Verdict: Ready for merge\n<!-- review-data: x -->",
            "", "github-actions",
        ) == "clean",
    )
    check(
        "classify_verdict: a mid-line comment closed within its paragraph still hides (#3685)",
        checker.classify_verdict(
            pre_3685 + "note <!-- Verdict: Ready for merge --> end", "", "github-actions"
        ) != "clean",
    )
    for selfclosed in ("<!-->", "<!--->"):
        check(
            f"classify_verdict: {selfclosed} closes itself and hides nothing after (#3685)",
            checker.classify_verdict(
                "### Verdict\n" + selfclosed + "\nVerdict: Ready for merge\n", "", "github-actions"
            ) == "clean",
        )
    blank_probes = [
        "<!-- a --> x <!-- unterm\nVerdict: Ready for merge",
        "a <!-- b --> c", "x <!-- y", "x\n  <!-- y\nz", "<!-->", "<!--->", "",
        "x\r\n<!-- y\r\nz",
    ]
    check(
        "_blank_html_comments: output length always equals input length (#3685)",
        all(len(checker._blank_html_comments(t)) == len(t) for t in blank_probes),
    )
    # The issue's own repro: a schema_version-less payload with an explicit,
    # empty findings list. It clears through the deliberate late
    # payload_is_clean path (#2736), after the prose scans have had their
    # veto -- not through the prose scan, which #3685 was about. Pinned so a
    # change to that policy is a visible decision.
    issue_repro = json.dumps({"verdict": "approved", "findings": []})
    check(
        "classify_verdict: #3685 repro clears only via the late payload path (pinned)",
        checker.classify_verdict(
            pre_3685 + "<!-- review-data: " + issue_repro + " -->", "", "github-actions"
        ) == "clean",
    )


    # check_required_checks (ai-config#5143): a required check that never ran
    # blocks the merge even though every check run that exists passed.
    from types import SimpleNamespace

    def required(rules, state, runs, status=None, pr_state="OPEN", branch=None):
        pr = SimpleNamespace(state=pr_state, base_ref="main", head_sha="sha123",
                             repo=TEST_REPO, pr_num="7",
                             get_check_runs=lambda: [SimpleNamespace(name=n) for n in runs])

        def fake_fetch(cmd):
            path = cmd[2]
            if "/rules/branches/" in path:
                return json.dumps(rules)
            if path.endswith("/branches/main"):
                return json.dumps(branch or {})
            if path.endswith("/pulls/7"):
                return json.dumps({"mergeable_state": state})
            if "/actions/runs?head_sha=" in path:
                return json.dumps({"total_count": 0, "workflow_runs": []})
            return json.dumps({"statuses": status or []})

        with patch.object(checker, "fetch", side_effect=fake_fetch):
            return checker.check_required_checks(pr)

    gate_rule = [{"type": "required_status_checks", "parameters": {
        "required_status_checks": [{"context": "annotation-gate"}]}}]
    ok, issues = required(gate_rule, "blocked", ["lint"])
    check("check_required_checks: a required check with no run blocks (#5143)",
          not ok and "annotation-gate" in issues[0])
    ok, issues = required(gate_rule, "clean", ["lint", "annotation-gate"])
    check("check_required_checks: a present required check is clean (#5143)",
          ok and issues == [])
    ok, issues = required(gate_rule, "clean", ["lint"], status=[{"context": "annotation-gate"}])
    check("check_required_checks: a required commit status counts as present (#5143)",
          ok and issues == [])
    # Classic branch protection lists its checks on the branch (ai-config#7140).
    classic = {"protected": True, "protection": {"enabled": True, "required_status_checks": {
        "enforcement_level": "non_admins", "contexts": ["validate"]}}}
    ok, issues = required([], "clean", ["lint"], branch=classic)
    check("check_required_checks: a classic required check with no run blocks (#7140)",
          not ok and "validate" in issues[0])
    ok, issues = required([], "clean", ["lint", "validate"], branch=classic)
    check("check_required_checks: a present classic required check is clean (#7140)",
          ok and issues == [])
    ok, issues = required(gate_rule, "clean", ["lint"], branch=classic)
    check("check_required_checks: ruleset and classic checks are both named (#7140)",
          not ok and "annotation-gate, validate" in issues[0])
    ok, issues = required([], "blocked", ["lint"])
    check("check_required_checks: blocked with no missing check is still not clean (#5143)",
          not ok and "'blocked'" in issues[0])
    ok, issues = required(gate_rule, "blocked", ["lint"], pr_state="MERGED")
    check("check_required_checks: a merged PR is skipped (#5143)", ok and issues == [])

    # A workflow that failed to start posts no check run (ai-config#6325):
    # lds#3536's Cluster checks run was named by its path and failed with no
    # job listed; an hour later it listed one job with no runner and no steps.
    def unstarted(runs, jobs=()):
        jobs = list(jobs)
        def fake_fetch(cmd):
            path = cmd[2]
            if "/rules/branches/" in path:
                return json.dumps([])
            if path.endswith("/pulls/7"):
                return json.dumps({"mergeable_state": "clean"})
            if "/actions/runs?head_sha=" in path:
                return json.dumps({"total_count": len(runs), "workflow_runs": runs})
            if "/jobs?filter=latest&per_page=100&page=1" in path:
                return json.dumps({"total_count": len(jobs), "jobs": jobs})
            return json.dumps({"statuses": []})

        pr = SimpleNamespace(state="OPEN", base_ref="main", head_sha="sha123",
                             repo=TEST_REPO, pr_num="7", get_check_runs=lambda: [])
        with patch.object(checker, "fetch", side_effect=fake_fetch):
            return checker.check_required_checks(pr)

    wf = ".github/workflows/cluster-checks.yml"
    path_named = {"id": 1, "status": "completed", "conclusion": "failure", "event": "push",
                  "name": wf, "path": wf, "created_at": "2026-12-02T10:00:00Z"}
    ok, issues = unstarted([path_named])
    check("unstarted workflow: a failed run named by its path with no jobs blocks (#6325)",
          not ok and wf in issues[0] and "failed to start" in issues[0])
    # lds run 46851411112 later listed one job with no runner and no steps.
    posted_later = {"name": "annotation-gate", "runner_name": None, "steps": [],
                    "conclusion": "success"}
    ok, issues = unstarted([path_named], jobs=[posted_later])
    check("unstarted workflow: a job with no runner and no steps did not run (#6325)",
          not ok and "no job ran" in issues[0])
    named = dict(path_named, name="Cluster checks")
    ran = {"name": "lint", "runner_name": "cf463-01", "steps": [{"name": "Run"}],
           "conclusion": "failure"}
    ok, issues = unstarted([named], jobs=[ran])
    check("unstarted workflow: a failed run that ran jobs is left to check_ci_runs (#6325)",
          ok and issues == [])
    ok, issues = unstarted([path_named], jobs=[ran])
    check("unstarted workflow: a path-named run that ran jobs (no name:) is left alone (#6325)",
          ok and issues == [])
    ok, issues = unstarted([dict(path_named, conclusion="startup_failure", name="Cluster checks")])
    check("unstarted workflow: startup_failure blocks (#6325)", not ok)
    later_pass = dict(path_named, id=2, conclusion="success", name="Cluster checks",
                      created_at="2026-12-02T10:05:00Z")
    ok, issues = unstarted([path_named, later_pass])
    check("unstarted workflow: a later success of the same file and event excuses it (#6325)",
          ok and issues == [])
    earlier_pass = dict(later_pass, created_at="2026-12-02T09:55:00Z")
    ok, issues = unstarted([path_named, earlier_pass])
    check("unstarted workflow: an earlier success does not excuse it (#6325)", not ok)
    ok, issues = unstarted([dict(path_named, conclusion="success", name="Cluster checks")])
    check("unstarted workflow: a successful run is clean (#6325)", ok and issues == [])

    def runs_listing(pages):
        """Fetch answering page N of the runs listing with pages[N-1]."""
        def fake_fetch(cmd):
            path = cmd[2]
            if "/actions/runs?head_sha=" in path:
                page = int(path.rsplit("page=", 1)[1])
                return json.dumps(pages[page - 1])
            return json.dumps({"total_count": 0, "jobs": []})
        return fake_fetch

    second = dict(path_named, id=101)
    with patch.object(checker, "fetch", side_effect=runs_listing([
            {"total_count": 101, "workflow_runs": [dict(path_named, conclusion="success",
                                                        id=n, created_at="2026-12-02T08:00:00Z")
                                                   for n in range(100)]},
            {"total_count": 101, "workflow_runs": [dict(second, path=".github/workflows/other.yml",
                                                        name=".github/workflows/other.yml")]}])):
        found = checker._unstarted_workflow_runs(TEST_REPO, "sha123")
    check("unstarted workflow: a run on the second page of the listing is read (#6325)",
          len(found) == 1 and "other.yml" in found[0])
    try:
        with patch.object(checker, "fetch", side_effect=runs_listing([{"oops": 1}])):
            checker._unstarted_workflow_runs(TEST_REPO, "sha123")
        exited = None
    except SystemExit as exc:
        exited = exc.code
    check("unstarted workflow: a malformed runs listing exits 2, not a pass (#6325)", exited == 2)

    # A job that ran on the second page of the jobs listing means the run started.
    skipped = {"name": "skip", "runner_name": None, "steps": [], "conclusion": "skipped"}

    def jobs_listing(job_pages):
        def fake_fetch(cmd):
            path = cmd[2]
            if "/actions/runs?head_sha=" in path:
                return json.dumps({"total_count": 1, "workflow_runs": [named]})
            page = int(path.rsplit("page=", 1)[1])
            return json.dumps(job_pages[page - 1])
        return fake_fetch

    with patch.object(checker, "fetch", side_effect=jobs_listing([
            {"total_count": 101, "jobs": [skipped] * 100},
            {"total_count": 101, "jobs": [ran]}])):
        found = checker._unstarted_workflow_runs(TEST_REPO, "sha123")
    check("unstarted workflow: a job that ran on the second jobs page counts (#6325)", found == [])
    with patch.object(checker, "fetch", side_effect=jobs_listing([
            {"total_count": 1, "jobs": [skipped]}])):
        found = checker._unstarted_workflow_runs(TEST_REPO, "sha123")
    check("unstarted workflow: negative control, one page of skipped jobs blocks (#6325)",
          len(found) == 1)

    # check_base_drift (ai-config#2982): a head the base gained a workflow
    # change behind is not clean, since a check added there never ran on it.
    from types import SimpleNamespace

    def drift(compare, state="OPEN", base="main", sha="sha123"):
        pr = SimpleNamespace(state=state, base_ref=base, head_sha=sha, repo=TEST_REPO, pr_num=7)
        calls = []

        def fake_fetch(cmd):
            calls.append(cmd)
            return json.dumps(compare)

        with patch.object(checker, "fetch", side_effect=fake_fetch):
            ok, issues = checker.check_base_drift(pr)
        return ok, issues, calls

    ok, issues, calls = drift({"ahead_by": 3, "files": []}, state="MERGED")
    check("check_base_drift: a merged PR is skipped (#2982)", ok and issues == [] and calls == [])
    ok, issues, calls = drift({}, base="")
    check("check_base_drift: no base branch is a NOTE (#2982)",
          ok and calls == [] and issues and issues[0].startswith("NOTE"))
    ok, issues, calls = drift({"_not_in_payload": True})
    check("check_base_drift: payload without base_compare is a NOTE (#2982)",
          ok and issues and issues[0].startswith("NOTE")
          and calls == [["gh", "api", f"repos/{TEST_REPO}/compare/sha123...main"]])
    ok, issues, _ = drift({"ahead_by": 0, "files": []})
    check("check_base_drift: an up-to-date head is clean (#2982)", ok and issues == [])
    ok, issues, _ = drift({"ahead_by": 4, "files": [{"filename": "scripts/x.py"}]})
    check("check_base_drift: drift with no workflow change is a NOTE (#2982)",
          ok and issues and issues[0].startswith("NOTE"))
    ok, issues, _ = drift({"ahead_by": 2, "files": [
        {"filename": "scripts/x.py"}, {"filename": ".github/workflows/validate.yml"}]})
    check("check_base_drift: a workflow change on the base blocks (#2982)",
          not ok and issues and ".github/workflows/validate.yml" in issues[0])
    ok, issues, _ = drift({"ahead_by": 9, "files": [
        {"filename": f"f{i}.md"} for i in range(checker.COMPARE_FILE_CAP)]})
    check("check_base_drift: a capped file list blocks rather than passing (#2982)",
          not ok and issues and "cap" in issues[0])

    # ai-config#7910: past the cap, the workflow folder's tree ids decide.
    def capped_drift(trees, pr_files, in_payload=None, last="z.md", pr_patch="@@ -1 +1 @@\n+See @fig-x."):
        compare = {"ahead_by": 9, "merge_base_commit": {"sha": "mb"},
                   "files": [{"filename": f"f{i}.md"}
                             for i in range(checker.COMPARE_FILE_CAP - 1)] + [{"filename": last}]}
        if in_payload is not None:
            compare["workflows_unchanged"] = in_payload
        pr = SimpleNamespace(state="OPEN", base_ref="main", head_sha="sha123",
                             repo=TEST_REPO, pr_num=7)

        def fake_fetch(cmd):
            path = cmd[2]
            if "/compare/" in path:
                return json.dumps(compare)
            if path.startswith(f"repos/{TEST_REPO}/contents/.github?ref="):
                ref = path.rsplit("=", 1)[1]
                if ref not in trees:
                    raise RuntimeError("HTTP 404")
                return json.dumps([{"path": ".github/workflows", "type": "dir",
                                    "sha": trees[ref]},
                                   {"path": ".github/x", "type": "dir", "sha": "other"}])
            if path.endswith("/pulls/7/files") and pr_files is None:
                raise RuntimeError("HTTP 502")
            if path.endswith("/pulls/7/files") and "patch" in cmd[-1]:
                return "\n".join(json.dumps({"filename": f.split("\t")[0], "changes": 1,
                                             "patch": pr_patch}) for f in pr_files)
            if path.endswith("/pulls/7/files"):
                return "\n".join(pr_files)
            raise RuntimeError(f"HTTP 404 {path}")

        with patch.object(checker, "fetch", side_effect=fake_fetch), \
                patch.object(checker, "shared_file_notes", return_value=[]), \
                patch.object(checker, "crossref_drift_issues", return_value=[]):
            return checker.check_base_drift(pr)

    same = {"mb": "t1", "main": "t1"}
    ok, issues = capped_drift(same, ["a.yml"])
    check("check_base_drift: past the cap, an unchanged workflow folder is a NOTE (#7910)",
          ok and issues and issues[0].startswith("NOTE"))
    for label, trees, pr_files, words in (
            ("a changed workflow folder", {"mb": "t1", "main": "t2"}, ["a.yml"], "workflows"),
            ("an unreadable merge base", {"main": "t1"}, ["a.yml"], "workflows"),
            ("an unreadable base branch", {"mb": "t1"}, ["a.yml"], "workflows"),
            ("a PR that cites an id, with unreadable trees", same, ["a.yml", "b.qmd"],
             "cross-reference"),
            ("a PR that renames a page", same, ["b.txt\tb.qmd"], "cross-reference"),
            ("an unreadable PR file list", same, None, "cross-reference"),
            ("an empty PR file list", same, [], "cross-reference"),
            ("a PR file list at its own cap", same,
             [f"g{i}.yml" for i in range(checker.PR_FILES_CAP)], "cross-reference")):
        ok, issues = capped_drift(trees, pr_files)
        check(f"check_base_drift: past the cap, {label} blocks (#7910)",
              not ok and words in issues[0])
    ok, issues = capped_drift(
        same, [f"new{i}.yml\told{i}.yml" for i in range(checker.PR_FILES_CAP // 2)])
    check("check_base_drift: past the cap, a rename counts once toward the PR's cap (#7910)", ok)
    ok, issues = capped_drift(same, ["a.yml"], last=".github/workflows/new.yml")
    check("check_base_drift: past the cap, a listed workflow change still blocks (#7910)", not ok)
    with patch.object(checker, "_FETCHER", object()):
        for recorded, want in ((True, True), (False, False), (None, False), ("yes", False)):
            ok, issues = capped_drift(same, ["a.yml"], in_payload=recorded)
            check(f"check_base_drift: a capped payload with workflows_unchanged={recorded!r} "
                  f"{'is a NOTE' if want else 'blocks'} (#7910)", ok is want)
    ok, issues, _ = drift({"ahead_by": 9, "files": [
        {"filename": f"f{i}.md"} for i in range(checker.COMPARE_FILE_CAP - 1)]})
    check("check_base_drift: one file under the cap is a NOTE", ok)
    for lookalike in (".github/workflows-notes.md", "docs/.github/workflows/a.yml"):
        ok, issues, _ = drift({"ahead_by": 1, "files": [{"filename": lookalike}]})
        check(f"check_base_drift: {lookalike} is not a workflow change", ok)
    # A script a workflow runs counts too: it can add a check as surely as YAML.
    ok, issues, _ = drift({"ahead_by": 1, "files": [
        {"filename": ".github/workflows/scripts/x.sh"}]})
    check("check_base_drift: a nested .github/workflows/ script blocks", not ok)
    for bad in (None, "3", True, -1):
        ok, issues, _ = drift({"ahead_by": bad, "files": []})
        check(f"check_base_drift: ahead_by={bad!r} blocks", not ok and issues)
    ok, issues, _ = drift({"ahead_by": 2, "files": "x"})
    check("check_base_drift: a non-list files blocks", not ok and issues)
    fail_pr = SimpleNamespace(state="OPEN", base_ref="main", head_sha="sha123", repo=TEST_REPO)
    with patch.object(checker, "fetch", side_effect=RuntimeError("HTTP 404")):
        try:
            checker.check_base_drift(fail_pr)
            code = None
        except SystemExit as exc:
            code = exc.code
    check("check_base_drift: a failed live compare exits 2, not 1 or a pass", code == 2)
    _, _, calls = drift({"ahead_by": 0, "files": []}, base="feat#1?x")
    check("check_base_drift: the base name is percent-encoded",
          calls and calls[0][-1].endswith("/compare/sha123...feat%231%3Fx"))

    # ai-config#4911: an edit that changes no trigger or job is not a new check.
    wf = ".github/workflows/annotation-gate.yml"
    body = "@@ -1,3 +1,3 @@\n name: x\n-      run: a\n+      run: b\n"
    ok, issues, _ = drift({"ahead_by": 90, "files": [
        {"filename": wf, "status": "modified", "patch": body}]})
    check("check_base_drift: a step-only edit to a workflow is a NOTE (#4911)",
          ok and issues and issues[0].startswith("NOTE"))
    check("check_base_drift: that NOTE names the edited workflow and denies nothing (#7112)",
          "annotation-gate.yml" in issues[0] and "none of them changed" not in " ".join(issues))
    ok, issues, _ = drift({"ahead_by": 1, "files": [{"filename": "a.md", "status": "modified"}]})
    check("check_base_drift: drift with no workflow edit still says none changed (#7112)",
          ok and "none of them changed" in issues[0])
    for label, step_patch in (
            ("an action version pin", "@@ -1 +1 @@\n-      - uses: actions/checkout@v4\n+      - uses: actions/checkout@v5\n"),
            ("a step condition", "@@ -1 +1 @@\n-        if: github.event_name == 'push'\n+        if: always()\n")):
        ok, issues, _ = drift({"ahead_by": 1, "files": [
            {"filename": wf, "status": "modified", "patch": step_patch}]})
        check(f"check_base_drift: {label} is a NOTE (#4911)", ok)
    for label, job_patch in (
            ("a job condition", "@@ -1 +1 @@\n-    if: a\n+    if: b\n"),
            ("a reusable-workflow job call", "@@ -1 +1 @@\n-    uses: o/r/.github/workflows/a.yml@v1\n+    uses: o/r/.github/workflows/a.yml@v2\n")):
        ok, issues, _ = drift({"ahead_by": 1, "files": [
            {"filename": wf, "status": "modified", "patch": job_patch}]})
        check(f"check_base_drift: {label} still blocks (#4911)", not ok)
    # ai-config#5099: a manual or reusable-call trigger cannot gate a PR.
    for label, trig_patch in (
            ("a new workflow_dispatch trigger", "@@ -1 +1,2 @@\n+  workflow_dispatch:\n"),
            ("a workflow_call trigger edit", "@@ -1 +1 @@\n-  workflow_call:\n+  workflow_call: {}\n")):
        ok, issues, _ = drift({"ahead_by": 1, "files": [
            {"filename": wf, "status": "modified", "patch": trig_patch}]})
        check(f"check_base_drift: {label} is a NOTE (#5099)",
              ok and issues and issues[0].startswith("NOTE"))
    ok, issues, _ = drift({"ahead_by": 1, "files": [
        {"filename": wf, "status": "modified",
         "patch": "@@ -1 +1,2 @@\n+  workflow_dispatch:\n+  pull_request:\n"}]})
    check("check_base_drift: a dispatch trigger beside a pull_request trigger blocks (#5099)", not ok)
    for label, status, diff_text in (
            ("a new workflow", "added","@@ -0,0 +1 @@\n+name: x\n"),
            ("a trigger edit", "modified", "@@ -1 +1 @@\n-  pull_request:\n+  push:\n"),
            ("a paths filter edit", "modified",
             "@@ -1 +1 @@\n-      paths: [a]\n+      paths: [b]\n"),
            ("a new job", "modified", "@@ -1 +1,2 @@\n+  newcheck:\n+    runs-on: x\n"),
            ("a renamed workflow", "renamed", body),
            ("a modified workflow with no patch", "modified", None)):
        ok, issues, _ = drift({"ahead_by": 1, "files": [
            {"filename": wf, "status": status, "patch": diff_text}]})
        check(f"check_base_drift: {label} still blocks (#4911)", not ok)
    ok, issues, _ = drift({"ahead_by": 1, "files": [
        {"filename": ".github/workflows/scripts/x.sh", "status": "modified",
         "patch": body}]})
    check("check_base_drift: a nested workflow script edit still blocks (#4911)", not ok)
    ok, issues, _ = drift({"ahead_by": 2, "files": [
        {"filename": wf, "status": "modified", "patch": body},
        {"filename": ".github/workflows/new.yml", "status": "added", "patch": "+name: n"}]})
    check("check_base_drift: a new workflow beside a step edit blocks, naming only it (#4911)",
          not ok and "new.yml" in issues[0] and "annotation-gate" not in issues[0])

    # ai-config#7307: name the files both sides changed, since no conflict shows them.
    def both_sides(pr_files, base_files):
        pr = SimpleNamespace(state="OPEN", base_ref="main", head_sha="sha123",
                             repo=TEST_REPO, pr_num=7)

        def fake_fetch(cmd):
            if "/files" not in cmd[2]:
                return json.dumps({"ahead_by": 1, "files": base_files})
            if pr_files is None:
                raise RuntimeError("HTTP 502")
            return pr_files

        with patch.object(checker, "fetch", side_effect=fake_fetch):
            return checker.check_base_drift(pr)

    both = {"filename": "tests/a.py"}
    ok, issues = both_sides("tests/a.py\nb.py", [both, {"filename": "c.py"}])
    check("check_base_drift: a file both sides changed is a NOTE naming it (#7307)",
          ok and len(issues) == 2 and issues[1].startswith("NOTE")
          and "tests/a.py" in issues[1] and "c.py" not in issues[1])
    ok, issues = both_sides("tests/b.py", [both])
    check("check_base_drift: a neighbouring file is not named (#7307)", ok and len(issues) == 1)
    ok, issues = both_sides("old.py", [{"filename": "new.py", "previous_filename": "old.py"}])
    check("check_base_drift: a file the base renamed is named (#7307)", ok and "old.py" in issues[-1])
    ok, issues = both_sides(None, [both])
    check("check_base_drift: an unreadable file list says so and does not block (#7307)",
          ok and "not checked" in issues[-1])

    # ai-config#7049: a new workflow that could not have run on this PR is no gate.
    def new_wf(on, pr_files="scripts/a.py", status="added", name="new.yml", cut=False, beside=()):
        lines = ["name: n", *on.splitlines(), "jobs: {}"]
        text = "\n".join(f"+{line}" for line in (lines[:-1] if cut else lines))
        entry = {"filename": f".github/workflows/{name}", "status": status,
                 "patch": f"@@ -0,0 +1,{len(lines)} @@\n{text}"}
        pr = SimpleNamespace(state="OPEN", base_ref="main", head_sha="sha123",
                             repo=TEST_REPO, pr_num=7)

        def fake_fetch(cmd):
            if "/files" not in cmd[2]:
                return json.dumps({"ahead_by": 1, "files": [entry, *beside]})
            if pr_files is None:
                raise RuntimeError("HTTP 502")
            return pr_files

        with patch.object(checker, "fetch", side_effect=fake_fetch):
            return checker.check_base_drift(pr)

    filtered = "on:\n  schedule:\n    - cron: '1 2 * * *'\n  pull_request:\n    paths:\n      - scripts/b.py"
    ok, issues = new_wf(filtered)
    check("check_base_drift: a new workflow whose paths miss the PR is a NOTE naming it (#7049)",
          ok and issues[0].startswith("NOTE") and "new.yml" in issues[0])
    step_edit = {"filename": ".github/workflows/old.yml", "status": "modified", "patch": body}
    ok, issues = new_wf(filtered, beside=[step_edit])
    check("check_base_drift: a skipped new workflow and a step edit each get a NOTE (#7112)",
          ok and "new.yml" in issues[0] and "old.yml" in issues[1])
    for label, on in (("a string trigger", "on: workflow_dispatch"),
                      ("a list of triggers", "on: [schedule, workflow_dispatch]")):
        check(f"check_base_drift: a new workflow with only {label} that skips PRs is a NOTE (#7049)",
              new_wf(on)[0])
    folder = "on:\n  pull_request:\n    paths: ['tools/**', '.github/workflows/new.yml']"
    check("check_base_drift: a new workflow for a folder the PR leaves alone is a NOTE (#7666)",
          new_wf(folder)[0] and new_wf(folder, pr_files="tools-old/a.py\nx/tools/a.py")[0])
    base_push = "on:\n  push:\n    branches: [main]\n    paths: ['tools/**']"
    check("check_base_drift: a new workflow for a folder on a push to the base is a NOTE (#7666)",
          new_wf(base_push)[0] and new_wf(folder + base_push[3:])[0])
    for label, on, kwargs in (
            ("on a push to the base that the merge would start", base_push, {"pr_files": "tools/a.py"}),
            ("on a push to another branch", base_push.replace("main", "dev"), {}),
            ("on a push to the base and more", base_push.replace("[main]", "[main, 'claude/**']"), {}),
            ("on a push to the base with no paths", "on:\n  push:\n    branches: [main]", {}),
            ("on a push with a tag filter", base_push + "\n    tags: [v1]", {}),
            ("for a folder the PR changes", folder, {"pr_files": "scripts/a.py\ntools/tests/a.py"}),
            ("for a folder a rename leaves", folder, {"pr_files": "scripts/a.py\ttools/a.py"}),
            ("whose paths match the PR", filtered, {"pr_files": "scripts/b.py"}),
            ("whose paths match a renamed file's old path", filtered, {"pr_files": "scripts/c.py\tscripts/b.py"}),
            ("when the PR's files cannot be read", filtered, {"pr_files": None}),
            ("when the PR's file list is empty", filtered, {"pr_files": ""}),
            ("with a file-type pattern", "on:\n  pull_request:\n    paths: ['**/*.md']", {}),
            ("with a one-level pattern", "on:\n  pull_request:\n    paths: ['docs/*']", {}),
            ("with a wildcard folder", "on:\n  pull_request:\n    paths: ['doc*/**']", {}),
            ("on every path", "on:\n  pull_request:\n    paths: ['**']", {}),
            ("with an excluded folder", "on:\n  pull_request:\n    paths: ['docs/**', '!docs/a/**']", {}),
            ("with paths-ignore", "on:\n  pull_request:\n    paths-ignore: [scripts/a.py]", {}),
            ("on every pull request", "on: [pull_request, schedule]", {}),
            ("on workflow_call", "on: workflow_call", {}),
            ("on push", "on:\n  push:\n    paths: [scripts/b.py]", {}),
            ("on pull_request_target", "on:\n  pull_request_target:\n    paths: [scripts/b.py]", {}),
            ("that is not valid YAML", "on: [", {}),
            ("with a cut-off patch", filtered, {"cut": True}),
            ("in a subdirectory", filtered, {"name": "sub/new.yml"}),
            ("that was renamed", filtered, {"status": "renamed"})):
        check(f"check_base_drift: a new workflow {label} still blocks (#7049)",
              not new_wf(on, **kwargs)[0])

    # A cloud container (CLAUDE_CODE_REMOTE=true plus a token, and -R) builds
    # its own REST payload; anywhere else main() leaves `gh` in charge.
    from types import SimpleNamespace as NS

    forwarded = []

    def drive_main(env, from_json="", gh="/usr/bin/gh", mwr=False):
        built = []

        def fake_build(repo, num, mwr=False):
            built.append((repo, num))
            forwarded.append(mwr)
            return "/tmp/fake-payload.json"

        args = NS(from_json=from_json, pr_number="7", repo="o/r", quorum=1, mwr=mwr)
        with patch.dict(os.environ, env, clear=True), \
                patch.object(checker, "_AUTO_PAYLOAD", False), \
                patch.object(checker.shutil, "which", return_value=gh), \
                patch.object(checker, "parse_args", return_value=args), \
                patch.object(checker, "_auto_build_payload", fake_build), \
                patch.object(checker.PayloadFetcher, "from_file",
                             side_effect=checker.PayloadError("stop here")), \
                patch.object(checker, "resolve_repo", side_effect=SystemExit(7)):
            try:
                checker.main()
            except SystemExit:
                pass
            return built, checker._AUTO_PAYLOAD

    remote = {"CLAUDE_CODE_REMOTE": "true", "GITHUB_TOKEN": "t"}
    built, auto = drive_main(remote)
    check("main: a cloud container with a token and -R builds the REST payload",
          built == [("o/r", "7")] and auto is True)
    drive_main(remote, mwr=True)
    check("main: --mwr is passed on to the payload builder, and only then (#5981)",
          forwarded == [False, True])
    built, auto = drive_main(remote, gh=None)
    check("main: a cloud container without `gh` keeps the CI signs its payload holds",
          built == [("o/r", "7")] and auto is False)
    built, _ = drive_main({"CLAUDE_CODE_REMOTE": "true", "GH_TOKEN": "t"})
    check("main: GH_TOKEN alone is enough to build the REST payload",
          built == [("o/r", "7")])
    built, _ = drive_main({"CLAUDE_CODE_REMOTE": "true"})
    check("main: no token means no auto-built payload", built == [])
    built, _ = drive_main({"GITHUB_TOKEN": "t"})
    check("main: outside a cloud container no payload is auto-built", built == [])
    built, auto = drive_main(remote, from_json="given.json")
    check("main: an explicit --from-json is never replaced", built == [] and auto is False)

    with patch.dict(os.environ, remote, clear=True):
        try:
            checker._auto_build_payload("o/r", "12abc")
            code = None
        except SystemExit as exc:
            code = exc.code
    check("_auto_build_payload: a non-integer PR number exits 2, not a traceback",
          code == 2)

    # Copilot's "open issues" wording (Morrison-Lab/mcs#47 reviews,
    # 2026-11-02): no `**Findings:**` or `Comments generated:` field.
    v2_marker = "<!-- ccr-overview-v2 -->\n\n"
    approve_none = (
        v2_marker + "### \U0001f7e2 Approval recommended\n\n"
        "No active review issues are identified.\n\n"
        "**No open issues** \U0001f389\n\n<sub>Review effort: Balanced</sub>"
    )
    check("copilot_verdict: 'Approval recommended' + '**No open issues**' is clean",
          checker.copilot_verdict(approve_none) == "clean")
    approve_two = (
        v2_marker + "### \U0001f7e2 Approval recommended\n\nok\n\n"
        "<details open>\n<summary><strong>2 open issues</strong></summary>\n\n"
        "- a finding\n</details>"
    )
    check("copilot_verdict: '<strong>2 open issues</strong>' is not clean",
          checker.copilot_verdict(approve_two) == "not-clean")
    quoted_zero = (
        v2_marker + "### \U0001f7e2 Approval recommended\n\nok\n\n"
        "<details>\n<summary>Earlier round</summary>\n\n"
        "**No open issues**\n</details>"
    )
    check("copilot_verdict: a '**No open issues**' inside <details> gives no verdict",
          checker.copilot_verdict(quoted_zero) == "")
    no_marker = "### \U0001f7e2 Approval recommended\n\n**No open issues**"
    check("copilot_verdict: '**No open issues**' without the v2 marker gives no verdict",
          checker.copilot_verdict(no_marker) == "")
    later_clean = checker.check_latest_verdict(
        [
            ("review", "2026-11-02T09:18:26Z",
             v2_marker + "### \U0001f535 Needs a closer look\n\n"
             "A maintainer must confirm the license.\n\n"
             "**No open issues** \U0001f389\n\n<sub>Review effort: Balanced</sub>",
             "598c277", "COMMENTED", "copilot-pull-request-reviewer[bot]"),
            ("review", "2026-11-02T17:06:50Z", approve_none,
             "598c277", "COMMENTED", "copilot-pull-request-reviewer[bot]"),
        ],
        head_oid="598c2772f9fc49cd56fcb50c5103ed6ecef91973",
        review_comments=[],
    )
    check("check_latest_verdict: a later Copilot '**No open issues**' approval "
          "supersedes its own earlier not-clean",
          later_clean[0] is True)

    # ai-config#4892: a passing run that carries annotations is not clean until
    # the agent has read them.
    annotated = json.dumps({"check_runs": [
        {"id": 77, "name": "lint", "status": "completed", "conclusion": "success",
         "completed_at": "2026-11-12T22:02:00Z",
         "html_url": "https://github.com/o/r/actions/runs/9/job/9",
         "output": {"annotations_count": 2}},
        {"id": 78, "name": "build", "status": "completed", "conclusion": "success",
         "html_url": "https://github.com/o/r/actions/runs/9/job/10",
         "output": {"annotations_count": 0}},
    ]})

    def annotated_router(cmd):
        return annotated if "check-runs" in " ".join(cmd) else "{}"

    with patch.object(checker, "run_cmd", side_effect=annotated_router):
        ann_ok, ann_issues = checker.check_ci_runs("sha123", TEST_REPO)
        check("passing run with annotations fails check_ci_runs and names the read command",
              not ann_ok and len(ann_issues) == 1
              and "batch-read-annotations.py --repo" in ann_issues[0])
        # ai-config#4893: marking runs read is not enough; a PR comment newer
        # than the head commit must record the dispositions.
        head_date = "2026-11-12T22:00:00Z"
        dispo = [{"body": "Annotation dispositions for head sha1234:\n- lint: false positive"
                          "\nShould fail CI: none; the gate already fails each one",
                  "createdAt": "2026-11-12T22:05:00Z", "author": {"login": "a"}}]
        checker._ANNOTATIONS_READ.add(77)
        bare_ok, bare_issues = checker.check_ci_runs("sha1234abc", TEST_REPO)
        check("--annotations-read without a disposition comment still fails (ai-config#4893)",
              not bare_ok and len(bare_issues) == 1
              and "Annotation dispositions for head sha1234" in bare_issues[0])
        read_ok, read_issues = checker.check_ci_runs(
            "sha1234abc", TEST_REPO, comments=dispo, commit_date=head_date)
        check("--annotations-read ids plus a disposition comment clear the finding",
              read_ok and read_issues == [])
        stale = [dict(dispo[0], createdAt="2026-11-12T21:00:00Z")]
        stale_ok, _ = checker.check_ci_runs(
            "sha1234abc", TEST_REPO, comments=stale, commit_date=head_date)
        check("a disposition comment older than the head commit does not count", not stale_ok)
        other = [dict(dispo[0], body="Annotation dispositions for head 0000000: ok\nShould fail CI: none")]
        other_ok, _ = checker.check_ci_runs(
            "sha1234abc", TEST_REPO, comments=other, commit_date=head_date)
        check("a disposition comment for another head does not count", not other_ok)
        quoted = [dict(dispo[0], body="The checker asks for `Annotation dispositions for head sha1234:`\nShould fail CI: none")]
        quoted_ok, _ = checker.check_ci_runs(
            "sha1234abc", TEST_REPO, comments=quoted, commit_date=head_date)
        check("a comment that only quotes the marker mid-text does not count", not quoted_ok)
        same = [dict(dispo[0], createdAt=head_date)]
        same_ok, _ = checker.check_ci_runs(
            "sha1234abc", TEST_REPO, comments=same, commit_date=head_date)
        check("a disposition comment stamped with the head's own time does not count", not same_ok)
        for label, line in (("no", ""), ("an empty", "\nShould fail CI:  \n"),
                            ("a placeholder", "\nShould fail CI: <what, or none and why>"),
                            ("a bulleted", "\n- Should fail CI: none")):
            unasked = [dict(dispo[0], body="Annotation dispositions for head sha1234: ok" + line)]
            unasked_ok, _ = checker.check_ci_runs(
                "sha1234abc", TEST_REPO, comments=unasked, commit_date=head_date)
            check(f"a disposition comment with {label} `Should fail CI:` answer does not count",
                  not unasked_ok)
        undated_ok, _ = checker.check_ci_runs("sha1234abc", TEST_REPO, comments=dispo)
        check("with no head commit date, no disposition comment counts (fail closed)", not undated_ok)
        ticked = [dict(dispo[0], body="Annotation dispositions for head `sha1234`: ok\nShould fail CI: none")]
        ticked_ok, _ = checker.check_ci_runs(
            "sha1234abc", TEST_REPO, comments=ticked, commit_date=head_date)
        check("a sha in backticks counts (ai-config#6407)", ticked_ok)
        ticked_other = [dict(dispo[0], body="Annotation dispositions for head `0000000`: ok\nShould fail CI: none")]
        ticked_other_ok, _ = checker.check_ci_runs(
            "sha1234abc", TEST_REPO, comments=ticked_other, commit_date=head_date)
        check("another head in backticks does not count", not ticked_other_ok)
        glued = [dict(dispo[0], body="Annotation dispositions for headsha1234: ok\nShould fail CI: none")]
        glued_ok, _ = checker.check_ci_runs(
            "sha1234abc", TEST_REPO, comments=glued, commit_date=head_date)
        check("the sha must follow the marker after one space", not glued_ok)
        # ai-config#6808: a comment posted before a marked run completed
        # (same head) could not have read that run's annotations.
        early = [dict(dispo[0], createdAt="2026-11-12T22:01:00Z")]
        early_ok, early_issues = checker.check_ci_runs(
            "sha1234abc", TEST_REPO, comments=early, commit_date=head_date)
        check("a disposition comment older than a marked run's completion does not count "
              "(ai-config#6808)",
              not early_ok and any("ai-config#6808" in i for i in early_issues))
        checker._ANNOTATIONS_READ.discard(77)
        checker._ANNOTATIONS_READ.add("all")
        all_ok, _ = checker.check_ci_runs(
            "sha1234abc", TEST_REPO, comments=dispo, commit_date=head_date)
        checker._ANNOTATIONS_READ.discard("all")
        check("--annotations-read all plus a disposition comment clears every annotation finding",
              all_ok)
        none_ok, none_issues = checker.check_ci_runs("sha1234abc", TEST_REPO)
        check("with nothing marked read, no disposition finding is added",
              not none_ok and not any("ai-config#4893" in i for i in none_issues))

    # ai-config#6972: --annotations-base sets aside runs whose warnings and
    # failures all appear on the base commit, under the same run name.
    base_sha = "b" * 40

    def base_router(head_anns, base_anns, base_status="completed", rid=77):
        def runs(status, rid, count):
            ended = status == "completed"
            return {"total_count": 1, "check_runs": [
                {"id": rid, "name": "lint", "status": status,
                 "conclusion": "success" if ended else None,
                 "completed_at": "2026-11-12T22:02:00Z" if ended else None,
                 "html_url": "https://github.com/o/r/actions/runs/9/job/9",
                 "output": {"annotations_count": count}}]}
        # A distinct head id per case: the annotation cache is keyed by id.
        anns = {rid: head_anns, 66: base_anns}

        def route(cmd):
            path = " ".join(cmd)
            if "/annotations" in path:
                asked = int(path.split("/check-runs/")[1].split("/")[0])
                return json.dumps(anns[asked] if "page=1" in path else [])
            if f"/commits/{base_sha}/check-runs" in path:
                return json.dumps(runs(base_status, 66, len(base_anns)))
            if "check-runs" in path:
                return json.dumps(runs("completed", rid, len(head_anns)))
            return "{}"
        return route

    def warn(msg, level="warning"):
        return {"annotation_level": level, "path": ".github", "message": msg}

    same = [warn("fixture flagged"), warn("Retrying in 10.20s", level="failure")]
    moved = [warn("fixture flagged"), warn("Retrying in 10.71s", level="failure")]
    with tempfile.TemporaryDirectory() as cache_dir, \
            patch.dict(os.environ, {"AI_CONFIG_ANNOTATION_CACHE": cache_dir}):
        checker._ANNOTATIONS_BASE = base_sha
        try:
            with patch.object(checker, "run_cmd", side_effect=base_router(moved, same)):
                b_ok, b_issues = checker.check_ci_runs("sha1234abc", TEST_REPO)
            check("--annotations-base: a run whose annotations all match the base "
                  "needs no read and no disposition (ai-config#6972)",
                  b_ok and len(b_issues) == 1
                  and "1 annotated run(s) carrying 2 warning or failure" in b_issues[0])
            extra = moved + [warn("new on head")]
            with patch.object(checker, "run_cmd", side_effect=base_router(extra, same)):
                x_ok, x_issues = checker.check_ci_runs("sha1234abc", TEST_REPO)
            check("--annotations-base: a run with an annotation the base lacks "
                  "still needs reading",
                  not x_ok and any("--annotations-read 77`" in i for i in x_issues)
                  and any("0 annotated run(s)" in i for i in x_issues))
            notices = [warn("platform notice", level="notice")]
            with patch.object(checker, "run_cmd", side_effect=base_router(notices, [], rid=79)):
                n_ok, n_issues = checker.check_ci_runs("sha1234abc", TEST_REPO)
            check("--annotations-base: a notice-only run is not set aside unread",
                  not n_ok and any("--annotations-read 79`" in i for i in n_issues))
            with patch.object(checker, "run_cmd",
                              side_effect=base_router(moved[:1], same, rid=80)):
                m_ok, _ = checker.check_ci_runs("sha1234abc", TEST_REPO)
            check("--annotations-base: an annotation only the base carries does not block",
                  m_ok)
            checker._ANNOTATIONS_BASE = "auto"
            auto_route = base_router(moved, same, rid=81)

            def auto_router(cmd):
                if cmd[-1].endswith("/commits/main"):
                    return json.dumps({"sha": base_sha})
                return auto_route(cmd)
            with patch.object(checker, "run_cmd", side_effect=auto_router):
                a_ok, a_issues = checker.check_ci_runs(
                    "sha1234abc", TEST_REPO, base_ref="main")
            check("--annotations-base auto reads the base branch's tip",
                  a_ok and any(f"match the base {base_sha[:7]}" in i for i in a_issues))
            with patch.object(checker, "run_cmd", side_effect=auto_router):
                u_ok, u_issues = checker.check_ci_runs("sha1234abc", TEST_REPO)
            check("--annotations-base auto with no base branch fails closed and says so",
                  not u_ok and any("base branch is unknown" in i for i in u_issues))
            # ai-config#7887: another PR merged first, so the tip is still tested.
            tip_sha = "c" * 40

            def busy_tip_router(route, merge_base):
                def busy(cmd):
                    path = cmd[-1]
                    if path.endswith("/commits/main"):
                        return json.dumps({"sha": tip_sha})
                    if f"/compare/{tip_sha}...sha1234abc" in path:
                        return json.dumps({"merge_base_commit": {"sha": merge_base}})
                    if f"/commits/{tip_sha}/check-runs" in path:
                        return json.dumps({"total_count": 1, "check_runs": [
                            {"id": 55, "name": "lint", "status": "queued", "conclusion": None}]})
                    return route(cmd)
                return busy
            for name, route, merge_base, want in [
                    ("an unfinished tip falls back to the merge base and names it",
                     base_router(moved, same, rid=82), base_sha, True),
                    ("an unfinished tip and merge base fail closed",
                     base_router(moved, same, "in_progress", rid=83), base_sha, False),
                    ("an unfinished tip that is the merge base fails closed",
                     base_router(moved, same, rid=84), tip_sha, False),
                    ("a merge base that is the head fails closed",
                     base_router(moved, same, rid=85), "sha1234abc", False)]:
                with patch.object(checker, "run_cmd", side_effect=busy_tip_router(route, merge_base)):
                    t_ok, t_issues = checker.check_ci_runs(
                        "sha1234abc", TEST_REPO, base_ref="main")
                note = (f"match the base {base_sha[:7]} (the merge base" if want
                        else "could not compare")
                check(f"--annotations-base auto: {name} (ai-config#7887)",
                      t_ok == want and any(note in i for i in t_issues))
            checker._ANNOTATIONS_BASE = base_sha
            with patch.object(checker, "run_cmd",
                              side_effect=base_router(moved, same, "in_progress")):
                p_ok, p_issues = checker.check_ci_runs("sha1234abc", TEST_REPO)
            check("--annotations-base: an unfinished base fails closed and says so",
                  not p_ok and any("could not compare" in i for i in p_issues)
                  and any("--annotations-read 77`" in i for i in p_issues))
        finally:
            checker._ANNOTATIONS_BASE = None
    check("--annotations-base parses, and is off by default",
          checker.parse_args(["1", "--annotations-base", "auto"]).annotations_base == "auto"
          and checker.parse_args(["1"]).annotations_base is None)

    # ai-config#5045: above the threshold, name the shared core budget and the
    # batched read, from GET /rate_limit (free).
    def budget_issues(n, core):
        def route(cmd):
            if cmd == ["gh", "api", "rate_limit"]:
                if core is None:
                    raise RuntimeError("HTTP 403")
                return json.dumps({"resources": {"core": core}})
            return json.dumps({"check_runs": [
                {"id": 100 + i, "name": f"job{i}", "status": "completed",
                 "conclusion": "success", "output": {"annotations_count": 1}}
                for i in range(n)]}) if "check-runs" in " ".join(cmd) else "{}"
        with patch.object(checker, "run_cmd", side_effect=route):
            return checker.check_ci_runs("sha123", TEST_REPO)[1]

    limit = checker.UNREAD_RUNS_BUDGET_THRESHOLD
    core = {"remaining": 1234, "reset": 1767225600}  # 2026-01-01 00:00 UTC
    many = budget_issues(limit + 1, core)
    check("above the threshold, a budget NOTE names remaining, reset and the batched command",
          many[-1].startswith("NOTE: ") and "1234 request(s) left until 00:00 UTC" in many[-1]
          and "batch-read-annotations.py --repo" in many[-1] and "--sha sha123" in many[-1]
          and all("batch-read-annotations.py" in i for i in many))
    check("at the threshold, no budget NOTE",
          not any("core budget" in i for i in budget_issues(limit, core)))
    check("a failed /rate_limit read is stated in the NOTE, not dropped",
          "could not be read (RuntimeError: HTTP 403)" in budget_issues(limit + 1, None)[-1])

    parsed = checker.parse_args(
        ["1", "--annotations-read", "5", "--annotations-read", "6,7"])
    check("repeated --annotations-read keeps every value (ai-config#4980)",
          parsed.annotations_read == ["5", "6,7"])

    # --mwr (ai-config#3946): review verdicts and quorum stop blocking, a
    # formal objection and every other axis still block, and the pass line
    # is never the FULLY CLEAN line an mwc gate keys on.
    check("--mwr parses, and is off by default",
          checker.parse_args(["1", "--mwr"]).mwr is True
          and checker.parse_args(["1"]).mwr is False)

    full_sha = "abcdef1234567890abcdef1234567890abcdef12"

    def run_mwr(review_issues, mwr=True, ci=(True, []), ci_edits=(), reviews=()):
        from types import SimpleNamespace
        pr = PullRequest.__new__(PullRequest)
        pr.pr_num, pr.repo = "7", TEST_REPO
        pr._data = {"headRefOid": full_sha, "headRefName": "b",
                    "state": "OPEN", "reviewDecision": "", "reviews": list(reviews)}
        args = SimpleNamespace(from_json="", pr_number="7", repo=TEST_REPO,
                               quorum=1, mwr=mwr)
        out = io.StringIO()
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_REMOTE"}
        with patch.dict(os.environ, env, clear=True), \
                patch.object(checker, "parse_args", return_value=args), \
                patch.object(checker, "resolve_repo", return_value=TEST_REPO), \
                patch.object(checker, "get_pr_info", return_value=pr), \
                patch.object(checker, "check_ci_runs", return_value=ci), \
                patch.object(checker, "check_review_threads", return_value=(True, [])), \
                patch.object(checker, "check_maintainer_feedback", return_value=(True, [])), \
                patch.object(checker, "check_review_comments",
                             return_value=(not review_issues, list(review_issues))), \
                patch.object(checker, "check_base_drift", return_value=(True, [])), \
                patch.object(checker, "check_required_checks", return_value=(True, [])), \
                patch.object(checker, "check_mwr_ci_edits", return_value=list(ci_edits)), \
                patch.object(checker, "check_merge_blockers", return_value=(True, [])), \
                patch.object(checker, "same_issue_pr_notes", return_value=[]), \
                patch.object(checker, "check_preview_deployed", return_value=(True, [])), \
                contextlib.redirect_stdout(out):
            try:
                checker.main()
                code = 0
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue()

    no_review = "No clean automated review found evaluating HEAD SHA abcdef12"
    code, text = run_mwr([no_review])
    check("--mwr passes a PR with no clean review, on a MERGE-READY line",
          code == 0 and "is MERGE-READY under mwr" in text
          and "FULLY CLEAN" not in text and "review verdicts and quorum were not evaluated" in text)
    code, text = run_mwr([no_review], mwr=False)
    check("without --mwr the same PR is not clean",
          code == 1 and "MERGE-READY" not in text)
    objection = "PR has active formal review state 'CHANGES_REQUESTED' from alice"
    code, text = run_mwr([no_review, objection])
    check("--mwr still blocks on a formal CHANGES_REQUESTED",
          code == 1 and objection in text and no_review not in text)
    code, text = run_mwr([], ci=(False, ["Check run 'validate' failed"]))
    check("--mwr still blocks on failing CI",
          code == 1 and "MERGE-READY" not in text)
    # ai-config#6448: the review workflow's verdict job restates the review
    # verdict, so --mwr does not count its failure; every other run still blocks.
    verdict_fail = ("Check run 'review / require-clean-verdict' completed "
                    "with conclusion 'failure'")
    code, text = run_mwr([no_review], ci=(False, [verdict_fail]))
    check("--mwr does not count a failed require-clean-verdict run",
          code == 0 and "is MERGE-READY under mwr" in text
          and "not counted, since it restates the review verdict" in text)
    code, text = run_mwr([no_review], mwr=False, ci=(False, [verdict_fail]))
    check("without --mwr a failed require-clean-verdict run still blocks",
          code == 1 and verdict_fail in text and "MERGE-READY" not in text)
    code, text = run_mwr([], ci=(False, [
        "Check run 'review / require-clean-verdict' is still in status 'in_progress'"]))
    check("--mwr still blocks on an unfinished require-clean-verdict run",
          code == 1 and "MERGE-READY" not in text)
    code, text = run_mwr([], ci=(False, [
        verdict_fail, "Check run 'render' completed with conclusion 'failure'"]))
    check("--mwr still blocks on another failing run beside the verdict job",
          code == 1 and "Check run 'render'" in text and "MERGE-READY" not in text)
    code, text = run_mwr([], ci=(False, [
        "Check run 'require-clean-verdict-x' completed with conclusion 'failure'"]))
    check("--mwr matches the verdict job's exact name only",
          code == 1 and "MERGE-READY" not in text)

    # Round 6: the full head sha on the MERGE-READY line.
    code, text = run_mwr([no_review])
    check("--mwr prints the full 40-character head sha on the MERGE-READY line",
          code == 0 and f"on HEAD {full_sha}!" in text)
    code, text = run_mwr([], mwr=False)
    check("the FULLY CLEAN line keeps the 8-hex prefix",
          code == 0 and f"FULLY CLEAN on HEAD {full_sha[:8]}!" in text
          and full_sha not in text.split("FULLY CLEAN", 1)[1])

    # Round 6: a PR that edits `.github/` is never mwr-ready.
    ci_edit = ("mwr cannot merge a PR that edits CI: it changes "
               ".github/workflows/ci.yml")
    code, text = run_mwr([no_review], ci_edits=[ci_edit])
    check("--mwr blocks a PR that edits .github/",
          code == 1 and ci_edit in text and "MERGE-READY" not in text)

    def mwr_files_issues(payload_files, absent=False, workflows={}):
        pr = PullRequest.__new__(PullRequest)
        pr.pr_num, pr.repo = "7", TEST_REPO
        payload = {} if absent else {"pr_files": payload_files, "ci_workflows": workflows}
        with patch.object(checker, "_FETCHER", checker.PayloadFetcher(payload)):
            return checker.check_mwr_ci_edits(pr)

    edits = mwr_files_issues([{"filename": ".github/workflows/ci.yml"},
                              {"filename": "README.md"}])
    check("a changed workflow file blocks, and the issue names mwc",
          len(edits) == 1 and "mwr cannot merge a PR that edits CI" in edits[0]
          and ".github/workflows/ci.yml" in edits[0] and "mwc" in edits[0])
    check("a non-workflow file under .github/ blocks too",
          len(mwr_files_issues([".github/CODEOWNERS"])) == 1)
    check("a rename out of .github/ blocks on its previous name",
          len(mwr_files_issues([{"filename": "x.yml",
                                 "previous_filename": ".github/workflows/x.yml"}])) == 1)
    check("a PR touching no .github/ path passes the CI-edit gate",
          mwr_files_issues(["README.md", "docs/.github-notes.md"]) == [])
    check("a payload with no pr_files fails closed",
          len(mwr_files_issues(None, absent=True)) == 1)
    check("a recorded failed files read fails closed",
          len(mwr_files_issues({"error": "fetch failed: 502"})) == 1)
    check("an empty file list fails closed",
          len(mwr_files_issues([])) == 1)
    check("a file list at the endpoint's cap fails closed",
          len(mwr_files_issues([f"f{i}" for i in range(checker.PR_FILES_CAP)])) == 1)
    half = checker.PR_FILES_CAP // 2
    check("renames count once each toward the cap, as the endpoint counts entries",
          mwr_files_issues([{"filename": f"new{i}", "previous_filename": f"old{i}"}
                            for i in range(half)]) == [])
    check("a path that is .github itself blocks",
          len(mwr_files_issues([".github"])) == 1)
    check("a rename of .github itself blocks on its previous name",
          len(mwr_files_issues([{"filename": "ci", "previous_filename": ".github"}])) == 1)
    check("a sibling such as .githubx does not block",
          mwr_files_issues([".githubx/a.yml", ".github-notes"]) == [])
    # Round 16: an empty path names no file, so it fails closed.
    check("an entry with an empty filename fails closed",
          len(mwr_files_issues([{"filename": ""}, {"filename": "README.md"}])) == 1)
    check("an empty string entry fails closed",
          len(mwr_files_issues(["", "README.md"])) == 1)
    # ai-config#5981: a file outside `.github/` that the workflows run.
    ci = {".github/workflows/ci.yml": "      - run: python3 scripts/validate.py\n"}
    ran = mwr_files_issues(["scripts/lib/shared.py", "README.md"], workflows=ci)
    check("a file beside a script the workflows run blocks, naming mwc",
          len(ran) == 1 and "what its own CI runs" in ran[0] and "scripts/lib/shared.py" in ran[0]
          and "README.md" not in ran[0] and "mwc" in ran[0])
    check("a rename out of a script folder blocks on its previous name",
          len(mwr_files_issues([{"filename": "old.py", "previous_filename": "scripts/old.py"}], workflows=ci)) == 1)
    check("a PR touching nothing the workflows run passes",
          mwr_files_issues(["README.md", "src/app.py"], workflows=ci) == [])
    for bad in ({"error": "fetch failed: 502"}, None, {"a.yml": 3}):
        check(f"workflows recorded as {bad!r} fail closed",
              len(mwr_files_issues(["README.md"], workflows=bad)) == 1)
    # Step 3: the root AGENTS.md holds the repository's amwr marker, so an mwr
    # merge never changes it, whatever case the name is in or however it arrives.
    marker = mwr_files_issues(["AGENTS.md", "README.md"])
    check("a change to the root AGENTS.md blocks, naming the amwr marker and mwc",
          len(marker) == 1 and "AGENTS.md" in marker[0] and "amwr" in marker[0]
          and "mwc" in marker[0] and "edits CI" not in marker[0])
    check("a lowercase root agents.md blocks too",
          len(mwr_files_issues(["agents.md"])) == 1)
    check("a rename into the root AGENTS.md blocks",
          len(mwr_files_issues([{"filename": "AGENTS.md",
                                 "previous_filename": "docs/draft.md"}])) == 1)
    check("a rename out of the root AGENTS.md blocks",
          len(mwr_files_issues([{"filename": "docs/AGENTS.md",
                                 "previous_filename": "AGENTS.md"}])) == 1)
    check("a nested docs/AGENTS.md alone does not block",
          mwr_files_issues(["docs/AGENTS.md", "AGENTS.md.bak"]) == [])
    both = mwr_files_issues([".github/workflows/ci.yml", "AGENTS.md"])
    check("a PR changing both CI and the root AGENTS.md reports both",
          len(both) == 2 and "edits CI" in both[0] and "amwr" in both[1])
    files_fetcher = checker.PayloadFetcher({"pr_files": ["README.md"]})
    check("the payload answers the PR files route",
          files_fetcher._api(f"repos/{TEST_REPO}/pulls/7/files") == "README.md")
    try:
        files_fetcher._api(f"repos/{TEST_REPO}/commits/abc/pulls/files")
        loose = True
    except checker.PayloadError:
        loose = False
    check("another path ending in /files is not answered with the PR's files",
          not loose)

    def gh_files_issues(stdout=None, error=None, truncated=False):
        pr = PullRequest.__new__(PullRequest)
        pr.pr_num, pr.repo = "7", TEST_REPO
        seen = []

        def fake(cmd):
            seen.append(cmd)
            if error:
                raise RuntimeError(error)
            path = cmd[2]
            if path.endswith("/files"):
                return stdout
            if path.endswith("/pulls/7"):
                return "b" * 40 + "\n"
            if "/git/trees/" in path:
                return json.dumps({"truncated": truncated, "tree": [
                    {"type": "blob", "path": ".github/workflows/ci.yml"},
                    {"type": "blob", "path": "scripts/validate.py"}]})
            if path == f"repos/{TEST_REPO}/contents/.github/workflows/ci.yml?ref={'b' * 40}":
                return "      - run: python3 scripts/validate.py\n"
            raise AssertionError(f"unexpected call {cmd}")
        with patch.object(checker, "_FETCHER", None), \
                patch.object(checker, "run_cmd", side_effect=fake):
            return checker.check_mwr_ci_edits(pr), seen

    issues, seen = gh_files_issues(".github/workflows/a.yml\nsrc/x.py\n")
    check("the gh path reads every page of the PR's files",
          len(issues) == 1 and seen and "--paginate" in seen[0]
          and seen[0][2] == f"repos/{TEST_REPO}/pulls/7/files")
    issues, _ = gh_files_issues("src/x.py\t.github/workflows/a.yml\n")
    check("the gh path reads a rename's old path after the tab",
          len(issues) == 1 and ".github/workflows/a.yml" in issues[0])
    check("the gh path reads the base commit's workflows",
          "what its own CI runs" in "".join(gh_files_issues("scripts/validate.py\n")[0])
          and gh_files_issues("src/x.py\n")[0] == [])
    check("a file list cut short fails closed",
          len(gh_files_issues("src/x.py\n", truncated=True)[0]) == 1)
    issues, _ = gh_files_issues(error="HTTP 502")
    check("a failed gh files read fails closed",
          len(issues) == 1 and "could not read the PR's changed files" in issues[0])

    # Round 6: a dismissed review blocks under --mwr.
    dismissed = {"state": "DISMISSED", "author": {"login": "alice"},
                 "body": "", "commit": {"oid": full_sha}}
    code, text = run_mwr([no_review], reviews=[dismissed])
    check("--mwr blocks on a dismissed review",
          code == 1 and "dismissed review from alice" in text
          and "MERGE-READY" not in text)
    approved = dict(dismissed, state="APPROVED")
    code, text = run_mwr([no_review], reviews=[approved])
    check("--mwr does not block on an approval",
          code == 0 and "MERGE-READY" in text)
    code, text = run_mwr([], mwr=False, reviews=[dismissed])
    check("without --mwr the dismissed-review gate is not run",
          "dismissed review" not in text)

    _test_preview_live_branch()
    _test_cp1252_stdout_utf8_glyph()
    _test_out_of_quota_needs_self_review()
    _test_opencode_ci_read()
    _test_gate_list_note()

    print(f"\n{passes} passed, {failures} failed")
    return 1 if failures else 0


def _test_cp1252_stdout_utf8_glyph():
    """U+2705 survives piped stdout even when PYTHONIOENCODING=cp1252 (ai-config#6724)."""
    import subprocess
    import tempfile

    head_sha = "abcdef1234567890abcdef1234567890abcdef12"
    payload = {
        "repo": TEST_REPO,
        "pr": {
            "headRefOid": head_sha,
            "headRefName": "feat/utf8-glyph",
            "state": "OPEN",
            "reviewDecision": "",
            "commits": [{"committedDate": "2026-12-14T00:00:00Z"}],
            "reviews": [],
            "comments": [
                {
                    "body": "**Claude finished review**\n\n### Verdict\n"
                            f"**Ready for merge**\n\nReviewed commit: {head_sha}" + clean_payload(head_sha),
                    "author": {"login": "github-actions"},
                    "createdAt": "2026-12-14T00:05:00Z",
                    "authorAssociation": "NONE",
                }
            ],
        },
        "check_runs": [
            {"name": "validate", "status": "completed",
             "conclusion": "success", "html_url": "https://example.invalid/1"},
        ],
        "review_threads": [],
        "merge_blockers": [],
        "pr_files": ["README.md"], "ci_workflows": {},
        "preview_deploy": {"status": "exempt",
                           "stamp": f"PREVIEW EXEMPT: {TEST_REPO}#7 head 0000000 (no preview)"},
    }
    script = Path(__file__).resolve().parent / "check-pr-fully-clean.py"
    env = {k: v for k, v in os.environ.items() if k != "PYTHONUTF8"}
    env["PYTHONIOENCODING"] = "cp1252"
    expected_prefix = "\u2705 ".encode("utf-8")

    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json", delete=False) as fh:
        json.dump(payload, fh)
        payload_path = fh.name
    try:
        for label, extra in (("standard", []), ("--mwr", ["--mwr"])):
            proc = subprocess.run(
                [sys.executable, str(script), "7", "-R", TEST_REPO,
                 "--from-json", payload_path, *extra],
                capture_output=True, text=False, env=env, check=False,
            )
            lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
            last = lines[-1] if lines else b""
            check(f"ai-config#6724: {label} mode prints UTF-8 U+2705 last under PYTHONIOENCODING=cp1252",
                  proc.returncode == 0
                  and last.startswith(expected_prefix)
                  and not last.startswith(b"? "),
                  )
    finally:
        Path(payload_path).unlink(missing_ok=True)


def _test_out_of_quota_needs_self_review():
    """--reviewer-out-of-quota passes only beside a clean adversarial
    self-review of the full head SHA (ai-config#5959; Ezra's card, 2026-12-16)."""
    import subprocess
    import tempfile

    head_sha = "abcdef1234567890abcdef1234567890abcdef12"
    footer = "\n\n_Posted by Claude Code (AI agent) --- not written by a human._"
    bot_clean = {
        "body": "**Claude finished review**\n\n### Verdict\n"
                f"**Ready for merge**\n\nReviewed commit: {head_sha}" + clean_payload(head_sha),
        "author": {"login": "github-actions"},
        "createdAt": "2026-12-14T00:05:00Z",
        "authorAssociation": "NONE",
    }

    def self_review(commit=head_sha, verdict="Clean", at="2026-12-14T00:06:00Z"):
        return {
            "body": f"## Adversarial review at {commit[:8]}\n\n### Summary\n\nNo defects.\n\n"
                    f"### Findings\n\nNone.\n\n### Verdict: {verdict}\n\n"
                    f"Reviewed-Commit: {commit}"
                    + ("" if verdict == "Needs more work" else clean_payload(commit)) + footer,
            "author": {"login": "d-morrison"},
            "createdAt": at,
            "authorAssociation": "OWNER",
        }

    def run(comments, extra, reviews=()):
        payload = payload_for(comments, reviews)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json",
                                         delete=False) as fh:
            json.dump(payload, fh)
            path = fh.name
        try:
            proc = subprocess.run(
                [sys.executable, str(Path(__file__).resolve().parent / "check-pr-fully-clean.py"),
                 "7", "-R", TEST_REPO, "--from-json", path, *extra],
                capture_output=True, text=True, encoding="utf-8", check=False)
        finally:
            Path(path).unlink(missing_ok=True)
        lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
        return proc.returncode, lines, proc.stdout

    def run_cloud(comments, extra):
        """main() in a cloud container: no --from-json in argv, and the
        auto-build (stubbed here) supplies the payload."""
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json",
                                         delete=False) as fh:
            json.dump(payload_for(comments, ()), fh)
            path = fh.name
        # A fresh interpreter, since this test file rebinds checker functions
        # in place; only the network-bound auto-build is stubbed.
        wrapper = (
            "import importlib.util, sys\n"
            "script, payload = sys.argv[1], sys.argv[2]\n"
            "spec = importlib.util.spec_from_file_location('checker_cloud', script)\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "spec.loader.exec_module(mod)\n"
            "mod._auto_build_payload = lambda repo, num, mwr=False: payload\n"
            "sys.argv = ['check-pr-fully-clean.py'] + sys.argv[3:]\n"
            "mod.main()\n")
        script = str(Path(__file__).resolve().parent / "check-pr-fully-clean.py")
        env = dict(os.environ, CLAUDE_CODE_REMOTE="true", GH_TOKEN="x")
        try:
            proc = subprocess.run(
                [sys.executable, "-c", wrapper, script, path, "7", "-R", TEST_REPO, *extra],
                capture_output=True, text=True, encoding="utf-8", env=env, check=False)
        finally:
            Path(path).unlink(missing_ok=True)
        return proc.returncode, [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]

    def payload_for(comments, reviews):
        return {
            "repo": TEST_REPO,
            "pr": {
                "headRefOid": head_sha, "headRefName": "feat/quota",
                "state": "OPEN", "reviewDecision": "",
                "commits": [{"committedDate": "2026-12-14T00:00:00Z"}],
                "reviews": list(reviews), "comments": comments,
            },
            "check_runs": [{"name": "validate", "status": "completed",
                            "conclusion": "success",
                            "html_url": "https://example.invalid/1"}],
            "review_threads": [], "merge_blockers": [], "pr_files": ["README.md"], "ci_workflows": {},
            "preview_deploy": {"status": "exempt",
                               "stamp": f"PREVIEW EXEMPT: {TEST_REPO}#7 head 0000000 (no preview)"},
        }

    confirm = checker.OUT_OF_QUOTA_CONFIRM.format(repo=TEST_REPO, num=7, sha=head_sha)
    quota = ["--reviewer-out-of-quota", "copilot"]

    passed = "is FULLY CLEAN"
    code, lines, _ = run([bot_clean], [])
    check("#5959: no out-of-quota flag needs no self-review and prints no confirmation",
          code == 0 and confirm not in lines)
    check("#5959: a caller's --from-json pass line does not match the merge gate's pattern",
          code == 0 and checker.PAYLOAD_PASS_NOTE in lines[-1]
          and "is FULLY CLEAN on HEAD" not in lines[-1]
          and "[stale-base rule]" not in lines[-1])
    code, _, text = run([bot_clean], quota)
    check("#5959: --reviewer-out-of-quota with no self-review is NOT fully clean",
          code == 1 and passed not in text and "none was found" in text)
    code, lines, _ = run([bot_clean, self_review()], quota)
    check("#5959: a clean self-review of the full head prints the confirmation last but one",
          code == 0 and len(lines) >= 2 and lines[-2] == confirm and passed in lines[-1])
    code, _, text = run([bot_clean, self_review(verdict="Ready for merge")], quota)
    check("#5959: the persona's `Verdict: Ready for merge` counts as clean",
          code == 0 and confirm in text)
    bare = dict(self_review(), body=self_review()["body"].replace(
        "### Verdict: Clean", "### Verdict\n\nclean").replace(clean_payload(head_sha), ""))
    code, _, text = run([bot_clean, bare], quota)
    check("#6878: a bare `clean` under the heading is refused by naming the line to write",
          bare["body"] != self_review()["body"] and code == 1
          and "no verdict could be read in it" in text
          and "verdict is not clean" not in text)
    named = dict(self_review(), body=self_review()["body"].replace(
        "No defects.", "Copilot is out of quota. No defects."))
    code, _, text = run([bot_clean, named], quota)
    check("#5959: a self-review that names the waived reviewer still counts",
          code == 0 and confirm in text)
    code, _, text = run([bot_clean, dict(self_review(), authorAssociation="NONE")], quota)
    check("#5959: a self-review from a non-maintainer does not count",
          code == 1 and passed not in text and "none was found" in text)
    code, _, text = run([bot_clean, self_review(commit=head_sha[:8])], quota)
    check("#5959: a self-review naming only a short sha does not count",
          code == 1 and "not the full head SHA" in text)
    code, _, text = run([bot_clean, self_review(commit="0" * 40)], quota)
    check("#5959: a self-review of another head does not count",
          code == 1 and "none was found" in text)
    code, _, text = run([bot_clean, self_review(),
                         self_review(verdict="Needs more work", at="2026-12-14T00:07:00Z")],
                        quota)
    check("#5959: a later not-clean self-review of the head replaces the clean one",
          code == 1 and "verdict is not clean" in text)
    code, _, text = run([bot_clean, self_review(),
                         self_review(commit=head_sha[:8], verdict="Needs more work",
                                     at="2026-12-14T00:07:00Z")], quota)
    check("#5959: a later not-clean self-review naming a short sha replaces the clean one",
          code == 1 and passed not in text)
    later_review = {"state": "COMMENTED", "body": self_review(verdict="Needs more work")["body"],
                    "author": {"login": "d-morrison"}, "submittedAt": "2026-12-14T00:07:00Z",
                    "commit": {"oid": head_sha}, "authorAssociation": "OWNER"}
    code, _, text = run([bot_clean, self_review()], quota, reviews=[later_review])
    check("#5959: a later not-clean self-review posted as a PR review replaces the clean one",
          code == 1 and passed not in text)
    code, _, text = run([bot_clean, self_review(at="2026-12-14T00:07:00.500Z"),
                         self_review(verdict="Needs more work", at="2026-12-14T00:07:01Z")],
                        quota)
    check("#5959: comment times are compared as times, not strings",
          code == 1 and "verdict is not clean" in text)
    no_payload = dict(self_review(), body=self_review()["body"].replace(clean_payload(head_sha), ""))
    code, _, text = run([bot_clean, no_payload], quota)
    check("#4402: a self-review with no review-data payload does not count",
          code == 1 and passed not in text and "no review-data payload" in text)
    no_footer = dict(self_review(), body=self_review()["body"].replace(footer, ""))
    code, _, text = run([bot_clean, no_footer], quota)
    check("#5959: a self-review without the agent disclosure footer does not count",
          code == 1 and passed not in text and "disclosure footer" in text)
    claude_titled = dict(self_review(), body=self_review()["body"].replace(
        "## Adversarial review", "### Claude review"))
    code, _, text = run([bot_clean, claude_titled], quota)
    check("#5959: an own review not titled `Adversarial review` does not unlock the waiver",
          code == 1 and "Adversarial review" in text and confirm not in text)
    later_clean = dict(claude_titled, createdAt="2026-12-14T00:07:00Z")
    code, _, text = run([bot_clean, self_review(), later_clean], quota)
    check("#5959: a later clean non-adversarial own review does not cancel the waiver",
          code == 0 and confirm in text)
    later_open = dict(claude_titled, createdAt="2026-12-14T00:07:00Z",
                      body=claude_titled["body"].replace("Verdict: Clean", "Verdict: Needs more work")
                      .replace(clean_payload(head_sha), ""))
    code, _, text = run([bot_clean, self_review(), later_open], quota)
    check("#5959: a later not-clean non-adversarial own review cancels the waiver",
          code == 1 and "is not clean" in text and confirm not in text)
    body_only = self_review(verdict="Needs more work", at="2026-12-14T00:07:00Z")
    body_only["body"] = ("## Adversarial review\n\nRe-read of " + head_sha + ".\n\n"
                         "### Verdict: Needs more work" + footer)
    code, _, text = run([bot_clean, self_review(), body_only], quota)
    check("#5959: a later not-clean adversarial review naming the head only in its body cancels",
          code == 1 and "the latest one does not count" in text and confirm not in text)
    tie_review = {"state": "COMMENTED", "body": self_review()["body"],
                  "author": {"login": "d-morrison"}, "submittedAt": "2026-12-14T00:06:00Z",
                  "commit": {"oid": head_sha}, "authorAssociation": "OWNER"}
    code, _, text = run([bot_clean, self_review(verdict="Needs more work")], quota,
                        reviews=[tie_review])
    check("#5959: a not-clean self-review in the same second as a clean one fails closed",
          code == 1 and confirm not in text)
    code, _, text = run([bot_clean], ["--quorum", "0"])
    check("#5959: --quorum 0 exits 1 with no FULLY CLEAN line (relayed-line safety rests on it)",
          code == 1 and passed not in text and "Failing closed" in text)
    # The credited path: a cloud run whose payload the checker built itself.
    gate_line = f"✅ {TEST_REPO}#7 is FULLY CLEAN on HEAD {head_sha[:8]}! [stale-base rule]"
    code, lines = run_cloud([bot_clean], [])
    check("#5959: a cloud -R run (auto-built payload) prints the line the merge gate credits",
          code == 0 and lines and lines[-1] == gate_line)
    code, lines = run_cloud([bot_clean, self_review()], quota)
    check("#5959: a cloud out-of-quota run prints the confirmation just before the credited line",
          code == 0 and len(lines) >= 2 and lines[-1] == gate_line and lines[-2] == confirm)
    code, lines, text = run([bot_clean, self_review()], quota + ["--mwr"])
    check("#5959: --mwr passes without printing the confirmation",
          code == 0 and "MERGE-READY" in lines[-1] and confirm not in text)


def _test_opencode_ci_read():
    """The OpenCode review gha's workflow posts is the head's non-Claude read:
    the checker prints the CI read line just before the credited FULLY CLEAN
    line only when that review is clean, names the full head, and its run is
    an opencode workflow run in this repository (gha#2294)."""
    import subprocess
    import tempfile

    head_sha = "abcdef1234567890abcdef1234567890abcdef12"
    run_id = "4711"
    bot_clean = {
        "body": "**Claude finished review**\n\n### Verdict\n"
                f"**Ready for merge**\n\nReviewed commit: {head_sha}" + clean_payload(head_sha),
        "author": {"login": "github-actions"},
        "createdAt": "2026-12-14T00:05:00Z",
        "authorAssociation": "NONE",
    }

    def opencode(commit=head_sha, verdict="CLEAN", repo=TEST_REPO,
                 at="2026-12-14T00:06:00Z", login="github-actions"):
        data = ('{"schema_version": "1.1", "reviewer": "opencode", '
                f'"commit_sha": "{commit}", "verdict": "{verdict}", '
                '"findings": []}')
        word = "APPROVE" if verdict == "CLEAN" else "REQUEST_CHANGES"
        return {
            "body": "## OpenCode review (`opencode/big-pickle`)\n\n"
                    "No defects found.\n\n### Verdict\n\n" + word + "\n\n"
                    "<details>\n<summary>Structured Review Data (JSON)</summary>\n\n"
                    "<!-- review-data:\n" + data + "\n-->\n\n</details>\n\n"
                    "---\nReviewed by [opencode](https://opencode.ai) | "
                    f"[View run](https://github.com/{repo}/actions/runs/{run_id})",
            "author": {"login": login},
            "createdAt": at,
            "authorAssociation": "NONE",
        }

    def payload_for(comments, path, run):
        return {
            "repo": TEST_REPO,
            "pr": {
                "headRefOid": head_sha, "headRefName": "feat/ci-read",
                "state": "OPEN", "reviewDecision": "",
                "commits": [{"committedDate": "2026-12-14T00:00:00Z"}],
                "reviews": [], "comments": comments,
            },
            "check_runs": [{"name": "validate", "status": "completed",
                            "conclusion": "success",
                            "html_url": "https://example.invalid/1"}],
            "actions_runs": {run_id: {"path": path, **run}},
            "review_threads": [], "merge_blockers": [], "pr_files": ["README.md"], "ci_workflows": {},
            "preview_deploy": {"status": "exempt",
                               "stamp": f"PREVIEW EXEMPT: {TEST_REPO}#7 head 0000000 (no preview)"},
        }

    def run_cloud(comments, path=".github/workflows/opencode-code-review.yml",
                  run={"event": "workflow_dispatch"}):
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json",
                                         delete=False) as fh:
            json.dump(payload_for(comments, path, run), fh)
            payload = fh.name
        wrapper = (
            "import importlib.util, sys\n"
            "script, payload = sys.argv[1], sys.argv[2]\n"
            "spec = importlib.util.spec_from_file_location('checker_cloud', script)\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "spec.loader.exec_module(mod)\n"
            "mod._auto_build_payload = lambda repo, num, mwr=False: payload\n"
            # 53 lines, and only for the arguments the gate should pass.
            f"mod._line_count = lambda *args: 53 if args[:2] == ({TEST_REPO!r}, {head_sha!r}) else None\n"
            "sys.argv = ['check-pr-fully-clean.py'] + sys.argv[3:]\n"
            "mod.main()\n")
        script = str(Path(__file__).resolve().parent / "check-pr-fully-clean.py")
        env = dict(os.environ, CLAUDE_CODE_REMOTE="true", GH_TOKEN="x")
        try:
            proc = subprocess.run(
                [sys.executable, "-c", wrapper, script, payload, "7", "-R", TEST_REPO],
                capture_output=True, text=True, encoding="utf-8", env=env, check=False)
        finally:
            Path(payload).unlink(missing_ok=True)
        return proc.returncode, [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]

    gate_line = f"✅ {TEST_REPO}#7 is FULLY CLEAN on HEAD {head_sha[:8]}! [stale-base rule]"
    ci_line = (f"✓ non-Claude read: OpenCode CI review is CLEAN on {TEST_REPO}#7 "
               f"HEAD {head_sha} (gha#2294)")

    check("gha#2294: the CI header gives the OpenCode identity, not the shared login",
          checker._reviewer_identity(opencode()["body"], "github-actions") == "OpenCode")
    code, lines = run_cloud([bot_clean, opencode()])
    check("gha#2294: a clean CI OpenCode review prints the read line just before the credited line",
          code == 0 and len(lines) >= 2 and lines[-1] == gate_line and lines[-2] == ci_line)
    code, lines = run_cloud([bot_clean])
    check("gha#2294: no OpenCode review, no read line",
          code == 0 and lines[-1] == gate_line and ci_line not in lines)
    code, lines = run_cloud([bot_clean, opencode()], path=".github/workflows/claude-review.yml")
    check("gha#2294: a run of a non-opencode workflow is not a CI read",
          code == 0 and lines[-1] == gate_line and ci_line not in lines)
    for run, credited in (({"event": "pull_request", "head_sha": head_sha}, True),
                          ({"event": "pull_request", "head_sha": "0" * 40}, False),
                          ({"event": "pull_request"}, False)):
        code, lines = run_cloud([bot_clean, opencode()], run=run)
        check(f"#6963: a pull_request run on {run.get('head_sha', 'an unknown head')[:15]} "
              f"{'is' if credited else 'is not'} a CI read", code == 0 and (ci_line in lines) == credited)
    code, lines = run_cloud([bot_clean, opencode()], path="")
    check("gha#2294: an unresolvable run is not a CI read",
          code == 0 and ci_line not in lines)
    code, lines = run_cloud([bot_clean, opencode(repo="someone/else")])
    check("gha#2294: a run link into another repository is not a CI read",
          code == 0 and ci_line not in lines)
    code, lines = run_cloud([bot_clean, opencode(commit=head_sha[:8])])
    check("gha#2294: a payload naming only a short sha is not a CI read",
          ci_line not in lines)
    code, lines = run_cloud([bot_clean, opencode(login="d-morrison")])
    check("gha#2294: the header under a person's login is not a CI read",
          ci_line not in lines)
    code, lines = run_cloud([bot_clean, opencode(verdict="NOT_CLEAN")])
    check("gha#2294: a not-clean CI OpenCode review blocks and prints no read line",
          code == 1 and ci_line not in lines and gate_line not in lines)
    code, lines = run_cloud([bot_clean, opencode(verdict="NOT_CLEAN"),
                             opencode(at="2026-12-14T00:07:00Z")])
    check("gha#2294: a later clean OpenCode review supersedes its own not-clean",
          code == 0 and lines[-2] == ci_line)

    other = "ff392796a054530aaef16480931f4ebe0784a3a7"

    def named_review(commit, verdict="CLEAN"):
        return dict(bot_clean, body=(
            f"**Claude finished review**\n\nReviewed commit: {head_sha}\n\n"
            "### Verdict\n**No blocking issues**\n\n"
            f'<!-- review-data: {{"schema_version": "1.1", "commit_sha": "{commit}", '
            f'"verdict": "{verdict}", "findings": [], '
            '"detailed_assessment": "Read the parser and its tests; no defect.", '
            '"holistic_assessment": "Small change, covered by tests."} -->'))

    def mismatch(lines):
        return [ln for ln in lines if "review-data payload of" in ln]

    code, lines = run_cloud([named_review(other)])
    check("ai-config#3508: a payload naming another commit is noted and does not block",
          code == 0 and lines[-1] == gate_line and len(mismatch(lines)) == 1
          and other in mismatch(lines)[0] and head_sha[:8] in mismatch(lines)[0])
    for label, commit in (("the head", head_sha), ("a short head", head_sha[:8]),
                          ("no commit", "")):
        code, lines = run_cloud([named_review(commit)])
        check(f"ai-config#3508: a payload naming {label} gets no note",
              code == 0 and lines[-1] == gate_line and not mismatch(lines))

    # ai-config#5254: a finding on a line past the end of its file is noted.
    def cited(*findings):
        return (None, "", '<!-- review-data: ' + json.dumps(
            {"schema_version": "1.1", "verdict": "NOT_CLEAN", "findings": list(findings)}) + " -->",
                "", "", "github-actions[bot]")

    reads = []

    def served(path):
        reads.append(path)
        if "gone" in path:
            raise RuntimeError("404")
        text = b"" if "empty" in path else b"line\n" * 53
        return {"encoding": "base64", "content": base64.b64encode(text).decode()}

    with patch.object(checker, "_gh_api_json", served), \
            patch.object(checker.shutil, "which", lambda name: "/bin/gh"):
        def past_end(*findings):
            return checker._past_end_notes([cited(*findings)], TEST_REPO, head_sha)

        notes = past_end({"file": "a b.qmd", "line": 150}, {"path": "a b.qmd", "line": 54},
                         {"file": "a b.qmd", "line": 53})
        check("ai-config#5254: lines 150 and 54 of a 53-line file are noted, and 53 is not",
              len(notes) == 2 and "a b.qmd:150" in notes[0] and "53 line(s)" in notes[0]
              and "a b.qmd:54" in notes[1] and all(n.startswith("NOTE:") for n in notes))
        check("ai-config#5254: each file is read once, at the head, with its path quoted",
              reads == [f"repos/{TEST_REPO}/contents/a%20b.qmd?ref={head_sha}"])
        check("ai-config#5254: any line of an empty file is past its end",
              len(past_end({"file": "empty.md", "line": 1})) == 1)
        check("ai-config#5254: nothing is noted for a file that cannot be read or a finding with no line",
              not past_end({"file": "gone.md", "line": 9}, {"file": "x.md"}, "prose",
                           {"file": "x.md", "line": True}, {"line": 900}, {"file": "x.md", "line": "900"}))
    with patch.object(checker.shutil, "which", lambda name: None):
        check("ai-config#5254: with no gh, the check is skipped",
              checker._line_count(TEST_REPO, head_sha, "x.md") is None)

    past = dict(bot_clean, body=(
        f"**Claude finished review**\n\nReviewed commit: {head_sha}\n\n"
        "### Verdict\n**Needs more work**\n\n<!-- review-data: " + json.dumps({
            "schema_version": "1.1", "commit_sha": head_sha, "verdict": "NOT_CLEAN",
            "findings": [{"file": "x.md", "line": 150, "message": "wrong word"}],
            "detailed_assessment": "Read it.", "holistic_assessment": "One defect."}) + " -->"))
    code, lines = run_cloud([past])
    check("ai-config#5254: the gate prints the note, and the finding still blocks",
          code == 1 and sum("cites x.md:150, but that file has 53 line(s)" in ln for ln in lines) == 1
          and any("structured finding in x.md" in ln for ln in lines))

    # ai-config#4426: a payload that does not say clean withholds the prose's.
    ready = "### Verdict\n\n**Ready for merge.**\n\n"

    def data(verdict):
        return (f'<!-- review-data: {{"schema_version": "1.0", "verdict": "{verdict}", '
                '"findings": []} -->')

    lost = "```text\nexample\n    ```\n\n" + data("NOT_CLEAN")
    for label, body, want in (
        ("a SKIPPED payload", ready + data("SKIPPED"), "unreadable"),
        ("a CLEAN payload", ready + data("CLEAN"), "clean"),
        ("a NOT_CLEAN payload", ready + data("NOT_CLEAN"), "not-clean"),
        ("a payload lost in an unclosed fence", ready + lost, "unreadable"),
        ("a CLEAN payload before a lost one", ready + data("CLEAN") + "\n\n" + lost,
         "unreadable"),
        ("a payload quoted in a closed fence",
         ready + "```text\n" + data("NOT_CLEAN") + "\n```\n", "clean"),
        ("an unclosed fence with no payload", ready + "```text\nexample\n", "clean"),
    ):
        got = checker.classify_verdict(body)
        check(f"ai-config#4426: {label} reads {want}", got == want)

    # ai-config#3957: a section that never closes may hold a live count.
    overview = ("<!-- ccr-overview-v2 -->\n\n## Copilot review overview\n\n"
                "### \U0001f7e2 Approval recommended\n\n**Findings:** None\n\n")
    count = "\n**Findings:** 3 <picture><img></picture>\n"
    for label, tail, want in (
        ("a count in an open section", "<details>\nx\n" + count, ""),
        ("a None in an open section", "<details>\nx\n\n**Findings:** None\n", "clean"),
        ("a count quoted in a closed section",
         "<details>\nx\n" + count + "\n</details>\n", "clean"),
        ("a count after a closed section",
         "<details>\nx\n</details>\n" + count, "not-clean"),
        ("a closed section, then a count in an open one",
         "<details>\nx\n</details>\n\n<details>\ny\n" + count, ""),
    ):
        check(f"ai-config#3957: {label} reads {want or 'no verdict'}",
              checker.copilot_verdict(overview + tail) == want)

    # ai-config#5393: an answer on one line does not negate the next block.
    for label, body in (
        ("a blank line", "Needs more work: none\n\n## Nits\nReal finding here"),
        ("CRLF", "Needs more work: none\r\n\r\n## Nits\r\nReal finding here"),
        ("no blank line", "Needs more work: no\n## Nits\nReal finding here"),
        ("a paragraph", "Open questions: none\n\nBlocking: the parser drops a row"),
        ("the next line", "Open questions: none\nBlocking: the parser drops a row"),
    ):
        check(f"ai-config#5393: 'none' across {label} does not hide a finding",
              checker._unresolved_finding_pattern(body) is not None)
    for label, body in (
        ("on one line", "There are no blocking findings here."),
        ("wrapped once", "There are no\nblocking findings here."),
        ("wrapped once, CRLF", "There are no\r\nblocking findings here."),
    ):
        check(f"ai-config#5393: 'no' {label} still negates",
              checker._unresolved_finding_pattern(body) is None)

    # ai-config#3956: an HTML block and a heading each end a paragraph, so
    # backticks on the lines around them make no code span, and they count.
    for label, body in (
        ("the marker", overview.replace("<!-- ccr-overview-v2 -->",
                                        "``\n<!-- ccr-overview-v2 -->\n``", 1)),
        ("the overview", "``\n" + overview + "``\n"),
    ):
        check(f"ai-config#3956: backtick lines around {label} are not a code span",
              checker.copilot_verdict(body) == "clean")



def _test_gate_list_note():
    """ai-config#7693: point at the annotation-gate check run's list, with its ids."""
    sha = "a" * 40
    good = f"{checker.GATE_LIST_MARKER} head={sha}\n\n| h |\n| --- |\n| 1 |\n\nCheck-run ids: 11,22"
    check("ai-config#7693: a list for this head yields its ids",
          checker.gate_list_ids(good, sha) == "11,22")
    check("ai-config#7693: a list for another head yields nothing",
          checker.gate_list_ids(good.replace(sha, "b" * 40), sha) is None)
    cut = good.replace("Check-run ids", "3 more row(s) omitted: x\n\nCheck-run ids")
    check("ai-config#7693: a cut list yields nothing",
          checker.gate_list_ids(cut, sha) is None)
    check("ai-config#7693: text with no marker yields nothing",
          checker.gate_list_ids("Gated at ...", sha) is None)

    payload = json.dumps({"check_runs": [
        {"id": 5, "name": "annotation-gate", "html_url": "https://x/5", "output": {"text": "old"}},
        {"id": 9, "name": "annotation-gate", "html_url": "https://x/9", "output": {"text": good}},
        {"id": 12, "name": "build", "html_url": "https://x/12", "output": {"text": good}},
    ]})
    with patch.object(checker, "fetch", return_value=payload):
        note = checker._gate_list_note("o/r", sha)
    check("ai-config#7693: the note names the check run and the ids",
          note is not None and "https://x/9" in note and "--annotations-read 11,22" in note)
    with patch.object(checker, "fetch", return_value=payload):
        note = checker._gate_list_note("o/r", sha, [11, 22])
    check("ai-config#7693: unread runs all in the list keep the plain note",
          note is not None and "finished after the gate" not in note)
    with patch.object(checker, "fetch", return_value=payload):
        note = checker._gate_list_note("o/r", sha, [11, 33])
    check("ai-config#7693: an unread run the list lacks is named, with every id to pass",
          note is not None and "run(s) 33" in note and "--annotations-read 11,22,33" in note)
    trailing = json.dumps({"check_runs": [
        {"id": 9, "name": "annotation-gate", "html_url": "https://x/9",
         "output": {"text": good.replace("11,22", "11,22,")}}]})
    with patch.object(checker, "fetch", return_value=trailing):
        note = checker._gate_list_note("o/r", sha, [11, 33, 44])
    check("ai-config#7693: a trailing comma is ignored, and two missing runs are both named in order",
          note is not None and "run(s) 33,44" in note and "--annotations-read 11,22,33,44" in note)
    issue = "Check run 'x' passed but carries 1 annotation(s) not yet read: ... `--annotations-read 33` (or pass"
    m = checker.UNREAD_ID_RE.search(issue)
    check("ai-config#7693: the run id is read back from the unread issue line",
          m is not None and m.group(1) == "33")
    with patch.object(checker, "fetch", return_value=json.dumps({"check_runs": []})):
        check("ai-config#7693: no gate check run, no note",
              checker._gate_list_note("o/r", sha) is None)
    with patch.object(checker, "fetch", side_effect=RuntimeError("boom")):
        note = checker._gate_list_note("o/r", sha)
    check("ai-config#7693: a failed read is stated",
          note is not None and "could not be read" in note)


if __name__ == "__main__":
    sys.exit(main())
