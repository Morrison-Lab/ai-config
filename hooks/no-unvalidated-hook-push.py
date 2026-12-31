#!/usr/bin/env python3
"""PreToolUse guard: refuse a push that local validation failed, or a new hook it never passed.

ai-config#6320. `shared/workflow/hook-first-push.md` lists the checks a new hook
fails most often, and sessions still pushed first and learned of the miss from
CI: a literal curly quote in a regex twice, and a hook with no reviewer section
three times (ai-config#5686, #5707, #5807, #6319).
`warn-partial-validation-before-push.py` spoke up before the last of those
pushes and was passed over, since it only warns.

Denies a `git push` in a repository that has `scripts/run-local-validation.py`
when a step of that script failed on HEAD's exact content in this worktree and
has not passed on it since (ai-config#7783). A thread once read the exit code
of a trailing `echo` as the run's, and pushed a commit the run had failed. A
commit made after the failure is new content, so it is left to the warning hook.

Also denies a `git push` when all of these hold:

* the repository has `scripts/run-local-validation.py`;
* HEAD adds a `hooks/<name>.py` (not a `test-*` or `_*` file) that the remote
  default branch lacks;
* the server does not have the branch yet, so this is its first push (the branch
  is the one named when the whole command is `git push origin src:dst` or `git
  push origin branch` and sends HEAD's commit, and the current branch otherwise
  or when the name is the default branch); and
* the last clean run of `scripts/run-local-validation.py` in this worktree did
  not validate HEAD's exact content (`scripts/lib/validation_stamp.py`).

The runner writes that stamp only when every selected step passed and neither
`--only`, a custom `--skip` nor `--in-place` narrowed the run. The stamp is a
file rather than a reading of the transcript, because a project thread has no
transcript to read and a command's text does not say which content it checked.

LIMITS: it reads HEAD, so a push of another branch by name is judged by HEAD.
From a branch the server has, a first push of a new name passes when the
command holds anything more: a second push, another option (`--force`,
`+src:dst`), several refspecs or another remote. That is accepted on purpose
(ai-config#7850): no parser can list every such command, denying them all would
refuse ordinary later pushes such as `git push | tail`, and CI runs the same
checks on what gets through.
A push that only deletes a branch is judged by HEAD too. A run or a commit
earlier in the push's own command has not happened when this hook reads the
record. A run killed before its summary records no failure.
A later push with no failure on record is left to CI and to the warning hook.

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
# `git push origin src` or `git push origin src:dst`, with an optional `-C <dir>`
# and `-u`; the groups are `src` and `dst`.
NAMED_PUSH = re.compile(r"""
    git\ (?:-C\ [\w./-]+\ )?push\ (?:-u\ )?origin
    \ ([\w./-]+) (?: : (?:refs/heads/)? (?!refs/) ([\w./-]+) )?
""", re.VERBOSE)
# The deny text lives in hooks/messages/ (shared/coding/prose-in-files.md).
MESSAGES = os.path.join(os.path.dirname(os.path.realpath(__file__)), "messages")


def message(name, **fields):
    """The deny text in hooks/messages/<name>, filled in."""
    with open(os.path.join(MESSAGES, name), encoding="utf-8") as fh:
        return fh.read().rstrip("\n").format(**fields)


def new_hooks(root, base):
    """The hooks that HEAD adds since it left `base`."""
    added = push.git(root, "diff", "--name-only", "--diff-filter=A", f"{base}...HEAD", "--", "hooks/")
    return [p for p in (added or "").splitlines() if NEW_HOOK.fullmatch(p)]


def on_server(root, branch):
    """True when the server has `branch`, or cannot be asked."""
    return push.git(root, "ls-remote", "--heads", "origin", f"refs/heads/{branch}") != ""


def pushed_branch(command, root, base):
    """The remote branch the push starts or updates, or None on a detached HEAD.

    NAMED_PUSH must match the whole command. Any longer command is judged by the
    current branch, since a second push can hide in it in more ways than a
    parser can list.
    """
    named = NAMED_PUSH.fullmatch(command.strip())
    if named and f"origin/{named[2] or named[1]}" != base:
        # A bare name may be HEAD or a tag, so it must be a local branch.
        source = named[1] if named[2] else f"refs/heads/{named[1]}"
        commit = push.git(root, "rev-parse", "-q", "--verify", f"{source}^{{commit}}")
        if commit and commit == push.git(root, "rev-parse", "HEAD"):
            return named[2] or named[1]
    return push.git(root, "symbolic-ref", "--short", "-q", "HEAD")


def decide(command, cwd):
    """The denial reason, or None to allow."""
    match = push.PUSH.search(command)
    if not match or ALLOW.search(command):
        return None
    where = push.push_dir(command, cwd) or match.group(1) or cwd
    root = push.git(where, "rev-parse", "--show-toplevel")
    if not root or not os.path.isfile(os.path.join(root, "scripts", "run-local-validation.py")):
        return None
    failed = validation_stamp.failed_steps_at_head(root)
    if failed:
        return message("no-unvalidated-hook-push-failed.md", steps="\n".join(f"- {s}" for s in failed))
    base = push.default_base(root)
    hooks = new_hooks(root, base) if base else []
    if not hooks or validation_stamp.covers_head(root):
        return None
    branch = pushed_branch(command, root, base)
    if not branch or on_server(root, branch):
        return None
    return message("no-unvalidated-hook-push.md", hooks=", ".join(f"`{h}`" for h in hooks), base=base)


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
