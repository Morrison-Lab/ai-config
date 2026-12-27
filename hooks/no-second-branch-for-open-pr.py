#!/usr/bin/env python3
"""PreToolUse guard: deny a push that starts a second branch for work an open PR holds.

The incident (ai-config#6443): on 2026-12-03 an agent fixing Morrison-Lab/lds
PR 3582 typed `git push origin HEAD:claude/variance-as-example`, while the PR's
branch was `claude/project-thread-wemuuw-variance-as-example`. The push made a
new remote branch, the fix never reached the PR, and the cloud proxy refuses to
delete a remote branch, so the stray one stayed.

DENIES a `git push <remote> <src>:<dst>` when all of these hold:

- `<dst>` is not on the remote yet, and is not the source branch's own name
  (`feat:feat` is how a new or stacked branch is normally pushed);
- the commits come from another remote branch: the source branch tracks it, or,
  when the source tracks nothing, that branch's tip is inside what is pushed and
  is not yet in the default branch;
- that other branch has an open pull request.

The message names the pull request's branch and the push that updates it.

Only a refspec with an explicit `src:dst` is read. `git push` and
`git push origin feat` cannot misspell a destination.

Bypass: prefix the push with `ALLOW_NEW_PR_BRANCH=1`, as for a stacked branch
whose local name differs from its remote one.

Fails open when the payload, the repository, the remote or GitHub cannot be
read: a push must not be wedged on a guess.
"""
import json
import os
import re
import subprocess
import sys

_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                    "scripts", "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
try:
    from sibling import load_sibling
except ImportError as _exc:
    print(f"{os.path.basename(__file__)}: cannot load scripts/lib/sibling.py "
          f"({_exc}); running without its sibling hooks", file=sys.stderr)
    load_sibling = None

SHELL_TOOLS = ("Bash", "bash", "run_command", "execute_command", "terminal", "shell")
BYPASS = "ALLOW_NEW_PR_BRANCH"
# Stands in for GitHub in the tests: {"<branch>": <PR number>}.
FAKE_PRS = "NO_SECOND_BRANCH_PRS_JSON"
# Each candidate costs one GitHub call, and the hook has 40 seconds in all.
MAX_CANDIDATES = 2
GIT_VALUE_OPTIONS = ("-C", "-c", "--git-dir", "--work-tree", "--namespace")
PUSH_VALUE_OPTIONS = ("--repo", "-o", "--push-option", "--receive-pack", "--exec")

# `no-push-without-self-review.py`, whose `iter_pushes` decides what a push is.
_SIBLING = (load_sibling(__file__, "no-push-without-self-review.py", "no_push_without_self_review")
            if load_sibling else None)
if _SIBLING is None:
    print(f"{os.path.basename(__file__)}: cannot load "
          "no-push-without-self-review.py; not gating", file=sys.stderr)


def run(args, directory, timeout=8):
    """The command's output, or None when it fails."""
    result = subprocess.run(args, cwd=directory, capture_output=True, encoding="utf-8",
                            errors="replace", timeout=timeout)
    return result.stdout.strip() if result.returncode == 0 else None


def git(directory, *args):
    return run(["git", *args], directory)


def push_words(argv):
    """The remote and refspec words of a push, with every option dropped.

    The first word is always the remote. Git reads it so even after `--repo=<url>`,
    and reads `HEAD:dst` alone as an address, so neither form can push a branch."""
    args = list(argv or [])
    i = 1 if args[:1] == ["git"] else 0
    while i < len(args) and args[i] != "push":
        i += 2 if args[i] in GIT_VALUE_OPTIONS else 1
    words, skip = [], False
    for arg in args[i + 1:]:
        if skip:
            skip = False
        elif arg in PUSH_VALUE_OPTIONS:
            skip = True
        elif not arg.startswith("-"):
            words.append(arg)
    return words


def branch_refspecs(argv):
    """Yield (remote, src, dst) for each `src:dst` word that names a destination branch."""
    words = push_words(argv)
    for word in words[1:]:
        src, colon, dst = word.lstrip("+").partition(":")
        dst = dst.removeprefix("refs/heads/")
        # `:dst` deletes, `refs/tags/...` is no branch, and an unexpanded variable names nothing.
        if colon and src and dst and not dst.startswith("refs/") and not re.search(r"[$`*]", word):
            yield words[0], src.removeprefix("refs/heads/"), dst


def default_branch(directory, remote):
    head = git(directory, "rev-parse", "--abbrev-ref", f"{remote}/HEAD") or ""
    if head.startswith(f"{remote}/"):
        return head[len(remote) + 1:]
    for name in ("main", "master"):
        if git(directory, "rev-parse", "--verify", "-q", f"refs/remotes/{remote}/{name}"):
            return name
    return "main"


def source_branches(directory, remote, src, default):
    """Remote branches the pushed commits come from, the default branch left out."""
    local = git(directory, "symbolic-ref", "--short", "-q", "HEAD") if src in ("HEAD", "@") else src
    upstream = local and git(directory, "for-each-ref", "--format=%(upstream)", f"refs/heads/{local}")
    prefix = f"refs/remotes/{remote}/"
    if upstream:
        name = upstream.removeprefix(prefix)
        return [] if name in (upstream, default) else [name]
    merged = git(directory, "for-each-ref", "--sort=-committerdate", "--format=%(refname)",
                 f"--merged={src}", f"--no-merged={prefix}{default}", prefix)
    names = [ref.removeprefix(prefix) for ref in (merged or "").splitlines()]
    return [name for name in names if name not in ("HEAD", default)][:MAX_CANDIDATES]


def open_pr_number(directory, remote, branch):
    """The number of the open pull request whose head is `branch`, or None."""
    fake = os.environ.get(FAKE_PRS)
    if fake is not None:
        return json.loads(fake).get(branch)
    url = git(directory, "remote", "get-url", remote) or ""
    match = re.search(r"github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?/?$", url)
    if not match:
        return None
    owner, repo = match.groups()
    answer = run(["gh", "api", f"repos/{owner}/{repo}/pulls?state=open&head={owner}:{branch}"],
                 directory, timeout=10)
    pulls = json.loads(answer or "[]")
    return pulls[0]["number"] if pulls else None


def refusal(directory, remote, src, dst):
    """The refusal for one refspec, or None."""
    local = git(directory, "symbolic-ref", "--short", "-q", "HEAD") if src in ("HEAD", "@") else src
    default = default_branch(directory, remote)
    if dst in (local, default):
        return None
    candidates = [b for b in source_branches(directory, remote, src, default) if b != dst]
    # An empty answer means the branch is new; None means the remote did not answer.
    if not candidates or git(directory, "ls-remote", "--heads", remote, f"refs/heads/{dst}") != "":
        return None
    for branch in candidates:
        number = open_pr_number(directory, remote, branch)
        if number:
            return (f"`{dst}` is not on {remote}, and these commits come from `{branch}`, the "
                    f"branch of open pull request #{number}. This push would start a second branch "
                    f"and leave the pull request unchanged. To update it, run "
                    f"`git push {remote} {src}:{branch}`. For a new or stacked branch on purpose, "
                    f"prefix the push with {BYPASS}=1 (ai-config#6443).")
    return None


def evaluate(command, cwd):
    """The refusal for the first push in `command` that starts a second branch, or None."""
    for env, argv, directory in _SIBLING.iter_pushes(command):
        if f"{BYPASS}=1" in env:
            continue
        # iter_pushes yields a marker object, not a path, for a push it cannot place.
        where = os.path.join(cwd, directory or "") if isinstance(directory, (str, type(None))) else ""
        if not os.path.isdir(where):
            print(f"no-second-branch-for-open-pr: cannot tell which checkout {directory!r} is",
                  file=sys.stderr)
            continue
        for remote, src, dst in branch_refspecs(argv):
            reason = refusal(where, remote, src, dst)
            if reason:
                return reason
    return None


def main():
    try:
        payload = json.load(sys.stdin)
        tool_input = payload.get("tool_input") or {}
        command = tool_input.get("command") or tool_input.get("CommandLine") or ""
        if payload.get("tool_name") not in SHELL_TOOLS or "push" not in command or _SIBLING is None:
            return 0
        reason = evaluate(command, payload.get("cwd") or os.getcwd())
    except (AttributeError, KeyError, OSError, TypeError, ValueError,
            subprocess.SubprocessError) as exc:
        print(f"no-second-branch-for-open-pr: not checked ({exc})", file=sys.stderr)
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
