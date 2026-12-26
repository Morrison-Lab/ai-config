#!/usr/bin/env python3
"""Test the no-unfetched-pr-state-claim guard.

Verifies that a reply saying a PR awaits merge or review, or that work is still
to do, is refused (PreToolUse) or blocked (Stop) unless a tool call since the
last user turn read that state live, and that past-tense, negated, quoted and
non-PR text passes.

Run: python3 hooks/test-no-unfetched-pr-state-claim.py hooks/no-unfetched-pr-state-claim.py
"""
import json
import os
import re
import subprocess
import sys
import tempfile

# A project-thread marker in the environment running these tests would turn on
# the no-transcript pass (ai-config#6755); the blind cases set it themselves.
os.environ.pop("CLAUDE_CODE_PROJECTS_SESSION", None)
os.environ.pop("CLAUDE_CODE_ENTRYPOINT", None)
PROJECT_ENV = dict(os.environ, CLAUDE_CODE_PROJECTS_SESSION="1")

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-unfetched-pr-state-claim.py")

USER = {"type": "user", "message": {"content": [{"type": "text", "text": "status?"}]}}
SYSTEM = {"type": "user", "message": {"content": [
    {"type": "text", "text": "<system-reminder>wake</system-reminder>"}]}}


def call(tool_id, name="Bash", **inp):
    return {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": tool_id, "name": name, "input": inp}]}}


def result(tool_id, text="{}", is_error=False):
    return {"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": tool_id, "content": text,
         "is_error": is_error}]}}


def say(text):
    return {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}


def posted(text):
    return call("p0", name="mcp__hearthbot__post_message", text=text)


GET52 = [call("g1", name="mcp__github__pull_request_read", method="get",
              owner="Morrison-Lab", repo="mcsg", pullNumber=52), result("g1")]
GET53 = [call("g1", name="mcp__github__pull_request_read", method="get",
              owner="Morrison-Lab", repo="mcsg", pullNumber=53), result("g1")]
CHECKS52 = [call("g1", name="mcp__github__pull_request_read", method="get_check_runs",
                 owner="Morrison-Lab", repo="mcsg", pullNumber=52), result("g1")]
GHVIEW = [call("b1", command="gh pr view 52 -R Morrison-Lab/mcsg --json state"), result("b1")]
GHAPI = [call("b1", command="gh api repos/Morrison-Lab/mcsg/pulls/52"), result("b1")]
GHFILES = [call("b1", command="gh api repos/Morrison-Lab/mcsg/pulls/52/files"), result("b1")]
LISTPRS = [call("h1", name="mcp__hearthbot__list_prs"), result("h1")]
GHLIST = [call("b1", command="gh pr list -R Morrison-Lab/mcsg --state all"), result("b1")]
FETCH = [call("b1", command="git fetch origin main && git log --oneline origin/main -5"),
         result("b1")]
LOCAL_LOG = [call("b1", command="git log --oneline -5"), result("b1")]
READ_MEMORY = [call("r1", name="Read", file_path="/tmp/memory/MEMORY.md"), result("r1")]
SEARCH = [call("s1", name="mcp__github__search_issues", query="homework"), result("s1")]
OTHER_REPO = [call("g1", name="mcp__github__pull_request_read", method="get",
                   owner="Morrison-Lab", repo="mcs", pullNumber=52), result("g1")]
SAME_REPO = [call("b1", command="gh api repos/Morrison-Lab/mcsg/pulls/52 --jq .state"),
             result("b1")]
GHVIEW_URL = [call("b1", command="gh pr view https://github.com/Morrison-Lab/mcsg/pull/52"),
              result("b1")]
# ai-config#7003: a renamed repo is read under its old name; the result gives the new one.
RENAMED_BODY = ('{"html_url": "https://github.com/Morrison-Lab/mcsg/pull/52", '
                '"mergeable_state": "clean"}')
RENAMED = [call("b1", command="gh api repos/Morrison-Lab/oldname/pulls/52"),
           result("b1", RENAMED_BODY)]
RENAMED_OTHER = [call("b1", command="gh api repos/Morrison-Lab/oldname/pulls/53"),
                 result("b1", RENAMED_BODY)]
# Another repository's PR with the same number, printed by a second command or a second read.
SAME_NUMBER_SEARCH = [call("b1", command="gh api repos/Morrison-Lab/dds/pulls/52 --jq .state; "
                                         "gh api 'search/issues?q=x'"), result("b1", RENAMED_BODY)]
SAME_NUMBER_VIEW = [call("b1", command="gh pr view 52 -R Morrison-Lab/dds --json mergeable; "
                                       "gh pr view 52 -R Morrison-Lab/mds --json url"),
                    result("b1", RENAMED_BODY)]
SAME_NUMBER_BOTH = [call("b1", command="gh api repos/Morrison-Lab/dds/pulls/52"),
                    result("b1", RENAMED_BODY + RENAMED_BODY.replace("mcsg", "dds"))]
# ai-config#5694: two reads in one call, each with its own -R flag.
TWO_VIEWS = [call("b1", command="gh pr view 57 -R Morrison-Lab/dds --json state -q .state; "
                                "gh pr view 27 -R Morrison-Lab/dlg --json state -q .state"),
             result("b1")]
GHVIEW_CUR = [call("b1", command="gh pr view --json state"), result("b1")]
GHVIEW_MERGE = [call("b1", command="gh pr view 52 -R Morrison-Lab/mcsg --json mergeable,mergeStateStatus"),
                result("b1")]
CHECKER = [call("b1", command="python3 scripts/check-pr-fully-clean.py 52 -R Morrison-Lab/mcsg"),
           result("b1")]
# ai-config#6244, #6307: an issue's state, read at its own address.
GHISSUE = [call("b1", command="gh api repos/Morrison-Lab/mcsg/issues/52 --jq .state"),
           result("b1", "open")]
GHISSUE_PREFIX = [call("b1", command="ALLOW_REPEAT_GITHUB_READ=1 gh api "
                                       "repos/Morrison-Lab/mcsg/issues/52 --jq .state"),
                  result("b1", "open")]
GHISSUE_COMMENTS = [call("b1", command="gh api repos/Morrison-Lab/mcsg/issues/52/comments"),
                    result("b1")]
GHISSUE_VIEW = [call("b1", command="gh issue view 52 -R Morrison-Lab/mcsg"), result("b1")]
# ai-config#6264, #6292: the number is in the loop's word list.
LOOP = [call("b1", command="for n in 51 52; do gh api repos/Morrison-Lab/mcsg/pulls/$n; done"),
        result("b1")]
LOOP_OTHER = [call("b1", command="for n in 51 53; do gh api repos/Morrison-Lab/mcsg/pulls/$n; done"),
              result("b1")]
LOOP_JQ = [call("b1", command="for n in 51 52; do gh api repos/Morrison-Lab/mcsg/pulls/$n --jq .state; done"),
           result("b1")]
LOOP_SET = [call("b1", command='for p in "ai-config 6290" "mcsg 52"; do set -- $p; '
                                 'gh api repos/Morrison-Lab/$1/pulls/${2} --jq .mergeable_state; done'),
            result("b1", "clean")]
LOOP_COMPUTED = [call("b1", command="for n in $(cat 52); do gh api repos/Morrison-Lab/mcsg/pulls/$n; done"),
                 result("b1")]
LOOP_WRITE = [call("b1", command="for n in 51 52; do gh api -X PUT repos/Morrison-Lab/mcsg/pulls/$n; done"),
              result("b1")]
GREP_PULLS = [call("b1", command="grep repos/Morrison-Lab/mcsg/pulls/52 notes.md"), result("b1")]
ORIGIN_LOG = [call("b1", command="git log --oneline origin/main -5"), result("b1")]
GH_MERGE = [call("b1", command="gh pr merge 52 --squash"), result("b1")]
GH_CREATE = [call("b1", command="gh issue create -t x -b y"), result("b1")]
API_PUT = [call("b1", command="gh api repos/o/r/pulls/52/merge -X PUT"), result("b1")]
GH_API_GET = [call("b1", command="gh api repos/Morrison-Lab/mcsg/contents/Homework"),
              result("b1")]
STRING_USER = {"type": "user", "message": {
    "content": "<system-reminder>ctx</system-reminder>\nplease check status"}}
ERRORED = [call("g1", name="mcp__github__pull_request_read", method="get",
                owner="Morrison-Lab", repo="mcsg", pullNumber=52),
           result("g1", "Not Found", is_error=True)]

INCIDENT = "mcsg#52 is waiting on your merge."
REVIEW = "PR mcsg#52 is awaiting review."
READY = "PR mcsg#52 is ready to merge."
HOMEWORK = "Next up is to draft Homework 2-6."

# (pre-events, text, expected_block, label). Each runs in both modes.
# The lds#3251 incident (ai-config#6157): called ready, had merge conflicts.
LDS3251 = "lds#3251 is ready for your merge."
GET3251_OK = [call("g1", name="mcp__github__pull_request_read", method="get",
                   owner="Morrison-Lab", repo="lds", pullNumber=3251),
              result("g1", '{"number": 3251, "mergeable": true, "mergeable_state": "clean"}')]
GET3251_DIRTY = [call("g1", name="mcp__github__pull_request_read", method="get",
                      owner="Morrison-Lab", repo="lds", pullNumber=3251),
                 result("g1", '{"number": 3251, "mergeable": false, "mergeable_state": "dirty"}')]
GET3251_PARTS = [call("g1", name="mcp__github__pull_request_read", method="get",
                      owner="Morrison-Lab", repo="lds", pullNumber=3251),
                 result("g1", [{"type": "text", "text": '{"mergeable_state": "dirty"}'}])]
VIEW3251_CONFLICT = [call("b1", command="gh pr view 3251 -R Morrison-Lab/lds --json mergeable"),
                     result("b1", '{"mergeable":"CONFLICTING"}')]
# ai-config#6321: Ezra's comment at 23:48 PST had no agent reply.
CHECK3532_FEEDBACK = [
    call("c1", command="python3 scripts/check-pr-fully-clean.py 3532 -R Morrison-Lab/lds"),
    result("c1", "❌ PR is NOT fully clean:\n  - Maintainer feedback no agent reply has "
                 "answered: comment by carol at 2026-12-02T07:48:54Z")]
CHECK3532_CLEAN = [
    call("c1", command="python3 scripts/check-pr-fully-clean.py 3532 -R Morrison-Lab/lds"),
    result("c1", "✓ No maintainer feedback is unanswered by an agent reply.\n"
                 "✅ PR #3532 is FULLY CLEAN")]
LDS3532 = "lds#3532 is ready for your merge."

CASES = [
    ([USER], LDS3251, True, "the lds#3251 incident blocks with no read"),
    ([USER] + LISTPRS, LDS3251, True, "the lds#3251 incident blocks after a state-only list"),
    ([USER] + GET3251_OK, LDS3251, False, "a get showing mergeable passes"),
    ([USER] + GET3251_DIRTY, LDS3251, True, "a get showing conflicts does not cover ready"),
    ([USER] + GET3251_PARTS, LDS3251, True, "a dirty result in text parts does not cover ready"),
    ([USER] + VIEW3251_CONFLICT, LDS3251, True, "gh pr view showing CONFLICTING does not cover"),
    ([USER] + GET3251_DIRTY, "lds#3251 has merge conflicts.", False,
     "reporting the conflicts passes"),
    ([USER] + CHECK3532_FEEDBACK, LDS3532, True,
     "a checker run showing unanswered user feedback does not cover ready"),
    ([USER] + CHECK3532_CLEAN, LDS3532, False, "a clean checker run covers ready"),
    # The incidents
    ([USER], INCIDENT, True, "the mcsg#52 incident blocks with no fetch"),
    ([USER], "It's waiting on your merge.", True, "unnumbered merge claim blocks"),
    ([USER], HOMEWORK, True, "the Homework 2-6 incident blocks with no read"),
    ([USER], "Drafting Homework 2-6 is next.", True, "'X is next' blocks"),
    # Other PR-state shapes
    ([USER], "PR #52 is ready for you to merge.", True, "ready for you to merge blocks"),
    ([USER], "The PR awaits your merge.", True, "awaits your merge blocks"),
    ([USER], "mcs#14 is still open.", True, "numbered 'still open' blocks"),
    ([USER], "The PR is in review.", True, "'PR is in review' blocks"),
    ([USER], "#52 hasn't been merged yet.", True, "hasn't been merged blocks"),
    ([USER], "The PR needs your review.", True, "PR needs your review blocks"),
    ([USER], "#52 is awaiting your merge.", True, "awaiting with no preposition blocks"),
    ([USER], "PR #52 is awaiting review.", True, "awaiting review blocks"),
    ([USER], "mcsg#52 is waiting on the merge.", True, "waiting on the merge blocks"),
    ([USER], "#52 is waiting on mwc.", True, "waiting on mwc blocks"),
    ([USER], "#52 is blocked on your merge.", True, "blocked on your merge blocks"),
    ([USER], "#52 is up for review.", True, "up for review blocks"),
    ([USER], "Hook: no, #52 is waiting on your merge.", True,
     "a 'no,' in an earlier clause does not negate"),
    ([USER], "mcsg#52 is pending review.", True, "pending review blocks"),
    # Other pending-work shapes
    ([USER], "Homework 3 still needs drafting.", True, "still needs drafting blocks"),
    ([USER], "The Week 4 worksheet hasn't been written yet.", True,
     "hasn't been written blocks"),
    ([USER], "Lab 2 is yet to be ported.", True, "yet to be ported blocks"),

    # A live read of the same PR passes
    ([USER] + GET52, INCIDENT, False, "pull_request_read get of #52 passes"),
    ([USER] + GHVIEW, REVIEW, False, "gh pr view 52 passes a review claim"),
    ([USER] + GHAPI, INCIDENT, False, "gh api .../pulls/52 passes"),
    ([USER] + LISTPRS, REVIEW, False, "hearthbot list_prs passes a review claim"),
    ([USER] + GHLIST, REVIEW, False, "gh pr list passes a review claim"),
    ([USER] + GET52, "It's waiting on your merge.", False,
     "unnumbered claim passes after a PR fetch"),
    # ...and a read of something else does not
    ([USER] + GET53, INCIDENT, True, "a fetch of a different PR does not cover #52"),
    ([USER] + CHECKS52, INCIDENT, True, "check runs do not report merge state"),
    ([USER] + GHFILES, INCIDENT, True, "the PR's file list does not report merge state"),
    ([USER] + ERRORED, INCIDENT, True, "an errored fetch does not count"),
    ([USER] + FETCH, INCIDENT, True, "a git fetch does not read a PR's state"),
    ([USER] + OTHER_REPO, INCIDENT, True, "a fetch of another repo's #52 does not cover mcsg#52"),
    ([USER] + SAME_REPO, REVIEW, False, "a fetch of mcsg#52 by repo covers mcsg#52"),
    ([USER] + GHVIEW_URL, REVIEW, False, "gh pr view with a PR URL passes"),
    ([USER] + RENAMED, REVIEW, False, "a read under a renamed repo's old name covers the new name"),
    ([USER] + RENAMED, READY, False, "and so does its mergeability"),
    ([USER] + SAME_NUMBER_SEARCH, REVIEW, True, "a second command's same-numbered PR covers nothing"),
    ([USER] + SAME_NUMBER_VIEW, READY, True, "nor does a second read of the same number"),
    ([USER] + SAME_NUMBER_BOTH, REVIEW, True, "nor a result that names two repos for the number"),
    ([USER] + RENAMED_OTHER, REVIEW, True, "a link to another number in the result covers nothing"),
    ([USER] + GHVIEW_URL, INCIDENT, True,
     "plain gh pr view output carries no mergeability"),
    ([USER] + TWO_VIEWS, "dlg#27 is awaiting review.", False,
     "the second gh pr view in a chain counts under its own -R repo (#5694)"),
    ([USER] + TWO_VIEWS, "dds#57 is awaiting review.", False,
     "the first gh pr view in a chain still counts"),
    ([USER] + TWO_VIEWS, "dds#27 is awaiting review.", True,
     "the second view's number is not filed under the first view's repo"),
    ([USER] + GHISSUE, "mcsg#52 is still open.", False, "an issues/52 read covers its state"),
    # ai-config#5674: an issue named beside the fetched PR is not a PR to merge.
    ([USER] + GET52, "mcsg#52 is ready to merge and closes mcsg#40.", False,
     "an issue the PR closes needs no mergeability read"),
    ([USER] + GET52, "mcsg#52, for [mcsg#40](https://github.com/Morrison-Lab/mcsg/issues/40), is waiting "
     "on Ezra's approval.", False, "nor does one linked as an issue"),
    ([USER] + GET52, "mcsg#52, for [mcsg#40](https://github.com/Morrison-Lab/mcsg/pull/40), is waiting "
     "on Ezra's approval.", True, "one linked as a PR does"),
    ([USER] + GET53, "mcsg#52 is ready to merge and closes mcsg#53.", True,
     "a read of the issue does not cover the PR"),
    ([USER] + GET53, "Issue mcsg#52 is ready to merge.", True, "a lone reference is still judged"),
    ([USER] + GET52, "PR mcsg#52 and issue mcsg#40 are still open.", True,
     "an issue's own state still needs a read"),
    ([USER] + GHISSUE_PREFIX, "mcsg#52 is still open.", False, "so does one with a prefix"),
    ([USER] + GHISSUE_VIEW, "mcsg#52 is still open.", False, "so does gh issue view 52"),
    ([USER] + GHISSUE, "mcsg#53 is still open.", True, "an issues/52 read does not cover #53"),
    ([USER] + GHISSUE, "mds#52 is still open.", True, "nor another repo's #52"),
    ([USER] + GHISSUE_COMMENTS, "mcsg#52 is still open.", True, "its comments carry no state"),
    ([USER] + GHISSUE, READY, True, "issues/52 carries no mergeability"),
    ([USER] + GHISSUE_VIEW, READY, True, "nor does gh issue view 52"),
    ([USER] + LOOP, READY, False, "a loop over 51 52 reads #52"),
    ([USER] + LOOP_OTHER, READY, True, "a loop over 51 53 does not"),
    ([USER] + LOOP_JQ, REVIEW, False, "a loop reading .state covers the state"),
    ([USER] + LOOP_JQ, READY, True, "but not the mergeability"),
    ([USER] + LOOP_SET, READY, False, "set -- splits a repo and number pair"),
    ([USER] + LOOP_COMPUTED, READY, True, "a computed word list is not read"),
    ([USER] + LOOP_WRITE, READY, True, "a write loop is not a read"),
    ([USER] + GREP_PULLS, INCIDENT, True, "grep of a /pulls/52 string is not a fetch"),
    ([USER] + GHVIEW_CUR, "It's awaiting review.", False,
     "numberless gh pr view covers an unnumbered claim"),
    ([USER] + GHVIEW_CUR, REVIEW, True, "numberless gh pr view does not cover #52"),

    # Merge readiness needs a live mergeability read (ai-config#6157, lds#3251)
    ([USER], READY, True, "a ready-to-merge claim blocks with no read"),
    ([USER] + LISTPRS, READY, True, "list_prs reports no mergeability"),
    ([USER] + LISTPRS, INCIDENT, True, "list_prs does not cover an awaiting-merge claim"),
    ([USER] + GHLIST, READY, True, "gh pr list reports no mergeability"),
    ([USER] + GHVIEW, READY, True, "gh pr view --json state reports no mergeability"),
    ([USER] + SAME_REPO, READY, True, "a jq filter without mergeable does not count"),
    ([USER] + GET52, READY, False, "pull_request_read get reports mergeable_state"),
    ([USER] + GHAPI, READY, False, "an unfiltered gh api pulls/52 reports mergeable_state"),
    ([USER] + GHVIEW_MERGE, READY, False, "gh pr view --json mergeable passes"),
    ([USER] + CHECKER, READY, False, "check-pr-fully-clean.py 52 passes"),
    *(([USER, call("b1", command=f"python3 scripts/check-pr-fully-clean.py {args} -R Morrison-Lab/mcsg"),
        result("b1")], READY, blocks, f"checker with `{args}`") for args, blocks in (
        ("--waive-check-run 45678 --waiver-words 'waive validate' 52", False),
        ("--waive-check-run=45678 --waiver-words=\"waive 9; it is flaky\" 52", True),
        ("52 --waive-check-run 45678 --waiver-words 'waive validate'", False),
        ("--quorum 2 52", False),
        ("--waive-reviewer copilot --waiver-words 'waive copilot on 52' 9", True),
        ("--waiver-words 'waive 52; it is flaky' 9", True),
        ("--waive-check-run 52 9", True))),
    ([USER] + GET53, READY, True, "a mergeability read of #53 does not cover #52"),
    ([USER], "#52 is ready for your review.", True, "ready for your review blocks"),
    ([USER], "mcsg#52 looks mergeable.", True, "'looks mergeable' blocks"),
    ([USER], "mcsg#52 is green and mergeable.", True, "'green and mergeable' blocks (ai-config#6130)"),
    ([USER] + GHAPI, "mcsg#52 is green and mergeable.", False, "'green and mergeable' passes after a read"),
    ([USER] + LISTPRS, "PR mcsg#52 is ready to merge (unverified).", False,
     "a claim marked unverified passes after a state read"),
    ([USER], "The spec is ready.", False, "'ready' with no PR reference passes"),
    ([STRING_USER] + [], INCIDENT, True,
     "a string user turn after a reminder prefix still resets the turn"),
    (GET52 + [STRING_USER], INCIDENT, True,
     "a fetch before a reminder-prefixed string user turn does not count"),
    (GET52 + [USER], INCIDENT, True, "a fetch before the last user turn does not count"),
    (GET52 + [SYSTEM], INCIDENT, False, "a system-reminder is not a user turn"),

    # Pending work: any live forge or remote read passes, local reads do not
    ([USER] + FETCH, HOMEWORK, False, "git fetch plus log origin/main passes"),
    ([USER] + SEARCH, HOMEWORK, False, "a GitHub issue search passes"),
    ([USER] + GHLIST, HOMEWORK, False, "a PR list passes"),
    ([USER] + LOCAL_LOG, HOMEWORK, True, "a local git log does not count"),
    ([USER] + READ_MEMORY, HOMEWORK, True, "reading a memory note does not count"),
    ([USER] + ORIGIN_LOG, HOMEWORK, True, "a remote-tracking log without a fetch does not count"),
    ([USER] + GH_MERGE, HOMEWORK, True, "a forge write is not a read"),
    ([USER] + GH_CREATE, HOMEWORK, True, "an issue create is not a read"),
    ([USER] + API_PUT, HOMEWORK, True, "a gh api PUT is not a read"),
    ([USER] + GH_API_GET, HOMEWORK, False, "a gh api GET passes"),

    # Ordinary text with no PR or deliverable in view
    ([USER], "This draft needs your review before I send it.", False,
     "needs your review without a PR passes"),
    ([USER], "The spec is ready for review.", False, "ready for review without a PR passes"),
    ([USER], "Pending review comments are listed below.", False,
     "pending review without a PR passes"),
    ([USER], "The config isn't done by default.", False, "isn't done without a work item passes"),
    ([USER], "The helper hasn't been added to PATH.", False,
     "hasn't been added without a work item passes"),
    ([USER], "Next, write the tests for the parser.", False,
     "'next, write' without a work item passes"),
    ([USER], "Step 2 is next: build the image.", False, "'is next' without a work item passes"),
    ([USER], 'You said "waiting on your merge" earlier.', False, "quoted words pass"),
    ([USER], "The owner wrote:\n\n> it's waiting on your merge", False,
     "a blockquote passes"),

    # Not a pending claim
    ([USER], "mcsg#52 merged at 00:40 PDT.", False, "past tense passes"),
    ([USER], "Nothing is waiting on your merge.", False, "negated claim passes"),
    ([USER], "No PR is still open.", False, "negated weak claim passes"),
    ([USER], "The file is still open in the editor.", False,
     "'still open' without a PR in the sentence passes"),
    ([USER], "The hook catches `waiting on your merge` phrasing.", False,
     "phrase in a code span passes"),
    ([USER], "I drafted Homework 2 and opened mcsg#18.", False, "report of done work passes"),
    ([USER], "Done.", False, "unrelated text passes"),

    # A code-review verdict on a diff is not a merge-readiness claim
    # (Morrison-Lab/mcs#278): gha's review job forbids reading mergeability.
    ([USER], "I found no blocking issues in #278.\n\n### Verdict\n\n**Ready for merge**",
     False, "a verdict under a Verdict heading passes"),
    ([USER], "No issues.\n\n**Verdict:** Ready for merge", False,
     "a bold Verdict label passes"),
    ([USER], "<!-- review-data:\nholistic_assessment: #278 is ready for merge\n-->",
     False, "a claim inside a review-data block passes"),
    ([USER], "### Verdict\n\n**Ready for merge**\n\nAlso, mcsg#52 is ready to merge.", True,
     "a ready claim after the verdict line is still judged"),
]


def write(events):
    fd, path = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w") as fh:
        for e in events:
            fh.write(json.dumps(e) + "\n")
    return path


def run(payload, tmpdir=None, base=None):
    env = dict(base or os.environ, TMPDIR=tmpdir or tempfile.mkdtemp())
    return subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                          capture_output=True, text=True, env=env)


def pretool(events, text, tmpdir=None):
    path = write(events)
    try:
        out = run({"transcript_path": path, "tool_name": "mcp__hearthbot__post_message",
                   "tool_input": {"text": text}}, tmpdir).stdout
    finally:
        os.unlink(path)
    if not out.strip():
        return False
    spec = json.loads(out)["hookSpecificOutput"]
    assert spec["hookEventName"] == "PreToolUse"
    assert "ai-config#4834" in spec["permissionDecisionReason"]
    return spec["permissionDecision"] == "deny"


def stop(events, text, tmpdir=None):
    path = write(events + [say(text)])
    try:
        out = run({"transcript_path": path}, tmpdir).stdout
    finally:
        os.unlink(path)
    if not out.strip():
        return False
    data = json.loads(out)
    assert "ai-config#4834" in data["reason"]
    return data["decision"] == "block"


def main():
    passes = failures = 0

    def check(ok, label):
        nonlocal passes, failures
        print(("PASS: " if ok else "FAIL: ") + label)
        if ok:
            passes += 1
        else:
            failures += 1

    for events, text, expected, label in CASES:
        check(pretool(events, text) == expected, f"[PreToolUse] {label}")
        check(stop(events, text) == expected, f"[Stop] {label}")

    # The missing number is named in the reason.
    path = write([USER] + GET53)
    out = run({"transcript_path": path, "tool_name": "mcp__hearthbot__post_message",
               "tool_input": {"text": INCIDENT}}).stdout
    os.unlink(path)
    check("read PR mcsg#52" in out, "the reason names the unfetched PR and repo")

    # A non-reply tool is ignored at PreToolUse.
    path = write([USER])
    out = run({"transcript_path": path, "tool_name": "Bash",
               "tool_input": {"command": "echo " + INCIDENT}}).stdout
    os.unlink(path)
    check(not out.strip(), "a non-reply tool call is ignored")

    # At Stop, a reply tool since the last user turn hands the text to PreToolUse.
    check(not stop([USER, posted(INCIDENT), result("p0")], INCIDENT),
          "Stop yields when a reply tool ran this turn")

    # A denied reply tool call does not hand the Stop text over.
    check(stop([USER, posted(INCIDENT), result("p0", "denied", is_error=True)], INCIDENT),
          "Stop still judges the text when the reply tool call was denied")

    # Sentinel: the same text is refused once, and a turn is refused at most twice.
    d = tempfile.mkdtemp()
    path = write([USER])
    try:
        def deny(text):
            out = run({"transcript_path": path, "tool_name": "mcp__hearthbot__post_message",
                       "tool_input": {"text": text}}, d).stdout
            return '"deny"' in out
        # Pending-state claims stay capped; merge-readiness ones are not (#6157).
        first, second = deny("mcs#14 is still open."), deny("mcs#14 is still open.")
        check(first and not second, "sentinel refuses the same text only once")
        third = deny("#52 hasn't been merged yet.")
        fourth = deny("I think #52 hasn't been merged yet.")
        check(third and not fourth, "a reworded claim is refused at most twice per turn")
    finally:
        os.unlink(path)
    other = write([USER])
    try:
        out = run({"transcript_path": other, "tool_name": "mcp__hearthbot__post_message",
                   "tool_input": {"text": INCIDENT}}, d).stdout
    finally:
        os.unlink(other)
    check('"deny"' in out, "another transcript's sentinel does not excuse this one")

    # ai-config#6157: a merge-readiness claim is refused every time at
    # PreToolUse, so resending the same "ready" cannot get it through, and it
    # is refused on the relays that carry a thread's "ready" to the coordinator.
    d = tempfile.mkdtemp()
    path = write([USER])
    try:
        outs = [run({"transcript_path": path, "tool_name": "mcp__hearthbot__post_message",
                     "tool_input": {"text": LDS3251}}, d).stdout for _ in range(4)]
        check(all('"deny"' in o for o in outs), "a ready claim is not capped at PreToolUse")
        for tool in ("mcp__hearthbot__message_coordinator", "mcp__hearthbot__message_thread"):
            out = run({"transcript_path": path, "tool_name": tool,
                       "tool_input": {"text": LDS3251}}, d).stdout
            check('"deny"' in out and "ai-config#6157" in out, f"{tool} ready claim is refused")
        # ai-config#6130: a Remote Control session reports through send_message, whose field is `message`.
        MLG437 = "[mlg#437](https://github.com/Morrison-Lab/mlg/pull/437) is green and mergeable, waiting on your review."
        for tool in ("mcp__claude-code-remote__send_message", "mcp__Claude_Code_Remote__send_message"):
            out = run({"transcript_path": path, "tool_name": tool, "tool_input": {"message": MLG437}}, d).stdout
            check('"deny"' in out, f"{tool} ready claim is refused")
        LINK5 = "[x#5](https://github.com/Morrison-Lab/x/pull/5)"
        for claim in ("Merge when you can \u2014 PR #5 is ready to merge.", "Merge when you can -- PR #5 is ready to merge.",
                      "I waited until CI finished and PR #5 is green and mergeable."):
            out = run({"transcript_path": path, "tool_name": "mcp__claude-code-remote__send_message",
                       "tool_input": {"message": claim}}, d).stdout
            check('"deny"' in out, f"a claim after a condition is refused: {ascii(claim)}")
        for ask in ("Tell me when PR #5 is green and mergeable.", "Check whether PR #5 is ready.",
                    f"Tell me when {LINK5} is green and mergeable.", f"Check whether {LINK5} is ready to merge."):
            for tool in ("mcp__claude-code-remote__send_message", "mcp__hearthbot__message_thread"):
                out = run({"transcript_path": path, "tool_name": tool,
                           "tool_input": {"message": ask, "text": ask}}, d).stdout
                check(not out.strip(), f"{tool}: {ask} asks and does not claim")
        out = run({"transcript_path": path, "tool_name": "mcp__claude-code-remote__send_message",
                   "tool_input": {"message": "The tests pass."}}, d).stdout
        check(not out.strip(), "send_message with no ready claim passes")
        out = run({"transcript_path": path, "tool_name": "mcp__hearthbot__message_coordinator",
                   "tool_input": {"text": "#52 hasn't been merged yet."}}, d).stdout
        check(not out.strip(), "a relay gets only the merge-readiness check")
    finally:
        os.unlink(path)

    # ai-config#6755: no transcript on disk (a claude.ai project thread), so no
    # read can be seen. A claim passes with a notice rather than a refusal no
    # read could lift; a message with no claim gets no notice; Stop stays quiet.
    gone = os.path.join(tempfile.gettempdir(), "no-such-transcript-6755.jsonl")
    for tool, text, path, want_notice, label in (
            ("mcp__hearthbot__post_message", INCIDENT, gone, True, "pending claim"),
            ("mcp__hearthbot__post_message", LDS3251, "", True, "ready claim, empty path"),
            ("mcp__hearthbot__message_coordinator", LDS3251, gone, True, "relayed ready claim"),
            ("mcp__hearthbot__post_message", "The tests pass.", gone, False, "no claim")):
        out = run({"transcript_path": path, "tool_name": tool, "tool_input": {"text": text}},
                  base=PROJECT_ENV).stdout
        spec = json.loads(out)["hookSpecificOutput"] if out.strip() else {}
        got_notice = "ai-config#6755" in str(spec.get("additionalContext") or "")
        check(spec.get("permissionDecision") != "deny" and got_notice == want_notice,
              f"missing transcript: {label} passes, notice={want_notice}")
    # Outside a project thread a missing transcript is a fault, not the known gap: still strict.
    out = run({"transcript_path": gone, "tool_name": "mcp__hearthbot__post_message",
               "tool_input": {"text": LDS3251}}).stdout
    check('"deny"' in out, "not a project thread: missing transcript still refuses a ready claim")

    # The hook skips the values of the checker's options, so its list must match them.
    with open(os.path.join(os.path.dirname(os.path.realpath(HOOK)), os.pardir, "scripts",
                           "check-pr-fully-clean.py"), encoding="utf-8") as f:
        options = re.findall(r'add_argument\(([^)]*)', f.read())
    takes_value = {name for o in options if "store_true" not in o
                   for name in re.findall(r'"--([\w-]+)"', o)} - {"repo"}
    with open(HOOK, encoding="utf-8") as f:
        listed = f.read().split("SCRIPT_VALUE_OPT_RX = re.compile(")[1].split('""')[0]
    listed = set(re.findall(r"[a-z]+(?:-[a-z]+)*", listed.replace("(?:", " ").replace("\\s--", " ")))
    check(takes_value and takes_value <= listed, f"every value option is skipped: {takes_value - listed}")

    bad = subprocess.run([sys.executable, HOOK], input="not json",
                         capture_output=True, text=True)
    check(bad.returncode == 0 and not bad.stdout.strip(), "unreadable payload fails open")

    with tempfile.TemporaryDirectory() as tmp:
        lone = os.path.join(tmp, "no-unfetched-pr-state-claim.py")
        with open(HOOK, encoding="utf-8") as src, open(lone, "w", encoding="utf-8") as dst:
            dst.write(src.read())
        orphan = subprocess.run([sys.executable, lone], input="{}",
                                capture_output=True, text=True)
    check(orphan.returncode == 0 and not orphan.stdout.strip(),
          "missing sibling module fails open")

    print(f"\n{passes} passed, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
