#!/usr/bin/env python3
"""PreToolUse guard: a push carries no rule, tool or edited copy that lives in one repository only.

Ezra, 2026-12-26 (pds#707): "is 'recording a rule in one repo only' not a
mistake you should be learning from", then "and same with the check?" and
"breadth also means generality". The page-free link rule of 2026-11-26 went
only into lds's CLAUDE.md, and its check only into lds's tools/, so pds's
CLAUDE.md went on asking for the page name and pds#707 wrote 58 links that way
(ai-config#7498).

no-standing-rule-outside-ai-config.py denies the same text in a Write or Edit
call. An edit made by a script passes it, and that is how the rule was written
into pds's CLAUDE.md that evening. This hook reads the branch's diff at
`git push`, so how the edit was made does not matter.

What counts, and the `repo-only:` way past, are in scripts/lib/one_repo.py.
A stacked branch is judged against the branch it is stacked on, which
no-oversized-pr-push.py finds.

This is an early warning, not the gate. It reads the commits at HEAD when the
command starts, so it misses a commit made by the same command, a push of
another branch, and a push spelled in a way no-oversized-pr-push.py does not
read (a quoted `git -C` path, `git -c ... push`). It is left simple on purpose:
the pull request check that ai-config#7498 asks for sees every route.

Fails open on any parse trouble, outside a repository, with no default branch,
and on any git error.
"""
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from one_repo import ADVICE, one_repo_findings  # noqa: E402
from sibling import load_sibling  # noqa: E402

SHOWN = 5
ALLOW_RX = re.compile(r"(?:^|[;&|(\s])ALLOW_ONE_REPO=1\s")


def message(found):
    """The denial text: each kind's advice, then where it was found."""
    parts = ["[hook: no-one-repo-push] This branch records something in one repository only."]
    for kind, advice in ADVICE.items():
        hits = [(path, line, text) for what, path, line, text in found if what == kind]
        if hits:
            parts.append(advice)
            parts += [f"  {path}:{line}: {text[:160]}".rstrip(": ") for path, line, text in hits[:SHOWN]]
            if len(hits) > SHOWN:
                parts.append(f"  and {len(hits) - SHOWN} more")
    parts.append("For a deliberate exception, start the command with ALLOW_ONE_REPO=1 and say why in the reply. "
                 "Rule: shared/workflow/global-by-default.md (ai-config#7498).")
    return "\n".join(parts)


def stack_parents(push, where, base):
    """[the branch this one is stacked on], or [] when it starts at the default branch."""
    branch = push.git(where, "rev-parse", "--abbrev-ref", "HEAD")
    if not branch or branch == "HEAD":
        return []
    try:
        pr = push.open_pr(where, branch)
    except (OSError, ValueError, subprocess.SubprocessError):
        pr = None  # no gh, or no answer: the remote branches can still name the parent
    try:
        return push.stacked_parents(where, branch, base, pr)
    except (OSError, ValueError, subprocess.SubprocessError):
        return []  # no parent found: the default branch stands


def decide(command, cwd):
    """The denial text, or None to allow."""
    push = load_sibling(__file__, "no-oversized-pr-push.py")
    match = push.PUSH.search(command) if push else None
    if not match:
        return None
    if ALLOW_RX.search(command):
        return None
    where = push.push_dir(command, cwd) or match.group(1) or cwd
    where = os.path.join(cwd or "", os.path.expanduser(where or ""))
    if not os.path.isdir(where):
        return None
    base = push.default_base(where)
    found = one_repo_findings(where, base) if base else []
    if not found:
        return None
    # A stacked branch also holds its parent's commits, which the parent's own push answered for.
    for parent in stack_parents(push, where, base):
        found = one_repo_findings(where, parent)
    return message(found) if found else None


def main():
    try:
        data = json.load(sys.stdin)
        if data.get("tool_name") not in (None, "Bash"):
            return 0
        command = (data.get("tool_input") or {}).get("command") or ""
        reason = decide(command, data.get("cwd") or os.getcwd())
    except Exception:
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
