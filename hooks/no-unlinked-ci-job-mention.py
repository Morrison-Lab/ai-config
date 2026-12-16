#!/usr/bin/env python3
"""PreToolUse block: a project post names a CI job, check run or workflow run without linking it.

On 2026-12-15 (Machine Learning course project) a thread told Ezra a PR was
clean "except for one `validate` job that is just finishing". Two `validate`
jobs ran on that head, one per workflow run, so "one" did not say which, and
nothing linked it. Ezra: "cai: always say which one and link to it"
(ai-config#6781). shared/writing/link-forge-artifacts.md already says to link
every run and check; no hook enforced it for CI jobs.

Why a deny: the defect is lexically decidable (a job, check-run or
workflow-run noun in a paragraph with no Actions or checks URL), and the fix
is one resend, so a warning a session reads past is not enough
(ai-config#4741).

What counts:
  - A mention is the word "job" or "jobs"; "check run(s)", "workflow run(s)",
    "CI run(s)", "CI job(s)" or "CI check(s)"; or an inline-code name directly
    followed by "check", "workflow" or "run" (`validate` check).
  - A link is a URL holding `/actions/runs/`, `/actions/workflows/`,
    `/job/`, `/check-runs/`, `/checks` or `/runs/`, in the same paragraph or
    list item. A link to the PR alone does not say which job.
  - Fenced code is removed first. Inline code is kept as a placeholder, so a
    backticked check name still counts.
ALLOW_UNLINKED_CI_MENTION=1 overrides. Fails open on any parse trouble.
"""
import json
import os
import re
import sys
from pathlib import Path

REPLY_TOOL = re.compile(r"(^|__)(reply|post_message|update_message|edit_message)$")
FENCE = re.compile(
    r"^ {0,3}(```+|~~~+).*?(?:^ {0,3}\1[`~]*[ \t]*$|\Z)", re.M | re.S)
INLINE_CODE = re.compile(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)", re.S)
UNIT_BREAK = re.compile(r"\n[ \t]*\n|\n(?=[ \t]*(?:[-*+]|\d+[.)])[ \t])")
MENTION = re.compile(
    r"\bjobs?\b|\b(?:check|workflow|CI)[- ]runs?\b|\bCI (?:jobs?|checks?)\b|"
    r"\x00CODE\x00\s+(?:checks?|workflows?|runs?)\b", re.I)
CI_LINK = re.compile(
    r"https?://\S*(?:/actions/runs/|/actions/workflows/|/job/|/check-runs/|/checks\b|/runs/)\S*",
    re.I)

MESSAGE = (Path(__file__).resolve().parent / "messages"
           / "no-unlinked-ci-job-mention.md")


def unlinked_mention(text: str):
    """The first CI job mention in a unit with no Actions or checks link, or None."""
    text = FENCE.sub(" ", text.replace("\r\n", "\n"))
    for unit in UNIT_BREAK.split(text):
        links = CI_LINK.search(unit)
        masked = INLINE_CODE.sub("\x00CODE\x00", unit)
        m = MENTION.search(masked)
        if not m or links:
            continue
        return m.group(0).replace("\x00CODE\x00", "`...`")
    return None


def main() -> int:
    if os.environ.get("ALLOW_UNLINKED_CI_MENTION") == "1":
        return 0
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    if not isinstance(payload, dict):
        return 0
    if not REPLY_TOOL.search(str(payload.get("tool_name") or "")):
        return 0
    tool_input = payload.get("tool_input")
    text = tool_input.get("text") if isinstance(tool_input, dict) else None
    if not isinstance(text, str):
        return 0
    try:
        phrase = unlinked_mention(text)
    except re.error:
        return 0
    if not phrase:
        return 0
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": MESSAGE.read_text(encoding="utf-8").format(phrase=phrase).strip(),
        }
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
