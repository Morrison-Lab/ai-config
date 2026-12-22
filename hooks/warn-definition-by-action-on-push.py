#!/usr/bin/env python3
"""PreToolUse guard: warn before `git push` adds a definition that says what a term does.

## The incident

mcs#454 shipped `#def-function` as "A function f : A -> B assigns to each
element a in A exactly one element f(a) in B".
Ezra asked (2026-12-21): "that says what it does, not what it is?"
The fix (mcs#458) defines a function as a subset of A x B,
and moves "assigns" into a remark.
The rule now lives in `shared/writing/informal-definitions.md`,
"A definition says what the term is, not what it does".

## What it does

For each genuine `git push` in the command (the sibling
`no-push-without-self-review.py` decides what a push is), it lists the
`.qmd` files that HEAD changes against the base branch, reads each
at HEAD, and runs `action_predicates()` from `scripts/check-definition-divs.py`,
the function behind its `predicate` subcommand, on it.
It reads HEAD, not the refspec: a push of another branch is checked as the
current one, as the sibling push hooks do, which is the common case of
pushing the branch you are on. Only a definition div that the pushed commits touch is reported, so
existing content is never swept (AGENTS.md "No sweeps for new rules by
default").

## Why it warns rather than blocks

The check is a lexical heuristic: an action verb ("assigns", "maps",
"returns") before any copula in a noun definition's first sentence. A
definition of a process can legitimately say what it produces, so a hit is
a candidate for the author to read, not a finding.

Why not deny: ai-config#6975 measured hits in mcs, sds and mds, and found some are definitions of processes that may name what they produce.

Fails OPEN on any parse trouble, a non-git directory, an unresolvable base
ref, or a checker load error.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
_LIB = os.path.join(ROOT, "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from sibling import load_sibling
except ImportError as _exc:
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/sibling.py "
          f"({_exc}); running without its sibling hooks", file=sys.stderr)
    load_sibling = None

SHELL_TOOLS = ("Bash", "bash", "run_command", "execute_command", "terminal", "shell")
HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


# The warning text lives in hooks/messages/ (shared/coding/prose-in-files.md).
MESSAGE_FILE = os.path.join(os.path.dirname(os.path.realpath(__file__)), "messages",
                            "warn-definition-by-action-on-push.md")
MESSAGE_FALLBACK = ("This push adds definition divs that say what the term does, not what it is:\n\n"
                    "{listing}\n\nSee shared/writing/informal-definitions.md.")


def message() -> str:
    """The warning text, read from MESSAGE_FILE; MESSAGE_FALLBACK if it cannot be read."""
    try:
        with open(MESSAGE_FILE, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError as exc:
        print(f"warn-definition-by-action-on-push: cannot read {MESSAGE_FILE} ({exc}); using the short message",
              file=sys.stderr)
        return MESSAGE_FALLBACK


def _load_sibling():
    if load_sibling is None:
        return None
    try:
        return load_sibling(__file__, "no-push-without-self-review.py", "no_push_without_self_review")
    except Exception as exc:  # fail open, visibly
        print(f"{os.path.basename(__file__)}: cannot load no-push-without-self-review.py ({exc})", file=sys.stderr)
        return None


def _load_checker():
    path = os.path.join(ROOT, "scripts", "check-definition-divs.py")
    try:
        spec = importlib.util.spec_from_file_location("check_definition_divs", path)
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        sys.modules["check_definition_divs"] = module
        spec.loader.exec_module(module)
        return module
    except Exception as exc:  # fail open, visibly
        print(f"{os.path.basename(__file__)}: cannot load check-definition-divs.py ({exc})", file=sys.stderr)
        return None


_SIBLING = _load_sibling()
_CHECKER = _load_checker()


def _git(args: list[str], cwd: str, timeout: int = 5) -> str | None:
    try:
        res = subprocess.run(["git"] + args, capture_output=True, text=True, cwd=cwd, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    if res.returncode != 0:
        return None
    return res.stdout


def _base_ref(root: str) -> str | None:
    for candidate in ("origin/main", "origin/master", "main", "master"):
        if _git(["rev-parse", "--verify", "--quiet", candidate + "^{commit}"], cwd=root):
            return candidate
    return None


def added_lines(root: str, base: str) -> dict[str, set[int]]:
    """Map each .qmd path changed in base...HEAD to its added or changed line numbers at HEAD."""
    diff = _git(["diff", "-U0", "--no-color", "--diff-filter=AM", f"{base}...HEAD", "--", "*.qmd"],
                cwd=root, timeout=15)
    if diff is None:
        return {}
    result: dict[str, set[int]] = {}
    path = None
    for line in diff.splitlines():
        if line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else None
            continue
        match = HUNK_RE.match(line)
        if match and path:
            start = int(match.group(1))
            count = int(match.group(2)) if match.group(2) is not None else 1
            # A pure deletion ("+start,0") leaves no added line; count the
            # line it follows, so a div that only lost text is still checked.
            result.setdefault(path, set()).update(range(start, start + max(count, 1)))
    return result


def findings(root: str, base: str) -> list[str]:
    out: list[str] = []
    for path, lines in sorted(added_lines(root, base).items()):
        if not lines:
            continue
        text = _git(["show", f"HEAD:{path}"], cwd=root)
        if text is None:
            continue
        hits, _ = _CHECKER.action_predicates(text)
        for start, def_id, verb, end in hits:
            if any(start <= n <= end for n in lines):
                out.append(f"{path}:{start}: {def_id}: '{verb}' comes before 'is'")
    return out


def evaluate(command: str) -> tuple[str, str] | None:
    if _SIBLING is None or _CHECKER is None:
        return None
    try:
        pushes = list(_SIBLING.iter_pushes(command))
    except Exception:
        return None
    redirected = getattr(_SIBLING, "REDIRECTED", object())
    for _env, _rest, directory in pushes:
        if directory is redirected:
            continue
        root = _git(["rev-parse", "--show-toplevel"], cwd=directory or os.getcwd())
        if not root:
            continue
        root = root.strip()
        base = _base_ref(root)
        if not base:
            continue
        hits = findings(root, base)
        if hits:
            listing = "\n".join(f"  * {h}" for h in hits[:20])
            note = message().replace("{listing}", listing)
            summary = f"`git push` adds {len(hits)} definition(s) that say what a term does, not what it is."
            return note, summary
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception as exc:
        print(f"warn-definition-by-action-on-push: unreadable hook input ({exc})", file=sys.stderr)
        return 0
    if not isinstance(payload, dict) or payload.get("tool_name") not in SHELL_TOOLS:
        return 0
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return 0
    command = tool_input.get("command") or tool_input.get("CommandLine") or tool_input.get("cmd")
    if not isinstance(command, str) or not command.strip():
        return 0
    try:
        verdict = evaluate(command)
    except Exception as exc:
        print(f"warn-definition-by-action-on-push: evaluation failed ({exc})", file=sys.stderr)
        return 0
    if verdict is None:
        return 0
    note, summary = verdict
    out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": note}}
    if not os.environ.get("ANTIGRAVITY_AGENT"):
        out["systemMessage"] = summary
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
