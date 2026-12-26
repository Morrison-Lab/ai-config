"""Tests for hooks/no-unreviewed-claim-without-comments-read.py (ai-config#1958).

Run: python3 hooks/test-no-unreviewed-claim-without-comments-read.py \
         hooks/no-unreviewed-claim-without-comments-read.py
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
SUBJECT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    HERE, "no-unreviewed-claim-without-comments-read.py")
POST = "mcp__hearthbot__post_message"
COMMENT = "mcp__github__add_issue_comment"
CLAIM = "#709 has never had a review verdict at any head."


def user(text="status?", **extra):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "text", "text": text}]}, **extra}


def call(name, **inp):
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "name": name, "input": inp}]}}


def bash(command):
    return call("Bash", command=command)


RESULT = {"type": "user", "message": {"role": "user", "content": [
    {"type": "tool_result", "content": "ok"}, {"type": "text", "text": "a reminder"}]}}
READ = bash("gh api repos/o/r/issues/709/comments")

# (transcript, tool, text, expect deny, label)
CASES = [
    # What is a claim.
    ([user()], POST, CLAIM, True, "the bcs#709 claim with no read"),
    ([user()], COMMENT, "#728 has no review yet.", True, "no review, in a GitHub comment"),
    ([user()], POST, "[#5](https://github.com/o/r/pull/5) is still unreviewed.", True, "unreviewed, linked"),
    ([user()], POST, "PR 5 has no review.", True, "a PR number with no #"),
    ([user()], POST, "No review has evaluated #5.", True, "the number after the claim"),
    ([user()], POST, "#5 hasn't been reviewed.", True, "has not been reviewed"),
    ([user()], POST, "There is no automated verdict on #5.", True, "no automated verdict"),
    ([user()], "Bash", "gh pr comment 5 --body 'PR #5 has no review.'", True, "gh pr comment"),
    ([user()], "Bash", "gh pr comment 5 --body \"PR #5 has no review.\"", True, "a double-quoted body"),
    ([user()], "Bash", "gh api repos/o/r/issues/5/comments -f body='#5 has no review.'", True,
     "a comment posted with gh api"),
    ([user(), READ], POST, "#709 has no review. #710 has no review.", True, "a second sentence's PR"),
    ([user()], POST, "#5 has no review findings.", False, "no review findings is another claim"),
    ([user()], POST, "#5 has no open review threads.", False, "no review threads is another claim"),
    ([user()], POST, "#5 was reviewed and is clean.", False, "a reviewed PR"),
    ([user()], POST, "If #5 has no review, I will ask for one.", False, "a conditional"),
    ([user()], POST, "The PR has no review yet.", False, "no number: out of scope"),
    ([user()], POST, "#5 is merged. The other one has no review.", False, "the number is in another sentence"),
    ([user()], POST, "The issue quotes `#709 has no review` as the mistake.", False, "a claim in code"),
    ([user()], POST, "The issue quotes \"#709 has no review\" as the mistake.", False, "a quoted claim"),
    ([user()], "Bash", "echo '#5 has no review.'", False, "a command that posts nothing"),
    # What is evidence.
    ([user(), READ, RESULT], POST, CLAIM, False, "the conversation comments were read"),
    ([user(), bash("python3 scripts/check-pr-fully-clean.py 709 -R o/r")], POST, CLAIM, False, "the checker ran"),
    ([user(), bash("gh pr view 709 --json reviews,comments")], POST, CLAIM, False, "gh pr view with comments"),
    ([user(), bash("gh pr view 709 --json comments,body")], POST, CLAIM, False, "gh pr view with the body too"),
    ([user(), bash("gh pr view 709 --json comments --jq '.comments | map({body: .body})'")], POST, CLAIM, False,
     "gh pr view reshaping bodies with jq"),
    ([user(), bash("gh pr view 709 --json comments --jq 'map({body: .body})'")], POST, CLAIM, False,
     "the same with no pipe before body"),
    ([user(), call("mcp__github__pull_request_read", method="get_comments", pullNumber=709)],
     POST, CLAIM, False, "the MCP conversation read"),
    ([user(), bash("for n in 708 709; do gh api repos/o/r/issues/$n/comments; done")],
     POST, CLAIM, False, "a loop over PR numbers"),
    ([user(), READ, user("skill body", isMeta=True, sourceToolUseID="t1")], POST, CLAIM, False,
     "a skill load is not a new turn"),
    ([user(), bash("gh api repos/o/r/pulls/709/comments")], POST, CLAIM, True,
     "the inline endpoint proves nothing (bcs#728)"),
    ([user(), bash("gh api repos/o/r/issues/709/comments -F body=@f")], POST, CLAIM, True,
     "posting a comment is not reading"),
    ([user(), bash("gh api repos/o/r/issues/709/comments --method POST")], POST, CLAIM, True,
     "an explicit POST is not reading"),
    ([user(), bash("curl -X POST https://api.github.com/repos/o/r/issues/709/comments -d '{\"body\": \"hi\"}'")],
     POST, CLAIM, True, "posting with curl is not reading"),
    ([user(), bash("curl https://api.github.com/repos/o/r/issues/709/comments -d '{\"body\": \"hi\"}'")],
     POST, CLAIM, True, "curl -d posts without naming POST"),
    ([user(), bash("curl -s https://api.github.com/repos/o/r/issues/709/comments | jq '.[].body'")],
     POST, CLAIM, True, "only gh counts for the API path"),
    ([user(), bash("curl https://api.github.com/repos/o/r/issues/709/comments -d @payload.json")],
     POST, CLAIM, True, "curl posting from a file (#7252)"),
    ([user(), bash("gh api user\ncurl https://api.github.com/repos/o/r/issues/709/comments -d @p.json")],
     POST, CLAIM, True, "gh on another line does not vouch for curl"),
    ([user(), bash("gh api --jq '.[]|.body' 'repos/o/r/issues/709/comments?per_page=100&page=2'")],
     POST, CLAIM, False, "gh api with a filter first and a query string"),
    ([user(), bash("gh api repos/o/r/issues/7090/comments")], POST, CLAIM, True, "another PR was read"),
    ([user(), bash("gh api repos/o/r/issues/7090/comments; gh api repos/o/r/pulls/709")], POST, CLAIM, True,
     "another PR was read in a call that also names this one"),
    ([user(), READ], POST, "#709 and #710 have never been reviewed.", True, "one of two PRs was read"),
    ([user(), READ], POST, "#709 has no review, and it closes #3.", False, "an issue after the claim needs no read"),
    ([READ, user()], POST, CLAIM, True, "a read before the last user message is stale"),
    ([user(), call(POST, text="I ran check-pr-fully-clean.py 709")], POST, CLAIM, True,
     "the agent's own prose is not a read"),
]


def run(stdin):
    proc = subprocess.run([sys.executable, SUBJECT], input=stdin,
                          capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0 and not proc.stderr, proc.stderr
    return proc.stdout


def main() -> int:
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "t.jsonl")
        for entries, tool, text, expect, label in CASES:
            with open(path, "w", encoding="utf-8") as fh:
                fh.writelines(json.dumps(e) + "\n" for e in entries)
            field = {"Bash": "command", COMMENT: "body"}.get(tool, "text")
            out = run(json.dumps({"tool_name": tool, "tool_input": {field: text},
                                  "transcript_path": path}))
            results.append((('"deny"' in out) == expect, label))
        missing = json.dumps({"tool_name": POST, "tool_input": {"text": CLAIM},
                              "transcript_path": os.path.join(tmp, "none.jsonl")})
        for bad in ("", "[]", "not json", missing):
            results.append((run(bad) == "", f"fails open on {bad[:20]!r}"))
    for ok, label in results:
        print("PASS" if ok else "FAIL", label)
    failed = sum(not ok for ok, _ in results)
    print(f"{len(results) - failed}/{len(results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
