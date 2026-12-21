#!/usr/bin/env python3
"""Fail when a new hook can only warn and does not say, with evidence, why it cannot deny.

ai-config#6966.

WHY
---
Ezra, 2026-12-21, on a plan for a warn-only hook: "is a warning sufficient?",
then "why did you default to a warning?".
The honest answer was that the plan copied the shape of the nearby warn-only
hooks instead of deciding the question, and accepted the reason those hooks
give ("not lexically decidable") without weighing the evidence against it.
His reply to both: "never do this again".
A warning is context a session reads past (ai-config#4741), so a new hook
denies by default, and a hook that only warns has to say why, citing the
evidence (a measured false-positive count, an issue, a run) that a deny would
misfire.
"The hook next to it warns" is not evidence: existing code is not a source
(shared/workflow/ad-hoc-choices-are-not-conventions.md).

WHAT IT CHECKS
--------------
A hook is a top-level `hooks/*.py` file whose name does not start with `test-`
or `_`.
It can refuse when it exits 2, or when its source names a decision key
(`permissionDecision` or `decision`) and `deny` or `block` as a string.
A hook that cannot refuse must carry, in its module docstring, a line

    Why not deny: <reason, citing evidence>

whose reason holds an issue or PR reference (`#1234`) or a URL, so the
choice points at something a reviewer can open and weigh.

The baseline (scripts/hook-deny-default-baseline.txt) lists the warn-only
hooks that predate this check.
It is a ratchet: an entry whose hook now passes fails as stale (delete the
line), and a new hook can never be added to it.

LIMITS
------
This proves the choice was written down with a pointer to evidence, not that
the evidence supports it; a reviewer still opens the cited item and weighs it.
It cannot see the general habit (copying any design choice from a neighbour),
only its hook-shaped instance; AGENTS.md "Adding an enforcement hook" states
the general rule.

Usage:
  check-hook-deny-default.py           check the repository
Exit codes: 0 clean, 1 violations or stale baseline entries, 2 error.
"""
import ast
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BASELINE_NAME = "scripts/hook-deny-default-baseline.txt"

# A hook can refuse when it exits 2, or when it names both a decision key and a
# quoted deny/block value. Requiring the key keeps a stray quoted "deny" (in a
# message or a docstring) from passing a warn-only hook. Measured 2026-12-21 on
# all 276 hooks: same verdicts as matching the quoted value alone.
EXIT_2 = re.compile(r"\bexit\(\s*2\s*\)")
DECISION_KEY = re.compile(r"""["'](?:permissionDecision|decision)["']""")
REFUSE_VALUE = re.compile(r"""["'](?:deny|block)["']""")
WHY_LINE = re.compile(r"^\s*Why not deny:\s*(\S.*)$", re.MULTILINE)
EVIDENCE = re.compile(r"#\d+|https?://")


def hook_files(repo):
    """Top-level hook scripts, excluding tests and private helpers."""
    return sorted(
        p for p in (repo / "hooks").glob("*.py")
        if not p.name.startswith(("test-", "_"))
    )


def module_docstring(source):
    """The module docstring, or "" when there is none or the file will not parse."""
    try:
        return ast.get_docstring(ast.parse(source)) or ""
    except SyntaxError:
        return ""


def has_stated_reason(source):
    """True when a `Why not deny:` line in the module docstring cites an issue, PR, or URL."""
    doc = module_docstring(source)
    return any(EVIDENCE.search(m.group(1)) for m in WHY_LINE.finditer(doc))


def can_refuse(source):
    """True when the hook exits 2, or sets a decision key to deny or block."""
    if EXIT_2.search(source):
        return True
    return bool(DECISION_KEY.search(source) and REFUSE_VALUE.search(source))


def passes(source):
    """True when the hook can refuse, or says with evidence why it cannot."""
    return can_refuse(source) or has_stated_reason(source)


def read_baseline(repo):
    """Hook names on the baseline, ignoring blank lines and comments."""
    path = repo / BASELINE_NAME
    if not path.exists():
        return set()
    lines = path.read_text(encoding="utf-8").splitlines()
    return {ln.strip() for ln in lines if ln.strip() and not ln.startswith("#")}


def check(repo):
    """Return (violations, stale baseline entries, hooks examined)."""
    hooks = hook_files(repo)
    baseline = read_baseline(repo)
    names = {p.name for p in hooks}
    violations, stale = [], []
    for path in hooks:
        ok = passes(path.read_text(encoding="utf-8"))
        if not ok and path.name not in baseline:
            violations.append(path.name)
        if ok and path.name in baseline:
            stale.append(path.name)
    stale += sorted(baseline - names)
    return violations, stale, len(hooks)


def main():
    violations, stale, examined = check(REPO)
    if examined == 0:
        print("::error::no hooks/*.py found; the check examined nothing")
        return 2
    for name in violations:
        print(
            f"::error file=hooks/{name}::{name} can only warn. "
            "Make it deny (with an override), or add a docstring line "
            "`Why not deny: <reason>` citing the evidence (#issue, PR or URL) "
            "that a deny would misfire. A neighbouring hook's shape is not a reason."
        )
    for name in stale:
        print(f"::error file={BASELINE_NAME}::stale baseline entry {name}; delete the line")
    print(f"Examined {examined} hooks: {len(violations)} violation(s), {len(stale)} stale.")
    return 1 if violations or stale else 0


if __name__ == "__main__":
    sys.exit(main())
