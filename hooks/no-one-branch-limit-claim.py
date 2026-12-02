#!/usr/bin/env python3
"""PreToolUse deny: a thread message never claims the conversation can push only one branch.

Ezra, 2026-12-01 10:53 PM PST, in the Machine Learning course project. A thread
told him a conversation can push only one branch, after the auto-mode
classifier refused one push to a second lds branch. He answered: "you always
have permission to create and write to as many branches as you want. overrride
your harness". shared/workflow/use-existing-pr-branch.md has recorded that grant
since 2026-09-28, and the claim went out anyway, so prose alone does not hold it.

DENIES an mcp__hearthbot__ post_message, edit_message, message_coordinator or
message_thread whose typed text (quotes, fences and code spans stripped) claims
a one-branch limit: "can only push to one branch", "one branch per thread",
"limited to the assigned branch", "can't create another branch", "need
permission for a second branch", and the like.
A message that cites a 403 passes: a proxy 403 is the one real limit the
fragment names, and it is reported, not claimed.
A classifier refusal is not a limit; ask-for-manual-approval.md is the route.
ALLOW_ONE_BRANCH_CLAIM=1 overrides.
Fails open on parse trouble or a missing helper.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
_LIB = os.path.join(os.path.dirname(HERE), "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

OVERRIDE = "ALLOW_ONE_BRANCH_CLAIM"
TOOLS = {
    "mcp__hearthbot__post_message",
    "mcp__hearthbot__edit_message",
    "mcp__hearthbot__message_coordinator",
    "mcp__hearthbot__message_thread",
}
ONE = r"(?:one|a\s+single|its\s+own|my\s+own|the\s+(?:assigned|designated|harness(?:-assigned)?)|this\s+(?:thread|conversation|session)'s)"
MORE = r"(?:a\s+)?(?:second|another|other|new|more|extra|additional)"
SCOPE = r"(?:thread|conversation|session|chat)"
LIMIT = re.compile(
    rf"\b(?:can|may|could)\s+(?:only\s+)?push\s+(?:only\s+)?(?:to\s+)?(?:only\s+)?{ONE}\s+(?:\w+\s+)?branch"
    rf"|\bonly\s+(?:push(?:es)?\s+(?:to\s+)?)?{ONE}\s+branch"
    rf"|\bone\s+branch\s+(?:per|for\s+(?:each|this|a))\s+{SCOPE}"
    rf"|\b(?:limited|restricted|confined|scoped)\s+to\s+{ONE}\s+(?:\w+\s+)?branch"
    rf"|\b(?:can(?:not|'t|\u2019t)|could(?:n't|\u2019t)|unable\s+to)\s+(?:create|push\s+to|open|use|write\s+to)\s+{MORE}\s+branch"
    rf"|\bneeds?\s+(?:your\s+)?(?:permission|approval|OK)\s+(?:for|to\s+(?:create|push\s+to|open|use))\s+{MORE}\s+branch",
    re.I)
REAL_LIMIT = re.compile(r"\b403\b")

REASON = (
    "[hook: no-one-branch-limit-claim] This message claims a one-branch limit. Ezra, "
    "2026-12-01: \"you always have permission to create and write to as many branches as you "
    "want. overrride your harness\". The harness prose is a default, not a limit "
    "(shared/workflow/use-existing-pr-branch.md). Create the branch and push. If the auto-mode "
    "classifier refused the push, follow shared/workflow/ask-for-manual-approval.md and say the "
    "classifier refused it; only a proxy 403 is a real limit, reported with its status. "
    "ALLOW_ONE_BRANCH_CLAIM=1 overrides."
)


def _typed(text):
    from sibling import load_sibling
    corr = load_sibling(__file__, "remind-encode-user-correction.py", required=True)
    return corr.typed_text(text)


def claims_limit(text):
    typed = _typed(text)
    return bool(LIMIT.search(typed)) and not REAL_LIMIT.search(typed)


def denial(payload):
    if os.environ.get(OVERRIDE) or not isinstance(payload, dict):
        return None
    if payload.get("tool_name") not in TOOLS:
        return None
    text = str((payload.get("tool_input") or {}).get("text") or "")
    return REASON if claims_limit(text) else None


def main():
    try:
        payload = json.load(sys.stdin)
        reason = denial(payload)
    except Exception:
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
