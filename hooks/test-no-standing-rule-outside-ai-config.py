#!/usr/bin/env python3
"""Test the no-standing-rule-outside-ai-config guard.

Run: python3 hooks/test-no-standing-rule-outside-ai-config.py hooks/no-standing-rule-outside-ai-config.py
"""
import json
import os
import subprocess
import sys

HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "no-standing-rule-outside-ai-config.py")

RULE = "- **Link the preview of every page a PR changes** (Ezra, 2026-12-03, on lds#3655)."

CASES = [
    ("Edit", "/w/lds/CLAUDE.md", {"new_string": RULE}, True, "the lds#3672 miss is denied"),
    ("Write", "/w/mds/.github/copilot-instructions.md", {"content": RULE}, True, "Write is judged"),
    ("MultiEdit", "/w/pds/AGENTS.md", {"edits": [{"new_string": RULE}]}, True, "MultiEdit is judged"),
    ("Edit", "/w/lds/.github/instructions/qmd.instructions.md", {"new_string": "Ezra said no sweeps."},
     True, "an instructions file is judged"),
    ("Edit", "/w/lds/CLAUDE.md", {"new_string": RULE + " Global copy: ai-config shared/workflow/x.md."},
     False, "a pointer to ai-config passes"),
    ("Edit", "/w/lds/CLAUDE.md", {"new_string": RULE + " repo-only: Ezra, \"only lds\"."},
     False, "a repo-only marker passes"),
    ("Edit", "/w/lds/CLAUDE.md", {"new_string": "Fix a typo in the table."}, False, "no attribution passes"),
    ("Edit", "/w/lds/chapters/x.qmd", {"new_string": RULE}, False, "a content file passes"),
    ("Edit", "/w/ai-config/AGENTS.md", {"new_string": RULE}, False, "ai-config itself passes"),
    ("Edit", "/w/ai-config-wt/lds/CLAUDE.md", {"new_string": RULE}, True,
     "a folder that only starts with ai-config is not ai-config"),
]


def run(tool, path, extra):
    inp = {"file_path": path, **extra}
    out = subprocess.run([sys.executable, HOOK], input=json.dumps(
        {"tool_name": tool, "tool_input": inp}), capture_output=True, text=True)
    return "deny" in out.stdout


def main():
    bad = 0
    for tool, path, extra, want, label in CASES:
        got = run(tool, path, extra)
        if got != want:
            bad += 1
            print(f"FAIL: {label} (wanted deny={want})")
    out = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True)
    if out.stdout.strip():
        bad += 1
        print("FAIL: bad input must fail open")
    print("ok" if not bad else f"{bad} failed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
