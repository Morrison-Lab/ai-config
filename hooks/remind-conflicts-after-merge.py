#!/usr/bin/env python3
"""UserPromptSubmit and PostToolUse reminder: a merge can put your other open PRs in conflict.

Ezra merged a batch of rme pull requests on 2026-12-25 and had to ask twice for
the conflicts it caused (ai-config#7441). GitHub sends no event when a pull
request becomes conflicted, but a thread that drives one is told when a pull
request it watches merges. That notice is the moment to look.

It reads the merge notice where a session receives it: in the prompt itself, or
in a `ReadNotifications` result. It cannot see a merge nobody told the session
about, or which pull requests the session drives.

Why not deny: ai-config#7441 --- no call is wrong here, a check is only due.

Input: hook JSON on stdin. Output: additional context, or nothing. Fails open.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
try:
    from agent_notice import context_notice
except ImportError as _exc:  # broken install: no reminder
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/agent_notice.py ({_exc})", file=sys.stderr)
    context_notice = None

# The body of a `pull_request.closed` event; quotes may be escaped inside a tool result.
MERGED = re.compile(r'\\*"outcome\\*":\s?\\*"merged\\*",\s?\\*"pr\\*":\s?\\*"([\w.-]+/[\w.-]+#\d+)')


def merged_prs(payload):
    """The pull requests PAYLOAD reports as merged, in order, each once."""
    event = payload.get("hook_event_name")
    if event == "UserPromptSubmit":
        text = str(payload.get("prompt") or "")
    elif event == "PostToolUse" and payload.get("tool_name") == "ReadNotifications":
        text = json.dumps(payload.get("tool_response"), ensure_ascii=False)
    else:
        return []
    return list(dict.fromkeys(MERGED.findall(text)))


def main():
    try:
        payload = json.load(sys.stdin)
        found = merged_prs(payload)
    except (ValueError, AttributeError):
        return 0
    if found and context_notice:
        repos = ", ".join(dict.fromkeys(pr.split("#")[0] for pr in found))
        print(context_notice(
            f"[hook: remind-conflicts-after-merge] {', '.join(found)} merged. If you drive other open pull "
            f"requests in {repos}, read each one's `mergeable_state` in this turn and resolve every `dirty` one "
            "without being asked. Do not trust a clean local merge of a file with `merge=union`. "
            "shared/workflow/batch-merge-and-resolve.md#look-for-conflicts-right-after-a-merge (ai-config#7441).",
            payload["hook_event_name"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
