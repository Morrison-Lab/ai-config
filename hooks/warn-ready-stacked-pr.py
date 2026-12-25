#!/usr/bin/env python3
"""PreToolUse warn: a stacked PR is opened ready for review instead of as a draft.

Rule: `shared/workflow/surface-merge-order.md` (ai-config#7106, #7111).
A PR whose base is another PR's branch can be merged into that branch after it
has already merged, and its commits then never reach the default branch
(mds#928, 2026-11-30).

It fires on `gh pr create|new`, `gh api repos/O/R/pulls` and
`mcp__github__create_pull_request` when the call names a `base` other than
`main`, `master` or the default branch of the checkout it runs in, and does not
ask for a draft.

Why not deny: the rule lets an agent that merges the whole stack itself leave the PR ready (ai-config#7111), and no call shows who will merge.

Deliberate limits:
  - The hook makes no network call, so a base in another repository whose
    default branch is neither `main` nor `master` is warned about too. The
    message says when to ignore it.
  - A base held in a shell variable, sent in an `--input` file, or used through
    xargs or curl is not read.
  - A later change of base (`gh pr edit --base`) is not seen.
  - Fails open on any parse trouble.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts", "lib"))
from pr_create import created_pr_targets  # noqa: E402

USUAL_DEFAULTS = ("main", "master")

# The warning's text lives in hooks/messages/ (shared/coding/prose-in-files.md).
MESSAGE = os.path.join(HERE, "messages", "warn-ready-stacked-pr.md")


def default_branch(directory):
    """The default branch recorded in the checkout at DIRECTORY, or None."""
    if not directory or not os.path.isdir(directory):
        return None
    out = subprocess.run(
        ["git", "-C", directory, "symbolic-ref", "--short", "refs/remotes/origin/HEAD"],
        capture_output=True, encoding="utf-8", timeout=5)
    return out.stdout.strip().partition("/")[2] or None


def stacked_base(payload):
    """The base of the first ready PR this call opens on a non-default branch, or None."""
    bases = [base.strip().removeprefix("refs/heads/")
             for base, draft in created_pr_targets(payload.get("tool_name"), payload.get("tool_input"))
             if isinstance(base, str) and base.strip() and not draft]
    bases = [b for b in bases if b not in USUAL_DEFAULTS and "$" not in b and "`" not in b]
    if not bases:
        return None
    default = default_branch(payload.get("cwd"))
    return next((b for b in bases if b != default), None)


def warning(base):
    """The warning about a PR opened against BASE."""
    with open(MESSAGE, encoding="utf-8") as handle:
        return handle.read().replace("{base}", base).strip()


def main():
    try:
        payload = json.load(sys.stdin)
        base = stacked_base(payload) if isinstance(payload, dict) else None
        note = warning(base) if base else None
    except Exception as exc:  # fail open: a warning must never stop a PR
        print(f"warn-ready-stacked-pr: not checked ({exc})", file=sys.stderr)
        return 0
    if note:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "additionalContext": note}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
