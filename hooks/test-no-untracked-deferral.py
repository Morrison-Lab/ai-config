#!/usr/bin/env python3
"""Tests for hooks/no-untracked-deferral.py (ai-config#6966).

Run: python3 hooks/test-no-untracked-deferral.py
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
HOOK = os.path.join(HERE, "no-untracked-deferral.py")
ISSUE = "https://github.com/Morrison-Lab/ai-config/issues/3960"

# The reply on Morrison-Lab/mcs#447, paraphrased from ai-config#6966: it links
# an issue, but that issue is the blocker and tracks nothing about the finding.
MCS_447 = ("Skipping the optional suggestion to add a worked example: the Sets page is over "
           "its length budget (mcs#376), so I left it for a later change.")

# (name, body, should_deny)
CASES = [
    ("mcs#447 reply, blocker linked", MCS_447, True),
    ("ai-config#7115 reply",
     "Four suggestions. All optional, none blocking. They go in a later PR.", True),
    ("bare defer", "Good finding. I'm deferring this one.", True),
    ("out of scope", "The reviewer's nit is out of scope.", True),
    ("skipping it", "This suggestion is optional, so I am skipping it.", True),
    ("not fixed here", "Valid finding, but not fixed in this PR.", True),
    ("follow-up PR", "I'll take the second finding in a follow-up PR.", True),
    ("line break inside the wording", "This finding is out\nof scope.", True),
    ("list item among tracked ones",
     f"Review round 2:\n- Finding 1: deferred, filed as {ISSUE}.\n- Finding 2: deferred.", True),
    ("summary row with no link", "Review:\n\n| 3 | rename helper | Defer | later |", True),
    ("another paragraph's link",
     f"Finding 1 is tracked in {ISSUE}.\n\nFinding 2 is out of scope.", True),
    ("filed and linked", f"Out of scope for this review round, filed as [#3960]({ISSUE}).", False),
    ("deferred to an issue",
     f"Deferred to [#3960]({ISSUE}), together with the other finding.", False),
    ("short reference", "Deferring this finding; tracked in mcs#451.", False),
    ("work item link", "Deferring this finding, now tracked in "
     "https://gitlab.example.org/g/p/-/work_items/12.", False),
    ("summary row with a link", f"Review:\n\n| 3 | rename helper | Defer | {ISSUE} |", False),
    ("nothing deferred", "All five findings addressed. Nothing deferred.", False),
    ("none are deferred", "None are deferred; every finding is fixed.", False),
    ("zero deferred", "Review findings: 4 addressed, 0 deferred.", False),
    ("heading with none after it", "Findings addressed: 3. Deferred: none.", False),
    ("not about a review", "Splitting this issue: the Windows half is out of scope.", False),
    ("quoted reviewer text", "> This is out of scope.\n\nFixed the finding.", False),
    ("code span", "The finding named `defer`, which I renamed.", False),
    ("describing a step to skip",
     "The finding misreads step 0: the paragraph above says to skip that whole step.", False),
]


def run(tool, tool_input, cwd=HERE, env=None):
    """The hook's deny reason for one call, or None."""
    clean = {k: v for k, v in os.environ.items() if k != "ALLOW_UNTRACKED_DEFERRAL"}
    done = subprocess.run(
        [sys.executable, "-X", "utf8", HOOK], encoding="utf-8", capture_output=True, check=True,
        input=json.dumps({"tool_name": tool, "tool_input": tool_input, "cwd": cwd}),
        env={**clean, **(env or {})})
    if not done.stdout:
        return None
    out = json.loads(done.stdout)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny"
    return out["permissionDecisionReason"]


def main():
    wrong = 0

    def check(name, ok):
        nonlocal wrong
        print(f"{'ok  ' if ok else 'FAIL'} {name}")
        wrong += not ok

    for name, body, expected in CASES:
        reason = run("mcp__github__add_issue_comment", {"body": body})
        check(name, (reason is not None) == expected)

    bad = "This finding is out of scope."
    api = "gh api repos/o/r/issues/5/comments"
    replies = "gh api repos/o/r/pulls/5/comments/9/replies"
    check("gh api -f body", run("Bash", {"command": f"{api} -f body='{bad}'"}))
    check("inline reply", run("Bash", {"command": f"{replies} -f body='{bad}'"}))
    check("gh pr comment", run("Bash", {"command": f"gh pr comment 5 --body '{bad}'"}))
    check("an issue body is not a reply",
          run("Bash", {"command": f"gh api repos/o/r/issues -f title=x -f body='{bad}'"}) is None)
    check("another tool", run("Write", {"content": bad}) is None)
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, "b.md"), "w", encoding="utf-8") as fh:
            fh.write(bad)
        check("-F body=@file", run("Bash", {"command": f"{api} -F body=@b.md"}, cwd=tmp))
        check("a file not written yet passes",
              run("Bash", {"command": f"{api} -F body=@none.md"}, cwd=tmp) is None)

    prefix = "ALLOW_UNTRACKED_DEFERRAL="
    reason = "quotes the reviewer's words"
    check("override with a reason",
          run("Bash", {"command": f"{prefix}\"{reason}\" {api} -f body='{bad}'"}) is None)
    check("override with no reason still denies",
          run("Bash", {"command": f"{prefix}'1' {api} -f body='{bad}'"}))
    check("override in the environment",
          run("mcp__github__add_issue_comment", {"body": bad},
              env={"ALLOW_UNTRACKED_DEFERRAL": reason}) is None)

    text = run("mcp__github__add_issue_comment", {"body": bad}) or ""
    check("the refusal quotes the wording and names the override",
          '"out of scope"' in text and prefix in text)

    print(f"{'FAILED' if wrong else 'passed'}: {wrong} wrong")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
