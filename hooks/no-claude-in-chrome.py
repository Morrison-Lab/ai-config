#!/usr/bin/env python3
"""PreToolUse: refuse every Claude in Chrome tool.

ai-config#5608. Ezra, 2026-10-22: "no chrome ever", and 2026-11-19: "i meant the
claude in browser plugin". shared/workflow/browser-last-resort.md bans the plugin
for any task, and warn-browser-without-route-check.py only reminds, which a session
reads past.

Denies any tool of the `claude-in-chrome` server, by its local name
(`mcp__claude-in-chrome__navigate`), its cloud-session name under
`mcp__remote-devices__`, and the tool that turns the server on
(`enable__mcp__claude-in-chrome`), with underscores for hyphens too. The tool's name decides it, so no page, file or
argument is read.

Passes, by design:
- the built-in browser and computer use, a last resort that the warning covers;
- a headless browser that the agent runs in its own container.

ALLOW_CLAUDE_IN_CHROME=1 in the environment that starts the session turns it off.
A tool call cannot carry a variable, so only the user can set it. Fails open on
bad input, and says so on stderr.
"""
import json
import os
import re
import sys

OVERRIDE = "ALLOW_CLAUDE_IN_CHROME"
# The matcher in run-all.json lists the same spellings.
SERVER = re.compile(r"(?:^|__)(?:claude-in-chrome|claude_in_chrome|Claude-in-Chrome|Claude_in_Chrome)(?:__|$)")
MESSAGE = (
    "[hook: no-claude-in-chrome] Refused: Claude in Chrome is not used for any task "
    "(Ezra, 2026-10-22: \"no chrome ever\").\n\n"
    "Use a CLI, an MCP server, the service's API, `curl` or `gh api` instead. To check a "
    "rendered page, run a headless browser in your own container. If a site needs a login "
    "that you do not have, ask the user for that one step.\n"
    "See shared/workflow/browser-last-resort.md (ai-config#5608)."
)


def main():
    try:
        name = str(json.load(sys.stdin).get("tool_name") or "")
    except Exception as exc:  # fail open
        print(f"no-claude-in-chrome: passed unchecked ({exc!r})", file=sys.stderr)
        return 0
    if SERVER.search(name) and os.environ.get(OVERRIDE) != "1":
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny",
            "permissionDecisionReason": MESSAGE}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
