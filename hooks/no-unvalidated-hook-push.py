#!/usr/bin/env python3
"""PreToolUse guard: refuse the first push of a new hook before local validation passed.

ai-config#6320. `shared/workflow/hook-first-push.md` lists the checks a new hook
fails most often, and sessions still pushed first and learned of the miss from
CI: a literal curly quote in a regex twice, and a hook with no reviewer section
three times (ai-config#5686, #5707, #5807, #6319).
`warn-partial-validation-before-push.py` spoke up before the last of those
pushes and was passed over, since it only warns.

Denies a `git push` when all of these hold:

* the repository has `scripts/run-local-validation.py`;
* HEAD adds a `hooks/<name>.py` (not a `test-*` or `_*` file) that the remote
  default branch lacks;
* the server does not have the branch yet, so this is its first push; and
* the last clean run of `scripts/run-local-validation.py` in this worktree did
  not validate HEAD's exact content (`scripts/lib/validation_stamp.py`).

The runner writes that stamp only when every selected step passed and neither
`--only`, a custom `--skip` nor `--in-place` narrowed the run. The stamp is a
file rather than a reading of the transcript, because a project thread has no
transcript to read and a command's text does not say which content it checked.

LIMITS: it reads HEAD, so a push of another branch by name is judged by HEAD.
A later push of the branch is left to CI and to the warning hook.

ALLOW_UNVALIDATED_HOOK_PUSH=1 on the push overrides. Fails open on any parse or
git trouble.
"""
import json
import os
import re
import sys

try:
    _LIB = os.path.join(
        os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib")
    if _LIB not in sys.path:
        sys.path.insert(0, _LIB)
    import validation_stamp
    from sibling import load_sibling
    # The push detection, `cd` tracking and base lookup of the size guard.
    push = load_sibling(__file__, "no-oversized-pr-push.py")
except Exception as _exc:  # broken install: fail open and say so
    print(f"no-unvalidated-hook-push: cannot load its helpers ({_exc}); not checking",
          file=sys.stderr)
    push = None

ALLOW = re.compile(r"(?:^|[;&|\s])ALLOW_UNVALIDATED_HOOK_PUSH=1\b")
NEW_HOOK = re.compile(r"hooks/(?!test-|_)[^/]+\.py")
REASON = (
    "[hook: no-unvalidated-hook-push] This is the first push of a branch that adds {hooks}, and no "
    "clean local validation covers this exact commit (ai-config#6320). Commit, then run\n\n"
    "    python3 scripts/run-local-validation.py --changed --base {base}\n\n"
    "without --only, --skip or --in-place, fix what it reports, and push. An untracked file in the "
    "checkout also counts as content, so remove or commit it first. If a step cannot pass on this "
    "machine for a reason unrelated to the branch, prefix the push with "
    "ALLOW_UNVALIDATED_HOOK_PUSH=1 and name that step in your reply. "
    "See shared/workflow/hook-first-push.md."
)


def new_hooks(root, base):
    """The hooks that HEAD adds since it left `base`."""
    added = push.git(root, "diff", "--name-only", "--diff-filter=A", f"{base}...HEAD", "--", "hooks/")
    return [p for p in (added or "").splitlines() if NEW_HOOK.fullmatch(p)]


def on_server(root, branch):
    """True when the server has `branch`, or cannot be asked."""
    return push.git(root, "ls-remote", "--heads", "origin", f"refs/heads/{branch}") != ""


def decide(command, cwd):
    """The denial reason, or None to allow."""
    match = push.PUSH.search(command)
    if not match or ALLOW.search(command):
        return None
    where = push.push_dir(command, cwd) or match.group(1) or cwd
    root = push.git(where, "rev-parse", "--show-toplevel")
    if not root or not os.path.isfile(os.path.join(root, "scripts", "run-local-validation.py")):
        return None
    base = push.default_base(root)
    hooks = new_hooks(root, base) if base else []
    if not hooks or validation_stamp.covers_head(root):
        return None
    branch = push.git(root, "symbolic-ref", "--short", "-q", "HEAD")
    if not branch or on_server(root, branch):
        return None
    return REASON.format(hooks=", ".join(f"`{h}`" for h in hooks), base=base)


def main():
    if push is None:
        return 0
    try:
        data = json.load(sys.stdin)
        if data.get("tool_name") not in (None, "Bash"):
            return 0
        command = (data.get("tool_input") or {}).get("command") or ""
        reason = decide(command, data.get("cwd") or os.getcwd())
    except Exception as exc:
        print(f"no-unvalidated-hook-push: not checking ({exc})", file=sys.stderr)
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
