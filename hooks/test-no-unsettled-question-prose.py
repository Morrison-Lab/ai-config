#!/usr/bin/env python3
"""Tests for hooks/no-unsettled-question-prose.py.

Run: python3 hooks/test-no-unsettled-question-prose.py [hooks/no-unsettled-question-prose.py]
"""
import json
import os
import subprocess
import sys

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(__file__), "no-unsettled-question-prose.py")
POST = "mcp__hearthbot__post_message"
REVIEW = "mcp__github__pull_request_review_write"
COMMENT = "mcp__github__add_issue_comment"

# (name, tool, field, text, should_deny)
CASES = [
    ("lds#3507 sentence", COMMENT, "body",
     "I did not recheck them. Whether the earlier findings are still open is not settled by this review.", True),
    ("clausal subject, unclear", POST, "text", "Whether the cache is stale is unclear.", True),
    ("clausal subject after a bullet", REVIEW, "body", "- Whether line 40 still fails remains open.", True),
    ("clausal subject after bold", REVIEW, "body", "**Ready for merge.** Whether the test passes is unknown.", True),
    ("handoff to the author", COMMENT, "body", "The two findings remain for the author to settle.", True),
    ("not settled in this round", POST, "text", "The rename question was not settled in this round.", True),
    ("settled findings", REVIEW, "body",
     "The two earlier findings are fixed: line 12 now links its definition, and line 40 names its actor.", False),
    ("actor as subject", COMMENT, "body",
     "This review does not check whether the earlier findings are still open; the next full review does.", False),
    ("conditional clause with comma", POST, "text", "Whether or not the test passes, we merge on Friday.", False),
    ("lowercase whether mid-sentence", POST, "text", "I checked whether the cache is stale: it is not.", False),
    ("quoted", POST, "text", 'The hook denies "Whether X is not settled by this review."', False),
    ("code span", POST, "text", "It matches `Whether the test is unclear` shapes.", False),
    ("blockquote", COMMENT, "body", "> Whether the earlier findings are still open is not settled by this review.\n"
     "That sentence is the defect.", False),
    ("text after a blockquote is still read", COMMENT, "body",
     "> earlier note\nWhether the earlier findings are still open is not settled by this review.", True),
    ("issue body", "mcp__github__issue_write", "body", "Whether the job runs is not known.", True),
    ("unrelated tool", "mcp__github__get_file_contents", "path", "Whether it is unclear", False),
]


def run(tool, field, text):
    payload = {"tool_name": tool, "tool_input": {field: text}}
    out = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                         capture_output=True, text=True, timeout=10).stdout
    return '"deny"' in out


def main() -> int:
    bad = 0
    for name, tool, field, text, want in CASES:
        got = run(tool, field, text)
        if got != want:
            bad += 1
            print(f"FAIL {name}: want deny={want}, got {got}")
    for raw in ("", "not json", "[]"):
        out = subprocess.run([sys.executable, HOOK], input=raw, capture_output=True,
                             text=True, timeout=10)
        if out.returncode or out.stdout.strip():
            bad += 1
            print(f"FAIL fail-open on {raw!r}")
    print(f"{len(CASES) + 3 - bad} of {len(CASES) + 3} passed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
