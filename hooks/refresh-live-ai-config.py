#!/usr/bin/env python3
"""SessionStart, UserPromptSubmit: keep a cloud session's copy of ai-config `main` current.

WHY THIS EXISTS (ai-config#6401)
--------------------------------
A cloud thread loads ai-config once and lives for days. On 2026-12-02 a stale
checker kept failing a pull request after its fix had merged, and someone had to
update the plugin by hand. This hook starts `scripts/lib/live_copy.py` in the
background, so the prompt never waits for the network. That script reads origin
at most once in five minutes, also when a read fails, and writes only to `~/.claude/ai-config-live/`.

WHAT USES THE COPY
------------------
`scripts/check-pr-fully-clean.py` reruns itself from it, and
`block-merge-from-stale-plugin.py` runs its merge gates, when the session's
plugin copy is older. `hooks/_live.py` runs every other Python hook from it.
The list of hooks, with their matchers and timeouts, still comes from the copy
the session loaded, until a restart.

It tells the session once where the copy is, and never blocks.

Why not deny: it refreshes files and has nothing to refuse (ai-config#6401).

Only when CLAUDE_CODE_REMOTE=true. Off with AI_CONFIG_NO_LIVE_COPY=1.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(os.path.realpath(__file__)).parent.parent
# The copy the session loaded, also when hooks/_live.py runs a newer one of this file.
ROOT = Path(os.environ.get("AI_CONFIG_SESSION_ROOT") or HERE)
_LIB = HERE / "scripts" / "lib"
if str(_LIB) not in sys.path:
    sys.path.insert(0, str(_LIB))


def start_refresh() -> None:
    """Run the refresh detached; it exits at once when the copy is recent."""
    subprocess.Popen([sys.executable, str(_LIB / "live_copy.py"), "--loaded", str(ROOT)],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def first_time(live_dir: Path, session: str) -> bool:
    """True once per session, by creating a marker file."""
    told = live_dir / "told"
    told.mkdir(parents=True, exist_ok=True)
    try:
        (told / re.sub(r"[^\w-]", "_", session)[:100]).touch(exist_ok=False)
    except FileExistsError:
        return False
    return True


def main() -> int:
    if os.environ.get("CLAUDE_CODE_REMOTE") != "true":
        return 0
    try:
        import live_copy
        payload = json.load(sys.stdin)
        if live_copy.off():
            return 0
        start_refresh()
        snapshot = live_copy.newer_than(ROOT)
        session = str(payload.get("session_id") or "unknown")
        if snapshot and first_time(live_copy.live_dir(), session):
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": payload.get("hook_event_name") or "UserPromptSubmit",
                "additionalContext": (
                    f"ai-config `main` is kept current at {live_copy.live_dir()}/current "
                    f"(now {snapshot.name[:12]}), newer than the plugin copy this session "
                    "loaded. Read rules and run ai-config scripts from there. The merge "
                    "checker and the hooks already run from it; a hook added since this "
                    "session began waits for a restart (ai-config#6401)."),
            }}))
    except Exception as exc:  # a refresh must never stop a prompt
        print(f"refresh-live-ai-config: {type(exc).__name__}: {exc}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
