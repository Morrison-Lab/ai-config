#!/usr/bin/env python3
"""PreToolUse: a repo's missing reviewer or CI is a defect to fix, not a fact.

ai-config#6537. On 2026-12-07 a thread found that Morrison-Lab/equation-anchors
had no automated reviewer. Instead of adding gha's review callers, it posted a
self-review and asked Ezra to press Merge. Ezra: "why didn't you do this without
me asking?" and "haven't I told you to avoid workarounds?" AGENTS.md's "No cheap
fixes" and "Prefer systemic solutions over one-off fixes" already covered it;
they did not fire because the gap read as a property of the repo.

Denies a user-visible message (hearthbot post_message, reply, update_message,
edit_message, request_decision, message_coordinator, message_thread) that says a repository has no review bot, reviewer,
review workflow, CI or checks, unless the same paragraph links a pull request
and says it adds, wires or sets up the missing piece. A deny is possible because
the report is lexical; a reminder would be read past (ai-config#4741).

Writer instruction: when a repo lacks a reviewer or CI that gha provides, open
the PR adding the caller first, then report it with its link.
Reviewer instruction: flag a PR or report that routes around a missing gha
caller (self-review standing in for a review bot, a manual check standing in
for CI) instead of adding it.

ALLOW_MISSING_CAPABILITY_REPORT=1 overrides, for a report that genuinely cannot
come with a fix (say why in the message). Fails open on any parse trouble.
"""
import json
import os
import re
import sys

OVERRIDE = "ALLOW_MISSING_CAPABILITY_REPORT"
TOOL = re.compile(
    r"^mcp__(?:hearthbot__(?:reply|post_message|update_message|edit_message|request_decision"
    r"|message_coordinator|message_thread))$")

CAPABILITY = (
    r"(?:automated\s+)?(?:review(?:er)?\s+bot|reviewers?|review\s+workflows?|"
    r"code\s+review|review\s+app|CI|checks?|continuous\s+integration)"
    r"(?!\s+(?:comments?|findings?|requests?|threads?|failures?|errors?))"
)
MISSING = re.compile(
    r"\b(?:ha(?:s|d|ve)\s+no|there\s+(?:is|was|are)\s+no|lacks?|lacked|without\s+(?:a|any))\s+"
    + CAPABILITY + r"\b"
    r"|\b(?:no|doesn't\s+have\s+(?:a|any)|does\s+not\s+have\s+(?:a|any))\s+"
    + CAPABILITY + r"\s+(?:runs?|configured|set\s+up|on\s+(?:that|this|the)\s+repo)",
    re.I)
PR_LINK = re.compile(r"https?://github\.com/[^/\s)]+/[^/\s)]+/pull/\d+")
FIX_VERB = re.compile(r"\b(?:add(?:s|ed|ing)?|wir(?:e|es|ed|ing)|set(?:s|ting)?\s+up|install(?:s|ed|ing)?)\b",
                      re.I)
CODE = re.compile(r"```.*?```|~~~.*?~~~|`[^`\n]*`", re.S)

REASON = (
    "[hook: no-missing-capability-workaround] This message reports that a repository has no "
    "reviewer or CI ({quote!r}) without linking a PR that adds it. A missing gha caller is a "
    "defect to fix, not a constraint to work around (AGENTS.md 'No cheap fixes', 'Prefer "
    "systemic solutions'; Ezra 2026-12-07, ai-config#6537). Open the PR that adds the caller "
    "(gha's claude.yml and claude-code-review.yml for review; the repo's usual check callers "
    "for CI), then report it with its link in the same paragraph. Set "
    "ALLOW_MISSING_CAPABILITY_REPORT=1 only when no PR can add it, and say why."
)


def user_text(tool_input: dict) -> str:
    parts = [tool_input.get(k) for k in ("text", "question", "body", "message")]
    for opt in tool_input.get("options") or []:
        if isinstance(opt, dict):
            parts += [opt.get("label"), opt.get("consequence")]
    return "\n".join(p for p in parts if isinstance(p, str))


def unfixed_report(text: str):
    """The first missing-capability phrase in a paragraph with no fixing PR link."""
    for paragraph in re.split(r"\n\s*\n", CODE.sub(" ", text)):
        match = MISSING.search(paragraph)
        if not match:
            continue
        if PR_LINK.search(paragraph) and FIX_VERB.search(paragraph):
            continue
        return match.group(0)
    return None


def denial(payload: dict):
    if os.environ.get(OVERRIDE) or not isinstance(payload, dict):
        return None
    if not TOOL.search(str(payload.get("tool_name") or "")):
        return None
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    quote = unfixed_report(user_text(tool_input))
    if quote is None:
        return None
    return REASON.format(quote=quote)


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        reason = denial(payload)
    except Exception:
        return 0
    if reason:
        json.dump({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason}}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
