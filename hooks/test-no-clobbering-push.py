"""Test the no-clobbering-push guard, clause by clause.

Test case #1 is the incident shape verbatim, per
`shared/workflow/algorithmatize-checks.md`'s "Test the instrument against the
incident that prompted it": a branch whose remote tip carries a commit the
local checkout does not have -- the `@claude` agent's `main`-sync push, or a
second session's fix -- and a `git push --force` about to overwrite it.

Like `test-flag-reset-hard-uncommitted-work.py`, this hook reads LIVE
repository state, so each case is a real scratch git repo. It additionally
needs a real REMOTE, because the whole point of the guard is that it takes a
fresh `git ls-remote` reading rather than trusting a remote-tracking ref -- so
every fixture builds a bare repo alongside and wires it up as `origin`.

The second half is the MUTATION harness described in
`shared/principles/fail-fast.md`'s "A guard whose condition ANDs several
clauses masks its own mutation test the same way".

Run:  python3 hooks/test-no-clobbering-push.py hooks/no-clobbering-push.py
"""
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402

isolate_test_process()

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from shell_fixtures import sh_path  # noqa: E402

HOOK = os.path.realpath(sys.argv[1])
_TMPDIRS = []


def _run(cwd, *args, check=True):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True,
                          text=True, check=check)


def _write(path, name, content="x\n"):
    with open(os.path.join(path, name), "w", encoding="utf-8") as handle:
        handle.write(content)


def _commit(path, name, content):
    _write(path, name, content)
    _run(path, "add", name)
    _run(path, "commit", "-qm", f"add {name}")


def bash(command, payload_cwd=None):
    payload = {"tool_name": "Bash", "tool_input": {"command": command}}
    if payload_cwd is not None:
        payload["cwd"] = payload_cwd
    return payload


# `case_id -> directory`, filled in by the fixture that builds it. For each
# entry, every `git -C ...` line the warning emits must survive `shlex.split`
# and name that directory as one argument. A substring check cannot see this:
# `git -C /tmp/a b/wt fetch ...` contains `git -C ` and is still unrunnable.
ROUNDTRIP = {}


# ---------------------------------------------------------------- fixtures

def _new_repo():
    """A repo on `main` with one commit and a bare `origin` carrying it."""
    bare = tempfile.mkdtemp()
    _TMPDIRS.append(bare)
    _run(bare, "init", "-q", "--bare", "-b", "main")

    path = tempfile.mkdtemp()
    _TMPDIRS.append(path)
    _run(path, "init", "-q", "-b", "main")
    _run(path, "config", "user.email", "t@t.com")
    _run(path, "config", "user.name", "t")
    _commit(path, "base.txt", "base\n")
    _run(path, "remote", "add", "origin", bare)
    _run(path, "push", "-q", "-u", "origin", "main")
    return path, bare


def _remote_advances(path, bare, keep_object):
    """Put a commit on `origin/main` that local HEAD does not contain.

    `keep_object=True` leaves the object in the local store (the shape a prior
    fetch produces); `keep_object=False` builds it in a separate clone, so the
    local repo has never seen it -- the sharper of the two signals.
    """
    if keep_object:
        _commit(path, "theirs.txt", "theirs\n")
        _run(path, "push", "-q", "origin", "main")
        _run(path, "reset", "--hard", "-q", "HEAD~1")
        return
    other = tempfile.mkdtemp()
    _TMPDIRS.append(other)
    _run(other, "clone", "-q", bare, "wc")
    wc = os.path.join(other, "wc")
    _run(wc, "config", "user.email", "o@o.com")
    _run(wc, "config", "user.name", "other-agent")
    _commit(wc, "theirs.txt", "theirs\n")
    _run(wc, "push", "-q", "origin", "main")


def _local_advances(path):
    """A local commit the remote does not have -- an ordinary fast-forward."""
    _commit(path, "mine.txt", "mine\n")


def _named_remote(path, bare, name):
    """Add a second remote under a name that is NOT the config fallback."""
    _run(path, "remote", "add", name, bare)


def _second_worktree(path, branch, start="HEAD", leaf="wt"):
    """A second worktree of `path`, checked out on a new `branch`.

    `HEAD` is per-worktree; branch refs are not. That asymmetry is why every
    cross-worktree case below pushes `HEAD:<branch>` rather than a named
    source ref: a named branch resolves identically in both directories, so it
    could not tell the two readings apart.

    `leaf` names the directory inside the holder. Every other caller leaves it
    alone; the one that does not passes a name carrying a SPACE, which is the
    only way to tell a quoted remediation command from an unquoted one.
    """
    holder = tempfile.mkdtemp()
    _TMPDIRS.append(holder)
    target = os.path.join(holder, leaf)
    _run(path, "worktree", "add", "-q", "-b", branch, target, start)
    return sh_path(target)


def _diverged_peer_worktree(path, branch, leaf="wt", target=None):
    """A second worktree whose HEAD diverges from `origin/<branch>`, while the
    session's own HEAD equals that remote tip exactly.

    Both halves are load-bearing. The worktree half is the divergence the
    guard exists to report; the session half is what it read instead, and it
    reads as "already pushed" -- so resolving HEAD in the session's directory
    is a false NEGATIVE here, not merely a wrongly-worded warning.

    `target` places the worktree at an EXACT path rather than inside a fresh
    holder. Only the two `-C` cases pass it, and they need it: what they pin
    is a `-C` value the guard must DECLINE, and a decline is observable only
    where the literal path the guard would otherwise build is itself a real
    diverged worktree.
    """
    _commit(path, "shared.txt", "shared\n")
    _run(path, "push", "-q", "origin", "main")
    if target is None:
        wt = _second_worktree(path, branch, "HEAD~1", leaf)
    else:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        _run(path, "worktree", "add", "-q", "-b", branch, target, "HEAD~1")
        wt = sh_path(target)
    _commit(wt, "peer.txt", "peer\n")
    _run(wt, "push", "-q", "origin", branch)
    _run(path, "push", "-q", "-f", "origin", f"main:{branch}")
    return wt


def _wrong_repo_worktree(path, bare, branch):
    """A second worktree whose push is an ordinary fast-forward, while the
    session's own directory diverges from `origin/<branch>`.

    The mirror of `_diverged_peer_worktree`: there a reading taken in the
    session's directory is a false NEGATIVE, here it is a false POSITIVE. Any
    case built on this one is silent only if the guard read the right
    repository, or declined to read at all.
    """
    _remote_advances(path, bare, keep_object=False)
    _local_advances(path)
    wt = _second_worktree(path, branch)
    _commit(wt, "first.txt", "first\n")
    _run(wt, "push", "-q", "origin", branch)
    _commit(wt, "second.txt", "second\n")
    return wt


# --- should DENY ---------------------------------------------------------

def incident_case(path, bare):
    """TEST CASE #1: the remote gained another agent's commit, and a bare
    `--force` is about to overwrite it."""
    _remote_advances(path, bare, keep_object=False)
    _local_advances(path)
    return "git push --force origin HEAD"


def head_alias_case(path, bare):
    """A lone `@` pushes the current branch (ai-config#4178)."""
    _remote_advances(path, bare, keep_object=True)
    return "git push origin @"


def head_alias_source_case(path, bare):
    """`@:main` from `main` pushes the checked-out branch."""
    _remote_advances(path, bare, keep_object=True)
    return "git push origin @:main"


def head_case_variant_case(path, bare):
    """`head` may name another checkout's branch, so no reading is given."""
    _remote_advances(path, bare, keep_object=True)
    return "git push origin head"


def bare_force_case(path, bare):
    _local_advances(path)
    return "git push --force"


def shell_c_wrapped_case(path, bare):
    """ai-config#1973: the force push wrapped in a shell's `-c` argument.

    `shlex` collapses the embedded command into ONE opaque token, so `argv[0]`
    is the interpreter and every `== "git"` comparison fails. Measured silent
    on `main`, on the guard that DENIES.
    """
    _local_advances(path)
    return 'sh -c "git push --force origin HEAD"'


def shell_c_nonadjacent_operand_case(path, bare):
    """After `-c`, bash keeps parsing options and takes the first OPERAND.

    An adjacency assumption handed the descent `-x` and missed the command
    entirely. `bash -c -x '<cmd>'` really runs `<cmd>` -- verified directly.
    """
    _local_advances(path)
    return 'bash -c -x "git push --force origin HEAD"'


def shell_c_option_value_case(path, bare):
    """An option's VALUE is not a flag, so a walk-back from `-c` stopped on it.

    `bash -o pipefail -c '<cmd>'` resolved a program of `pipefail` and
    descended into nothing. Resolving the program from ARGV's head instead is
    what fixes it.
    """
    _local_advances(path)
    return 'bash -o pipefail -c "git push --force origin HEAD"'


def shell_c_alt_shell_case(path, bare):
    """A shell the first SHELL_PROGRAM spelling omitted.

    `ash` is the default shell on Alpine and the busybox applet. A bypass
    guard's coverage is decided by its weakest spelling.
    """
    _local_advances(path)
    return 'ash -c "git push --force origin HEAD"'


def nested_diverged_case(path, bare):
    """A warn-worthy push wrapped in a shell's `-c`.

    Silent BECAUSE nested pieces get `deny_only`. Without that, `evaluate`
    would read the remote and warn -- against a directory it cannot know the
    nested shell starts in, which is what fabricated a cross-repository report
    in the sibling guard (ai-config#1973 review).
    """
    _remote_advances(path, bare, keep_object=True)
    return 'sh -c "git push origin HEAD"'


def nested_override_case(path, bare):
    """A real `ALLOW_FORCE_PUSH=1` prefixing the WRAPPER, not the push.

    The variable really reaches the inner `git`, so the refusal must not fire.
    Silent BECAUSE the override is carried onto the nested piece.
    """
    _local_advances(path)
    return 'ALLOW_FORCE_PUSH=1 bash -c "git push --force origin HEAD"'


def exported_override_case(path, bare):
    """`export ALLOW_FORCE_PUSH=1` in an EARLIER simple command still carries.

    Unlike a prefix assignment, an export reaches every later command in the
    same shell, which is checkable:

        $ bash -c 'export ALLOW_FORCE_PUSH=1; bash -c "echo [$ALLOW_FORCE_PUSH]"'
        [1]

    So refusing it left the escape hatch unusable in its most natural
    spelling, with no way to comply (round 4 finding 8).
    """
    _local_advances(path)
    return ('export ALLOW_FORCE_PUSH=1; '
            'bash -c "git push --force origin HEAD"')


def exported_override_after_push_case(path, bare):
    """An export written AFTER the push does not clear it.

    The scoping half of the case above. bash has not run the export when the
    push executes, so carrying it backwards would be a fail-open dressed as an
    escape hatch -- and without this case, dropping the ordering condition
    would be a silent no-op.
    """
    _local_advances(path)
    return ('bash -c "git push --force origin HEAD"; '
            'export ALLOW_FORCE_PUSH=1')


def exported_override_in_a_subshell_case(path, bare):
    """An export inside `( ... )` never reaches the parent shell.

    Measured against real bash:

        $ bash -c '( export ALLOW_FORCE_PUSH=1 ); sh -c "echo [$ALLOW_FORCE_PUSH]"'
        inner=[]

    so the push runs unexempted. Honouring the export by POSITION alone
    cleared the refusal here (ai-config#3645 pre-merge gate, finding 1).
    """
    _local_advances(path)
    return ('( export ALLOW_FORCE_PUSH=1 ); '
            'sh -c "git push --force origin HEAD"')


def exported_override_behind_a_branch_case(path, bare):
    """An export on the dead side of a short-circuit never runs.

    The sibling shape of the case above, and the reason the conditional
    separators here are WIDER than `evaluate`'s: `false && export VAR=1`
    executes nothing, and bash prints an empty `inner=[]`.
    """
    _local_advances(path)
    return ('false && export ALLOW_FORCE_PUSH=1; '
            'sh -c "git push --force origin HEAD"')


def exported_override_value_not_one_case(path, bare):
    """`export ALLOW_FORCE_PUSH=0` is an export of something else.

    Only the value test keeps it from clearing the refusal, and without this
    case dropping that test was a silent no-op.
    """
    _local_advances(path)
    return ('export ALLOW_FORCE_PUSH=0; '
            'sh -c "git push --force origin HEAD"')


def exported_override_reaches_no_wrapper_case(path, bare):
    """An export followed by a command that runs NO nested shell.

    The push comes first, so the export cannot reach it; a later `echo`
    carries no nested shell, so it cannot carry the override either. Dropping
    the requirement that the covered command actually run a nested shell
    turned the whole command silent, and no earlier case distinguished it
    (ai-config#3645 pre-merge gate, finding 6).
    """
    _local_advances(path)
    return ('sh -c "git push --force origin HEAD"; '
            'export ALLOW_FORCE_PUSH=1; echo done')


def wrapped_env_split_string_case(path, bare):
    """`env -S` behind a wrapper word still execs the shell it names.

    Measured: `command env -S "bash -c 'echo RAN'"` prints `RAN`. Testing
    only `argv[0]` for `env` asked whether it was TYPED first rather than
    whether it RUNS, and reopened the bypass the unwrapped case closes
    (ai-config#3645 pre-merge gate, finding 3).
    """
    _local_advances(path)
    return 'command env -S "bash -c \'git push --force origin HEAD\'"'


def exported_override_wrapper_prefix_case(path, bare):
    """`env ALLOW_FORCE_PUSH=1 bash -c "<push>"` really sets the variable.

    `env` is a transparent wrapper, so the assignment behind it is still a
    prefix of the command that runs the shell -- and refusing it left the
    escape hatch unusable with no way to comply (round 4 finding 8). Only the
    wrapper skip in the prefix arm allows it, and the existing
    `timeout 5 ALLOW_FORCE_PUSH=1 ...` case cannot test that skip: it expects
    a DENY either way (ai-config#3645 pre-merge gate, finding 6).
    """
    _local_advances(path)
    return 'env ALLOW_FORCE_PUSH=1 bash -c "git push --force origin HEAD"'


def exported_override_bare_push_case(path, bare):
    """An earlier `export` exempts an UNWRAPPED push too.

    Measured: `export ALLOW_FORCE_PUSH=1; git push ...` really sees
    `inner=[1]`. Honouring it only for a wrapped push left the guard strictly
    more permissive for `bash -c "<push>"` than for the bare command, which
    teaches wrapping (ai-config#3645 pre-merge gate, finding 4).
    """
    _local_advances(path)
    return 'export ALLOW_FORCE_PUSH=1; git push --force origin HEAD'


def exported_override_in_a_block_body_case(path, bare):
    """An export inside a branch body bash never takes, with a command before it.

    `if false; then echo a; export ALLOW_FORCE_PUSH=1; fi` sets nothing --
    measured `inner=[]` from real bash, and the push runs. The leading `echo`
    is the whole point: without it the export heads the body and arrives with
    the `then` keyword still attached, which was the accidental defence the
    region guard replaced (ai-config#3645 self-review, findings 1 and 3).
    """
    _local_advances(path)
    return ('if false; then echo a; export ALLOW_FORCE_PUSH=1; fi; '
            'sh -c "git push --force origin HEAD"')


def retired_override_wrapped_case(path, bare):
    """`export ALLOW_FORCE_PUSH=1` taken back before the push.

    Recording an override and never retiring it read the first `export` as
    permanent, so this dropped from a refusal to a non-blocking warning while
    bash ran the push with the variable set to `0` (ai-config#3645
    self-review, finding 2).
    """
    _local_advances(path)
    return ('export ALLOW_FORCE_PUSH=1; export ALLOW_FORCE_PUSH=0; '
            'sh -c "git push --force origin HEAD"')


def unset_override_bare_case(path, bare):
    """The same retirement spelled `unset`, on an UNWRAPPED push.

    The bare arm needs its own case because the override reaches it through
    `evaluate`'s loop rather than through `_override_before_wrapper`.
    """
    _local_advances(path)
    return ('export ALLOW_FORCE_PUSH=1; unset ALLOW_FORCE_PUSH; '
            'git push --force origin HEAD')


def prefix_assignment_does_not_retire_case(path, bare):
    """`ALLOW_FORCE_PUSH=0 echo hi` scopes the value to `echo`, not the shell.

    The other direction of the retirement: a PREFIX assignment leaves the
    exported variable alone, so the hatch must stay open. Without this case,
    widening the retirement to any assignment anywhere would be a silent
    no-op.
    """
    _local_advances(path)
    return ('export ALLOW_FORCE_PUSH=1; ALLOW_FORCE_PUSH=0 echo hi; '
            'sh -c "git push --force origin HEAD"')


def override_does_not_reach_a_sibling_wrapper_case(path, bare):
    """A prefix override authorizing ONE wrapped push, beside an unauthorized one.

    bash scopes a prefix assignment to the command it heads, so the second
    `sh -c` sees nothing -- measured `inner=[]`, and the push runs. Passing one
    override for the whole compound command silently authorized it
    (ai-config#3645 review round 4). The first push is genuinely exempt; the
    refusal has to fire on the second regardless.
    """
    _local_advances(path)
    return ('ALLOW_FORCE_PUSH=1 sh -c "git push --force origin scratch"; '
            'sh -c "git push --force origin HEAD"')


def exported_override_reaches_a_sibling_wrapper_case(path, bare):
    """The other direction: an `export` really does reach a later wrapper.

    Verified: `bash -c 'export ALLOW_FORCE_PUSH=1; bash -c "true";
    sh -c "echo inner=[$ALLOW_FORCE_PUSH]"'` prints `inner=[1]`. Without this
    case, scoping every override to its own argv would be a silent
    over-tightening -- the escape hatch would stop working in the spelling
    that is supposed to propagate.
    """
    _local_advances(path)
    return ('export ALLOW_FORCE_PUSH=1; sh -c "true"; '
            'sh -c "git push --force origin HEAD"')


def bare_override_mid_command_case(path, bare):
    """A BARE `ALLOW_FORCE_PUSH=1` token that is not a command prefix.

    `grep -r ALLOW_FORCE_PUSH=1 hooks/` really contains the assignment as its
    own argv token, so only the requirement that it HEAD a simple command keeps
    it from clearing the refusal. The quoted-mention case cannot test that: its
    whole string is one token and never matches the assignment pattern at all.
    """
    _local_advances(path)
    return ('grep -r ALLOW_FORCE_PUSH=1 hooks/ ; '
            'sh -c "git push --force origin HEAD"')


def override_behind_a_wrapper_argument_case(path, bare):
    """The override sits behind a WRAPPER'S OWN ARGUMENT, so bash never sets it.

    `timeout 5 ALLOW_FORCE_PUSH=1 bash -c "<push>"` does not export anything:
    `timeout` takes `5` as its duration and then execs `ALLOW_FORCE_PUSH=1` as
    a PROGRAM, which fails. The same holds for `env x VAR=1 cmd` and for
    `sudo -u me VAR=1 cmd` without `-E`. Only the contiguous-run requirement
    keeps these from clearing the refusal, and it is the one shape that still
    distinguishes that requirement now that the override is also scoped to the
    command carrying the nested shell -- the older `grep -r` case is caught by
    the scoping check first (ai-config#1973 review, round 4 finding 2).
    """
    _local_advances(path)
    return 'timeout 5 ALLOW_FORCE_PUSH=1 bash -c "git push --force origin HEAD"'


def mentioned_override_case(path, bare):
    """The override MENTIONED, not assigned -- the refusal must still fire.

    Searching the raw text for the assignment found it in a commit message, a
    comment, a heredoc body or a `grep` argument, and silenced the nested
    refusal. This repo documents the variable by name, so quoting it is the
    ordinary case rather than the adversarial one.
    """
    _local_advances(path)
    return ('echo "set ALLOW_FORCE_PUSH=1 to override" && '
            'sh -c "git push --force origin HEAD"')


def dash_c_argument_of_non_shell_case(path, bare):
    """`echo sh -c "<push>"` prints a string and pushes nothing.

    A walk-back from the `-c` to the nearest non-flag token returned `sh` and
    produced a hard REFUSAL on this, because it never asked whether that token
    was in command position. A false deny on a guard is not merely noise: it
    sends the author looking for a bypass.
    """
    _local_advances(path)
    return 'echo sh -c "git push --force origin HEAD"'


def noclobber_flag_case(path, bare):
    """`-C` is `noclobber`, not `--command`.

    `bash -C <file>` runs a FILE by that name and pushes nothing. Matching the
    `-c` flag case-insensitively refused it.
    """
    _local_advances(path)
    return 'bash -C "git push --force origin HEAD"'


def python_c_case(path, bare):
    """A PYTHON `-c` argument is SOURCE, not a command line."""
    _local_advances(path)
    return 'python3 -c "git push --force origin HEAD"'


def short_f_case(path, bare):
    _local_advances(path)
    return "git push -f origin HEAD"


def short_cluster_case(path, bare):
    """`-fu` is real, accepted bash: `f` inside a short cluster means force."""
    _local_advances(path)
    return "git push -fu origin HEAD"


def warn_then_force_case(path, bare):
    """A compound command whose FIRST push warns and whose SECOND is a bare
    force push.

    A single-pass `evaluate()` returned on the first verdict, and a warn only
    attaches context -- it does not block -- so the force push ran. The
    reverse order was always safe, because a deny blocks the whole Bash call
    regardless of position. Nothing in the suite chained two pushes, so the
    path was untested as well as wrong.
    """
    _remote_advances(path, bare, keep_object=False)
    _local_advances(path)
    return "git push; git push --force origin HEAD"


def force_plus_lease_case(path, bare):
    """`git push --help` on `-f, --force`: "when --force-with-lease option is
    used, the command refuses ... This flag disables these checks." So the two
    together are a plain force push, and reading the lease as clearing the
    refusal was a bypass."""
    _local_advances(path)
    return "git push --force --force-with-lease origin HEAD"


def negated_dry_run_case(path, bare):
    """Every `git push` option has a `--[no-]` form, so a positive-only scan is
    order-blind: this really does transfer."""
    _local_advances(path)
    return "git push --dry-run --no-dry-run --force origin HEAD"


def force_with_value_cluster_case(path, bare):
    """`-fo ci.skip` is accepted bash: `f` is force and `o` eats the next word.
    A matcher that does not know `o` misses the force AND mistakes `ci.skip`
    for the remote."""
    _local_advances(path)
    return "git push -fo ci.skip origin HEAD"


# --- should WARN ---------------------------------------------------------

def diverged_known_case(path, bare):
    """The remote tip is not an ancestor of HEAD, and its object IS local."""
    _remote_advances(path, bare, keep_object=True)
    return "git push origin HEAD"


def diverged_unknown_case(path, bare):
    """The remote tip is not an ancestor of HEAD, and its object is NOT local
    -- the remote moved after the last fetch."""
    _remote_advances(path, bare, keep_object=False)
    _local_advances(path)
    return "git push"


def diverged_lease_case(path, bare):
    """A leased force-push still gets the reading -- the lease is not the
    check, and this guard refuses only the bare form."""
    _remote_advances(path, bare, keep_object=False)
    _local_advances(path)
    return "git push --force-with-lease --force-if-includes"


def repo_option_case(path, bare):
    """`--repo <repository>` names the remote. Skipping it as a mere option
    value resolved the push against the configured remote instead."""
    _remote_advances(path, bare, keep_object=False)
    _local_advances(path)
    _named_remote(path, bare, "upstream")
    _run(path, "remote", "remove", "origin")
    return "git push --repo upstream"


def positional_beats_repo_option_case(path, bare):
    """ai-config#3291: git ignores `--repo` when a positional remote is given.

    `nowhere` is no remote at all, so reading it yields nothing to report.
    """
    _remote_advances(path, bare, keep_object=False)
    _local_advances(path)
    return "git push --repo=nowhere origin main"


def redirected_push_case(path, bare):
    """ai-config#1915: a redirection's words are not refspecs."""
    _remote_advances(path, bare, keep_object=False)
    _local_advances(path)
    return "git push origin main > push.log 2>&1"


def heredoc_into_shell_case(path, bare):
    """ai-config#1890: the heredoc body is the script `bash` runs."""
    _local_advances(path)
    return "bash <<'EOF'\ngit push --force origin HEAD\nEOF"


def heredoc_piped_to_shell_case(path, bare):
    """ai-config#1890: the shell reads the heredoc through `cat`."""
    _local_advances(path)
    return "cat <<EOF | sh\ngit push --force origin HEAD\nEOF"


def echo_piped_to_shell_case(path, bare):
    """ai-config#1890: the shell runs what `echo` prints."""
    _local_advances(path)
    return "echo 'git push --force origin HEAD' | sh"


def quoted_substitution_case(path, bare):
    """ai-config#7972: bash runs the push inside `"$(...)"`, at any depth."""
    _local_advances(path)
    return 'out="$(printf "%s" "$(git push --force origin HEAD 2>&1)")"'


def shell_c_in_quoted_substitution_case(path, bare):
    """ai-config#7972: a `-c` operand inside a quoted substitution."""
    _local_advances(path)
    return 'out="$(timeout 60 bash -c "cd /x; git push --force origin HEAD")"'


def backtick_substitution_case(path, bare):
    """ai-config#7972: unquoted backticks run their command too."""
    _local_advances(path)
    return "out=`git push --force origin HEAD`"


def substitution_override_case(path, bare):
    """The override heads the push inside the substitution."""
    return 'out="$(ALLOW_FORCE_PUSH=1 git push --force origin HEAD)"'


def conditional_export_with_substitution_case(path, bare):
    """The export runs only if `git diff` fails, whatever its words hold."""
    return 'git diff --quiet || export ALLOW_FORCE_PUSH=1 WHY="$(date)"; git push --force origin HEAD'


def backgrounded_export_with_substitution_case(path, bare):
    """The `&` puts the export in the background too, so it does not reach the push."""
    return 'export ALLOW_FORCE_PUSH=1 && echo "$(date)" & git push --force origin HEAD'


def backgrounded_export_with_bare_substitution_case(path, bare):
    """ai-config#7982: the unquoted `$(...)` splits `make` from the `&` after it."""
    return 'export ALLOW_FORCE_PUSH=1 && make -j$(nproc) & git push --force origin HEAD'


def backgrounded_export_with_words_after_substitution_case(path, bare):
    """ai-config#7982: the same, with an array and words after the `)`."""
    return ('export ALLOW_FORCE_PUSH=1 && a=(x) make -j$(nproc) -k & '
            'git push --force origin HEAD')


def backgrounded_export_with_subshell_case(path, bare):
    """ai-config#7989: the `&` follows a subshell, not a command."""
    return 'export ALLOW_FORCE_PUSH=1 && (true) & git push --force origin HEAD'


def backgrounded_export_with_compound_case(path, bare):
    """ai-config#7989: a `;` inside the `if` does not end the list."""
    return ('export ALLOW_FORCE_PUSH=1 && if true; then ls; fi & '
            'git push --force origin HEAD')


def backgrounded_export_with_process_substitution_case(path, bare):
    """ai-config#7989: the same past `<(...)`, for a push that a shell wraps."""
    return ('export ALLOW_FORCE_PUSH=1 && diff <(ls) <(ls -a) & '
            'sh -c "git push --force origin HEAD"')


def backgrounded_export_holding_a_substitution_case(path, bare):
    """ai-config#7989: the push's own `;` is not the export's operator."""
    return ('export ALLOW_FORCE_PUSH=1 A=$(date) & (true); '
            'git push --force origin HEAD')


def export_in_a_backgrounded_group_case(path, bare):
    """ai-config#7989: the `{ ...; }` runs in the background, and its export with it.

    The `{` shares its words with a `cd`, which `evaluate` handles on its own.
    """
    return '{ cd .; export ALLOW_FORCE_PUSH=1; } & git push --force origin HEAD'


def export_in_an_uncalled_function_case(path, bare):
    """ai-config#7989: nothing calls the function, so nothing exports."""
    return ('f() { true; export ALLOW_FORCE_PUSH=1; }; '
            'sh -c "git push --force origin HEAD"')


def export_piped_onward_case(path, bare):
    """The first stage of a pipeline is a subshell too."""
    return 'export ALLOW_FORCE_PUSH=1 | cat; git push --force origin HEAD'


def export_before_a_backgrounded_command_case(path, bare):
    """The `;` ends the export's own list, so a later `&` leaves it in this shell."""
    return 'export ALLOW_FORCE_PUSH=1; (true) & git push --force origin HEAD'


def export_beside_a_process_substitution_case(path, bare):
    """ai-config#7995: The `)` of `<(...)` does not close the export's subshell."""
    return '(cat <(ls); export ALLOW_FORCE_PUSH=1); git push --force origin HEAD'


def piped_export_with_process_substitution_case(path, bare):
    """ai-config#7995: The `|` after `<(...)` belongs to the export."""
    return 'export ALLOW_FORCE_PUSH=1 <(ls) | (cat); git push --force origin HEAD'


def piped_export_into_process_substitution_case(path, bare):
    """ai-config#7995: The same for a redirection into `>(...)`."""
    return 'export ALLOW_FORCE_PUSH=1 > >(cat) | (cat); git push --force origin HEAD'


def env_export_case(path, bare):
    """ai-config#7995: `env` starts a program, and `export` is none."""
    return 'env export ALLOW_FORCE_PUSH=1; git push --force origin HEAD'


def nohup_export_case(path, bare):
    """ai-config#7995: Neither does `nohup`, after a wrapper that could."""
    return 'command nohup export ALLOW_FORCE_PUSH=1; git push --force origin HEAD'


def coproc_if_case(path, bare):
    """ai-config#7995: `coproc` stands before the `if` that never runs the export."""
    return 'coproc if false; then true; export ALLOW_FORCE_PUSH=1; fi; git push --force origin HEAD'


def timed_if_case(path, bare):
    """ai-config#7995: So does `time -p`."""
    return 'time -p -- if false; then true; export ALLOW_FORCE_PUSH=1; fi; git push --force origin HEAD'


def function_if_case(path, bare):
    """ai-config#7995: And `function f`, which nothing calls."""
    return 'function f if true; then true; export ALLOW_FORCE_PUSH=1; fi; git push --force origin HEAD'


def command_export_case(path, bare):
    """ai-config#7995: `command export` runs the builtin in this shell."""
    return 'command export ALLOW_FORCE_PUSH=1; git push --force origin HEAD'


def export_after_a_redirected_subshell_case(path, bare):
    """ai-config#7995: The `)` of `(...)>f` closes that subshell."""
    return '(true)>/dev/null; export ALLOW_FORCE_PUSH=1; git push --force origin HEAD'


def export_after_a_timed_if_case(path, bare):
    """ai-config#7995: The `fi` closes the block behind `time -p`."""
    return 'time -p if true; then true; fi; export ALLOW_FORCE_PUSH=1; git push --force origin HEAD'


def command_time_export_case(path, bare):
    """ai-config#7995: After `command`, `time` is a program."""
    return 'command time export ALLOW_FORCE_PUSH=1; git push --force origin HEAD'


def timed_if_in_a_body_case(path, bare):
    """ai-config#7995: The inner `fi` does not close the outer `if`."""
    return 'if false; then time -p if true; then true; fi; export ALLOW_FORCE_PUSH=1; fi; git push --force origin HEAD'


def quoted_operators_in_a_subshell_case(path, bare):
    """ai-config#7995: Quoted operators end no subshell."""
    return "(echo ')>'; export ALLOW_FORCE_PUSH=1); git push --force origin HEAD"


def quoted_operators_before_force_case(path, bare):
    """ai-config#7995: a quoted `(>` is an option's value, and starts no command."""
    return "git push -o '(>' --force origin HEAD"


def export_after_a_group_case(path, bare):
    """The `}` closes the group, so the export after it holds."""
    return '{ true; }; export ALLOW_FORCE_PUSH=1; git push --force origin HEAD'


def piped_export_with_substitution_case(path, bare):
    """A pipeline's stages are subshells, so the export does not reach the push."""
    return 'echo x | export ALLOW_FORCE_PUSH=1 WHY="$(date)"; git push --force origin HEAD'


def substitution_in_case_pattern_case(path, bare):
    """The substitution in the pattern leaves the subshell, and its export, open."""
    return ('(export ALLOW_FORCE_PUSH=1; case "$x" in a) ls;; "$(pwd)") '
            'git push --force origin HEAD;; esac)')


def single_quoted_substitution_case(path, bare):
    """Single quotes make a substitution plain text, so no push runs."""
    _local_advances(path)
    return "git commit --allow-empty -m '$(git push --force origin HEAD)'"


def stdin_override_on_a_sibling_case(path, bare):
    """An override heading one shell does not reach the next one's script."""
    _local_advances(path)
    return ("ALLOW_FORCE_PUSH=1 bash <<A\ntrue\nA\n"
            "bash <<B\ngit push --force origin HEAD\nB")


def stdin_override_case(path, bare):
    """An override heading the shell reaches the script it reads."""
    return "ALLOW_FORCE_PUSH=1 bash <<A\ngit push --force origin HEAD\nA"


def stdin_export_case(path, bare):
    """An earlier `export` reaches the script, as it does a `-c` operand."""
    return ("export ALLOW_FORCE_PUSH=1; bash <<A\n"
            "git push --force origin HEAD\nA")


def stdin_export_elsewhere_case(path, bare):
    """An `export` in a subshell does not reach a shell outside it."""
    return ("( export ALLOW_FORCE_PUSH=1 ); bash <<A\n"
            "git push --force origin HEAD\nA")


def heredoc_as_script_data_case(path, bare):
    """`bash script.sh` runs the file, so its stdin is only data."""
    return "bash s.sh <<EOF\ngit push --force origin HEAD\nEOF"


def named_branch_case(path, bare):
    """`git push origin feature-x` while `main` is checked out pushes local
    `feature-x`, not HEAD.

    The remote's `feature-x` is forced to a commit that IS an ancestor of local
    `main` while local `feature-x` genuinely diverges from it. Resolving the
    local side as HEAD read that as a fast-forward and stayed silent -- a false
    negative in the exact situation this guard exists for.
    """
    # main advances to a commit the remote feature-x will also carry.
    _commit(path, "shared.txt", "shared\n")
    _run(path, "push", "-q", "origin", "main")
    # feature-x branches off the ORIGINAL base and diverges independently.
    _run(path, "checkout", "-q", "-b", "feature-x", "HEAD~1")
    _commit(path, "mine-fx.txt", "mine\n")
    _run(path, "push", "-q", "origin", "feature-x")
    # The remote's feature-x is moved onto main's tip; local feature-x is not.
    _run(path, "push", "-q", "-f", "origin", "main:feature-x")
    _run(path, "checkout", "-q", "main")
    return "git push origin feature-x"


def named_branch_source_missing_case(path, bare):
    """The source ref exists on the REMOTE and diverges, but does not resolve
    locally -- so there is nothing to compare and the guard declines rather
    than silently substituting HEAD.

    The remote half matters: without it the `ls-remote` read comes back empty
    and the case would pass for the wrong reason.
    """
    _run(path, "checkout", "-q", "-b", "theirs-only")
    _commit(path, "theirs-only.txt", "theirs\n")
    _run(path, "push", "-q", "origin", "theirs-only")
    _run(path, "checkout", "-q", "main")
    _run(path, "branch", "-q", "-D", "theirs-only")
    _local_advances(path)
    return "git push origin theirs-only"


def explicit_current_branch_case(path, bare):
    """`git push origin main` while `main` IS checked out.

    `source` resolves to the literal `"main"` rather than the `"HEAD"`
    sentinel, so a `source == "HEAD"` test sent this down the not-on-that-branch
    path and emitted `git checkout main   # you are not on the branch being
    pushed`, which is false. Harmless to run and still wrong to say.
    """
    _remote_advances(path, bare, keep_object=False)
    _local_advances(path)
    return "git push origin main"


def cross_worktree_diverged_case(path, bare):
    """The push runs in a second worktree, via a leading `cd`, and diverges
    there while the session's own directory shows nothing to report."""
    wt = _diverged_peer_worktree(path, "peer")
    return f"cd {wt} && git push origin HEAD:peer"


def dash_c_worktree_case(path, bare):
    """`git -C <worktree> push` moves the push without a `cd`, so the `-C`
    values have to be read out rather than skipped as option noise."""
    wt = _diverged_peer_worktree(path, "peer-c")
    return f"git -C {wt} push origin HEAD:peer-c"


def subshell_push_case(path, bare):
    """`(cd <worktree> && git push)` -- the `cd` and the push are in the SAME
    subshell, so the `cd` does apply. The counterpart to S21, which is the
    same `cd` with the push outside the parentheses."""
    wt = _diverged_peer_worktree(path, "peer-inner")
    return f"(cd {wt} && git push origin HEAD:peer-inner)"


def brace_group_case(path, bare):
    """`{ cd <worktree>; } && git push` -- a brace group runs in the CURRENT
    shell rather than forking, so its `cd` outlives the closing brace.

    `_simple_commands` splits on operators only, so the opening brace arrives
    attached to the `cd` as a word; without stripping it the `cd` is invisible
    and the push is read in the session's own repository -- ai-config#2451's
    wrong-repository reading by a third route.
    """
    wt = _diverged_peer_worktree(path, "peer-brace")
    return f"{{ cd {wt}; }} && git push origin HEAD:peer-brace"


def case_pattern_push_case(path, bare):
    """`(cd <worktree> && case a in a) git push;; esac)` -- the pattern's `)`
    is not the subshell's.

    Both characters are the same, so popping a scope on the pattern recorded
    the push OUTSIDE the parentheses it really runs in and dropped the `cd`
    beside it -- the wrong-repository reading of ai-config#2451, and here it
    is SILENT rather than merely misworded: the session's own HEAD equals the
    remote tip, which reads as already pushed. Real bash puts the push in the
    worktree (`bash -c '(cd wt && case a in a) pwd;; esac)'` prints it).
    """
    wt = _diverged_peer_worktree(path, "peer-casebug")
    return (f"(cd {wt} && case a in a) "
            "git push origin HEAD:peer-casebug;; esac)")


def two_clause_case_push_case(path, bare):
    """The push sits in the SECOND clause, so its pattern's `)` follows a
    `;;` rather than the `in`.

    A case returns to pattern position at each clause terminator. Without
    that, the first pattern's `)` is the only one read as a pattern and `b)`
    pops the enclosing subshell -- the same wrong-repository reading, arriving
    one clause later than the case above.
    """
    wt = _diverged_peer_worktree(path, "peer-case2")
    return (f"(cd {wt} && case b in a) true;; b) "
            "git push origin HEAD:peer-case2;; esac)")


def case_substitution_subject_case(path, bare):
    """`(cd <worktree> && case $(echo a) in a) git push;; esac)` -- the case
    SUBJECT carries parentheses of its own.

    Pattern position begins at the `in`, not at the `case`: reading it from
    the keyword makes the substitution's `(` a pattern opener, its `)` the
    pattern's close, and the real pattern's `)` a subshell pop again -- the
    same wrong-repository reading, one shape further along.
    """
    wt = _diverged_peer_worktree(path, "peer-casesubj")
    return (f"(cd {wt} && case $(echo a) in a) "
            "git push origin HEAD:peer-casesubj;; esac)")


def cd_before_a_case_pattern_case(path, bare):
    """The `=` ends a pattern, not the word before a `(`, so its `&` stays in
    the clause and the `cd` still applies."""
    wt = _diverged_peer_worktree(path, "peer-caseeq")
    return (f"cd {wt} && case x in a=) ls & ;; esac; "
            "git push origin HEAD:peer-caseeq")


def spaced_worktree_case(path, bare):
    """The worktree the push runs in lives under a directory carrying a space.

    The verdict is the same warning W8 gets; what this case pins is that the
    emitted `git -C <dir>` survives a round trip through `shlex.split`.
    Unquoted, git reads the first word as the directory and the rest as stray
    arguments, so advice whose whole purpose is to be runnable is not -- and
    every other fixture here uses a `tempfile.mkdtemp()` path with no space,
    which is what kept the omission invisible.
    """
    wt = _diverged_peer_worktree(path, "peer-space", leaf="my worktree")
    ROUNDTRIP["W13"] = wt
    return f"cd {shlex.quote(wt)} && git push origin HEAD:peer-space"


def payload_cwd_case(path, bare):
    """The Bash call's own `cwd` names a different directory from the hook
    process's, with no `cd` and no `-C` to reveal it."""
    wt = _diverged_peer_worktree(path, "peer-payload")
    return "git push origin HEAD:peer-payload", wt


def value_cluster_remote_case(path, bare):
    """`-uo ci.skip upstream HEAD`: `o` eats `ci.skip`, so the remote is
    `upstream`. Without that, `ci.skip` is read as the remote and the reading
    never happens."""
    _remote_advances(path, bare, keep_object=False)
    _local_advances(path)
    _named_remote(path, bare, "upstream")
    return "git push -uo ci.skip upstream HEAD"


# --- should STAY SILENT --------------------------------------------------

def leased_fast_forward_case(path, bare):
    """`--force-with-lease` is the prescribed remedy: never refused."""
    _local_advances(path)
    return "git push --force-with-lease --force-if-includes origin HEAD"


def override_case(path, bare):
    """A real `ALLOW_FORCE_PUSH=1` assignment clears the refusal."""
    _local_advances(path)
    return "ALLOW_FORCE_PUSH=1 git push --force origin HEAD"


def dry_run_case(path, bare):
    """A dry run transfers nothing, so it can clobber nothing."""
    _remote_advances(path, bare, keep_object=False)
    _local_advances(path)
    return "git push --dry-run --force origin HEAD"


def delete_case(path, bare):
    """Branch deletion is `skills/clean-branches`' territory, not this
    guard's."""
    _remote_advances(path, bare, keep_object=False)
    _local_advances(path)
    return "git push --delete origin main"


def fast_forward_case(path, bare):
    """The overwhelmingly common push: remote tip is an ancestor of HEAD."""
    _local_advances(path)
    return "git push origin HEAD"


def up_to_date_case(path, bare):
    """Remote tip equals local HEAD."""
    return "git push origin HEAD"


def new_branch_case(path, bare):
    """No remote ref of that name yet -- nothing to collide with."""
    _run(path, "checkout", "-q", "-b", "feature/new")
    _local_advances(path)
    return "git push -u origin HEAD"


def cross_worktree_fast_forward_case(path, bare):
    """ai-config#2451 verbatim: the push is an ordinary fast-forward in the
    worktree it runs from, while the session's own directory sits on an
    unrelated branch.

    Resolving HEAD there reported a divergence that did not exist, named the
    pushing session's own commits as somebody else's, and prescribed a
    `git merge origin/<branch>` that would have merged a branch into itself.
    """
    wt = _wrong_repo_worktree(path, bare, "ums-lessons")
    return f"cd {wt} && git push origin HEAD:ums-lessons"


def git_dir_option_case(path, bare):
    """`--git-dir`/`--work-tree` move the repository a push reads without
    moving any directory, so resolving the directory alone reads the
    session's. Declining is the answer, as for `pushd`."""
    wt = _wrong_repo_worktree(path, bare, "gitdir-opt")
    return (f"git --git-dir {wt}/.git --work-tree {wt} "
            "push origin HEAD:gitdir-opt")


def git_dir_env_case(path, bare):
    """The same redirection spelled as an env prefix, which `_lead_prefix`
    skips along with every other assignment."""
    wt = _wrong_repo_worktree(path, bare, "gitdir-env")
    return (f"GIT_DIR={wt}/.git GIT_WORK_TREE={wt} "
            "git push origin HEAD:gitdir-env")


def subshell_cd_case(path, bare):
    """A `cd` inside a subshell dies at the `)`, so this push runs in the
    call's own directory.

    Reading it in the subshell's directory is a warning about a repository the
    push never touches -- the wrong-repository reading of ai-config#2451, and
    one this guard introduced for itself when it started tracking `cd` at all.
    """
    wt = _diverged_peer_worktree(path, "peer-subshell")
    return f"(cd {wt} && true) && git push origin HEAD:peer-subshell"


def sibling_subshell_cd_case(path, bare):
    """`(cd <worktree> && true) && (git push ...)` -- two SIBLING subshells.

    Both sit at the same nesting depth, so a directory kept per depth hands
    them one slot and the first one's `cd` leaks into the second. That is the
    wrong-repository reading of ai-config#2451 arriving through the very
    mechanism added to stop it, which is why the pair with S21 is the pin
    rather than S21 alone: S21's push sits OUTSIDE the parentheses, so it is
    silent under either keying.
    """
    wt = _diverged_peer_worktree(path, "peer-sibling")
    return (f"(cd {wt} && true) && "
            "(git push origin HEAD:peer-sibling)")


def case_pattern_fast_forward_case(path, bare):
    """The WARN case above with nothing to report: the case-wrapped push is an
    ordinary fast-forward in the worktree it runs from, while the session's
    own directory diverges.

    The two-sided pin. Its partner shows the reading arriving where the push
    runs; this one shows that popping the scope at the pattern does not merely
    lose a warning but invents one, about a repository the push never touches.
    """
    wt = _wrong_repo_worktree(path, bare, "case-ff")
    return (f"(cd {wt} && case a in a) "
            "git push origin HEAD:case-ff;; esac)")


def subshell_in_case_body_case(path, bare):
    """A real subshell NESTED INSIDE a case body, with the push after the
    whole statement: `(cd <worktree> && case a in a) (true);; esac) && git
    push`.

    The mirror of W14. There a `)` had to stop popping; here one still has to
    pop, and the two are told apart by the depth the case was opened at. A fix
    that declined every `)` while a case is open leaves the inner subshell
    unclosed, so the statement's own `)` pops it instead and the push reads
    the worktree it never runs in.
    """
    wt = _diverged_peer_worktree(path, "peer-casesub")
    return (f"(cd {wt} && case a in a) (true);; esac) && "
            "git push origin HEAD:peer-casesub")


def conditional_cd_case(path, bare):
    """`if ...; then cd <worktree>; fi; git push` with a FALSE condition.

    A real shell never runs the `cd`, so the push is an already-pushed no-op
    in the call's own directory. `_simple_commands` splits on operators and
    models no short-circuiting, so the branch body arrives as an ordinary
    `cd` command and applying it warns about a repository the push never
    touches -- the wrong-repository reading of ai-config#2451.
    """
    wt = _diverged_peer_worktree(path, "peer-cond")
    return (f"if [ -d /nonexistent-ncp ]; then cd {wt}; fi; "
            "git push origin HEAD:peer-cond")


def alternative_cd_case(path, bare):
    """`cd <here> || cd <worktree>; git push` -- the first `cd` succeeds, so
    the alternative never runs.

    The counterpart to the branch body above, and the shape that shows why
    `&&` and `||` cannot be treated alike: a `cd` after `||` runs only when
    what preceded it FAILED.
    """
    wt = _diverged_peer_worktree(path, "peer-alt")
    return f"cd {sh_path(path)} || cd {wt}; git push origin HEAD:peer-alt"


def branch_body_cd_case(path, bare):
    """`if ...; then echo no; cd <worktree>; fi; git push` -- a branch body of
    MORE than one command.

    The keyword that opens a body attaches to that body's FIRST command, so
    the `cd` here carries none at all. Recognizing the keyword declined S23
    and applied this one, which is the same wrong-repository reading of
    ai-config#2451 arriving one command further along (measured 2026-09-04).
    """
    wt = _diverged_peer_worktree(path, "peer-body")
    return (f"if [ -d /nonexistent-ncp ]; then echo no; cd {wt}; fi; "
            "git push origin HEAD:peer-body")


def else_arm_cd_case(path, bare):
    """`if [ -d / ]; then true; else true && cd <worktree>; fi; git push` --
    the `then` branch is the one taken, so the `else` arm never runs.

    Its `cd` follows `&&`, the one separator this guard deliberately keeps, so
    no operator can decline it: only the region the `if` opened can.
    """
    wt = _diverged_peer_worktree(path, "peer-else")
    return (f"if [ -d / ]; then true; else true && cd {wt}; fi; "
            "git push origin HEAD:peer-else")


def background_cd_case(path, bare):
    """`cd <worktree> & git push` -- a backgrounded `cd` runs in a subshell,
    so the push runs where the Bash call started.

    The operator that reveals the fork FOLLOWS the `cd`. The one before it is
    the start of the command, which is what an ordinary `cd` carries too.
    """
    wt = _diverged_peer_worktree(path, "peer-bg")
    return f"cd {wt} & git push origin HEAD:peer-bg"


def pipeline_cd_case(path, bare):
    """`cd <worktree> | cat; git push` -- a pipeline element is forked as
    well, so this `cd` moves no directory the push can see."""
    wt = _diverged_peer_worktree(path, "peer-pipe")
    return f"cd {wt} | cat; git push origin HEAD:peer-pipe"


def condition_cd_if_case(path, bare):
    """`if cd <worktree>; then git push ...; fi` -- the `cd` is the CONDITION.

    It shares one argv with the keyword that opens the region, so the region
    never sees it and the operators recorded either side belong to the whole
    `if` rather than to the `cd`. Leaving it unseen read the push in the
    session's own repository, which diverges here: the
    wrong-repository warning of ai-config#2451, its misattributed commit list
    and its branch-into-itself merge included (measured 2026-09-04).

    A condition runs in the current shell, so declining is the answer rather
    than resolving: whether the shell is still there after `fi` depends on
    whether the condition succeeded.
    """
    wt = _wrong_repo_worktree(path, bare, "cond-if")
    return f"if cd {wt}; then git push origin HEAD:cond-if; fi"


def condition_cd_while_case(path, bare):
    """`while cd <worktree>; do git push ...; done` -- the same argv shape
    under a different keyword, so a fix keyed on `if` alone would miss it."""
    wt = _wrong_repo_worktree(path, bare, "cond-while")
    return f"while cd {wt}; do git push origin HEAD:cond-while; done"


def background_cd_newline_case(path, bare):
    """S29 with the `&` at the END OF A LINE, which is how a multi-line Bash
    call spells it.

    A newline is rewritten to `;` before parsing, so the fork arrives as the
    single punctuation run `&;`. Folding the run reported the `;` and
    discarded the `&`, which applied a `cd` a real shell forks -- the
    wrong-repository reading arriving through the very clause added to stop it
    (measured 2026-09-04).
    """
    wt = _diverged_peer_worktree(path, "peer-bg-nl")
    return f"cd {wt} &\ngit push origin HEAD:peer-bg-nl"


def background_list_cd_case(path, bare):
    """`cd <worktree> && true & git push` -- the `&` backgrounds the whole
    AND-OR list, so the `cd` is forked even though `&&` follows it.

    The operator after the `cd` is the one separator this guard deliberately
    keeps, so only propagating the `&` backwards over the chain can decline
    it.
    """
    wt = _diverged_peer_worktree(path, "peer-bg-list")
    return f"cd {wt} && true & git push origin HEAD:peer-bg-list"


def background_cd_with_substitution_case(path, bare):
    """ai-config#7982: the unquoted `$(...)` splits `make` from the `&` after it."""
    wt = _diverged_peer_worktree(path, "peer-bg-sub")
    return f"cd {wt} && make -j$(nproc) & git push origin HEAD:peer-bg-sub"


def background_cd_with_words_after_substitution_case(path, bare):
    """ai-config#7982: the same, with an array and words after the `)`."""
    wt = _diverged_peer_worktree(path, "peer-bg-words")
    return (f"cd {wt} && a=(x) make -j$(nproc) -k & "
            "git push origin HEAD:peer-bg-words")


def alternative_cd_newline_case(path, bare):
    """S24 with the `||` at the END OF A LINE, so the run is `||;`."""
    wt = _diverged_peer_worktree(path, "peer-alt-nl")
    return f"true ||\ncd {wt}\ngit push origin HEAD:peer-alt-nl"


def pipeline_rhs_cd_newline_case(path, bare):
    """S31 with the `|` at the END OF A LINE, so the run is `|;`."""
    wt = _diverged_peer_worktree(path, "peer-pipe-rhs-nl")
    return f"echo x |\ncd {wt}\ngit push origin HEAD:peer-pipe-rhs-nl"


def pipeline_rhs_cd_case(path, bare):
    """`echo x | cd <worktree>; git push` -- the same fork read from the other
    side, where the `|` PRECEDES the `cd` rather than following it."""
    wt = _diverged_peer_worktree(path, "peer-pipe-rhs")
    return f"echo x | cd {wt}; git push origin HEAD:peer-pipe-rhs"


def dash_c_unexpanded_case(path, bare):
    """`git -C "$WT" push` -- the variable is unexpanded, so no directory is
    named.

    The worktree really is at `<path>/$WT`, which is the only way to tell a
    decline from the silence a nonexistent directory produces anyway: joining
    the token on as a literal path component lands exactly there and warns.
    """
    _diverged_peer_worktree(path, "peer-var",
                            target=os.path.join(path, "$WT"))
    return 'git -C "$WT" push origin HEAD:peer-var'


def dash_c_tilde_case(path, bare):
    """`git -C ~ncp-nosuchuser/wt push` -- a `~` git never sees, because the
    SHELL is what expands one.

    Joining it on as a literal path component is what the worktree at
    `<path>/~ncp-nosuchuser/wt` catches. Expanding it is the right answer and
    an unknown user has none, so the reading is declined.
    """
    _diverged_peer_worktree(
        path, "peer-tilde",
        target=os.path.join(path, "~ncp-nosuchuser", "wt"))
    return "git -C ~ncp-nosuchuser/wt push origin HEAD:peer-tilde"


def indeterminate_cd_case(path, bare):
    """`cd -` needs OLDPWD, which no static scan has.

    Declining is the point: the session's directory genuinely diverges here,
    so falling back to it would produce a confident warning about a repository
    the push may never touch.
    """
    _remote_advances(path, bare, keep_object=False)
    _local_advances(path)
    return "cd - && git push origin HEAD"


def quoted_mention_case(path, bare):
    """A mention inside a quoted string is not an invocation."""
    _remote_advances(path, bare, keep_object=False)
    _local_advances(path)
    return 'echo "git push --force origin HEAD"'


def heredoc_mention_case(path, bare):
    """A heredoc that MENTIONS the command runs nothing."""
    _remote_advances(path, bare, keep_object=False)
    _local_advances(path)
    return "cat <<'EOF'\ngit push --force origin HEAD\nEOF"


def other_subcommand_case(path, bare):
    """A different git subcommand carrying a `--force`-shaped token."""
    _remote_advances(path, bare, keep_object=False)
    _local_advances(path)
    return "git pull --force origin main"


def negated_force_case(path, bare):
    """`--force --no-force`: the last one wins, so this is not a force push."""
    _local_advances(path)
    return "git push --force --no-force origin"


def branches_alias_case(path, bare):
    """`git push -h`: `--branches` is "alias of --all", so it pushes a ref set
    that a single-branch reading would misdescribe."""
    _remote_advances(path, bare, keep_object=False)
    _local_advances(path)
    return "git push --branches origin"


def delete_refspec_case(path, bare):
    """`git push origin :main` is a deletion written as a refspec, not a push
    to a branch named `:main`."""
    _remote_advances(path, bare, keep_object=False)
    _local_advances(path)
    return "git push origin :main"


def wildcard_refspec_case(path, bare):
    """A wildcard refspec names no single branch; guessing one would send
    `ls-remote` at a ref the push never touches."""
    _remote_advances(path, bare, keep_object=False)
    _local_advances(path)
    return "git push origin refs/heads/*:refs/heads/*"


def unknown_cluster_case(path, bare):
    """An unrecognized short cluster might or might not consume the next word,
    so destination resolution declines rather than guessing."""
    _remote_advances(path, bare, keep_object=False)
    _local_advances(path)
    return "git push -Z origin HEAD"


def git_global_option_case(path, bare):
    """`git -C <dir> push` is still a push; the global option must be skipped
    before `push` is looked for."""
    _local_advances(path)
    return f"git -C {sh_path(path)} push --force origin HEAD"


# ---------------------------------------------------------------- cases

SHOULD_DENY = [
    ("D1", incident_case,
     "TEST CASE #1: bare `--force` over another agent's remote commit"),
    ("D2", bare_force_case, "bare `git push --force` with no refspec"),
    ("D3", short_f_case, "`-f` is the same flag spelled short"),
    ("D4", short_cluster_case, "`f` inside a `-fu` short cluster"),
    ("D5", force_plus_lease_case,
     "`--force --force-with-lease` -- `--force` disables the lease check"),
    ("D6", negated_dry_run_case,
     "`--dry-run --no-dry-run --force` really does transfer"),
    ("D7", force_with_value_cluster_case,
     "`-fo ci.skip` is force, and `o` eats the next word"),
    ("D8", git_global_option_case,
     "`git -C <dir> push --force` -- the global option is skipped first"),
    ("D9", warn_then_force_case,
     "a warn-worthy push chained BEFORE a bare force push must still deny"),
    # ai-config#1973. Each of these four was measured SILENT before the
    # descent, and each really runs the push -- verified by running the
    # wrapper form directly under bash.
    ("D1973a", shell_c_wrapped_case,
     "a force push wrapped in a shell's `-c` argument"),
    ("D1973b", shell_c_nonadjacent_operand_case,
     "the `-c` operand is not adjacent: bash takes the first non-option word"),
    ("D1973c", shell_c_option_value_case,
     "an option's value before `-c` does not hide the shell"),
    ("D1973d", shell_c_alt_shell_case,
     "a shell spelling outside the first SHELL_PROGRAM list"),
    ("D1973e", mentioned_override_case,
     "the override MENTIONED rather than assigned does not clear a refusal"),
    ("D1973h", exported_override_after_push_case,
     "an `export` written AFTER the push does not clear it"),
    ("D1973g", override_behind_a_wrapper_argument_case,
     "the override behind a wrapper's own argument does not clear a refusal"),
    ("D1973i", exported_override_in_a_subshell_case,
     "an `export` inside a subshell does not reach the parent shell"),
    ("D1973j", exported_override_behind_a_branch_case,
     "an `export` on the dead side of a short-circuit never runs"),
    ("D1973k", exported_override_value_not_one_case,
     "`export ALLOW_FORCE_PUSH=0` exports something else"),
    ("D1973l", exported_override_reaches_no_wrapper_case,
     "an `export` reaches only a LATER command that runs a nested shell"),
    ("D1973m", wrapped_env_split_string_case,
     "`env -S` behind a wrapper word still hands its argument to a shell"),
    ("D1973n", exported_override_in_a_block_body_case,
     "an `export` in a branch body the shell never takes does not count"),
    ("D1973o", retired_override_wrapped_case,
     "an override set back to `0` before the push is retired"),
    ("D1973p", unset_override_bare_case,
     "an `unset` retires the override for an unwrapped push too"),
    ("D1973q", override_does_not_reach_a_sibling_wrapper_case,
     "a prefix override authorizes only its own wrapper, not a sibling one"),
    ("D7972a", quoted_substitution_case,
     "a force push inside nested quoted substitutions"),
    ("D7972b", shell_c_in_quoted_substitution_case,
     "a force push in a `-c` operand inside a quoted substitution"),
    ("D7972c", backtick_substitution_case,
     "a force push inside unquoted backticks"),
    ("D7972d", conditional_export_with_substitution_case,
     "a conditional export whose words hold a substitution clears nothing"),
    ("D7972e", piped_export_with_substitution_case,
     "a piped export whose words hold a substitution clears nothing"),
    ("D7972f", backgrounded_export_with_substitution_case,
     "an export in the background clears nothing past a quoted substitution"),
    ("D7982a", backgrounded_export_with_bare_substitution_case,
     "an export in the background clears nothing past an unquoted substitution"),
    ("D7982b", backgrounded_export_with_words_after_substitution_case,
     "nor past an array and a substitution with words after it"),
    ("D7989a", backgrounded_export_with_subshell_case,
     "nor past a subshell"),
    ("D7989b", backgrounded_export_with_compound_case,
     "nor past an `if` statement"),
    ("D7989c", backgrounded_export_with_process_substitution_case,
     "nor past a process substitution, for a wrapped push"),
    ("D7989d", export_in_a_backgrounded_group_case,
     "an export in a `{ ...; }` group clears nothing"),
    ("D7995a", export_beside_a_process_substitution_case,
     "a `<(...)` leaves the subshell around the export open"),
    ("D7995b", piped_export_with_process_substitution_case,
     "an export piped onward after `<(...)` clears nothing"),
    ("D7995c", piped_export_into_process_substitution_case,
     "nor does one redirected into `>(...)`"),
    ("D7995d", env_export_case,
     "an export behind `env` clears nothing"),
    ("D7995e", nohup_export_case,
     "nor does one behind `command nohup`"),
    ("D7995f", coproc_if_case,
     "an export in a `coproc if` clears nothing"),
    ("D7995g", timed_if_case,
     "nor does one in a `time -p if`"),
    ("D7995h", function_if_case,
     "nor does one in a `function f if`"),
    ("D7995i", command_time_export_case,
     "nor does one behind `command time`"),
    ("D7995j", timed_if_in_a_body_case,
     "nor does one after a `time -p if` inside a block"),
    ("D7995k", quoted_operators_in_a_subshell_case,
     "a quoted `)>` leaves the subshell around the export open"),
    ("D7995l", quoted_operators_before_force_case,
     "a quoted `(>` before `--force` ends no command"),
    ("D7989e", export_in_an_uncalled_function_case,
     "nor does one in a function body, for a wrapped push"),
    ("D7989f", export_piped_onward_case,
     "an export piped onward clears nothing"),
    ("D7989g", backgrounded_export_holding_a_substitution_case,
     "an export with an unquoted substitution among its words clears nothing"),
    ("D1890a", heredoc_into_shell_case,
     "a force push in a heredoc that a shell reads as its script"),
    ("D1890b", heredoc_piped_to_shell_case,
     "a force push in a heredoc piped to a shell"),
    ("D1890c", echo_piped_to_shell_case,
     "a force push that `echo` pipes to a shell"),
    ("D1890e", stdin_export_elsewhere_case,
     "an `export` in a subshell does not reach a shell outside it"),
    ("D1890d", stdin_override_on_a_sibling_case,
     "an override on one shell does not authorize another's script"),
    ("D1973f", bare_override_mid_command_case,
     "a bare override token away from the argv head does not clear a refusal"),
]

SHOULD_WARN = [
    ("W4178", head_alias_case, "`@` is git's alias for HEAD"),
    ("W4178b", head_alias_source_case, "`@` as the source is the current branch"),
    ("W1", diverged_known_case,
     "remote tip not an ancestor of HEAD, its object present locally"),
    ("W2", diverged_unknown_case,
     "remote tip not an ancestor of HEAD, object absent locally"),
    ("W3", diverged_lease_case,
     "a leased force-push over a diverged remote still gets the reading"),
    ("W4", repo_option_case,
     "`--repo upstream` names the remote, not a value to skip"),
    ("W3291", positional_beats_repo_option_case,
     "a positional remote beats `--repo`, as in git"),
    ("W1915", redirected_push_case,
     "a redirected push is still aimed at its own branch"),
    ("W5", value_cluster_remote_case,
     "`-uo ci.skip upstream` -- `o` eats `ci.skip`, so `upstream` is the remote"),
    ("W7", explicit_current_branch_case,
     "`git push origin main` from `main` -- same branch, named explicitly"),
    ("W6", named_branch_case,
     "`git push origin feature-x` from `main` compares against local "
     "`feature-x`, not HEAD"),
    ("W8", cross_worktree_diverged_case,
     "`cd <worktree> && git push` reads HEAD where the push runs"),
    ("W9", dash_c_worktree_case,
     "`git -C <worktree> push` moves the push without a `cd`"),
    ("W10", payload_cwd_case,
     "the Bash call's own `cwd`, with no `cd` and no `-C` to reveal it"),
    ("W11", subshell_push_case,
     "`(cd <worktree> && git push)` -- the `cd` shares the subshell, so it "
     "does apply"),
    ("W12", brace_group_case,
     "`{ cd <worktree>; } && git push` -- a brace group does not fork, so "
     "the `cd` outlives it"),
    ("W13", spaced_worktree_case,
     "a worktree path carrying a space -- the emitted `git -C` must still "
     "parse as one argument"),
    ("W14", case_pattern_push_case,
     "`(cd <worktree> && case a in a) git push;; esac)` -- a case pattern's "
     "`)` closes no subshell"),
    ("W15", two_clause_case_push_case,
     "`case b in a) true;; b) git push;; esac` -- a `;;` returns the case to "
     "pattern position, so the second clause's `)` is a pattern too"),
    ("W16", case_substitution_subject_case,
     "`case $(echo a) in a)` -- pattern position begins at the `in`, so the "
     "subject's own parentheses are a subshell"),
    ("W7982", cd_before_a_case_pattern_case,
     "a `case` pattern that ends in `=` leaves the `cd` before it in force"),
]

SHOULD_STAY_SILENT = [
    ("S4178", head_case_variant_case, "a case variant of HEAD is unclear"),
    # The other half of ai-config#1973: resolving the program from ARGV's head
    # rather than by walking back from the `-c` is what keeps these silent.
    # Each was a hard DENY on a command that pushes nothing.
    ("S1973a", dash_c_argument_of_non_shell_case,
     "`echo sh -c \"<push>\"` prints a string and runs no shell"),
    ("S1973b", noclobber_flag_case,
     "`-C` is noclobber, not a command flag"),
    ("S1973c", python_c_case,
     "a python `-c` argument is source, not a command line"),
    ("S1973d", nested_diverged_case,
     "a nested piece is refusal-only, so a warn-worthy nested push is silent"),
    ("S1973e", nested_override_case,
     "a real override before the WRAPPER clears the nested refusal"),
    ("S1973g", exported_override_wrapper_prefix_case,
     "an override behind a transparent wrapper is still a prefix of the "
     "command that runs the shell"),
    ("S1973h", exported_override_bare_push_case,
     "an earlier `export` exempts an unwrapped push, as it does a wrapped "
     "one"),
    ("S1973i", prefix_assignment_does_not_retire_case,
     "a PREFIX assignment does not change the shell's own variable, so it "
     "retires nothing"),
    ("S1973j", exported_override_reaches_a_sibling_wrapper_case,
     "an `export` really does reach a later wrapper, unlike a prefix"),
    ("S1973f", exported_override_case,
     "an `export` in an earlier simple command carries onto the wrapper"),
    ("S7972a", single_quoted_substitution_case,
     "a force push named in a single-quoted message is text"),
    ("S7972b", substitution_override_case,
     "an override heading the push inside a quoted substitution clears it"),
    ("S7972c", substitution_in_case_pattern_case,
     "a substitution in a `case` pattern keeps the push in its subshell"),
    ("S7972d", export_before_a_backgrounded_command_case,
     "an export before a `;` is not in the background"),
    ("S7995a", command_export_case,
     "an export behind `command` counts"),
    ("S7995b", export_after_a_redirected_subshell_case,
     "an export after `(...)>f` counts"),
    ("S7995c", export_after_a_timed_if_case,
     "an export after a closed `time -p if` counts"),
    ("S7989a", export_after_a_group_case,
     "an export after a closed `{ ...; }` group counts"),
    ("S7982a", background_cd_with_substitution_case,
     "a `cd` in the background stays there past an unquoted substitution"),
    ("S7982b", background_cd_with_words_after_substitution_case,
     "and past an array and a substitution with words after it"),
    ("S1890a", stdin_override_case,
     "an override heading the shell reaches the script it reads"),
    ("S1890c", stdin_export_case,
     "an earlier `export` reaches the script a shell reads"),
    ("S1890b", heredoc_as_script_data_case,
     "a heredoc given to `bash script.sh` is data, not a script"),
    ("S1", leased_fast_forward_case,
     "`--force-with-lease --force-if-includes` is the remedy, never refused"),
    ("S2", override_case, "`ALLOW_FORCE_PUSH=1` clears the refusal"),
    ("S3", dry_run_case, "a `--dry-run` push transfers nothing"),
    ("S4", delete_case, "a `--delete` push is out of scope"),
    ("S5", fast_forward_case, "an ordinary fast-forward push"),
    ("S6", up_to_date_case, "remote tip already equals local HEAD"),
    ("S7", new_branch_case, "no remote ref of that name yet"),
    ("S8", quoted_mention_case, "a mention inside a quoted string"),
    ("S9", heredoc_mention_case, "a heredoc that mentions the command"),
    ("S10", other_subcommand_case, "a different git subcommand entirely"),
    ("S11", negated_force_case, "`--force --no-force` -- the last one wins"),
    ("S12", branches_alias_case, "`--branches` is an alias of `--all`"),
    ("S13", delete_refspec_case, "`origin :main` is a deletion refspec"),
    ("S14", wildcard_refspec_case, "a wildcard refspec names no one branch"),
    ("S15", unknown_cluster_case,
     "an unrecognized short cluster -- decline rather than guess a remote"),
    ("S16", named_branch_source_missing_case,
     "the pushed source ref does not resolve locally -- decline, don't fall "
     "back to HEAD"),
    ("S17", cross_worktree_fast_forward_case,
     "ai-config#2451: a fast-forward in the worktree the push runs from"),
    ("S18", indeterminate_cd_case,
     "`cd -` is indeterminate -- decline rather than read the session's own "
     "directory"),
    ("S19", git_dir_option_case,
     "`--git-dir`/`--work-tree` name a repository, not a directory -- "
     "decline"),
    ("S20", git_dir_env_case,
     "`GIT_DIR=`/`GIT_WORK_TREE=` redirect the same way as an env prefix"),
    ("S21", subshell_cd_case,
     "`(cd <worktree> && true) && git push` -- the `cd` dies at the `)`"),
    ("S22", sibling_subshell_cd_case,
     "`(cd <worktree> && true) && (git push)` -- a sibling subshell starts "
     "from the caller's directory, not its predecessor's"),
    ("S23", conditional_cd_case,
     "`if ...; then cd <worktree>; fi; git push` -- the branch is not taken, "
     "so the `cd` never runs"),
    ("S24", alternative_cd_case,
     "`cd <here> || cd <worktree>; git push` -- the alternative never runs"),
    ("S25", dash_c_unexpanded_case,
     "`git -C \"$WT\" push` -- an unexpanded variable names no directory"),
    ("S26", dash_c_tilde_case,
     "`git -C ~ncp-nosuchuser/wt push` -- a `~` is expanded, not joined on "
     "as a literal path component"),
    ("S27", branch_body_cd_case,
     "`if ...; then echo no; cd <worktree>; fi` -- a branch body of more than "
     "one command, whose `cd` carries no keyword"),
    ("S28", else_arm_cd_case,
     "`else true && cd <worktree>` -- an untaken arm whose `cd` follows the "
     "one separator the guard keeps"),
    ("S29", background_cd_case,
     "`cd <worktree> & git push` -- a backgrounded `cd` forks"),
    ("S30", pipeline_cd_case,
     "`cd <worktree> | cat; git push` -- a pipeline element forks too"),
    ("S31", pipeline_rhs_cd_case,
     "`echo x | cd <worktree>; git push` -- the same fork with the `|` before "
     "the `cd`"),
    ("S32", condition_cd_if_case,
     "`if cd <worktree>; then git push; fi` -- the `cd` is the condition, "
     "which shares an argv with the keyword"),
    ("S33", condition_cd_while_case,
     "`while cd <worktree>; do git push; done` -- the same shape under "
     "another keyword"),
    ("S34", background_cd_newline_case,
     "`cd <worktree> &` at the end of a line -- the newline joins the fork "
     "into one punctuation run"),
    ("S35", background_list_cd_case,
     "`cd <worktree> && true & git push` -- the `&` backgrounds the whole "
     "AND-OR list"),
    ("S36", alternative_cd_newline_case,
     "`true ||` at the end of a line -- the newline joins the alternative "
     "into one punctuation run"),
    ("S37", pipeline_rhs_cd_newline_case,
     "`echo x |` at the end of a line -- the same run with the fork operator "
     "before the `cd`"),
    ("S38", case_pattern_fast_forward_case,
     "a case-wrapped push that is a fast-forward where it runs -- popping the "
     "scope at the pattern invents a divergence"),
    ("S39", subshell_in_case_body_case,
     "`(cd <worktree> && case a in a) (true);; esac) && git push` -- a "
     "subshell inside a case body still closes, so the statement's `)` pops "
     "the outer one"),
]


# The WARN text is behaviour, not decoration: it names the commit the guard
# compared against, and a reader reconciles against whatever it names. The
# suite used to assert only WARN-vs-DENY-vs-silent, which is how a message
# reading "your local HEAD" over `feature-x`'s tip shipped -- wrong in exactly
# the case the source-ref fix exists for.
#
# `(case_id) -> (must_appear, must_not_appear)`. A violation returns its own
# verdict string, so the mutation harness covers the label the same way it
# covers every other clause rather than needing a second pass.
# `(case_id) -> (must_all_appear, must_none_appear)`.
#
# The remediation COMMANDS are checked alongside the label, because they were
# the half that stayed wrong after the label was fixed: `WARN_TAIL` emitted
# `git merge origin/feature-x` unconditionally, which merges that branch into
# whatever is checked out. Advice is behaviour when a reader runs it.
LABEL_EXPECT = {
    "W6": (["your local `feature-x`",
            "git log --oneline feature-x..origin/feature-x",
            "git checkout feature-x"],
           ["your local HEAD", "HEAD..origin/"]),
    "W2": (["your local HEAD", "git log --oneline HEAD..origin/"],
           ["your local `", "git checkout "]),
    "W4178b": (["git log --oneline HEAD..origin/main"], ["you are not on the branch"]),
    "W7": (["git log --oneline main..origin/main"],
           ["git checkout ", "you are not on the branch being pushed"]),
    # The commit SUBJECT is the directory-sensitive half here: `add shared.txt`
    # is what `local..tip` contains only when `local` was resolved in the
    # worktree the push runs from. Asserting the branch name alone would pass
    # on a reading taken in the session's own directory.
    #
    # W8, W9 and W11 additionally pin the DIRECTORY the reading was taken in.
    # The reader's shell is still where the Bash call started, so a bare
    # `git merge origin/peer` typed there merges into whatever is checked out
    # THERE -- the branch-into-itself merge of ai-config#2451 with the
    # directory axis substituted for the ref one. Asserting the bare form's
    # ABSENCE is the half that catches a regression: `read in` could be added
    # while the commands stayed unqualified.
    "W8": (["your local HEAD", "log --oneline HEAD..origin/peer",
            "add shared.txt", "read in `", "git -C "],
           ["git checkout ", "git log --oneline HEAD..origin/peer",
            "git fetch origin peer"]),
    "W9": (["your local HEAD", "log --oneline HEAD..origin/peer-c",
            "add shared.txt", "read in `", "git -C "],
           ["git checkout ", "git log --oneline HEAD..origin/peer-c",
            "git fetch origin peer-c"]),
    "W11": (["your local HEAD", "log --oneline HEAD..origin/peer-inner",
             "add shared.txt", "read in `", "git -C "],
            ["git checkout ", "git log --oneline HEAD..origin/peer-inner",
             "git fetch origin peer-inner"]),
    "W12": (["your local HEAD", "log --oneline HEAD..origin/peer-brace",
             "add shared.txt", "read in `", "git -C "],
            ["git checkout ", "git log --oneline HEAD..origin/peer-brace",
             "git fetch origin peer-brace"]),
    "W13": (["your local HEAD", "log --oneline HEAD..origin/peer-space",
             "add shared.txt", "read in `", "git -C "],
            ["git checkout ", "git log --oneline HEAD..origin/peer-space",
             "git fetch origin peer-space"]),
    "W14": (["your local HEAD", "log --oneline HEAD..origin/peer-casebug",
             "add shared.txt", "read in `", "git -C "],
            ["git checkout ", "git log --oneline HEAD..origin/peer-casebug",
             "git fetch origin peer-casebug"]),
    "W15": (["your local HEAD", "log --oneline HEAD..origin/peer-case2",
             "add shared.txt", "read in `", "git -C "],
            ["git checkout ", "git log --oneline HEAD..origin/peer-case2",
             "git fetch origin peer-case2"]),
    "W16": (["your local HEAD", "log --oneline HEAD..origin/peer-casesubj",
             "add shared.txt", "read in `", "git -C "],
            ["git checkout ", "git log --oneline HEAD..origin/peer-casesubj",
             "git fetch origin peer-casesubj"]),
    "W7982": (["log --oneline HEAD..origin/peer-caseeq", "add shared.txt",
               "read in `", "git -C "], ["git checkout "]),
    # W10 is the opposite pin: the push runs in the call's OWN directory, so
    # naming it would be noise and `git -C` would be wrong.
    "W10": (["your local HEAD", "git log --oneline HEAD..origin/peer-payload",
             "add shared.txt"],
            ["git checkout ", "read in `", "git -C "]),
}


def _reconcile_runs(context, want_dir):
    """True when every `git -C ...` line in `context` names `want_dir`.

    Vacuously true when the case declared no directory, so this costs the
    other cases nothing. `comments=True` drops the trailing `# or rebase, ...`
    the reconcile block appends, which is a shell comment rather than an
    argument.
    """
    if want_dir is None:
        return True
    for line in context.splitlines():
        line = line.strip()
        if not line.startswith("git -C "):
            continue
        try:
            argv = shlex.split(line, comments=True)
        except ValueError:
            return False
        if len(argv) < 3 or os.path.realpath(argv[2]) != os.path.realpath(want_dir):
            return False
    return True


def verdict(hook_path, repo, command, case_id=None, payload_cwd=None):
    # sys.executable, not a bare "python3": that guarantees the same
    # interpreter running this test, rather than whatever (if anything)
    # "python3" resolves to on the machine's PATH. ai-config#2098 flagged a
    # bare "python3" as a suspect for a Windows hang -- the Windows App
    # Execution Alias stub for python3.exe -- but that issue itself calls
    # the mechanism unverified, and the redirector's documented behavior
    # when invoked with an argument is to print an error and exit, not
    # block. Keep sys.executable for the guaranteed-correct-interpreter
    # reason; don't restate the blocking hypothesis as settled.
    # The mutation harness copies ONE FILE to a temp directory, so a hook that
    # imports a shared module cannot resolve it from `__file__` there -- the
    # copy has no repo above it. Without this, `shell_c_expansions` lands as
    # `None` in every mutant, the interpreter-wrapper cases go silent under
    # EVERY clause, and they read as "flipped" for reasons that have nothing to
    # do with the clause being reverted (ai-config#1973). A mutant is a
    # reverted clause, not a broken install.
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                      "scripts", "lib")]
        + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
    proc = subprocess.run(
        [sys.executable, hook_path],
        input=json.dumps(bash(command, payload_cwd)),
        capture_output=True, text=True, cwd=repo, env=env,
    )
    if proc.returncode != 0:
        sys.exit(f"FATAL: hook exited {proc.returncode} on {command!r}\n"
                 f"{proc.stderr.strip()}")
    if not proc.stdout.strip():
        return "silent"
    try:
        out = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        sys.exit(f"FATAL: hook emitted non-JSON on stdout ({exc}): "
                 f"{proc.stdout!r}")
    hso = out.get("hookSpecificOutput") or {}
    decision = hso.get("permissionDecision")
    if decision == "allow":
        sys.exit("FATAL: hook emitted permissionDecision=allow, which would "
                 "BYPASS the normal permission prompt for every push")
    if decision == "deny":
        return "DENY"
    context = hso.get("additionalContext")
    if not context:
        return "silent"
    want, unwanted = LABEL_EXPECT.get(case_id, ([], []))
    if any(w not in context for w in want) or any(u in context for u in unwanted):
        return "WARN-WRONGLABEL"
    if not _reconcile_runs(context, ROUNDTRIP.get(case_id)):
        return "WARN-UNRUNNABLE"
    return "WARN"


# Fixture repos are built ONCE and reused across every hook variant.
#
# This is not a shortcut: the guard is read-only by construction (`ls-remote`,
# `rev-parse`, `merge-base`, `cat-file`, `log`), so no variant can leave a
# fixture in a state a later variant would see. Rebuilding per variant cost one
# repo-plus-bare-remote PAIR per case and per mutation clause; building once
# costs one pair per case and loses nothing.
_BUILT = {}


def build_all(cases):
    """Build every fixture. A builder returns its command, or that command
    paired with the `cwd` the Bash payload should carry -- which is how the
    tool call's own directory is exercised separately from the hook process's.
    """
    for case_id, builder in cases.items():
        path, bare = _new_repo()
        built = builder(path, bare)
        command, payload_cwd = built if isinstance(built, tuple) else (built,
                                                                       None)
        _BUILT[case_id] = (path, command, payload_cwd)


def build_and_verdict(hook_path, case_id):
    path, command, payload_cwd = _BUILT[case_id]
    return verdict(hook_path, path, command, case_id, payload_cwd)


if not os.path.isfile(HOOK):
    sys.exit(f"FATAL: hook not found at {HOOK} -- a missing file would "
             "otherwise read as 'silent' on every case and print a perfect "
             "pass")

with open(HOOK, encoding="utf-8") as handle:
    SOURCE = handle.read()

EXPECTED = {case_id: "DENY" for case_id, *_ in SHOULD_DENY}
EXPECTED.update({case_id: "WARN" for case_id, *_ in SHOULD_WARN})
EXPECTED.update({case_id: "silent" for case_id, *_ in SHOULD_STAY_SILENT})
CASES = {case_id: builder for case_id, builder, _ in
         SHOULD_DENY + SHOULD_WARN + SHOULD_STAY_SILENT}

build_all(CASES)

wrong = 0
for label, group, want in (("should DENY", SHOULD_DENY, "DENY"),
                           ("should WARN", SHOULD_WARN, "WARN"),
                           ("should STAY SILENT", SHOULD_STAY_SILENT,
                            "silent")):
    print(f"{label}:")
    for case_id, builder, desc in group:
        got = build_and_verdict(HOOK, case_id)
        wrong += got != want
        print(f"  {got:<6} {case_id:<4} {desc}")
    print()

total = len(CASES)
print(f"{total - wrong}/{total} correct"
      + ("" if wrong == 0 else f"  ({wrong} WRONG)"))

# ------------------------------------------------------------ mutation harness

MUTATIONS = {
    "nested_pieces_are_refusal_only": (
        "a nested `-c` piece contributes a refusal and never a reading",
        [("    if deny_only:\n        return None", "    if False:\n        return None")],
        {"S1973d"},
    ),
    "override_carried_onto_nested_piece": (
        "a real override before the wrapper reaches the nested piece",
        [("    overrides = _override_by_piece(command)",
          "    overrides = {}")],
        {"S1973e", "S1973f", "S1973g", "S1973i", "S1973j"},
    ),
    # `export_needs_a_nested_shell` was declared here and is gone. The
    # guarantee it pinned -- an override reaches only a command that really
    # runs a nested shell -- is now STRUCTURAL: `_override_by_piece` records a
    # piece only inside `for piece in nested_shell_commands(raw)`, so a
    # command with no nested shell contributes none and there is no conjunct
    # left to revert. D1973l still covers the behaviour.
    "override_is_scoped_to_its_own_piece": (
        "a prefix override authorizes only the pieces of the argv it heads, "
        "not every piece in the compound command",
        [("                           assume_override=overrides.get(piece, False))",
          "                           assume_override=any(overrides.values()))")],
        {"D1973q", "D1890d"},
    ),
    "override_must_head_a_simple_command": (
        "the override counts as an assignment at an argv head, not as a mention",
        [("        if not ASSIGNMENT.match(token):\n            return False",
          "        if not ASSIGNMENT.match(token):\n            continue")],
        # D1973f is deliberately NOT here. It used to be the only case, and it
        # stopped flipping once the override was scoped to the command carrying
        # the nested shell: `grep -r ALLOW_FORCE_PUSH=1 hooks/` is a different
        # simple command, so the scoping check refuses it before contiguity is
        # consulted. Declaring a case that no longer discriminates is how a
        # clause goes quietly untested, so the clause now names the one shape
        # that does -- an override behind a wrapper's own argument.
        {"D1973g"},
    ),
    "export_must_be_reached": (
        "an `export` counts only where bash really runs it -- not inside a "
        "subshell, and not on the dead side of a short-circuit",
        [("    if region or sep in _EXPORT_CONDITIONAL_SEPS "
          "or after in FORK_SEPS:\n        return",
          "    if False:\n        return")],
        # D1973i is deliberately absent: a subshell export is caught by the
        # scope clause below before reachability is consulted, so declaring
        # it here would hide that this clause rests on the branch case alone.
        # D1973n rides on it because this anchor reverts the whole guard,
        # region included; `export_region_guard` reverts only that term.
        # A background `&` has its own clause, `chained_export_before_a_fork`,
        # which refuses D7972f, D7982a and D7982b too.
        {"D1973j", "D1973n", "D7972d", "D7972e", "D7989d", "D7989e", "D7989f",
         "D7995f", "D7995g", "D7995h", "D7995j"},
    ),
    "chained_export_before_a_fork": (
        "an `export` that `&&` or `||` joins to what follows does not count "
        "when a background `&` comes later",
        [('    if forks_later and after != ";":', "    if False:")],
        {"D7989a", "D7989b"},
    ),
    "export_that_a_semicolon_ends": (
        "a later `&` leaves an export that a `;` ends alone",
        [('    if forks_later and after != ";":', "    if forks_later:")],
        {"S7972d"},
    ),
    "export_holding_a_substitution": (
        "an `export` that an unquoted `$(`, `=(` or `<(` splits does not count",
        [('    if argv[-1].endswith(("$", "=", "<", ">")):', "    if False:")],
        {"D7989g", "D7995b", "D7995c"},
    ),
    "export_behind_a_program": (
        "an `export` behind a wrapper that starts a program does not count",
        [('if argv[0] != "export" or not runs_builtin:', 'if argv[0] != "export":')],
        {"D7995d", "D7995e", "D7995i"},
    ),
    "export_behind_a_builtin_wrapper": (
        "`command` and `builtin` run the `export` in this shell",
        [('RUNS_BUILTINS = {"builtin", "command"}', "RUNS_BUILTINS = set()")],
        {"S7995a"},
    ),
    "time_keyword_comes_first": (
        "`time` runs the `export` in this shell only as the first word",
        [(' or argv[0] == "time" and len(argv) == len(raw))', ' or argv[0] == "time")')],
        {"D7995i"},
    ),
    "hidden_block_after_a_lead_word": (
        "`then` can stand before the `time` of a `time -p if`",
        [("argv[:lead + 1]", "argv[:1]")],
        {"D7995j"},
    ),
    "hidden_block": (
        "`coproc`, `function` and `time` can stand before an `if`",
        [('BEFORE_BLOCK = {"coproc", "function", "time"}', "BEFORE_BLOCK = set()")],
        {"D7995f", "D7995g", "D7995h", "D7995j"},
    ),
    "export_in_a_brace_group": (
        "an `export` in an open `{ ...; }` group does not count",
        [('argv.count("{")', "0")],
        {"D7989d", "D7989e"},
    ),
    "closing_brace_ends_the_group": (
        "a leading `}` closes the group",
        [(' - (argv[0] == "}")', "")],
        {"S7989a"},
    ),
    "export_scope_is_a_prefix": (
        "an `export` reaches its own shell and the subshells under it, not "
        "a sibling subshell's",
        [("    return any(scope[:len(done)] == done for done in exported)",
          "    return bool(exported)")],
        {"D1973i", "D1890e", "D7995a", "D7995k"},
    ),
    # `_env_split_string`'s wrapper window is NOT declared here, and cannot
    # be: `verdict` puts the real `scripts/lib` on PYTHONPATH so a one-file
    # mutant can still import it, which is exactly what stops every nested
    # case reading as flipped under every clause -- and it also means a
    # mutation of `shellcmd.py` never reaches the subprocess. D1973m is the
    # end-to-end case; the direct checks live in `scripts/test_shellcmd.py`.
    "export_region_guard": (
        "an `export` inside a compound-statement body does not count, "
        "whether the push is wrapped or bare",
        [("    if region or sep in _EXPORT_CONDITIONAL_SEPS "
          "or after in FORK_SEPS:",
          "    if sep in _EXPORT_CONDITIONAL_SEPS or after in FORK_SEPS:")],
        {"D1973n", "D7989d", "D7989e", "D7995f", "D7995g", "D7995h", "D7995j"},
    ),
    "wrapper_arm_tracks_the_region": (
        "`_override_before_wrapper` counts the region too, rather than "
        "relying on a body keyword still heading the argv",
        [("        _record_export(exported, scope, raw, sep, after, region + braces, forks_later)",
          "        _record_export(exported, scope, raw, sep, after, 0, forks_later)")],
        {"D1973n", "D7989e"},
    ),
    "override_is_retired": (
        "an override set to something else, or unset, stops counting",
        [("    if _retires_override(argv):\n"
          "        exported[:] = [done for done in exported "
          "if scope[:len(done)] != done]\n"
          "        return",
          "    if False:\n        return")],
        {"D1973o", "D1973p", "D1973k"},
    ),
    "retirement_needs_a_standalone_assignment": (
        "a PREFIX assignment is scoped to the command it heads and retires "
        "nothing",
        [("    elif all(ASSIGNMENT.match(token) for token in argv):\n"
          "        tokens = argv",
          "    elif any(ASSIGNMENT.match(token) for token in argv):\n"
          "        tokens = argv")],
        {"S1973i"},
    ),
    "override_prefix_skips_wrappers": (
        "a transparent wrapper before the assignment leaves it a prefix",
        [("    while argv and os.path.basename(argv[0]) in "
          "COMMAND_WRAPPERS:\n        argv = argv[1:]\n"
          "    return _prefix_override(argv)",
          "    return _prefix_override(argv)")],
        {"S1973g"},
    ),
    "exported_override_reaches_a_bare_push": (
        "an exported override exempts an unwrapped push too",
        [("        override = override or _scope_exported(scope, exported)",
          "        pass")],
        {"S1973h", "S7972c", "S7972d", "S7989a", "S7995a", "S7995b", "S7995c"},
    ),
    "force_deny": (
        "a force push is refused",
        [('        if (flags["force"] and not flags["dry_run"] and not override\n'
          '                and not assume_override):\n'
          '            return "deny", DENY.format(segment=" ".join(argv))',
          "        pass")],
        {"D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8", "D9",
         "D1973a", "D1973b", "D1973c", "D1973d", "D1973e", "D1973f",
         "D1973g", "D1973h", "D1973i", "D1973j", "D1973k", "D1973l",
         "D7972a", "D7972b", "D7972c", "D7972d", "D7972e", "D7972f", "D7982a", "D7982b",
         "D7989a", "D7989b", "D7989c", "D7989d", "D7989e", "D7989f", "D7989g",
         "D7995a", "D7995b", "D7995c", "D7995d", "D7995e", "D7995f", "D7995g", "D7995h",
         "D7995i", "D7995j", "D7995k", "D7995l", "D1973m", "D1973n", "D1973o", "D1973p", "D1973q",
         "D1890a", "D1890b", "D1890c", "D1890d", "D1890e"},
    ),
    "force_ignores_lease": (
        "the refusal does NOT consult the lease -- `--force` disables it",
        [('        if (flags["force"] and not flags["dry_run"] and not override',
          '        if (flags["force"] and not flags["lease"] '
          'and not flags["dry_run"] and not override')],
        {"D5"},
    ),
    "force_token_exact": (
        "`--force` matches as an exact long option, so `--force-with-lease` "
        "is not one",
        [('            if base == "--force-with-lease" '
          'or name.startswith("--force-with-lease"):\n'
          '                flags["lease"] = not negated\n'
          "                continue",
          '            if base == "--force-with-lease" '
          'or name.startswith("--force-with-lease"):\n'
          '                flags["lease"] = not negated\n'
          '                flags["force"] = not negated\n'
          "                continue")],
        {"S1", "W3"},
    ),
    "negation_aware": (
        "`--no-*` forms are honoured in order, so a later one wins",
        [("                flags[LONG_FLAG[base]] = not negated",
          "                flags[LONG_FLAG[base]] = True")],
        {"D6", "S11"},
    ),
    "short_value_letter": (
        "a value-taking letter in a short cluster (`-o`) eats the next word",
        [("                if pos == len(letters) - 1:\n"
          "                    i += 1  # its value is the next word, "
          "not the remote\n"
          "                break",
          "                break")],
        {"W5"},
    ),
    "repo_option": (
        "`--repo <repository>` supplies the remote",
        [('                if base == "--repo" and not negated:\n'
          "                    repo_opt = value",
          "                pass")],
        {"W4"},
    ),
    "positional_remote_wins": (
        "a positional remote is read before `--repo`",
        [("    if positionals:\n"
          "        remote, specs = positionals[0], positionals[1:]\n"
          "    else:\n"
          "        remote, specs = repo_opt, []",
          "    if repo_opt:\n"
          "        remote, specs = repo_opt, positionals\n"
          "    else:\n"
          "        remote, specs = (positionals or [None])[0], positionals[1:]")],
        {"W3291"},
    ),
    "redirections_are_not_arguments": (
        "a redirection's words are dropped before the push is parsed",
        [("    return without_redirections(argv[i + 1:]), override",
          "    return argv[i + 1:], override")],
        {"W1915"},
    ),
    "stdin_scripts_are_read": (
        "a script fed to a shell on stdin is scanned for a refusal",
        [("            from_stdin = _stdin_pieces(command)",
          "            from_stdin = {}")],
        {"D1890a", "D1890b", "D1890c", "D1890d", "D1890e"},
    ),
    "stdin_override_is_carried": (
        "an override heading the shell reaches its stdin script",
        [("carried.get(outer, False) or (\n"
          "                bool(readings) and all(readings))",
          "carried.get(outer, False)")],
        {"S1890a", "S1890c"},
    ),
    "override": (
        "a real `ALLOW_FORCE_PUSH=1` assignment clears the refusal",
        [('        if (flags["force"] and not flags["dry_run"] and not override\n'
          '                and not assume_override):',
          '        if (flags["force"] and not flags["dry_run"]\n'
          '                and not assume_override):')],
        # S1973h rides on this clause too: its override arrives from an
        # earlier `export` rather than from a prefix, and both feed the same
        # `not override` conjunct in the refusal.
        {"S2", "S1973h", "S7972b", "S7972c", "S7972d", "S7989a",
         "S7995a", "S7995b", "S7995c"},
    ),
    "out_of_scope_gate": (
        "dry-run, delete, ref-set, and unparsed pushes get no reading",
        [('        if flags["dry_run"] or flags["delete"] or flags["refset"] '
          "or not ok:\n            continue",
          "        pass")],
        # S3 flips too: the deny path already excludes `--dry-run` on its own,
        # so without this gate a dry run over a diverged remote takes the
        # reading and warns. The harness caught the set being under-declared.
        {"S3", "S4", "S12", "S15"},
    ),
    "branches_is_all": (
        "`--branches` is an alias of `--all`",
        [('    "--branches": "refset",   # `git push -h`: "alias of --all"', "")],
        {"S12"},
    ),
    "local_is_the_source_ref": (
        "the local side of the comparison is the ref being PUSHED, not HEAD",
        [('        local = _git(["rev-parse", "--verify", "--quiet", '
          'source + "^{commit}"],\n'
          "                     timeout=5, cwd=cwd)",
          '        local = _git(["rev-parse", "HEAD"], timeout=5, cwd=cwd)')],
        # Also covers the deletion and wildcard refspecs: this one read is
        # what declines them, so reverting it makes both warn about the
        # currently checked-out branch instead.
        {"W6", "S16", "S13", "S14"},
    ),
    "deny_scans_every_command": (
        "the refusal pass examines every simple command, not just the first",
        [("    for argv, flags, _pos, _repo, _ok, override, _cwd in parsed:\n"
          '        if (flags["force"] and not flags["dry_run"] and not override',
          "    for argv, flags, _pos, _repo, _ok, override, _cwd in "
          "parsed[:1]:\n"
          '        if (flags["force"] and not flags["dry_run"] and not override')],
        {"D9"},
    ),
    "on_source_is_not_the_HEAD_sentinel": (
        "whether you are on the pushed branch is decided by comparing refs, "
        "not by testing the `HEAD` sentinel",
        [("        if on_source:", '        if source == "HEAD":')],
        {"W7"},
    ),
    "reconcile_uses_the_pushed_ref": (
        "the remediation commands operate on the ref being pushed",
        [("        if on_source:\n"
          '            reconcile = (f"    {gitc}fetch origin {branch}\\n"',
          "        if True:\n"
          '            reconcile = (f"    {gitc}fetch origin {branch}\\n"')],
        {"W6"},
    ),
    "warning_names_the_pushed_ref": (
        "the WARN text names the ref actually compared, not always HEAD",
        [('        srclabel = ("your local HEAD" if source == "HEAD"\n'
          '                    else f"your local `{source}`")',
          '        srclabel = "your local HEAD"')],
        {"W6"},
    ),
    "ancestor_gate": (
        "a remote tip that IS an ancestor of HEAD is a fast-forward and "
        "warns about nothing",
        [("        if anc.returncode == 0:\n            continue  # plain "
          "fast-forward; nothing at risk",
          "        if False:\n            continue")],
        # S1, S2 and S11 are fast-forward pushes too, so removing the gate
        # makes all of them warn -- the harness caught this set being
        # under-declared the first time. S17 and S38 join them: each is a
        # fast-forward READ IN THE RIGHT DIRECTORY, so both flip here as well
        # as under the `cd` clause below. S1973h joins them once its exported
        # override clears the refusal and lets it reach Pass 2 at all.
        {"S1", "S2", "S5", "S11", "S17", "S38", "S1973h"},
    ),
    "subcommand": (
        "only `git push` matches, not another git subcommand",
        [('    if i >= len(argv) or argv[i] != "push":\n'
          "        return None, False, ()",
          "    pass")],
        {"S10"},
    ),
    "cd_moves_the_push": (
        "a `cd` earlier in the compound command moves the directory the push "
        "runs in",
        [("        if head and head[0] in CD_WORDS:\n"
          "            if region or sep in BRANCH_SEPS or after in "
          "FORK_SEPS:\n"
          "                dirs[scope] = None\n"
          "            else:\n"
          "                dirs[scope] = _resolve_cd(head, dirs[scope])\n"
          "            continue",
          "        if head and head[0] in CD_WORDS:\n"
          "            continue")],
        # S23, S24 and S27-S31 do NOT flip: their `cd` is declined rather than
        # applied, and a `cd` that is not applied at all leaves the same
        # directory. W14-W16 and S38 do flip: a case statement changes which
        # scope the push lands in, never whether the `cd` before it applies.
        {"S17", "S18", "S38", "W8", "W11", "W12", "W13", "W14", "W15",
         "W16", "W7982"},
    ),
    "branch_region_declines": (
        "a compound statement opens a REGION, so every `cd` in its body is "
        "declined rather than only the one carrying the keyword",
        # Anchored on the region's USE rather than on `BLOCK_OPEN`: the
        # condition test below sits inside the same `head[0] in BLOCK_OPEN`
        # arm, so emptying that set would revert two clauses at once and
        # report a flip set neither of them owns.
        [("            if region or sep in BRANCH_SEPS or after in "
          "FORK_SEPS:",
          "            if sep in BRANCH_SEPS or after in FORK_SEPS:")],
        # S27 and S28 are the shapes a keyword-only test missed: their `cd` is
        # not the body's first command, so no keyword reaches it. S32 and S33
        # do NOT flip: their `cd` is the condition rather than the body, and
        # a separate clause declines it.
        {"S23", "S27", "S28"},
    ),
    "alternative_cd_declines": (
        "a `cd` the shell may never reach -- an `||` alternative, or a "
        "pipeline element -- makes the directory indeterminate rather than "
        "moving it",
        [('BRANCH_SEPS = {"||", "|"}', "BRANCH_SEPS = set()")],
        # D1973j does NOT ride on this clause, although it is a dead-side
        # `export`: `_record_export` reads `_EXPORT_CONDITIONAL_SEPS`, which
        # is deliberately wider than `BRANCH_SEPS` because the two readers
        # fail in opposite directions.
        {"S24", "S31", "S36", "S37"},
    ),
    "forked_cd_declines": (
        "a `cd` the shell forks into a subshell of its own -- backgrounded, "
        "or piped -- moves no directory the push can see",
        [('FORK_SEPS = {"&", "|"}', "FORK_SEPS = set()")],
        # S34 and S35 are the same decline reached by two shapes whose `&`
        # this clause could not see until it was recovered: one written at the
        # end of a line, and one backgrounding the whole AND-OR list.
        {"S29", "S30", "S34", "S35", "S7982a", "S7982b", "D7989f"},
    ),
    "separator_is_tracked": (
        "each simple command carries the operator before it, which is what "
        "tells an `||` alternative from an `&&` chain",
        [("                        sep = _next_sep(sep, ch)",
          "                        pass")],
        # S23, S27 and S28 cannot see this: their decline comes from the
        # region an `if` opened, which no separator reports.
        # D1973j rides on this clause: an `export` on the dead side of a
        # short-circuit is recognized from its LEADING separator, so losing
        # the separator makes it count and the refusal disappears.
        {"S24", "S31", "S36", "S37", "D1973j", "D7972d", "D7972e",
         "S35", "S7982a", "S7982b"},
    ),
    "separator_reads_the_first_operator": (
        "the leading punctuation run reports the operator it STARTS with, so "
        "the `;` a newline leaves behind cannot overwrite the `||` or `|` "
        "before it",
        [("                    if sep and ch != sep[-1]:\n"
          "                        frozen = True\n"
          "                    else:\n"
          "                        sep = _next_sep(sep, ch)",
          "                    sep = _next_sep(sep, ch)")],
        # Only the end-of-line spelling can see this: S24 and S31 write the
        # operator and the `cd` on one line, so each run is one operator --
        # `||` and `|` -- which folding leaves unchanged.
        {"S36", "S37"},
    ),
    "trailing_separator_is_tracked": (
        "each simple command also carries the operator after it, which is the "
        "only side a fork is visible from",
        # Anchored on the assignment alone rather than on the loop around it:
        # the loop now also carries the first-operator break, and blanking the
        # pair would revert two clauses at once.
        [("                trailing = _next_sep(trailing, ch)",
          "                pass")],
        # S7972d: without its `;`, the export looks joined to what follows.
        {"S29", "S30", "S34", "S35", "S7982a", "S7982b", "D7989f", "S7972d"},
    ),
    "trailing_separator_reads_the_first_operator": (
        "a punctuation run reports the operator it STARTS with, so the `;` a "
        "newline leaves behind cannot overwrite the `&` before it",
        [("                if trailing and ch != trailing[-1]:\n"
          "                    break\n", "")],
        # Only the end-of-line spelling can see this: S29 writes the `&` and
        # the next command on one line, so its run is a single character.
        {"S34"},
    ),
    "background_forks_the_whole_list": (
        "a `&` backgrounds the AND-OR list before it, so the trailing "
        "operator propagates backwards across `&&` and `||`",
        [('            cmds[i] = (scope, argv, sep, "&")', "            pass")],
        {"S35", "S7982a", "S7982b"},
    ),
    "split_word_keeps_its_operator": (
        "the words before an unquoted `$(` or `=(` get the operator that "
        "follows the whole command",
        [('            trailing = (here[2] or here[3]) if here else ""', '            pass')],
        {"S7982a", "S7982b"},
    ),
    "split_word_reads_past_its_own_rest": (
        "that operator can come after more words of the same command",
        [('(here[2] or here[3]) if here', 'here[2] if here')],
        {"S7982b"},
    ),
    "split_word_needs_its_parenthesis": (
        "a `case` pattern that ends in `=` splits no word",
        [('if not trailing and t[0] == "(" and', 'if not trailing and')],
        {"W7982"},
    ),
    "condition_cd_declines": (
        "a `cd` in a compound statement's own condition is declined, though "
        "it shares an argv with the keyword and the region never sees it",
        [("            if skip < len(cond) and cond[skip] in CD_WORDS:\n"
          "                dirs[scope] = None",
          "            if False:\n"
          "                dirs[scope] = None")],
        {"S32", "S33"},
    ),
    "unexpanded_value_declines": (
        "a `$name` or a command substitution names no directory, so it is "
        "declined rather than joined on as a literal path component",
        [('    if "$" in target or "`" in target:\n'
          "        return None  # unexpanded; resolving it means simulating "
          "the shell",
          "    pass")],
        {"S25"},
    ),
    "tilde_is_expanded": (
        "a leading `~` is expanded the way the shell would have expanded it, "
        "and an unknown user declines",
        [('    if target.startswith("~"):\n'
          "        target = os.path.expanduser(target)\n"
          '        if target.startswith("~"):\n'
          "            return None  # an unknown user",
          "    pass")],
        {"S26"},
    ),
    "indeterminate_cd_declines": (
        "a `cd` that cannot be resolved declines the reading rather than "
        "falling back to the hook's own directory",
        [("        if cwd is None:\n            continue",
          "        if cwd is None:\n            cwd = os.getcwd()")],
        # S19 and S20 reach the same gate by a different route: their
        # directory is indeterminate because the REPOSITORY was redirected,
        # not because a `cd` was. S32 and S33 reach it because a `cd` in a
        # condition is declined without being resolved.
        {"S18", "S19", "S20", "S32", "S33"},
    ),
    "dash_c_moves_the_push": (
        "the push's own `-C` values are read out, not skipped as option noise",
        [('            if argv[i] == "-C" and i + 1 < len(argv):\n'
          "                cdirs.append(argv[i + 1])\n"
          "            i += 2",
          "            i += 2")],
        {"W9"},
    ),
    "base_is_the_payload_cwd": (
        "the directory a push starts in is the Bash call's own `cwd`, not the "
        "hook process's",
        [('        verdict = evaluate_every_shell(command, payload.get("cwd"))',
          "        verdict = evaluate_every_shell(command)")],
        {"W10"},
    ),
    "subshell_scopes_cd": (
        "a subshell's parentheses are tracked, so a `cd` inside one does not "
        "leak onto a push outside it",
        # Anchored on the parenthesis clause alone, NOT on the `for ch in t`
        # loop around it: that loop also derives the separator each simple
        # command carries and tracks the `case` statements open, and blanking
        # it would revert three clauses at once and report a flip set none of
        # them owns. Only the PUSH is suppressed, which is enough: with
        # nothing ever pushed, `len(scopes) > 1` is never true and the pop
        # below cannot fire either.
        [('                if ch == "(" and not pattern:\n'
          "                    opened += 1\n"
          "                    scopes.append(scopes[-1] + (opened,))",
          "                if False:\n"
          "                    opened += 1\n"
          "                    scopes.append(scopes[-1] + (opened,))")],
        # W11's `cd` shares the subshell with its push, so it still applies
        # when every command reads as root -- which is what makes the pair a
        # two-sided pin rather than one case asserting silence. S39 is the
        # same pin around a case statement: its `cd` is in the OUTER subshell,
        # so a leak past the closing parenthesis reaches the push after it.
        # D1973i and D1890e ride on this clause: an `export` is scoped to its subshell
        # by the same parentheses tracking, so losing the scope lets it reach
        # a push outside the subshell.
        {"S21", "S22", "S39", "D1973i", "D1890e", "S7982a", "S7982b",
         "D7995a", "D7995k"},
    ),
    "subshells_have_identities": (
        "a subshell is identified, not merely counted, so a `cd` in one does "
        "not leak into its next SIBLING",
        [("                    opened += 1\n"
          "                    scopes.append(scopes[-1] + (opened,))",
          "                    scopes.append(scopes[-1] + (len(scopes),))")],
        # S21's push sits outside the parentheses, so a depth-shaped label
        # leaves it correct; only the sibling shape can see the difference.
        {"S22"},
    ),
    "case_pattern_is_not_a_subshell": (
        "a `)` that closes a `case` pattern pops no subshell, though it is "
        "the same character one closes with",
        [('                elif ch == ")" and pattern:\n'
          "                    cases[-1][1] = False\n"
          '                elif ch == ")" and len(scopes) > 1:',
          '                elif ch == ")" and len(scopes) > 1:')],
        {"W14", "W15", "W16", "S38", "S7972c"},
    ),
    "case_terminator_restores_pattern_position": (
        "a `;;` returns the case to pattern position, so every clause's `)` "
        "is read as a pattern and not only the first one's",
        [('                elif (ch in ";&" and prev == ";" and cases\n'
          "                        and cases[-1][0] == len(scopes)):\n"
          "                    cases[-1][1] = True",
          "                elif False:\n"
          "                    cases[-1][1] = True")],
        # Only a case of MORE than one clause can see this: W14's push sits in
        # the first clause, whose pattern position comes from the `in`.
        {"W15", "S7972c"},
    ),
    "case_pattern_begins_at_in": (
        "pattern position begins at the case's `in`, so parentheses in the "
        "SUBJECT are read as a subshell rather than as a pattern",
        [("        cases.append([depth, False, False])",
          "        cases.append([depth, True, True])")],
        {"W16"},
    ),
    "brace_group_is_transparent": (
        "a brace group's punctuation is stripped as a lead word, so the `cd` "
        "inside one is visible and outlives the closing brace",
        [('              "{", "}"}', "              }")],
        {"W12"},
    ),
    "remediation_quotes_the_directory": (
        "the directory is shell-quoted, so a `git -C` line naming a path with "
        "a space is still runnable",
        [("        gitc = f\"git -C {shlex.quote(cwd)} \" if moved else "
          '"git "',
          '        gitc = f"git -C {cwd} " if moved else "git "')],
        {"W13"},
    ),
    "git_dir_option_declines": (
        "`--git-dir`/`--work-tree` name a repository, so the reading is "
        "declined rather than taken in the session's",
        [('GIT_REPO_OPTS = {"--git-dir", "--work-tree"}',
          "GIT_REPO_OPTS = set()")],
        {"S19"},
    ),
    "git_dir_env_declines": (
        "the `GIT_DIR=`/`GIT_WORK_TREE=` env spellings decline the same way",
        [('GIT_ENV_REDIRECT = ("GIT_DIR=", "GIT_WORK_TREE=")',
          "GIT_ENV_REDIRECT = ()")],
        {"S20"},
    ),
    "warning_names_the_directory": (
        "a reading taken somewhere other than the call's own directory says "
        "where, and qualifies every remediation command with `git -C`",
        [("        moved = os.path.realpath(cwd) != os.path.realpath(base)",
          "        moved = False")],
        {"W8", "W9", "W11", "W12", "W13", "W14", "W15", "W16", "W7982"},
    ),
}

print("\nmutation tests (revert one clause, see which cases flip):")
mutation_wrong = 0
# Half the processors: other suites, some with time limits, run beside this one.
WORKERS = max(2, (os.cpu_count() or 2) // 2)
with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(WORKERS) as POOL:
    for clause, (statement, edits, expected_flips) in MUTATIONS.items():
        mutated = SOURCE
        for find, replace in edits:
            if mutated.count(find) != 1:
                sys.exit(f"FATAL: clause {clause}'s anchor is not present "
                         f"exactly once in {HOOK} (found "
                         f"{mutated.count(find)}). The mutation harness is "
                         "measuring nothing; re-derive the anchor.\n---\n"
                         f"{find}\n---")
            mutated = mutated.replace(find, replace)

        path = os.path.join(tmp, f"mutant-{clause}.py")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(mutated)

        # Re-run a case ONCE before calling it flipped.
        #
        # The guard fails open on any subprocess timeout, so a slow
        # `ls-remote` under load yields "silent" and reads as a mutation
        # flip. Observed once here: `negation_aware` reported flipping W3,
        # whose flags are provably identical under that mutant, and a clean
        # re-run showed 14/14. A genuine flip is deterministic and survives
        # the retry, so this removes the flake without masking a regression.
        # The first runs share the processors: one at a time, this harness
        # took 8 minutes on Linux and over 30 on Windows (ai-config#7730).
        verdicts = POOL.map(lambda cid: build_and_verdict(path, cid), CASES)
        suspects = [cid for cid, got in zip(CASES, list(verdicts)) if got != EXPECTED[cid]]
        flipped = {cid for cid in suspects if build_and_verdict(path, cid) != EXPECTED[cid]}

        ok = flipped == expected_flips
        mutation_wrong += not ok
        if not flipped and expected_flips:
            note = "NOTHING FLIPPED -- this clause is untested"
        elif ok:
            note = ("flipped " + ", ".join(sorted(flipped))
                    if flipped else "flipped nothing, as declared")
        else:
            note = (f"flipped {sorted(flipped)}, expected "
                    f"{sorted(expected_flips)}")
        print(f"  {'ok  ' if ok else 'WRONG'} {clause:<22} {statement}\n"
              f"         {note}")

print(f"\n{len(MUTATIONS) - mutation_wrong}/{len(MUTATIONS)} clauses behaved "
      "as declared under reversion")

# A Git Bash `cd /c/...` or `-C /c/...` target must reach git as `C:/...`:
# native Windows Python cannot use the MSYS form as a `cwd` (measured:
# NotADirectoryError, WinError 267), and on Python 3.13 `os.path.isabs` calls
# it relative, so it was joined onto the current directory. The rewrite is off
# on Linux, where CI runs, so it is forced here to pin the wiring.
import importlib.util as _ilu
_spec = _ilu.spec_from_file_location("ncp_msys", HOOK)
_ncp = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(_ncp)
_real_native = _ncp.native_path
msys_ok = _real_native("/c/Users/x", True) == "C:/Users/x"
print(f"{'ok  ' if msys_ok else 'WRONG'} the hook loads shellcmd's native_path")
_ncp.native_path = lambda path, is_windows=None: _real_native(path, True)
try:
    expanded = _ncp._shell_expand("/c/Users/x/repo")
finally:
    _ncp.native_path = _real_native
expand_ok = expanded == "C:/Users/x/repo"
print(f"{'ok  ' if expand_ok else 'WRONG'} _shell_expand hands on a native path "
      f"for a Git Bash target (got {expanded!r})")
wrong += (not msys_ok) + (not expand_ok)

# Broken install (no `scripts/lib`): deny only force-push-shaped commands
# and allow the rest (ai-config#3178).
_broken = tempfile.mkdtemp()
_TMPDIRS.append(_broken)
os.makedirs(os.path.join(_broken, "hooks"))
_broken_hook = os.path.join(_broken, "hooks", os.path.basename(HOOK))
shutil.copy(HOOK, _broken_hook)
for _cmd, _want in (("git push --force origin b", True),
                    ("git push -fu origin b", True),
                    ("git push origin b", False),
                    ("ALLOW_FORCE_PUSH=1 git push -f origin b", False),
                    ("X=1 ALLOW_FORCE_PUSH=1 git push -f origin b", False),
                    ("git push -f origin b; ALLOW_FORCE_PUSH=1 true", True),
                    ("git commit -m 'push -f' && ls", False),
                    ("git\tpush --force origin b", True),
                    ("git push --force # ALLOW_FORCE_PUSH=1", True)):
    _env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    _proc = subprocess.run(
        [sys.executable, _broken_hook],
        input=json.dumps({"tool_name": "Bash",
                          "tool_input": {"command": _cmd}}),
        capture_output=True, text=True, env=_env)
    _denied = '"deny"' in _proc.stdout
    _ok = _proc.returncode == 0 and _denied == _want
    print(f"{'ok  ' if _ok else 'WRONG'} broken install: {_cmd!r} "
          f"{'denied' if _want else 'allowed'}")
    wrong += not _ok

for d in _TMPDIRS:
    shutil.rmtree(d, ignore_errors=True)

sys.exit(1 if (wrong or mutation_wrong) else 0)
