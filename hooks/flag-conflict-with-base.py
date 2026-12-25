#!/usr/bin/env python3
"""PreToolUse guard: a `git push` whose branch conflicts with the default
branch, where the conflict may be a silent REVERSION of a merged sibling PR.

## The incident

`ucdavis/bcs#913`, 2026-09-03. A branch was cut from `main` at 19:23:33Z and
an early edit reflowed a paragraph in `vignettes/articles/simulation.qmd`.
That paragraph was also the subject of `ucdavis/bcs#908`, which the session
had inspected at the start, seen was open, and deliberately DEFERRED TO on
that exact sentence.

#908 merged at 23:55:21Z -- four and a half hours later, mid-session -- as
commit `f36b0c2f`, replacing "known exactly by construction" with a Monte
Carlo standard-error bound. The session's later commits kept editing the
pre-#908 paragraph, so the branch ended up proposing to put back the sentence
#908 had deliberately removed. An adversarial reviewer found it. This command
would have found it first:

    git merge-tree --write-tree origin/main HEAD

## Why the existing guards do not cover this

`no-clobbering-push.py` runs on the same event and asks a genuinely different
question: has the REMOTE BRANCH moved under me. That is a different ref and a
different collision -- it reads `refs/heads/<pushed-branch>` on the remote,
never the base -- so a branch nobody else has touched passes it while
diverging arbitrarily far from `main`.

`shared/workflow/sync-with-main.md`'s opening rule does look at the base, and
frames a moved `main` as STALENESS: a branch falling behind, whose cost is a
merge you owe later. That framing is what makes the warning skippable. The
cost here is not a merge; it is someone else's fix, deleted, in text that
reads as intentional -- a re-added sentence is indistinguishable from a
sentence you meant to write.

## Why it warns rather than blocks

A conflict with the base is frequently legitimate: two branches editing one
region on purpose, a rename, a deliberate revert. Nothing in the command or
the tree says which, and this hook cannot tell a reversion from a genuine
disagreement -- only the author can. Per README's "A hook that misfires is
worse than a missing one", it only ever ADDS context: `additionalContext` and
a `systemMessage`, never `permissionDecision`.

## Why it reads the remote, and why it moves no ref

`merge-tree` against an unfetched `origin/<base>` compares the push to the
`main` you cloned and reports clean, which is `batch-merge-and-resolve.md`'s
detector-that-never-ran: a clean result and a check that never saw the new
commits are the same output. So the hook has to ask the remote.

An ordinary fetch would do harm, though. A `--force-with-lease` compares the
remote branch with its remote-tracking ref, so a fetch that refreshes that ref
satisfies the lease over commits nobody has looked at
(`shared/workflow/check-before-pushing.md`). Fetching only the base is not
enough: `git push --force-with-lease origin HEAD:main` from a feature branch
leases the base itself.

So the hook reads the base's tip with `git ls-remote`, which writes nothing,
and downloads that commit only when it is missing, with a fetch that writes no
ref at all: an empty `--refmap=` turns off git's opportunistic update of
`refs/remotes/<remote>/<base>`, and `--no-write-fetch-head` leaves `FETCH_HEAD`
alone. Measured on git 2.43.0: the tracking ref stayed where it was, and the
lease was still rejected as stale. An older git that lacks either option fails
the fetch, and the hook falls back to the tracking ref as it stands.

No git call here may stop at a terminal prompt for a password: git's prompt is
turned off and OpenSSH's `ssh` runs in batch mode. (Another ssh program, such as
PuTTY's `plink`, is run as configured and may still ask.) That covers `merge-tree` too, which can
download missing files in a partial clone. An askpass program the user has set
up may still open its own window, as it would for the push that follows.

## The match condition

  M1  the tool is `Bash` and the command contains a real `git push` simple
      command, as decided by `no-push-without-self-review.py`'s `iter_pushes`
      -- the same reuse `warn-new-line-breaks-on-push.py` makes, so all three
      guards agree on what counts as a push
  M2  the push's own repository resolves (its `-C`, or the directory a
      `cd`/`pushd` put it in); a `REDIRECTED` push is skipped, since the
      sibling could not say which repository it targets
  M3  a default branch resolves for that repository, from the repository
      itself -- `refs/remotes/origin/HEAD` first, never `origin/main` by
      assumption; `memories/preferences.md` records a measured
      `fatal: invalid reference: origin/main` on a repo whose default is
      named otherwise
  M3b the pushed commit is read off the refspec (`<branch>`, `<src>:<dst>`,
      or HEAD when none is given, or when the branch is a shell variable or
      substitution this hook cannot expand). Skipped: tags, a deletion, a wildcard,
      and `--all`, `--branches` or `--mirror`, which name no one branch
  M4  the destination is not the base branch itself. This half is
      load-bearing: without it, pushing the base warns about its own
      divergence.
  M4b the pushed commit is not already at or behind the base. This half is a
      pure short-circuit and guards no correctness case. When it is an
      ancestor of the base, the merge base IS it, so one side of the
      three-way diff is empty by construction and `merge-tree` cannot
      report a conflict whatever the content. Removing it changes no
      verdict, only the cost of a subprocess carrying a 20s timeout.
  M5  `git merge-tree --write-tree <base tip> <pushed>` exits 1, whose
      status IS the signal for this form. The legacy three-argument form
      always exits 0, which is why it is not used here

Fails OPEN on any parse trouble, outside a git repository, when `git` is
unreachable, and on any timeout -- consistent with every other guard here.
All its git calls together stop after `BUDGET_SECONDS`, below the timeout
`hooks.json` gives it, so a command holding many pushes cannot outlast it.

`ALLOW_BASE_CONFLICT=1` is not offered: the hook never blocks, so there is
nothing to override.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import time

# Test seam: pin the base branch name instead of resolving it. Tests set this
# so a fixture repository need not carry a `refs/remotes/origin/HEAD`.
BASE_REF_ENV = "BASE_CONFLICT_BASE_REF"
# Test seam: skip the remote read. Fixtures use local path remotes, so the
# real one runs offline in the suite by default; this exists for the failure
# path, which has to be reachable without breaking the network.
NO_FETCH_ENV = "BASE_CONFLICT_NO_FETCH"

# `git merge-tree`'s conflict lines, e.g.
#   CONFLICT (content): Merge conflict in vignettes/articles/simulation.qmd
RX_CONFLICT = re.compile(r"^CONFLICT \(([^)]+)\): (.*)$", re.M)

MAX_PATHS_SHOWN = 10

# Shared by every git call of one run; `hooks.json` allows 50 seconds.
BUDGET_SECONDS = 40
_deadline = None
# The no-prompt environment for the repository being checked; None inherits.
_env = None

# Push modes that send many refs and name no one branch to check.
_MANY_REFS = {"--all", "--branches", "--mirror"}

# Only consulted after `refs/remotes/origin/HEAD` fails, and each candidate is
# verified to exist before it is used -- so this is a fallback, not a default.
FALLBACK_BASES = ("main", "master", "trunk", "develop", "devel")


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


def _load_sibling():
    """`no-push-without-self-review.py`, whose `iter_pushes` decides what a
    push is, or None (scripts/lib/sibling.py)."""
    if load_sibling is None:
        return None
    return load_sibling(__file__, "no-push-without-self-review.py", "no_push_without_self_review")


_SIBLING = _load_sibling()

# Marks `--repo` having been seen, so its VALUE is the next token.
_NEXT = object()


def _git(args, cwd=None, timeout=10):
    """Run git; `(returncode, stdout)`, or `None` when it could not run."""
    if _deadline is not None:
        timeout = min(timeout, _deadline - time.monotonic())
        if timeout <= 0:
            return None
    try:
        res = subprocess.run(["git"] + args, capture_output=True, text=True,
                             encoding="utf-8", errors="replace",
                             stdin=subprocess.DEVNULL,
                             cwd=cwd, timeout=timeout, env=_env)
    except (OSError, subprocess.SubprocessError):
        return None
    return res.returncode, res.stdout


def _git_ok(args, cwd=None, timeout=10):
    """Stripped stdout on success, else None."""
    got = _git(args, cwd=cwd, timeout=timeout)
    if got is None or got[0] != 0:
        return None
    return got[1].strip()


def _is_branch(name, git_root):
    return _git_ok(["rev-parse", "--verify", "--quiet", f"refs/heads/{name}"],
                   cwd=git_root) is not None


def _git_root(directory):
    return _git_ok(["rev-parse", "--show-toplevel"], cwd=directory) or None


# `git push` options that consume the NEXT token, so that token is a value
# rather than the positional remote. `--repo` is handled separately because
# its value IS the remote.
# Long options whose value is a SEPARATE token. git's parse-options accepts
# the space form for any option with a REQUIRED argument, even where the
# manual shows only `--opt=<value>`; an option with an OPTIONAL argument
# (`--force-with-lease`, `--signed`) takes `=` alone and must stay out of this
# set, or it swallows the remote. `--force-if-includes` stays out for a
# stronger reason: it is `--[no-]force-if-includes`, a pure boolean with no
# `=` form at all.
_PUSH_VALUE_OPTS = {
    "--push-option", "--receive-pack", "--exec", "--recurse-submodules",
}

# Short options whose value is a separate token when the letter ends a
# cluster. `-o` is git push's only one.
_SHORT_VALUE_OPTS = "o"


def push_positionals(argv):
    """`(positionals, repo_opt)` of a `git push`: the remote and refspecs, and
    the value of `--repo` or None. `push_remote` documents the grammar."""
    tokens = list(argv)
    while tokens and tokens[0] != "push":
        tokens.pop(0)
    if tokens:
        tokens.pop(0)  # drop `push` itself

    repo_opt = None
    positionals = []
    skip = False
    for tok in tokens:
        if skip:
            skip = False
            continue
        if tok == "--":
            continue
        if tok.startswith("--repo="):
            repo_opt = tok[len("--repo="):]
            continue
        if tok == "--repo":
            repo_opt = _NEXT
            continue
        if repo_opt is _NEXT:
            repo_opt = tok
            continue
        if tok in _PUSH_VALUE_OPTS:
            skip = True
            continue
        if tok.startswith("--"):
            continue
        if tok.startswith("-") and len(tok) > 1:
            # A short-option CLUSTER. git accepts `-fo ci.skip` exactly as
            # `-f -o ci.skip`, so an exact-token test against `-o` misses it
            # and then reads `ci.skip` as the remote -- which resolves to no
            # base and makes the guard skip in silence. Walk the letters: a
            # value-taking one consumes the REST of the cluster when more
            # follows it, and the NEXT token when it ends the cluster.
            letters = tok[1:]
            for i, ch in enumerate(letters):
                if ch in _SHORT_VALUE_OPTS:
                    if i == len(letters) - 1:
                        skip = True
                    break
            continue
        if tok.startswith("-"):
            continue
        positionals.append(tok)
    return positionals, (None if repo_opt is _NEXT else repo_opt)


def push_remote(argv, cwd):
    """The remote a `git push` actually targets, defaulting to `origin`.

    The first positional after `push` is the remote; failing that `--repo <r>`
    names it; failing that the checked-out branch's configured remote; failing
    that `origin`.

    `no-clobbering-push.py`'s `_target` resolves the remote in the same order.

    Hard-coding `origin` was the earlier behaviour and is wrong in two ways at
    once. Where no `origin` exists the guard finds no base and skips silently,
    and in a fork-style checkout carrying both remotes it compares against a
    base the push was never aimed at. Either way the answer is about a branch
    nobody is pushing.

    `argv` is the token list `iter_pushes` yields, `git push ...` included, so
    this walks past the leading `git`, any pre-command git options, and `push`
    itself before reading positionals.

    Two argument-grammar details decide this, and getting either wrong makes
    the guard resolve a remote that does not exist and then skip in silence.

    An option with a REQUIRED argument accepts the space form even where the
    manual shows only `--opt=<value>`, so `--recurse-submodules on-demand`
    consumes its value. An option with an OPTIONAL argument does not:
    measured on git 2.50.1, `git push --force-with-lease origin feat/x`
    targets `origin`, so listing `--force-with-lease` here made this resolve
    `feat/x`. `--signed` is the same shape. A pure boolean such as
    `--[no-]force-if-includes` takes no value in any form and is a third
    case rather than a variant of the second.

    A short option may also arrive in a CLUSTER. `-fo ci.skip` is `-f -o
    ci.skip`, so an exact-token test against `-o` misses it and reads
    `ci.skip` as the remote.
    """
    positionals, repo_opt = push_positionals(argv)

    # The POSITIONAL wins over `--repo`. git's own manual is explicit:
    # "--repo=<repository> ... This option is equivalent to the <repository>
    # argument. If both are specified, the command-line argument takes
    # precedence." So `git push --repo=upstream origin main` targets `origin`.
    if positionals:
        return positionals[0]
    if repo_opt:
        return repo_opt

    head = _git_ok(["rev-parse", "--abbrev-ref", "HEAD"], cwd=cwd)
    if head and head != "HEAD":
        configured = _git_ok(["config", "--get", f"branch.{head}.remote"],
                             cwd=cwd)
        if configured:
            return configured
    return "origin"


def resolve_base_branch(git_root, remote="origin"):
    """The repository's default branch NAME, or None.

    Resolved from the repository rather than assumed. `origin/main` is only
    ever reached through `FALLBACK_BASES`, and only after being verified to
    exist -- the assumption this ordering exists to avoid is the measured
    `fatal: invalid reference: origin/main` on a repo whose default is not
    named `main`.
    """
    pinned = os.environ.get(BASE_REF_ENV, "").strip()
    if pinned:
        return pinned

    prefix = f"{remote}/"
    head = _git_ok(["symbolic-ref", "--short", f"refs/remotes/{remote}/HEAD"],
                   cwd=git_root)
    if head:
        return head[len(prefix):] if head.startswith(prefix) else head

    for name in FALLBACK_BASES:
        if _git_ok(["rev-parse", "--verify", "--quiet",
                    f"refs/remotes/{remote}/{name}^{{commit}}"], cwd=git_root):
            return name
    return None


def _current_branch(git_root):
    name = _git_ok(["rev-parse", "--abbrev-ref", "HEAD"], cwd=git_root)
    return None if not name or name == "HEAD" else name


def _unexpanded(source):
    """Whether the shell has yet to expand part of this refspec source."""
    return "$" in source or "`" in source


def pushed_refs(argv, git_root):
    """`[(source, destination branch)]` for each branch a push updates.

    The destination is None for a detached HEAD pushed with no refspec."""
    if _MANY_REFS.intersection(argv):
        return []
    current = _current_branch(git_root)
    specs = push_positionals(argv)[0][1:]
    if not specs:
        # `--tags` alone sends only tags.
        return [] if "--tags" in argv else [("HEAD", current)]
    found = []
    after_tag = False
    for spec in specs:
        if after_tag or spec == "tag":
            after_tag = not after_tag  # `tag <name>` is one refspec in two words
            continue
        source, colon, target = spec.lstrip("+").partition(":")
        if not source or "*" in source:
            continue  # a deletion, `:` (matching branches), or a wildcard
        if source.startswith(("refs/tags/", "v$", "v`")):
            continue  # a tag, even one such as `"v$VERSION"`
        # `"$BRANCH"` is almost always the branch checked out.
        is_head = source in ("HEAD", "@") or _unexpanded(source)
        if not colon:
            target = current if is_head else source
            if not is_head and not _is_branch(
                    source.removeprefix("refs/heads/"), git_root):
                continue  # a tag, or nothing git could push
        if target and target.startswith("refs/") and not target.startswith("refs/heads/"):
            continue
        found.append((source, target and target.removeprefix("refs/heads/")))
    return found


def conflicting_paths(git_root, base, pushed="HEAD"):
    """Paths `merge-tree` reports conflicting between commits `base` and `pushed`.

    `[]` means the merge is clean. `None` means the question could not be
    asked -- git unavailable, a timeout, a git older than 2.38, which has no
    `--write-tree` -- and the caller treats it as silence rather than as an
    all-clear. A missing ref exits 1, as a conflict does (git 2.43), so the
    caller checks first that both resolve.

    The `--write-tree` form's EXIT STATUS is the signal: 0 clean, 1 conflicted,
    anything else an error (git-merge-tree(1), "EXIT STATUS"). The legacy three-argument form always exits 0, so a guard
    keyed on status there can never fire.
    """
    got = _git(["merge-tree", "--write-tree", base, pushed], cwd=git_root,
               timeout=20)
    if got is None:
        return None
    code, out = got
    if code == 0:
        return []
    if code != 1:
        return None
    paths = [m.group(2) for m in RX_CONFLICT.finditer(out)]
    # An exit of 1 with no parsable CONFLICT line is still a conflict --
    # report it rather than swallowing it, since the empty list would read as
    # a clean merge.
    return paths or ["(path not reported by git merge-tree)"]


def _quiet_env(git_root):
    """The environment for git calls that must not stop to ask.

    `GIT_ASKPASS` is left alone: editors set it to a helper that answers by
    itself, and the push that follows would ask the same program anyway."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
    ssh = (env.get("GIT_SSH_COMMAND")
           or _git_ok(["config", "--get", "core.sshCommand"], cwd=git_root)
           or shlex.quote(env.get("GIT_SSH") or "ssh"))
    try:
        program = shlex.split(ssh)[:1]
    except ValueError:
        program = []
    # Another program, such as PuTTY's plink, may not take `-o`.
    if program and os.path.basename(program[0]) in ("ssh", "ssh.exe"):
        env["GIT_SSH_COMMAND"] = f"{ssh} -o BatchMode=yes"
    return env


def live_base(git_root, base, remote="origin"):
    """The sha of `base` on `remote` right now, its commit present locally, or
    None. Moves no ref: see "Why it reads the remote" above."""
    if os.environ.get(NO_FETCH_ENV, "").strip() == "1":
        return None
    ref = f"refs/heads/{base}"
    got = _git(["ls-remote", remote, ref], cwd=git_root, timeout=10)
    if got is None or got[0] != 0:
        return None
    sha = next((line.split("\t")[0] for line in got[1].splitlines()
                if line.endswith("\t" + ref)), None)
    if not sha:
        return None
    present = ["cat-file", "-e", f"{sha}^{{commit}}"]
    if _git_ok(present, cwd=git_root) is None:
        _git(["fetch", "--quiet", "--no-tags", "--no-prune",
              "--no-recurse-submodules", "--no-write-fetch-head", "--refmap=",
              remote, ref], cwd=git_root, timeout=20)
        if _git_ok(present, cwd=git_root) is None:
            return None
    return sha


NOTE = (
    "`git merge-tree` reports that `{pushed}`, which this push sends, "
    "CONFLICTS with `{base}` on `{remote}`, in {count} file(s):\n\n"
    "{paths}\n\n"
    "{freshness}"
    "The risk here is not the conflict. It is that resolving it toward THIS "
    "branch would silently REVERT whatever a sibling PR merged into `{base}` "
    "while you were working -- and a re-added sentence or restored function "
    "is indistinguishable from one you meant to write, so nothing downstream "
    "flags it. `shared/workflow/sync-with-main.md` records the measured case: "
    "a session deferred to an open PR on one paragraph, that PR merged four "
    "hours later, and the branch went on to propose putting back the exact "
    "sentence it had removed.\n\n"
    "A deferral to another open PR is a claim about LIVE STATE, and it "
    "expires. The record of the decision survives; its premise does not.\n\n"
    "Before pushing, merge the base in and read what the merge did:\n\n"
    "{switch}"
    "    git fetch {remote} {base}\n"
    "    git merge {base_ref}\n"
    "    git diff <pre-merge-tip> HEAD -- <each conflicting path>\n\n"
    "A line appearing there only as a DELETION, with nothing re-added in the "
    "same hunk, is a fix the resolution discarded. Note that "
    "`git diff {base_ref}...HEAD` cannot show this: a reverted line now "
    "matches the base again, so it produces no diff at all."
)

GUESSED = (
    "(The push names `{written}`, which this hook cannot expand, so it checked "
    "`HEAD` instead. If that is a tag or another branch, this does not apply.)"
    "\n\n"
)
FRESH_OK = ""
FRESH_STALE = (
    "(`{base}` could not be read from `{remote}`, so this compares "
    "against the `{base_ref}` already in your object store. The conflict "
    "reported is real; a CLEAN result would not have been trustworthy.)\n\n"
)


def _conflict_note(git_root, argv, live):
    """`(note, summary)` for one push, or None. `live` caches remote reads."""
    global _env
    _env = _quiet_env(git_root)
    remote = push_remote(argv, git_root)
    base = resolve_base_branch(git_root, remote)  # M3
    if not base:
        return None
    base_ref = f"{remote}/{base}"
    for written, target in pushed_refs(argv, git_root):  # M3b
        pushed = "HEAD" if _unexpanded(written) else written
        if target == base:
            continue  # M4: pushing the base itself; nothing to compare
        key = (git_root, remote, base)
        if key not in live:
            live[key] = live_base(git_root, base, remote)
        tip = live[key] or _git_ok(
            ["rev-parse", "--verify", "--quiet", f"{base_ref}^{{commit}}"],
            cwd=git_root)
        commit = _git_ok(
            ["rev-parse", "--verify", "--quiet", f"{pushed}^{{commit}}"],
            cwd=git_root)
        if not tip or not commit:
            continue

        if _git_ok(["merge-base", "--is-ancestor", commit, tip],
                   cwd=git_root) is not None:
            continue  # M4b: the push is already contained in the base

        paths = conflicting_paths(git_root, tip, commit)  # M5
        if not paths:
            continue  # clean, or unanswerable -- both stay silent

        shown = paths[:MAX_PATHS_SHOWN]
        listing = "\n".join(f"    {p}" for p in shown)
        if len(paths) > len(shown):
            listing += f"\n    ... and {len(paths) - len(shown)} more"

        branch = pushed.removeprefix("refs/heads/")
        elsewhere = (branch not in ("HEAD", "@", _current_branch(git_root))
                     and _is_branch(branch, git_root))
        names = {"base": base, "base_ref": base_ref, "remote": remote}
        note = NOTE.format(
            **names, pushed=pushed, count=len(paths), paths=listing,
            switch=f"    git switch {branch}\n" if elsewhere else "",
            freshness=(FRESH_OK if live[key] else FRESH_STALE.format(**names))
            + (GUESSED.format(written=written) if written != pushed else ""))
        summary = (
            f"`git push` carries a branch that conflicts with `{base}` in "
            f"{len(paths)} file(s); resolving toward this branch could revert "
            "a merged sibling PR."
        )
        return note, summary
    return None


def evaluate(command):
    """`(note, summary)` when a push's branch conflicts with its base, else
    `None`."""
    global _deadline
    if _SIBLING is None:
        return None
    try:
        pushes = list(_SIBLING.iter_pushes(command))
    except Exception:
        return None

    _deadline = time.monotonic() + BUDGET_SECONDS
    redirected = getattr(_SIBLING, "REDIRECTED", object())
    live = {}
    for _assigned, rest, directory in pushes:
        if directory is redirected:
            continue  # M2: the sibling could not say which repository
        git_root = _git_root(directory if directory is not None else os.getcwd())
        verdict = git_root and _conflict_note(git_root, rest, live)
        if verdict:
            return verdict
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception as exc:
        print(f"flag-conflict-with-base: unreadable hook input ({exc})",
              file=sys.stderr)
        return 0

    if not isinstance(payload, dict) or payload.get("tool_name") not in (
        "Bash", "bash", "run_command", "execute_command", "terminal", "shell"
    ):
        return 0

    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return 0
    command = (
        tool_input.get("command")
        or tool_input.get("CommandLine")
        or tool_input.get("cmd")
        or tool_input.get("script")
    )
    if not isinstance(command, str) or not command.strip():
        return 0

    try:
        verdict = evaluate(command)
    except Exception as exc:
        print(f"flag-conflict-with-base: evaluation failed ({exc})",
              file=sys.stderr)
        return 0

    if verdict is None:
        return 0

    note, summary = verdict
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "additionalContext": note,
        },
        "systemMessage": summary,
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
