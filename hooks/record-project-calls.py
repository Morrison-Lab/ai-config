#!/usr/bin/env python3
"""UserPromptSubmit, PostToolUse, PostToolUseFailure: record a project thread's calls.

A claude.ai project thread keeps no transcript on disk, so a hook that asks
whether a pull request was read this turn could only print a notice and let the
message through (ai-config#6755). This hook writes each prompt and each finished
Bash or MCP call to the session's ledger, `scripts/lib/call_ledger.py`, which
`no-unfetched-pr-state-claim.py` and `no-merge-list-without-conflict-check.py`
read there instead (ai-config#6772).

Why not deny: it keeps a record and has nothing to refuse (ai-config#6772).

It runs only in a project thread and prints nothing. On any error it records
nothing, and a prompt it could not record also removes the last turn's file,
which leaves those hooks with their notice.
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                                "scripts", "lib"))


def main() -> int:
    try:
        from call_ledger import forget_turn, record

        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            return 0
        try:
            record(payload)
        except Exception:
            if payload.get("hook_event_name") == "UserPromptSubmit":
                forget_turn(payload)
            raise
    except Exception as exc:
        print(f"record-project-calls: {type(exc).__name__}: {exc}; not recorded", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
