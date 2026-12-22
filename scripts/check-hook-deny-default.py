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
line).
This script does not see the baseline's history, so a reviewer rejects any
diff that adds a line to it; the check enforces only the removal half.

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
# message) from passing a warn-only hook, and reading both from the code's
# string constants, not the raw text, keeps a docstring that names them from
# passing one either. A hook that calls a shared helper which refuses (such as
# agent_notice.stop_notice, which blocks a Stop once per turn) can refuse too;
# the helpers are derived from scripts/lib. Measured 2026-12-21 on all 276
# hooks: 22 baselined Stop hooks block through stop_notice, so they left the
# baseline, and no hook changed verdict otherwise.
EXIT_2 = re.compile(r"\bexit\(\s*2\s*\)")
DECISION_KEY = re.compile(r"""["'](?:permissionDecision|decision)["']""")
REFUSE_VALUE = re.compile(r"""["'](?:deny|block)["']""")
DECISION_KEYS = {"permissionDecision", "decision"}
REFUSE_VALUES = {"deny", "block"}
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


def code_strings(source):
    """Exact string constants in the hook's code, leaving docstrings out.

    A docstring that mentions the decision key and "deny" (as one documenting
    why the hook only warns would) is prose, not code, so it must not count.
    Returns None when the file will not parse.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                docstrings.add(id(body[0].value))
    return {
        node.value for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
        and id(node) not in docstrings
    }


def refuses(strings):
    """True when a set of string constants holds a decision key and a deny or block value."""
    return bool(strings & DECISION_KEYS and strings & REFUSE_VALUES)


def refusing_helpers(repo):
    """Names of shared helpers in scripts/lib that can emit a refusal.

    A hook that calls one (such as agent_notice.stop_notice) can refuse though
    its own code holds neither the key nor the value. Derived from the helpers'
    code, so a new refusing helper needs no edit here.
    """
    names = set()
    for path in sorted((repo / "scripts" / "lib").glob("*.py")):
        if path.name.endswith("_test_support.py") or path.name.startswith("test_"):
            # Test fixtures build refusal payloads to assert on; they are not
            # helpers a hook calls, and their names (blocked, has_warning)
            # would credit any hook that happens to call a same-named function.
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if refuses(code_strings(ast.unparse(node)) or set()):
                    names.add(node.name)
    return names


def called_names(source):
    """Names of the functions the hook calls, or an empty set when it will not parse."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name):
                names.add(func.id)
            elif isinstance(func, ast.Attribute):
                names.add(func.attr)
    return names


def exits_2(source):
    """True when the hook's code calls exit(2), sys.exit(2), os._exit(2), or
    raises SystemExit(2).

    Read from the parsed code, so `exit(2)` in a comment, docstring, or message
    string does not count. Falls back to the text match when the file will not
    parse.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return bool(EXIT_2.search(source))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        func = node.func
        name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
        arg = node.args[0]
        if name in {"exit", "_exit", "SystemExit"} and isinstance(arg, ast.Constant) and arg.value == 2:
            return True
    return False


def can_refuse(source, helpers=frozenset()):
    """True when the hook exits 2, holds a decision key and a deny or block value,
    or calls a shared helper that can refuse."""
    if exits_2(source):
        return True
    strings = code_strings(source)
    if strings is None:
        # Unparsable: fall back to the text match rather than guess a verdict.
        return bool(DECISION_KEY.search(source) and REFUSE_VALUE.search(source))
    return refuses(strings) or bool(called_names(source) & helpers)


def passes(source, helpers=frozenset()):
    """True when the hook can refuse, or says with evidence why it cannot."""
    return can_refuse(source, helpers) or has_stated_reason(source)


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
    helpers = frozenset(refusing_helpers(repo))
    violations, stale = [], []
    for path in hooks:
        ok = passes(path.read_text(encoding="utf-8"), helpers)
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
