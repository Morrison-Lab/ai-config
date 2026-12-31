#!/usr/bin/env python3
"""Tests for hooks/no-claude-in-chrome.py (ai-config#5608); optional arg: hook path."""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
HOOK = os.path.realpath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "no-claude-in-chrome.py")
SCRIPT = os.path.basename(HOOK)
# (tool name, want a denial)
CASES = [
    ("mcp__claude-in-chrome__navigate", True),
    ("mcp__claude-in-chrome__tabs_context_mcp", True),
    ("mcp__claude-in-chrome__javascript_tool", True),
    ("mcp__remote-devices__claude-in-chrome__navigate", True),
    ("enable__mcp__claude-in-chrome", True),
    ("mcp__Claude_in_Chrome__navigate", True),
    ("mcp__claude_in_chrome__navigate", True),
    ("mcp__Claude-in-Chrome__navigate", True),
    ("enable__mcp__claude_in_chrome", True),
    ("mcp__Claude_Browser__navigate", False),
    ("mcp__remote-devices__Claude_Browser__navigate", False),
    ("mcp__computer-use__request_access", False),
    ("Bash", False),
]
failures = []


def check(label, got, want):
    print(f"  {'ok  ' if got == want else 'FAIL'} {label}")
    if got != want:
        failures.append(f"{label}: got {got!r}, want {want!r}")


def run(stdin, **env):
    base = {k: v for k, v in os.environ.items() if k != "ALLOW_CLAUDE_IN_CHROME"}
    done = subprocess.run([sys.executable, HOOK], input=stdin, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=20, env={**base, **env})
    out = json.loads(done.stdout)["hookSpecificOutput"] if done.stdout.strip() else {}
    return done, out


def registered_matcher():
    with open(os.path.join(HERE, "run-all.json"), encoding="utf-8") as fh:
        groups = json.load(fh)["hooks"]["PreToolUse"]
    return next(g["matcher"] for g in groups if any(h["script"] == "no-claude-in-chrome.py" for h in g["hooks"]))


def main():
    matcher = registered_matcher()
    for tool, want in CASES:
        # A page address in the input must not decide it.
        done, out = run(json.dumps({"tool_name": tool, "tool_input": {"url": "https://claude-in-chrome__x"}}))
        check(f"{tool}: {'denied' if want else 'passes'}",
              (done.returncode, out.get("permissionDecision")), (0, "deny" if want else None))
        check(f"{tool}: the registered matcher {'covers' if want else 'skips'} it",
              bool(re.fullmatch(matcher, tool)), want)
    _, out = run(json.dumps({"tool_name": CASES[0][0]}))
    reason = out["permissionDecisionReason"]
    check("the reason names the rule's file", "browser-last-resort.md" in reason, True)
    check("the reason does not name the override", "ALLOW_" in reason, False)
    _, out = run(json.dumps({"tool_name": CASES[0][0]}), ALLOW_CLAUDE_IN_CHROME="1")
    check("the override passes", out, {})
    done, out = run("not json")
    check("bad input passes and says so", (done.returncode, out, bool(done.stderr)), (0, {}, True))
    print("\n".join(failures) or "all passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
