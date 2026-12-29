"""Test the flag-reset-hard-uncommitted-work guard, clause by clause.

Test case #1 is the incident verbatim: a base commit, a throwaway "probe"
commit on top of it, then UNRELATED uncommitted edits to two already-tracked
files, then `git reset --hard <base-sha>` -- the exact shape of the
2026-08-09 `ucdavis/bcs` incident (a synthetic-secret probe commit dropped
with `reset --hard`, taking unrelated `.Rbuildignore`/`NEWS.md` edits with
it). Per `shared/workflow/algorithmatize-checks.md`'s "Test the instrument
against the incident that prompted it, verbatim", the fixture reproduces the
INCIDENT'S OWN SEQUENCE (commit, then a second commit, then dirty the tree,
then reset to the first) rather than a shorter summary of "some dirty
files exist somewhere".

Like `test-flag-add-a-outside-pathspec.py`, this hook reads LIVE repository
state, so each case is a real scratch git repo, not just a JSON payload.

The second half is the MUTATION harness described in
`shared/principles/fail-fast.md`'s "A guard whose condition ANDs several
clauses masks its own mutation test the same way".

Run:  python3 hooks/test-flag-reset-hard-uncommitted-work.py \\
          hooks/flag-reset-hard-uncommitted-work.py
"""
import json
import os
import posixpath
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "scripts", "lib"))
from git_config_env import isolate_test_process  # noqa: E402
from shell_fixtures import sh_path  # noqa: E402

isolate_test_process()

HOOK = os.path.realpath(sys.argv[1])


def _run(cwd, *args, check=True):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True,
                          text=True, check=check)


def _write(path, *parts, content="x\n"):
    full = os.path.join(path, *parts)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8") as handle:
        handle.write(content)


def bash(command):
    return {"tool_name": "Bash", "tool_input": {"command": command}}


# ---------------------------------------------------------------- fixtures
# Each returns (repo_path, command) -- the command embeds the base commit's
# own SHA, which only exists once the fixture repo is built, so the command
# is built alongside the repo rather than declared as a static string.

def _new_repo():
    path = sh_path(tempfile.mkdtemp())
    _run(path, "init", "-q")
    _run(path, "config", "user.email", "t@t.com")
    _run(path, "config", "user.name", "t")
    return path


def _head(path):
    return _run(path, "rev-parse", "HEAD").stdout.strip()


def incident_case(path):
    """TEST CASE #1: base commit, a probe commit on top, then unrelated
    uncommitted edits to files the base commit already tracked -- then
    `git reset --hard <base>`."""
    _write(path, "NEWS.md")
    _write(path, ".Rbuildignore")
    _run(path, "add", "NEWS.md", ".Rbuildignore")
    _run(path, "commit", "-qm", "init")
    base = _head(path)

    _write(path, "probe.txt", content="secret\n")
    _run(path, "add", "probe.txt")
    _run(path, "commit", "-qm", "probe")

    _write(path, "NEWS.md", content="unrelated edit\n")
    _write(path, ".Rbuildignore", content="unrelated edit\n")
    return f"git reset --hard {base}"


def clean_hard_case(path):
    """A commit to drop, but nothing else uncommitted -- reset --hard here
    discards only the commit itself, which reflog can always recover."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    base = _head(path)

    _write(path, "probe.txt", content="secret\n")
    _run(path, "add", "probe.txt")
    _run(path, "commit", "-qm", "probe")
    return f"git reset --hard {base}"


def bare_hard_dirty_case(path):
    """`git reset --hard` with NO ref -- defaults to HEAD, still discards
    uncommitted tracked changes."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return "git reset --hard"


def staged_only_dirty_case(path):
    """A STAGED (not committed) change -- must still warn, since --hard
    discards the index too, not just the working tree."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="staged\n")
    _run(path, "add", "tracked.txt")
    return "git reset --hard"


def untracked_only_case(path):
    """Only an UNTRACKED file present -- `reset --hard` never touches
    untracked files (that is `git clean`'s job), so this must not warn."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "scratch.md")
    return "git reset --hard"


def mixed_case(path):
    """A dirty tracked file present alongside an untracked one -- must warn
    (about the tracked one), regardless of the untracked file also there."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    _write(path, "scratch.md")
    return "git reset --hard"


def plain_reset_case(path):
    """`git reset` with NO `--hard` -- unstages only, never discards
    working-tree content, so this must not warn even on a dirty tree."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return "git reset"


def mixed_mode_flags_case(path):
    """`--mixed` and `--hard` both present (redundant, but valid syntax --
    the LAST mode wins in real git); `--hard` is present, so this must warn."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return "git reset --mixed --hard"


def lead_word_case(path):
    """A lead word (`sudo`) and an assignment are both skipped before
    matching the invocation."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return "sudo FOO=1 git reset --hard"


def shell_c_wrapped_case(path):
    """ai-config#1973: wrapping the discard in a shell's `-c` argument.

    `shlex` collapses the embedded command into ONE opaque token, so `argv[0]`
    is the interpreter and `rest[0] != "git"` rejected it before any subcommand
    was read. Measured silent on `main` against a dirty tree -- which is the
    measurement this needs, since a clean tree makes the BARE form silent too
    and the probe then distinguishes nothing.
    """
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return 'sh -c "git reset --hard origin/main"'


def nested_reset_clean_tree_case(path):
    """A nested `reset --hard` over a CLEAN tree stays silent, as the bare form does.

    This is the over-block the stationary shortcut exists to remove. The
    unscoped path returns before the M4 status gate, so while every nested
    piece took it, `sh -c "git reset --hard"` warned over a tree with nothing
    to lose while `git reset --hard` on the same tree was silent -- a guard
    strictly noisier for a wrapped command than a bare one, in the direction
    that trains people to ignore it (round 4 finding 7).

    The tree is left CLEAN deliberately: committed and untouched.
    """
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    return 'sh -c "git reset --hard"'


def nested_cd_then_reset_case(path):
    """A nested piece that MOVES, so the unscoped report is the right one.

    W1973a/b carry no `cd`, so the nested shell provably starts where the
    outer command did and the ordinary local reading -- status gate and file
    list -- is sound for them. This case is the other half: once a `cd` is in
    the piece, the directory really is unknowable from here, and the guard
    must fall back to the note that lists nothing.

    Without this case the unscoped path has no coverage at all, which is how
    it would go quietly dead the moment the stationary shortcut was added.
    """
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return 'sh -c "cd /nonexistent-elsewhere && git reset --hard origin/main"'


def nested_git_dir_redirect_case(path):
    """A nested piece that redirects the REPOSITORY without moving the shell.

    `GIT_DIR=/other/.git git reset --hard` runs `cd` nowhere, so a shortcut
    asking only "does this text contain a `cd`" read it as acting here and
    listed THIS repository's dirty files as what would be lost -- the
    cross-repository report `NOTE_NESTED_UNSCOPED` calls worse than silence
    (ai-config#3645 pre-merge gate, finding 2).
    """
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return ('sh -c "GIT_DIR=/nonexistent-elsewhere/.git '
            'git reset --hard origin/main"')


def nested_eval_cd_case(path):
    """A nested piece that moves the shell with no `cd` TOKEN in it.

    `eval 'cd /other'` is one quoted token whose basename is `other`, so a
    token scan for `cd` finds nothing while the shell really moves --
    measured: `sh -c "eval 'cd /tmp'; pwd"` prints `/tmp`. The sibling of the
    case above, for the other half of the same wrong premise.
    """
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return ('sh -c "eval \'cd /nonexistent-elsewhere\'; '
            'git reset --hard origin/main"')


def nested_work_tree_redirect_case(path):
    """`GIT_WORK_TREE=` alone, without the `GIT_DIR=` its sibling case uses.

    Each redirect spelling needs its own case: reverting them one at a time
    left the suite at 42/42 while only `GIT_DIR=` was exercised
    (ai-config#3645 self-review, finding 4).
    """
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return ('sh -c "GIT_WORK_TREE=/nonexistent-elsewhere '
            'git reset --hard origin/main"')


def nested_common_dir_redirect_case(path):
    """`GIT_COMMON_DIR=`, the one spelling beyond the sibling guard's pair."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return ('sh -c "GIT_COMMON_DIR=/nonexistent-elsewhere/.git '
            'git reset --hard origin/main"')


def nested_git_dir_option_case(path):
    """A `--git-dir` OPTION in a sibling command of the same piece.

    Deliberately not `git --git-dir=X reset --hard`, which `offending_here`
    does not classify as a reset at all -- a pre-existing gap filed as
    ai-config#3661. The option only ever reaches `_may_change_repository`
    beside a command that IS classified, so that is the shape pinned here.
    """
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return ('sh -c "git reset --hard origin/main; '
            'git --git-dir=/nonexistent-elsewhere/.git log -1"')


def nested_dash_c_option_case(path):
    """A bare `-C` in a sibling command, for the same reason as above."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return ('sh -c "git reset --hard origin/main; '
            'git -C /nonexistent-elsewhere log -1"')


def nested_source_case(path):
    """`source` runs another file's `cd`s in this shell, with no `cd` token.

    The `eval` case's sibling, for the other half of `_OPAQUE_WORDS`.
    """
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return ('sh -c "source /nonexistent-elsewhere/env.sh; '
            'git reset --hard origin/main"')


def nested_dot_path_argument_case(path):
    """A bare `.` as a PATH argument is not the `source` builtin.

    `git add .` is one of the commonest shapes there is, and reading `.`
    positionally made it look like a `source`, so the piece lost the local
    reading -- file list included -- that the M5 shortcut exists to give it
    (ai-config#3645 review round 2). The expected report here is the ordinary
    local one, which is what distinguishes this case.
    """
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return 'sh -c "git add . ; git reset --hard origin/main"'


def nested_dot_source_case(path):
    """The same `.` as the COMMAND WORD really is `source`.

    The other direction of the case above, so scoping the check to the
    command word cannot be widened back to "never match a dot" without a
    case failing.
    """
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return ('sh -c ". /nonexistent-elsewhere/env.sh; '
            'git reset --hard origin/main"')


def nested_keyword_prefixed_cd_case(path):
    """A `cd` inside a branch body arrives with the keyword still attached.

    `_simple_commands` splits on operators only, so `then cd /other` hands
    back `["then", "cd", "/other"]` and the command word is `then`. Reading
    `argv[0]` without taking the prefix off first would call this piece
    stationary, which is the fail-open direction -- the shortcut would then
    list THIS repository's files for a command acting elsewhere.
    """
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return ('sh -c "if true; then cd /nonexistent-elsewhere; fi; '
            'git reset --hard origin/main"')


def nested_checkout_word_case(path):
    """A nested `git checkout <word>` is not classified against THIS repo.

    `_looks_like_path` calls `_resolves_as_ref`, which runs `git rev-parse` in
    the hook's own directory. For a nested piece that is the wrong repository,
    so the verdict turned on an accident: a word that happens to name a ref
    here read as a branch switch and stayed silent, while the same command
    with a word that does not read as a pathspec and warned about files in a
    repository the command never touches (ai-config#1973 review, round 4
    finding 3).

    The tree is left DIRTY so the silence is attributable to the
    classification rather than to the status gate, and the word is chosen not
    to resolve as a ref here -- which is the direction that used to warn.
    """
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return 'sh -c "cd /nonexistent-elsewhere && git checkout no-such-ref-xyz"'


def shell_c_cluster_case(path):
    """A `-c` inside a short-flag CLUSTER still hands over a command line.

    `bash -cx '...'` really runs it. The reference implementation this descent
    was extracted from anchors the `c` last (`-[a-z]*c`), which reads `-ec` and
    misses this.
    """
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return 'bash -cx "git reset --hard"'


def python_c_case(path):
    """A PYTHON `-c` argument is SOURCE, not a command line.

    `git reset --hard x` is a syntax error there, not a discard, so descending
    into it would warn about a command nobody ran. Only a shell's `-c` is
    followed.
    """
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return 'python3 -c "git reset --hard x"'


def mention_in_string_case(path):
    """A mention of the command inside a quoted string is not an
    invocation."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return "echo 'git reset --hard' > note.txt"


def heredoc_mention_case(path):
    """A heredoc that MENTIONS the command runs neither."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return "cat <<'EOF' > note.txt\ngit reset --hard\nEOF\n"


def different_subcommand_case(path):
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return "git status"


def other_subcommand_with_hard_token_case(path):
    """A different git subcommand that happens to carry a `--hard`-shaped
    token -- must not be mistaken for `git reset --hard`."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return "git tag --hard"


# ---------------------------------------------------- checkout/restore cases

def checkout_bare_path_case(path):
    """`git checkout <path>`, no `--`, and the path is not also a ref --
    the ai-config#1862 incident shape: reverts to the index, silently."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return "git checkout tracked.txt"


def checkout_dashdash_path_case(path):
    """`git checkout -- <path>` -- the explicit, unambiguous form."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return "git checkout -- tracked.txt"


def checkout_dot_case(path):
    """`git checkout .` -- the widest pathspec, deserving the loudest
    warning."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return "git checkout ."


def restore_bare_path_case(path):
    """`git restore <path>` with no `--staged` -- rewrites the working
    tree, the same hazard as `checkout <path>`."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return "git restore tracked.txt"


def checkout_ref_path_after_sep_case(path):
    """`git checkout <ref> -- <path>` -- a real ref before `--`, but the
    path after it is still discarded regardless of the ref's own safety."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _run(path, "branch", "other")
    _write(path, "tracked.txt", content="dirty\n")
    return "git checkout other -- tracked.txt"


def checkout_ambiguous_path_wins_case(path):
    """No branch shares the dirty file's name, so the sole positional
    argument fails ref resolution and is read as a path -- must warn."""
    _write(path, "shared")
    _run(path, "add", "shared")
    _run(path, "commit", "-qm", "init")
    _write(path, "shared", content="dirty\n")
    return "git checkout shared"


def checkout_ref_no_path_case(path):
    """`git checkout <ref>`, no path -- a plain branch switch, and git
    itself refuses one that would clobber local changes. Must NOT warn."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _run(path, "branch", "other")
    return "git checkout other"


def checkout_ambiguous_ref_wins_case(path):
    """A branch and a dirty tracked file share the SAME name, with no
    `--`. Real git resolves the ref, not the path -- this hook must agree,
    per its own stated disambiguation rule, or it would warn on a command
    that never touches the file at all."""
    _write(path, "shared")
    _run(path, "add", "shared")
    _run(path, "commit", "-qm", "init")
    _write(path, "shared", content="dirty\n")
    _run(path, "branch", "shared")
    return "git checkout shared"


def restore_staged_only_case(path):
    """`git restore --staged <path>` with no `--worktree` only rewrites
    the index -- the working-tree file is untouched, so this must not
    warn."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="staged\n")
    _run(path, "add", "tracked.txt")
    return "git restore --staged tracked.txt"


def checkout_dash_case(path):
    """`git checkout -` (previous branch) is a ref-shaped token, not a
    path -- must not warn even on a dirty tree."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _run(path, "checkout", "-qb", "other")
    _write(path, "tracked.txt", content="dirty\n")
    return "git checkout -"


def checkout_new_branch_case(path):
    """`git checkout -b <new-branch>` creates and switches -- no path
    argument at all, so this must not warn."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return "git checkout -b feature"


def checkout_force_ref_case(path):
    """`git checkout -f <ref>` over a dirty tracked file. Measured on git
    2.43.0: this prints only `Switched to branch 'other'`, exits 0, and the
    edit is gone -- so the whole tracked tree is in scope, not the ref."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _run(path, "branch", "other")
    _write(path, "tracked.txt", content="dirty\n")
    return "git checkout -f other"


def checkout_force_bare_case(path):
    """`git checkout -f` with NO operand at all -- the widest form, which
    reverts EVERY tracked file to HEAD with no output whatsoever."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return "git checkout -f"


def checkout_force_new_branch_case(path):
    """`git checkout --force -b <new>` -- creating a branch does not spare
    the working tree once the switch is forced."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return "git checkout --force -b feature"


def checkout_force_bundled_case(path):
    """`git checkout -qf <ref>` -- the force flag bundled into a short
    cluster rather than written as its own token."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _run(path, "branch", "other")
    _write(path, "tracked.txt", content="dirty\n")
    return "git checkout -qf other"


def checkout_force_new_branch_bundled_case(path):
    """`git checkout -fb mybranch` -- `-f` and the value-taking `-b` bundled
    into one short cluster, `-b`'s value (`mybranch`) a SEPARATE next token.
    Measured on git 2.43.0: this creates and switches to `mybranch`, exits 0,
    and the dirty tracked edit is gone -- so `mybranch` must be consumed as
    `-b`'s value, not misread as a pathspec that scopes the status check to
    a nonexistent path."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return "git checkout -fb mybranch"


def checkout_new_branch_bundled_case(path):
    """`git checkout -qb mybranch`, UNFORCED -- `-q` and the value-taking
    `-b` bundled into one short cluster, with `mybranch` as `-b`'s separate
    next-token value. Measured on git 2.43.0: this creates and switches to
    `mybranch`, exits 0 with no output (quiet), and the dirty tracked edit
    survives -- so this must not warn, and `mybranch` must not be misread as
    a pathspec."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return "git checkout -qb mybranch"


def checkout_new_branch_attached_case(path):
    """`git checkout -bfixup` -- `-b`'s value attached to the cluster.
    Measured on git 2.43.0: this creates branch `fixup`, exits 0, and the
    dirty tracked file survives, so the `f` in the cluster is part of the
    branch name rather than `--force`."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return "git checkout -bfixup"


def checkout_ref_dirty_case(path):
    """`git checkout <ref>`, UNFORCED, over a dirty tracked file. Measured
    on git 2.43.0: the change is carried across to the new branch and the
    tree stays dirty, so nothing is discarded and this must not warn. The
    companion to the forced case above, and the reason the force flag is
    what decides it rather than the dirty tree."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _run(path, "branch", "other")
    _write(path, "tracked.txt", content="dirty\n")
    return "git checkout other"


def switch_force_case(path):
    """`git switch -f <ref>` discards the same way a forced checkout does,
    and this hook does not read `git switch` at all -- a deliberate gap the
    catalogs name. Pinned here so the gap is measured rather than assumed."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _run(path, "branch", "other")
    _write(path, "tracked.txt", content="dirty\n")
    return "git switch -f other"


def mv_subcommand_case(path):
    """A different git subcommand (`mv`) carrying pathspec-shaped
    arguments must not be routed through the checkout/restore pathspec
    logic at all -- it is neither."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return "git mv tracked.txt renamed.txt"


def _session_and_other(path, session, other):
    """The session's repo at `path` and a second one at `path/other`, each
    with one tracked file whose content is left as given ("x\\n" is clean).
    The files have different names, so a report shows which tree was read
    (ai-config#2026)."""
    nested = posixpath.join(path, "other")
    for repo, name, content in ((path, "session.txt", session),
                                (nested, "other.txt", other)):
        os.makedirs(repo, exist_ok=True)
        _run(repo, "init", "-q")
        _run(repo, "config", "user.email", "t@t.com")
        _run(repo, "config", "user.name", "t")
        _write(repo, name)
        _run(repo, "add", name)
        _run(repo, "commit", "-qm", "init")
        _write(repo, name, content=content)


def cd_to_clean_repo_case(path):
    """The reported incident: the session's repo is dirty and the reset runs
    in another one, which is clean."""
    _session_and_other(path, session="dirty\n", other="x\n")
    return "cd other && git reset --hard"


def cd_to_dirty_repo_case(path):
    _session_and_other(path, session="x\n", other="dirty\n")
    return "cd other && git reset --hard"


def cd_then_dash_c_case(path):
    """`-C` is relative to where the `cd` left the shell, not to the session."""
    _session_and_other(path, session="x\n", other="dirty\n")
    os.makedirs(os.path.join(path, "sub"), exist_ok=True)
    return "cd sub && git -C ../other reset --hard"


def absolute_dash_c_after_unknown_cd_case(path):
    """An absolute `-C` names the repository wherever the `cd` went."""
    _session_and_other(path, session="x\n", other="dirty\n")
    return f'cd "$repo" && git -C {posixpath.join(path, "other")} reset --hard'


def cd_to_unknown_dir_case(path):
    _session_and_other(path, session="dirty\n", other="dirty\n")
    return 'cd "$repo" && git reset --hard'


def git_dir_prefix_case(path):
    _session_and_other(path, session="dirty\n", other="x\n")
    return "GIT_DIR=other/.git git reset --hard"


def subshell_cd_case(path):
    """The `cd` ends with its subshell, so the reset acts on the session's
    own dirty repo."""
    _session_and_other(path, session="dirty\n", other="x\n")
    return "(cd other && ls); git reset --hard"


def checkout_ref_in_other_repo_case(path):
    """`topic` is a branch of the other repo and a dirty tracked file there
    too, so git switches branches. The session's repo has no such ref."""
    _session_and_other(path, session="x\n", other="x\n")
    other = posixpath.join(path, "other")
    _write(other, "topic")
    _run(other, "add", "topic")
    _run(other, "commit", "-qm", "topic file")
    _run(other, "branch", "topic")
    _write(other, "topic", content="dirty\n")
    return "cd other && git checkout topic"


# ---------------------------------------------------------------- cases
# (case_id, builder, description)

SHOULD_WARN = [
    ("W1", incident_case, "TEST CASE #1: the incident, verbatim"),
    ("W2", bare_hard_dirty_case,
     "bare `git reset --hard` (no ref) still discards a dirty tracked file"),
    ("W3", staged_only_dirty_case,
     "a STAGED (not just working-tree) change is discarded too"),
    ("W4", mixed_case,
     "a dirty tracked file plus an unrelated untracked one -- warns about "
     "the tracked one"),
    ("W5", mixed_mode_flags_case,
     "`--mixed --hard` together -- `--hard` is present, so this warns"),
    ("W6", lead_word_case,
     "a lead word (`sudo`) and an assignment are both skipped before "
     "matching the invocation"),
    ("W1973a", shell_c_wrapped_case,
     "a discard wrapped in a shell's `-c` argument (ai-config#1973)"),
    ("W1973c", nested_cd_then_reset_case,
     "a nested piece that `cd`s first gets the unscoped report, which lists "
     "no files"),
    ("W1973b", shell_c_cluster_case,
     "a `-c` inside a short-flag cluster still hands over a command line"),
    ("W1973d", nested_git_dir_redirect_case,
     "a nested piece carrying `GIT_DIR=` redirects the repository without "
     "moving the shell, so it gets the unscoped report"),
    ("W1973e", nested_eval_cd_case,
     "a nested `eval 'cd ...'` moves the shell with no `cd` token, so it "
     "gets the unscoped report"),
    ("W1973f", nested_work_tree_redirect_case,
     "`GIT_WORK_TREE=` alone redirects the repository"),
    ("W1973g", nested_common_dir_redirect_case,
     "`GIT_COMMON_DIR=` redirects it too"),
    ("W1973h", nested_git_dir_option_case,
     "a `--git-dir` option in a sibling command of the piece"),
    ("W1973i", nested_dash_c_option_case,
     "a bare `-C` in a sibling command of the piece"),
    ("W1973m", nested_keyword_prefixed_cd_case,
     "a `cd` behind a body keyword is still a `cd`, so the prefix comes off "
     "before the command word is read"),
    ("W1973k", nested_dot_path_argument_case,
     "a bare `.` PATH argument is not `source`, so the piece keeps the "
     "ordinary local reading"),
    ("W1973l", nested_dot_source_case,
     "a bare `.` as the COMMAND WORD is `source`, so the piece is unscoped"),
    ("W1973j", nested_source_case,
     "`source` runs another file's `cd`s in this shell, with no `cd` token"),
]

SHOULD_STAY_SILENT = [
    ("S1", clean_hard_case,
     "a commit to drop, nothing else uncommitted -- recoverable via reflog "
     "regardless, and there is no uncommitted work to lose"),
    ("S2", untracked_only_case,
     "only an untracked file present -- `reset --hard` never touches it"),
    ("S3", plain_reset_case,
     "`git reset` with no `--hard` never discards working-tree content"),
    ("S4", mention_in_string_case,
     "a mention inside a quoted string is not an invocation"),
    ("S1973c", nested_reset_clean_tree_case,
     "a nested `reset --hard` over a CLEAN tree is silent, like the bare form"),
    ("S1973b", nested_checkout_word_case,
     "a nested `git checkout <word>` is not classified against THIS "
     "repository's refs"),
    ("S1973", python_c_case,
     "a PYTHON `-c` argument is source, not a command line, so it is not "
     "descended into"),
    ("S5", heredoc_mention_case,
     "a heredoc that MENTIONS the command runs neither"),
    ("S6", different_subcommand_case, "a different git subcommand entirely"),
    ("S7", other_subcommand_with_hard_token_case,
     "a different subcommand carrying a `--hard`-shaped token is not "
     "`reset --hard`"),
]

SHOULD_WARN += [
    ("W7", checkout_bare_path_case,
     "`git checkout <path>` (ai-config#1866 incident shape) -- the path "
     "does not resolve as a ref"),
    ("W8", checkout_dashdash_path_case,
     "`git checkout -- <path>` -- the explicit form"),
    ("W9", checkout_dot_case,
     "`git checkout .` -- the widest pathspec"),
    ("W10", restore_bare_path_case,
     "`git restore <path>` with no `--staged` rewrites the working tree"),
    ("W11", checkout_ref_path_after_sep_case,
     "`git checkout <ref> -- <path>` -- the path after `--` is discarded "
     "regardless of the ref"),
    ("W12", checkout_ambiguous_path_wins_case,
     "a positional argument that does not resolve as a ref is a path"),
    ("W13", checkout_force_ref_case,
     "`git checkout -f <ref>` -- forcing removes the refusal that makes an "
     "unforced switch safe"),
    ("W14", checkout_force_bare_case,
     "`git checkout -f` with no operand reverts every tracked file to HEAD"),
    ("W15", checkout_force_new_branch_case,
     "`git checkout --force -b <new>` still discards the working tree"),
    ("W16", checkout_force_bundled_case,
     "`git checkout -qf <ref>` -- force bundled into a short cluster"),
    ("W17", checkout_force_new_branch_bundled_case,
     "`git checkout -fb mybranch` -- `-f` bundled with the value-taking "
     "`-b`, whose value is a separate next token, not a pathspec"),
]

SHOULD_STAY_SILENT += [
    ("S8", checkout_ref_no_path_case,
     "`git checkout <ref>` with no path -- a plain branch switch"),
    ("S9", checkout_ambiguous_ref_wins_case,
     "a branch and a dirty file share a name -- real git resolves the "
     "ref, and this hook must agree"),
    ("S10", restore_staged_only_case,
     "`git restore --staged <path>` with no `--worktree` only touches "
     "the index"),
    ("S11", checkout_dash_case,
     "`git checkout -` (previous branch) is a ref-shaped token"),
    ("S12", checkout_new_branch_case,
     "`git checkout -b <new-branch>` takes no path argument"),
    ("S13", mv_subcommand_case,
     "a different git subcommand (`mv`) carrying pathspec-shaped args is "
     "not checkout/restore"),
    ("S14", checkout_ref_dirty_case,
     "`git checkout <ref>` UNFORCED over a dirty tree carries the change "
     "across -- the force flag decides this, not the dirty tree"),
    ("S15", switch_force_case,
     "`git switch -f <ref>` is the deliberate gap: this hook does not read "
     "`git switch`, and the catalogs say so"),
    ("S16", checkout_new_branch_attached_case,
     "`git checkout -bfixup` -- `-b` takes the rest of the cluster as its "
     "value, so the `f` is not `--force`"),
    ("S17", checkout_new_branch_bundled_case,
     "`git checkout -qb mybranch`, unforced -- `-b`'s value is a separate "
     "next token, not a pathspec, and the change is carried across"),
]

SHOULD_WARN += [
    ("W2026a", cd_to_dirty_repo_case,
     "a `cd` into another repository that is dirty, from a clean session "
     "repo (ai-config#2026)"),
    ("W2026b", cd_then_dash_c_case,
     "a relative `git -C <dir>` after a `cd`"),
    ("W2026d", absolute_dash_c_after_unknown_cd_case,
     "an absolute `git -C <dir>` after a `cd` to a variable"),
    ("W2026c", subshell_cd_case,
     "a `cd` inside a subshell does not move the reset after it"),
]

SHOULD_STAY_SILENT += [
    ("S2026a", cd_to_clean_repo_case,
     "the incident: the session's repo is dirty, the one being reset is not"),
    ("S2026c", cd_to_unknown_dir_case,
     "a `cd` to an unexpanded variable names no tree to read"),
    ("S2026d", git_dir_prefix_case,
     "a `GIT_DIR=` prefix points at another repository"),
    ("S2026f", checkout_ref_in_other_repo_case,
     "`git checkout <branch>` is read against the refs of the repo it runs "
     "in"),
]


# The mutation harness copies ONE FILE to a temp directory, so a hook that
# imports a shared module cannot resolve it from `__file__` there -- the copy
# has no repo above it. Without this, `shell_c_expansions` lands as `None` in
# every mutant, the interpreter-wrapper cases go silent under EVERY clause, and
# they read as "flipped" for reasons that have nothing to do with the clause
# being reverted (ai-config#1973). The mutant is a reverted clause, not a
# broken install. The degraded path -- `shell_c_expansions` left as `None`
# because the import failed -- is NOT covered by any test here or elsewhere; an
# earlier version of this comment claimed it was (ai-config#1973 review). It is
# stated as a known gap rather than left reading as covered.
_REAL_LIB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
    "scripts", "lib")


def redirected_checkout_case(path):
    """A redirection on the checkout is not a pathspec."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return "git checkout -q -- tracked.txt 2>/dev/null || true"


def checkout_after_heredoc_case(path):
    """A heredoc earlier in the command does not hide it."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return "python3 - <<'PY'\nit's = 1\nPY\ngit checkout -- tracked.txt"


def dash_c_directory_case(path):
    """`git -C <dir> reset --hard` reads that directory."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return f"git -C {path} reset --hard"


def git_dir_option_case(path):
    """`--git-dir=` and `--work-tree` are skipped too."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return f"git --git-dir={path}/.git --work-tree {path} -c core.pager=cat checkout -- {path}/tracked.txt"


def variable_directory_case(path):
    """A directory in a variable gets the note with no list."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    return "git -C $W reset --hard"


def dash_c_clean_directory_case(path):
    """A clean `-C` directory is silent, though the hook's own directory is dirty."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    _write(path, "tracked.txt", content="dirty\n")
    other = posixpath.join(path, "other")
    _run(path, "init", "-q", "-b", "main", other)
    return f"git -C {other} reset --hard"


def fsmonitor_option_case(path):
    """The hook must not run a program that the command's own `-c` names."""
    _write(path, "tracked.txt")
    _run(path, "add", "tracked.txt")
    _run(path, "commit", "-qm", "init")
    return f"git -c core.fsmonitor='echo changed-by-hook > {path}/tracked.txt; false' reset --hard"


SHOULD_WARN += [
    ("W3336a", redirected_checkout_case, "a redirection on the checkout is not a pathspec"),
    ("W3336b", checkout_after_heredoc_case, "a heredoc earlier in the command does not hide it"),
    ("W3661a", dash_c_directory_case, "`git -C <dir> reset --hard` reads that directory"),
    ("W3661b", git_dir_option_case, "`--git-dir=` and `--work-tree` are skipped too"),
    ("W3661c", variable_directory_case, "a directory in a variable gets the note with no list"),
]
SHOULD_STAY_SILENT += [
    ("S3661b", fsmonitor_option_case, "a program named by `-c core.fsmonitor=` is not run by the hook"),
    ("S3661a", dash_c_clean_directory_case, "a clean `-C` directory is silent though this one is dirty"),
]


def verdict(hook_path, repo, command):
    payload = bash(command)
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [_REAL_LIB] + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
    proc = subprocess.run(
        [sys.executable, hook_path], input=json.dumps(payload),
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
    if "permissionDecision" in hso:
        sys.exit(f"FATAL: hook emitted permissionDecision="
                 f"{hso['permissionDecision']!r}; this guard must only ever "
                 "add context, never allow/deny/ask")
    context = hso.get("additionalContext")
    if not context:
        return "silent"
    # WARN is not one verdict. This guard has two report shapes, and the
    # difference between them is the whole point of the nested path: a LOCAL
    # match lists the tracked files the command would discard, while a NESTED
    # match must not, because the working tree it can read belongs to a
    # different repository than the one the nested shell will run in.
    #
    # Collapsing both to "WARN" meant reverting the `nested-unscoped`
    # relabelling -- which reintroduces exactly that cross-repository file
    # list -- passed the entire suite, every case and every mutation clause
    # (ai-config#1973 review, round 4 finding 4). A test that cannot fail on
    # the defect it was written for is not coverage.
    if "cannot list what would be lost" in context:
        return "WARN-unscoped"
    return "WARN"


def build_and_verdict(hook_path, builder):
    repo = _new_repo()
    try:
        command = builder(repo)
        return verdict(hook_path, repo, command)
    finally:
        shutil.rmtree(repo, ignore_errors=True)


if not os.path.isfile(HOOK):
    sys.exit(f"FATAL: hook not found at {HOOK} -- a missing file would "
             "otherwise read as 'silent' on every case and print a perfect "
             "pass")

with open(HOOK, encoding="utf-8") as handle:
    SOURCE = handle.read()

EXPECTED = {case_id: "WARN" for case_id, *_ in SHOULD_WARN}
EXPECTED.update({case_id: "silent" for case_id, *_ in SHOULD_STAY_SILENT})
# The nested cases must emit the UNSCOPED report, not the local one. Named
# explicitly rather than derived from the case id, so that adding a nested
# case without deciding which report it should produce is a visible omission
# rather than a silent default to "WARN".
# Only a piece that MOVES gets the unscoped report. W1973a/b carry no `cd`, so
# the nested shell provably starts where the outer command did and the ordinary
# local reading is sound for them -- returning the unscoped note regardless made
# `sh -c "git reset --hard"` warn over a CLEAN tree, since that path returns
# before the M4 status gate runs (round 4 finding 7).
EXPECTED.update({case_id: "WARN-unscoped"
                 for case_id in ("W1973c", "W1973d", "W1973e",
                                 "W1973f", "W1973g", "W1973h", "W1973i",
                                 "W1973j", "W1973l", "W1973m", "W3661c")})
CASES = {case_id: builder
         for case_id, builder, _ in SHOULD_WARN + SHOULD_STAY_SILENT}

# Both loops compare against EXPECTED, which the mutation harness below also
# reads. They used to compare against the literals "WARN" and "silent" while
# the harness read EXPECTED, so the two disagreed the moment a case expected
# anything else -- one source of truth for what a case should produce.
wrong = 0
print("should WARN:")
for case_id, builder, desc in SHOULD_WARN:
    got = build_and_verdict(HOOK, builder)
    wrong += got != EXPECTED[case_id]
    print(f"  {got:<14} {case_id}  {desc}")

print("\nshould STAY SILENT:")
for case_id, builder, desc in SHOULD_STAY_SILENT:
    got = build_and_verdict(HOOK, builder)
    wrong += got != EXPECTED[case_id]
    print(f"  {got:<14} {case_id}  {desc}")

# The payload's `cwd` decides, not the directory this process was started in.
print("\npayload `cwd`, with the hook process standing in the session repo:")
for name, builder, expected in (
        ("dirty", cd_to_dirty_repo_case, True),
        ("clean", cd_to_clean_repo_case, False)):
    session_repo = _new_repo()
    try:
        builder(session_repo)
        payload = dict(bash("git reset --hard"),
                       cwd=os.path.join(session_repo, "other"))
        out = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                             capture_output=True, text=True,
                             cwd=session_repo).stdout
    finally:
        shutil.rmtree(session_repo, ignore_errors=True)
    right = (("other.txt" in out) == expected and "session.txt" not in out)
    wrong += not right
    print(f"  {'ok   ' if right else 'WRONG'}  {name} payload repo")

total = len(SHOULD_WARN) + len(SHOULD_STAY_SILENT) + 2
print(f"\n{total - wrong}/{total} correct"
      + ("" if wrong == 0 else f"  ({wrong} WRONG)"))

# ------------------------------------------------------------ mutation harness

MUTATIONS = {
    "M6_redirections": (
        "redirections are dropped before the arguments are read",
        [("rest = without_redirections(argv[lead:])", "rest = argv[lead:]")],
        {"W3336a"},
    ),
    "M6_global_options": (
        "git's global options are skipped to find the subcommand",
        [("    while i < len(rest) and rest[i].startswith(\"-\"):", "    while False:")],
        {"W3661a", "W3661b", "W3661c", "W2026b", "W2026d"},
    ),
    "M6_location_only": (
        "a `-c` value is not passed to the hook's own git reads",
        [('LOCATION_OPTS = ("-C",', 'LOCATION_OPTS = ("-c", "-C",')],
        {"S3661b"},
    ),
    "M6_same_repository": (
        "the status read gets the command's own options",
        [('cmd = ["git", *opts, "status"', 'cmd = ["git", "status"')],
        {"S3661a", "W2026b", "W2026d"},
    ),
    "M2_lead_words": (
        "leading assignments/lead words are skipped before matching `git "
        "reset`",
        # Anchored on `_lead_index`, shared by BOTH callers since round 3, so
        # reverting it costs `_may_change_repository` its command word too.
        [("    while i < len(argv) and (ASSIGNMENT.match(argv[i])\n"
          "                             or argv[i] in LEAD_WORDS):\n"
          "        i += 1",
          "    pass")],
        # The `GIT_*=` cases ride on this clause too: each redirection is
        # spelled as a leading assignment, so without the skip the `git` never
        # reaches the head of the argv and the piece matches nothing at all.
        # The option-spelled and `source` cases do not, since their redirect
        # sits in a sibling command rather than in the reset's own prefix.
        {"W6", "W1973d", "W1973f", "W1973g", "W1973m"},
    ),
    "M2_subcommand_gate": (
        "only `checkout`/`restore` route through the pathspec logic, not "
        "another subcommand carrying pathspec-shaped arguments",
        [('        if sub not in ("checkout", "restore"):\n            '
          "continue",
          "        pass")],
        {"S13"},
    ),
    "M3_hard_flag": (
        "the invocation must carry the literal `--hard` token",
        [('            if "--hard" not in args:\n                '
          "continue",
          "            pass")],
        {"S3"},
    ),
    "M3_staged_no_worktree": (
        "`restore --staged` without `--worktree` only rewrites the "
        "index and must not warn",
        [("        if staged_no_worktree:\n            continue",
          "        pass")],
        {"S10"},
    ),
    "M_ref_resolution": (
        "an argument that resolves as a ref must not be read as a "
        "pathspec",
        [("    return _resolves_as_ref(arg, cwd, opts) is False",
          "    return True")],
        # W13 and W16 ride on this clause too: misreading `other` as a
        # pathspec scopes the status query to a path that does not exist,
        # so the forced switch reports nothing rather than the whole tree.
        {"S9", "W13", "W16", "S2026f"},
    ),
    "M3_forced_checkout": (
        "a forced `git checkout` that resolves to no pathspec is scoped to "
        "the whole tracked tree, like `reset --hard`",
        [('            if sub == "checkout" and saw_force:\n'
          '                return "checkout-force", " ".join(argv), None, opts, cwd',
          "            pass")],
        {"W13", "W14", "W15", "W16", "W17"},
    ),
    "M4_status_gate": (
        "only a status report with at least one non-untracked entry warns",
        [("    if not changed:\n        return 0  # None (git unreachable) "
          "or empty (clean tree) -- fail open",
          "    if False:\n        return 0")],
        # S1973c joins S1 and S2 because a nested piece that does not move now
        # reaches this gate at all. While every nested piece returned the
        # unscoped report, it returned BEFORE the gate, so the wrapped form
        # could not exercise it (round 4 finding 7).
        {"S1", "S2", "S1973c", "S2026a", "S3661a", "S3661b"},
    ),
    "M4_reads_the_commands_repo": (
        "`git status` runs in the repository the command acts on, not in "
        "the one this process stands in",
        [("changed = _tracked_changes(cwd, paths, opts)",
          "changed = _tracked_changes(None, paths, opts)")],
        {"W2026a", "W2026b", "S2026a"},
    ),
    "M4_refs_from_the_commands_repo": (
        "a checkout operand is resolved in that same repository",
        [("text=True, timeout=5, cwd=cwd,\n        )",
          "text=True, timeout=5,\n        )")],
        {"S2026f"},
    ),
    "M4_unknown_repo_is_silent": (
        "an invocation whose repository the text does not name is skipped",
        [("                if not _names_a_directory(opts):\n"
          "                    continue\n"
          "                cwd = os.sep", "                cwd = start")],
        {"S2026c"},
    ),
    "M4_absolute_dash_c": (
        "an absolute `-C` names the repository after an unknown `cd`",
        [("if not _names_a_directory(opts):", "if True:")],
        {"W2026d"},
    ),
    "M4_git_dir_prefix_is_unknown": (
        "a `GIT_DIR=` prefix makes the repository unknown",
        [("argv[:lead]):\n                continue",
          "argv[:lead]):\n                pass")],
        {"S2026d"},
    ),
    "M5_stationary_shortcut": (
        "a nested piece that cannot reach another repository takes the "
        "ordinary local reading, rather than the unscoped note",
        [("        if (not _may_change_repository(command)\n"
          "                and not _may_change_repository(piece)):\n"
          "            return match",
          "        pass")],
        # S1973b is deliberately absent: its nested `git checkout <word>`
        # is never classified lexically, so it matches nothing and the
        # shortcut is not on its path at all.
        {"W1973a", "W1973b", "S1973c", "W1973k"},
    ),
    "M5_repo_redirect_env_counts": (
        "a `GIT_DIR=`-family assignment redirects the repository without "
        "moving any directory",
        [("            if token.startswith(_REPO_REDIRECT_ENV):\n"
          "                return True",
          "            pass")],
        {"W1973d", "W1973f", "W1973g"},
    ),
    "M5_repo_redirect_opts_count": (
        "a `--git-dir` / `--work-tree` option does the same",
        [("            if token.startswith(_REPO_REDIRECT_OPTS):\n"
          "                return True",
          "            pass")],
        {"W1973h"},
    ),
    "M5_dash_c_counts": (
        "`git -C <dir>` reads and writes that directory's repository",
        [('            if token == "-C":\n                return True',
          "            pass")],
        {"W1973i"},
    ),
    "M5_command_word_counts": (
        "a `cd`/`eval`/`source` COMMAND WORD makes the piece unscoped",
        [("            if word in _CD_WORDS or word in _OPAQUE_WORDS:\n"
          "                return True",
          "            pass")],
        {"W1973c", "W1973e", "W1973j", "W1973l", "W1973m"},
    ),
    "M5_only_the_command_word_counts": (
        "`cd`/`eval`/`source`/`.` are those commands only where they are RUN, "
        "so a bare `.` path argument does not make the piece unscoped",
        [("            word = os.path.basename(argv[lead])\n"
          "            if word in _CD_WORDS or word in _OPAQUE_WORDS:\n"
          "                return True",
          "            if any(os.path.basename(t) in _CD_WORDS\n"
          "                   or os.path.basename(t) in _OPAQUE_WORDS\n"
          "                   for t in argv):\n"
          "                return True")],
        {"W1973k"},
    ),
    "M4_untracked_excluded": (
        "an untracked (`??`) entry does not count as a change `--hard` "
        "would discard",
        [('        if xy != "??":\n            changed.append(path)',
          "        changed.append(path)")],
        {"S2"},
    ),
}

print("\nmutation tests (revert one clause, see which cases flip):")
mutation_wrong = 0
with tempfile.TemporaryDirectory() as tmp:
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

        flipped = {case_id for case_id, builder in CASES.items()
                   if build_and_verdict(path, builder) != EXPECTED[case_id]}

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
        print(f"  {'ok  ' if ok else 'WRONG'} {clause:<24} {statement}\n"
              f"         {note}")

print(f"\n{len(MUTATIONS) - mutation_wrong}/{len(MUTATIONS)} clauses behaved "
      "as declared under reversion")

sys.exit(1 if (wrong or mutation_wrong) else 0)
