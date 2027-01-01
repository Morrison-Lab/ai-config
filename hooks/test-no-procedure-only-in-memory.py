#!/usr/bin/env python3
"""Test the no-procedure-only-in-memory guard.

Run: python3 hooks/test-no-procedure-only-in-memory.py hooks/no-procedure-only-in-memory.py
"""
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
HOOK = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "no-procedure-only-in-memory.py")

W = "mcp__memory__memory_write"
S = "mcp__memory__memory_str_replace"
A = "mcp__memory__memory_append"
TODAY = datetime.date.today().isoformat()

# Lines that real project-memory notes held in December 2026, shortened.
PROCEDURES = (
    "- `pip install markdown-it-py==3.0.0` first, or three steps of the validation fail.",
    "- gha pushes need `git -C <gha> config core.hooksPath .githooks` once.",
    "- Pass `PR_BODY=\"$(cat body.md)\" python3 scripts/run-local-validation.py` or the step fails.",
    "- After a squash-merge, run `git -C <repo> checkout -q -B <branch> origin/main`.",
    "- The Bash REST route now works: `gh api -X PUT repos/o/r/pulls/N/merge -f sha=<40>`.",
    "- `npm i -g @google/gemini-cli` works in the container.",
    "- Do: `git fetch origin main` before the check.",
    "- Call `gh api` with a path instead of `gh pr view 12`.",
    "- After a hang, rerun `opencode run -m glm` once.",
    "- Prefer `quarto render page.qmd` to a full build.",
    "- Renders need `Rscript -e 'renv::restore()'`.",
    "- `curl -sS https://example.org/x` worked where the tool failed.",
    "- Use `bash tools/setup.sh --all`.",
)
FACTS = (
    "- Settled 2026-12-30: the three older runs are finished.",
    "- `hooks/no-stale-pr-status.py` blocks the turn on the literal phrase.",
    "- The backlog count came from `gh api repos/o/r/issues`: 622 open.",
    "- Use `git` with care.",
    "- The first count from `gh api repos/o/r/pulls` was 12.",
    "- Ezra prefers two or three threads at a time.",
    "- Instead of a card, Ezra wants a message.",
)
STEP = PROCEDURES[0]

CASES = [(A, {"content": line}, True, f"a procedure: {line[:50]}") for line in PROCEDURES]
CASES += [(A, {"content": line}, False, f"a fact: {line[:50]}") for line in FACTS]
CASES += [
    (A, {"content": STEP + " Home: skills/push/SKILL.md."}, False, "a skill path on the line passes"),
    (A, {"content": STEP + "\n- Skill: https://github.com/o/r/pull/3"}, False,
     "a Skill: entry in the block passes"),
    (A, {"content": STEP + "\n- no skill: holds only for this laptop"}, False,
     "a no skill: reason passes"),
    (A, {"content": STEP + "\n- no skill:"}, True, "an empty reason does not count"),
    (A, {"content": STEP + "\n- no skill:\n- Two runs are left."}, True,
     "an empty reason does not borrow the next line"),
    (A, {"content": "- Skill:\n" + STEP}, True, "an empty Skill: entry does not either"),
    (A, {"content": STEP + "\n\nSee skills/push/SKILL.md."}, True,
     "a skill named in another block does not count"),
    (A, {"content": STEP + " memory only: a device detail"}, True,
     "a memory only: line does not excuse a procedure"),
    (A, {"content": "- The branch came from `git worktree add -q -b first main`."}, False,
     "a cue inside the command is not an instruction"),
    (S, {"old_str": STEP, "new_str": STEP + "\n- Two runs are left."}, False,
     "a procedure already in the file is not this write's"),
    (S, {"old_str": "## Setup\n", "new_str": "## Setup\n" + STEP}, True, "a replaced text adds one"),
    (S, {"old_str": "", "new_str": STEP + "\n- Skill: skills/push/SKILL.md"}, False,
     "a replaced text that names the skill passes"),
    (W, {"content": STEP, "if_version": "new"}, True, "every line of a new file counts"),
    (W, {"content": STEP, "if_version": "0123456789ab"}, False,
     "an undated line in a rewritten file passes, since it may be old"),
    (W, {"content": STEP + f" ({TODAY})", "if_version": "0123456789ab"}, True,
     "a line dated today in a rewritten file counts"),
    (W, {"content": STEP + " (2025-01-02)", "if_version": "0123456789ab"}, False,
     "a line with an old date in a rewritten file passes"),
    ("mcp__memory__memory_read", {"path": "/x.md", "content": STEP}, False, "a read passes"),
    ("Write", {"file_path": "/x.md", "content": STEP}, False, "a file write is not judged here"),
    (A, {"content": None}, False, "a call with no text passes"),
]


def run(hook, payload):
    return subprocess.run([sys.executable, hook], input=payload, capture_output=True,
                          encoding="utf-8")


def main():
    bad = 0

    def check(label, passed):
        nonlocal bad
        if not passed:
            bad += 1
            print(f"FAIL: {label}")

    for tool, inp, want, label in CASES:
        out = run(HOOK, json.dumps({"tool_name": tool, "tool_input": inp}))
        check(f"{label} (wanted deny={want}) {out.stderr.strip()}",
              ('"deny"' in out.stdout) == want and not out.stderr.strip())
    shown = run(HOOK, json.dumps({"tool_name": A, "tool_input": {"content": STEP}})).stdout
    check("the message names the line and the rule",
          "pip install" in shown and "write-know-how-into-skills" in shown
          and "Lines that state a command to run" in shown)
    broken = run(HOOK, "not json")
    check("bad input lets the call through and says so",
          not broken.stdout.strip() and "not checked" in broken.stderr)
    # With its sibling missing, the hook checks nothing and says so.
    with tempfile.TemporaryDirectory() as root:
        os.makedirs(os.path.join(root, "hooks"))
        alone = shutil.copy(HOOK, os.path.join(root, "hooks"))
        out = run(alone, json.dumps({"tool_name": A, "tool_input": {"content": STEP}}))
        check("a missing helper lets the call through and says so",
              not out.stdout.strip() and "not checked" in out.stderr)
    print("ok" if not bad else f"{bad} failed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
