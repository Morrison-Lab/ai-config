#!/usr/bin/env python3
"""Tests for hooks/suggest-skill-on-trigger.py (ai-config#6586)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile

HOOK = os.path.join(os.path.dirname(os.path.realpath(__file__)), "suggest-skill-on-trigger.py")
TMP = tempfile.mkdtemp()
ENV = dict(os.environ, TMPDIR=TMP)
wrong = 0
counter = 0


def run(tool, tool_input, transcript="", session=None):
    global counter
    counter += 1
    payload = {
        "hook_event_name": "PreToolUse",
        "tool_name": tool,
        "tool_input": tool_input,
        "session_id": session or f"s{counter}",
        "transcript_path": transcript,
    }
    done = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                          capture_output=True, text=True, env=ENV, timeout=30)
    return done.stdout


def check(name, ok):
    global wrong
    print(("  ok     " if ok else "  WRONG  ") + name)
    if not ok:
        wrong += 1


bash = lambda c: {"command": c}
check("gh api merge names merge-it",
      "`merge-it`" in run("Bash", bash("gh api -X PUT repos/O/R/pulls/12/merge -f merge_method=squash")))
check("gh pr merge names merge-it", "`merge-it`" in run("Bash", bash("gh pr merge 12 --squash")))
check("MCP merge names merge-it", "`merge-it`" in run("mcp__github__merge_pull_request", {"pullNumber": 3}))
check("PR creation names ardi",
      "`ardi`" in run("Bash", bash("gh api repos/O/R/pulls -f title=x -f head=b -f base=main")))
check("issue creation names defer-issue",
      "`defer-issue`" in run("Bash", bash("gh api repos/O/R/issues -f title=x -F body=@b.md")))
check("reading a PR is silent", run("Bash", bash("gh api repos/O/R/pulls/12 --jq .state")) == "")
check("a PR comment is silent",
      run("Bash", bash("gh api repos/O/R/issues/12/comments -f body=hi")) == "")
check("listing PRs is silent", run("Bash", bash("gh api repos/O/R/pulls?state=open")) == "")
check("an unrelated tool is silent", run("Read", {"file_path": "/x"}) == "")

once = run("Bash", bash("gh pr merge 1"), session="same")
again = run("Bash", bash("gh pr merge 2"), session="same")
check("fires once per skill per session", "`merge-it`" in once and again == "")

transcript = os.path.join(TMP, "t.jsonl")
with open(transcript, "w", encoding="utf-8") as handle:
    handle.write(json.dumps({"message": {"content": [
        {"type": "tool_use", "name": "Skill", "input": {"skill": "ai-config:merge-it"}}]}}) + "\n")
check("silent once the skill was invoked (plugin-prefixed name)",
      run("Bash", bash("gh pr merge 3"), transcript=transcript) == "")
check("another skill still fires with that transcript",
      "`ardi`" in run("Bash", bash("gh pr create --fill"), transcript=transcript))

out = json.loads(run("Bash", bash("gh pr merge 4")))["hookSpecificOutput"]
check("output is additionalContext, never a deny",
      out.get("permissionDecision") is None and "Skill tool" in out.get("additionalContext", ""))
check("bad stdin fails open",
      subprocess.run([sys.executable, HOOK], input="not json", capture_output=True,
                     text=True, env=ENV).returncode == 0)

print(f"\n{'all passed' if not wrong else 'FAILED'}: {wrong} wrong")
sys.exit(1 if wrong else 0)
