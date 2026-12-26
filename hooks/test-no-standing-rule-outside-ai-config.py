#!/usr/bin/env python3
"""Test the no-standing-rule-outside-ai-config guard.

Run: python3 hooks/test-no-standing-rule-outside-ai-config.py hooks/no-standing-rule-outside-ai-config.py
"""
import datetime
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()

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

TODAY = datetime.date.today().isoformat()
OLD = "2025-01-02"
# The 2026-12-07 misses, as the project chat wrote them into its memory index.
SAY_WHERE = f'- When saying a rule was added, always say where ({TODAY} 22:58, "always say where").'
ORDER = (f"- Write steps in the order Ezra does them ({TODAY} 22:48, "
         '"why didn\'t you put this paragraph before the previous one?").')
MW = "mcp__memory__memory_write"
MS = "mcp__memory__memory_str_replace"
MA = "mcp__memory__memory_append"
MEMORY_CASES = [
    (MS, {"old_str": "## Rules\n", "new_str": "## Rules\n" + SAY_WHERE + "\n"}, True,
     "a dated-quotation rule added by str_replace is denied"),
    (MA, {"content": ORDER}, True, "a rule appended is denied"),
    (MA, {"content": "- Prefer cards (Ezra: \"ask with cards\")."}, True, "Ezra: with a quotation is a rule"),
    (MW, {"content": "# Index\n" + SAY_WHERE}, True, "a rule dated today in a full write is denied"),
    (MW, {"content": f'# Index\n- Old rule ({OLD}, "x").'}, False,
     "an old rule already in a full write passes"),
    (MS, {"old_str": SAY_WHERE, "new_str": SAY_WHERE + "\n- Fact: mds renders in 43 min."}, False,
     "only the lines str_replace adds are judged"),
    (MA, {"content": SAY_WHERE + " Home: ai-config#6554."}, False, "an ai-config PR passes"),
    (MA, {"content": SAY_WHERE + " Home: ai-config shared/workflow/global-by-default.md."}, False,
     "an ai-config file passes"),
    (MA, {"content": SAY_WHERE + " Check: gha#2346."}, False, "a gha PR passes"),
    (MA, {"content": SAY_WHERE + " See ai-config."}, True, "a bare ai-config mention is not a home"),
    (MA, {"content": SAY_WHERE + " project-only: Ezra, \"just here\"."}, False,
     "a project-only marker passes"),
    (MA, {"content": "- mds publish took 43 min (2026-11-30, run 46503147170)."}, False,
     "a dated fact with no quotation passes"),
    ("mcp__memory__memory_read", {"path": "/x/MEMORY.md"}, False, "a read passes"),
]


def run_tool(tool, inp):
    out = subprocess.run([sys.executable, HOOK], input=json.dumps(
        {"tool_name": tool, "tool_input": inp}), capture_output=True, text=True)
    return "deny" in out.stdout


def run(tool, path, extra):
    inp = {"file_path": path, **extra}
    out = subprocess.run([sys.executable, HOOK], input=json.dumps(
        {"tool_name": tool, "tool_input": inp}), capture_output=True, text=True)
    return "deny" in out.stdout


def tool_cases():
    """A new tool written into a notes site, which only one repository would get."""
    root = tempfile.mkdtemp()
    for args in (["init", "-q"], ["remote", "add", "origin", "https://github.com/Morrison-Lab/pds.git"]):
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)
    for name in ("_quarto.yml", "old.lua"):
        with open(os.path.join(root, name), "w", encoding="utf-8") as handle:
            handle.write("x\n")
    check = os.path.join(root, "tools", "check_links.py")
    return [
        ("Write", check, {"content": "print()"}, True, "a new check in one site is denied"),
        ("Write", check, {"content": "# repo-only: this site's data\nprint()"}, False, "a repo-only reason passes"),
        ("Write", os.path.join(root, "old.lua"), {"content": "y"}, False, "rewriting an existing filter passes"),
        ("Write", os.path.join(root, "chapters", "x.qmd"), {"content": "y"}, False, "a page is not a tool"),
        ("Write", "/w/none/tools/check_x.py", {"content": "y"}, False, "outside a repository it passes"),
    ]


def main():
    bad = 0
    for tool, path, extra, want, label in CASES + tool_cases():
        got = run(tool, path, extra)
        if got != want:
            bad += 1
            print(f"FAIL: {label} (wanted deny={want})")
    for tool, inp, want, label in MEMORY_CASES:
        if run_tool(tool, inp) != want:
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
