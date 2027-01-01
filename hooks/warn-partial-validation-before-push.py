#!/usr/bin/env python3
"""PreToolUse warning: pushing after running only some of the repo's checks, or none.

## The failure this exists for

`scripts/run-local-validation.py` derives the check list from
`.github/workflows/validate.yml`, precisely so the list cannot be assembled
from memory. `memories/preferences.md` already says to take it from that
workflow "rather than from this bullet", and the script IS that derivation.

The rule is read at session start and broken at push time, which is why prose
does not reach it. The observed shape is not a session that skipped checking.
It is a session that checked diligently, several times, using whichever
checkers the FIRST round happened to need -- and then never widened the set.
Each later round re-runs that same subset, every run is green, and the green
means less each time because the diff has moved on to touch things the subset
does not cover.

Measured 2026-09-14/15 on ai-config#3629 and ai-config#3696, one session:

* Ten local rounds re-ran the test suite and `check-ascii-punctuation.py`.
  `check-python-escapes.py` had run ONCE, early, before the docstring that
  broke it existed. CI caught an invalid escape.
* After that was fixed and the lesson written down, the very next PR pushed a
  lead-in reading "Two forms are portable" above three bullets. CI caught it
  with `check-leadin-counts.py`, a checker the session had never run at all
  and did not know existed.

The second one is the argument for a hook rather than a better habit: the
session had just finished writing a memory entry about this exact miss.

## Why WARN and not block

The full sweep is slow -- minutes, not seconds -- and there are legitimate
pushes that should not wait for it: an empty claim commit, a one-character
fix to a file the sweep already covers, a branch whose CI runs the same checks
in parallel anyway. Blocking those would teach the operator to disable the
guard, which takes the real cases with it.

So this only ever adds a line, and it names the command to run.

## COMMAND POSITION, not substring

The first cut matched the script names anywhere in the command text, and both
directions of that were wrong (review finding, ai-config#3697):

* `grep -r "run-local-validation.py" memories/` set the "sweep already ran"
  flag and silenced the guard.
* `grep -rn "scripts/check-ascii-punctuation.py" README.md` counted as having
  RUN that checker, so the note asserted a checker had run when none had.

A script counts as invoked only when it sits in a command position: the
program token itself, or the first non-flag argument to an interpreter. That
is `_invoked_scripts`, and it is why `grep` naming a path is inert.

Push detection likewise delegates to `scripts/lib/shellcmd.py`'s
`git_subcommand`, which already models git's global-option grammar -- including
a long option taking a separate argument (`git --git-dir /path push`), which a
hand-rolled regex here missed. A second derivation of that grammar is exactly
the defect this hook warns about.

## What silences it: the stamp, not the transcript (ai-config#3698)

`run-local-validation.py` records the tree it validated in the worktree's own
Git directory, after a run in which every step passed and nothing narrowed the
list (`scripts/lib/validation_stamp.py`). The hook reads that file for the
worktree the push is made from, and stays silent when it matches HEAD.

It used to look for a run in the transcript, which holds a command's text and
neither its directory nor its result. So a run in one worktree, a failed run,
a `--only` or `--list` run (ai-config#5428), and a run from before the last
commit each silenced it.

A run earlier in the push's own command also silences it, since this hook
runs before that command does.

## Which note it prints

The transcript still picks the wording. A session that ran checkers by hand
gets the longer note, which names them. One that ran none gets the shorter
note (ai-config#3533), and so does a subagent, whose payload names the
parent's transcript (ai-config#2496). Both recommend `--changed`, which
narrows the slowest `validate` step, the hook test suites, to those the branch
reaches. Measured 2026-11-11 on a one-hook change: 6 of 193 suites, and 188 s
for the whole run.

## Scope

Fires only when the repository pushed from has a `run-local-validation.py`.
`scripts/check-*.py` is a common naming convention, so without that gate any
repo following it gets a nag pointing at a file it does not have.

LIMITS
------
It reads HEAD, so a push of another branch by name is judged by HEAD.
A run in the push's own command is missed when a wrapper hides it, such as
`bash -c "<sweep>" && git push` or `timeout 600 python3 <script>`.
`--git-dir` and `GIT_DIR` are not followed: such a push is judged by the
directory it runs in.
Only ai-config's runner leaves the stamp. Another repository with a script of
the same name would be warned on every push (none has one as of 2026-11-11).

Fails OPEN on any trouble reading the payload, the transcript or the
repository, and says so on STDERR when a helper or git failed. Nothing is ever
written to stdout except the warning itself, so no failure path can block or
alter a command.
"""
import json
import os
import sys

try:
    _LIB = os.path.join(
        os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
        "scripts", "lib")
    if _LIB not in sys.path:
        sys.path.insert(0, _LIB)
    import validation_stamp
    from shellcmd import (simple_commands, git_subcommand, strip_env,
                          shell_c_expansions)
    from sibling import load_sibling
    # The `cd` tracking and git runner of the size guard.
    push = load_sibling(__file__, "no-oversized-pr-push.py")
except Exception as _exc:  # broken install: degrade silently, never block
    print(f"warn-partial-validation-before-push: cannot load "
          f"its helpers ({_exc}); no warning will be emitted",
          file=sys.stderr)
    push = None

try:
    from transcript import transcript_records  # ai-config#5307
except ImportError as _exc:  # broken install: no record is read
    print(f"warn-partial-validation-before-push: cannot load scripts/lib/transcript.py ({_exc}); "
          "no transcript is read", file=sys.stderr)

    def transcript_records(path):
        return ()

DERIVED = "run-local-validation.py"


# Tool names that carry a shell command, across harnesses.
SHELL_TOOLS = frozenset({
    "Bash", "bash", "PowerShell", "run_command", "execute_command",
    "terminal", "shell",
})

NOTE = (
    "This session ran {n} of the repository's own checkers by hand "
    "({names}), and no clean run of `scripts/{derived}` covers the commit "
    "this push sends. That script derives the full list from "
    "`.github/workflows/validate.yml`.\n"
    "A hand-picked subset stays fixed while the diff moves, so a green local "
    "run stops meaning what it meant when the subset was chosen. Two pushes "
    "on 2026-09-14/15 went red in CI for exactly this reason, the second one "
    "on a checker the session did not know existed.\n"
    "Run it before the push, or say why this push does not need it:\n\n"
    "    python3 scripts/{derived} --changed --base origin/main\n"
)

NO_RUN_NOTE = (
    "No clean run of `scripts/{derived}`, which derives its checks from "
    "`.github/workflows/validate.yml`, covers the commit this push sends.\n"
    "`--changed` narrows the hook test suites, the step that takes most "
    "of the run's time, to those whose inputs this branch touched. Run it "
    "after the last commit, or say why this push does not need it:\n\n"
    "    python3 scripts/{derived} --changed --base origin/main\n"
)


def _basename(token):
    return os.path.basename(token.strip("'\"").replace("\\", "/"))


# Programs that RUN a script given as their first non-flag argument.
RUNNERS = frozenset({
    "python", "python3", "py", "python3.11", "python3.12", "python3.13",
    "uv", "uvx", "poetry", "pdm", "hatch", "pipenv", "rye", "pixi",
})

# Interpreter flags that mean "run this CODE or MODULE", not "run this file".
# `python3 -c scripts/check-x.py` evaluates that text as an expression and
# runs nothing.
# `-h`/`-V` belong here for the same reason: the interpreter prints and exits
# without ever reaching the file argument, so `python3 --version <script>`
# runs nothing (review finding, ai-config#3697).
NOT_A_FILE = frozenset({
    "-c", "--command", "-m", "--module",
    "-h", "--help", "-V", "--version",
})

# The same two flags in their ATTACHED spelling, which CPython accepts and
# which `python3 -mpip` uses in the wild. Exact-token matching missed it, so
# `python3 -munittest scripts/run-local-validation.py` credited the
# derivation and silenced the guard (review finding, ai-config#3697).
# A long option is unaffected: `--module`[:2] is `--`.
NOT_A_FILE_ATTACHED = frozenset({"-c", "-m"})

# A runner's own subcommand before the script: `uv run <script>`.
RUNNER_SUBCOMMANDS = frozenset({"run", "exec"})


def _is_tracked_script(name):
    """True for a checker or the derivation, by basename."""
    return name == DERIVED or (name.startswith("check-") and name.endswith(".py"))


def _script_after_runner(rest):
    """The tracked script this command RUNS, or None.

    `rest[0]` must itself be the runner or the script. That strictness is the
    whole of the fix, and it cost five review rounds to arrive at.

    Accepting a runner ANYWHERE earlier in the argv reads
    `grep python3 scripts/run-local-validation.py` as a run of the derivation
    --- an ordinary way to inspect a script's shebang --- which set the
    "already swept" flag and silenced the guard for the rest of the session.
    A Python file's text contains the word `python3` constantly, so that is
    not a rare shape (review finding, ai-config#3697).

    The cost is real and is the safe one: a genuine run behind a wrapper this
    cannot see through --- `timeout 60 python3 <script>`, `sudo -u me python3
    <script>`, `find ... -exec python3 <script> ;`, `make check`, `$PY
    <script>` --- is not credited, so the warning fires when it need not have.
    That spends a line. The alternative spent the guard.
    """
    if not rest:
        return None
    head = _basename(rest[0])
    if _is_tracked_script(head):
        return head  # a direct exec: ./scripts/check-x.py
    if head not in RUNNERS:
        return None
    for token in rest[1:]:
        if token in NOT_A_FILE or token[:2] in NOT_A_FILE_ATTACHED:
            return None  # runs code or a module, never this file
        if token.startswith("-") or token in RUNNER_SUBCOMMANDS:
            continue
        name = _basename(token)
        return name if _is_tracked_script(name) else None
    return None


def _invoked_scripts(command):
    """Basenames of the tracked scripts INVOKED by *command*.

    A path that is merely an argument to something else -- `grep`, a linter, a
    redirect, an editor -- is not an invocation, and neither is one named in a
    flag's value such as `--python=<path>`.
    """
    found = set()
    for line in shell_c_expansions(command):
        for argv in simple_commands(line):
            _env, rest = strip_env(argv)
            name = _script_after_runner(rest)
            if name:
                found.add(name)
    return found


# Options with which the sweep leaves steps out, or runs none of them. The
# stamp has its own test for this; a sweep in the push's own command has not
# written one yet.
NARROWING = ("--only", "--skip", "--list", "--help", "-h")


def _is_full_sweep(rest):
    """Whether this command runs the sweep with every step in it."""
    return (_script_after_runner(rest) == DERIVED
            and not any(token.split("=", 1)[0] in NARROWING for token in rest))


def _pushes_unchecked(command):
    """True when *command* pushes and no full sweep runs earlier in it."""
    for line in shell_c_expansions(command):
        for argv in simple_commands(line):
            if _is_full_sweep(strip_env(argv)[1]):
                return False
            parsed = git_subcommand(argv)
            if parsed and parsed[0] == "push":
                return True
    return False


def _pushed_root(command, cwd):
    """The root of the checkout the push runs in, or None outside one."""
    named = push.PUSH.search(command)
    where = push.push_dir(command, cwd) or (named and named.group(1)) or ""
    return push.git(os.path.join(cwd, where), "rev-parse", "--show-toplevel")


def _commands(record):
    """Yield every shell command string in one transcript record.

    Handles the Claude Code shape (`message.content` blocks of `tool_use`) and
    the Antigravity shape (`tool_calls`, whose arguments may arrive as a JSON
    string), matching `hooks/remind-ums-after-error.py`. AGENTS.md's
    "Generalize instructions to every AI agent by default" applies: this hook
    branches on `ANTIGRAVITY_AGENT` below, so it must be able to read that
    harness's records.
    """
    calls = []

    blocks = (record.get("message") or {}).get("content") or record.get("content") or []
    if isinstance(blocks, list):
        for b in blocks:
            if isinstance(b, dict) and b.get("type") == "tool_use":
                calls.append(b.get("input") or {})

    for tc in record.get("tool_calls") or []:
        if not isinstance(tc, dict):
            continue
        args = (tc.get("args") or tc.get("input")
                or (tc.get("function") or {}).get("arguments") or {})
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except Exception:
                args = {"command": args}
        calls.append(args)

    for inp in calls:
        if not isinstance(inp, dict):
            continue
        for key in ("command", "CommandLine", "cmd", "script"):
            val = inp.get(key)
            if isinstance(val, str) and val.strip():
                yield val


def scan(path):
    """The basenames of the checkers this session ran by hand."""
    checkers = set()
    for rec in transcript_records(path):
        # A subagent's own commands are not this session's validation habit.
        if rec.get("isSidechain"):
            continue
        for cmd in _commands(rec):
            try:
                invoked = _invoked_scripts(cmd)
            except Exception:
                continue
            checkers |= invoked - {DERIVED}
    return checkers


def main() -> int:
    if push is None:
        return 0
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0

    # `SHELL_TOOLS` is the set flag-chained-push.py,
    # no-commit-chained-to-push.py and flag-unread-commit-citation.py accept,
    # PLUS `PowerShell`, which none of them carry. The addition is deliberate
    # -- this harness exposes a PowerShell tool and `CLAUDE.md` documents it --
    # and it is stated rather than folded into a claim of matching them, which
    # an earlier version of this comment made and which was false.
    tool = payload.get("tool_name") or payload.get("toolName") or ""
    if tool and tool not in SHELL_TOOLS:
        return 0

    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        tool_input = payload.get("toolInput")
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
        if not _pushes_unchecked(command):
            return 0
        root = _pushed_root(command, payload.get("cwd") or os.getcwd())
        # Only where the script this note names actually exists.
        if not root or not os.path.isfile(os.path.join(root, "scripts", DERIVED)):
            return 0
        if validation_stamp.covers_head(root):
            return 0
        path = payload.get("transcript_path") or ""
        # In a subagent this is the PARENT's transcript (ai-config#2496),
        # which says nothing about what the subagent ran.
        readable = os.path.isfile(path) and not payload.get("agent_id")
        checkers = scan(path) if readable else set()
    except Exception as exc:
        print(f"warn-partial-validation-before-push: not checking ({exc})",
              file=sys.stderr)
        return 0

    if checkers:
        names = ", ".join(sorted(checkers)[:3])
        if len(checkers) > 3:
            names += ", ..."
        context = NOTE.format(n=len(checkers), names=names, derived=DERIVED)
        message = (
            f"Pushing after {len(checkers)} checker(s) run by hand, with no "
            f"clean {DERIVED} run on this commit."
        )
    else:
        context = NO_RUN_NOTE.format(derived=DERIVED)
        message = (f"Pushing with no clean {DERIVED} run on this commit; "
                   "--changed narrows the hook suites to those this branch "
                   "reaches.")

    out = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "additionalContext": context,
        },
    }
    if not os.environ.get("ANTIGRAVITY_AGENT"):
        out["systemMessage"] = message
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
