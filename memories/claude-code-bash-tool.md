# The Claude Code Bash tool: shell, cwd, background jobs, heredocs

Satellite of [`claude-code.md`](claude-code.md), split when that file was 9 lines under its 1,250-line limit ([#1306](https://github.com/Morrison-Lab/ai-config/issues/1306)).
[`shell.md`](shell.md) and [`zsh.md`](zsh.md) cover the shells themselves.

## Bash tool runs under zsh --- avoid bash-isms & reserved variable names
- The Bash tool's shell is zsh-initialized, where some names are **read-only
  special variables**: `status`, `path`, `pipestatus`, `argv`, `options`, `?`.
  Assigning to them (e.g. `status=$(...)` in a poll loop) fails with
  `read-only variable: status` and aborts the command.
- Use neutral names instead --- `st`, `rc`, `out`, `p`.
  Bit a `gh run view` status-poll loop once; renaming `status`→`st` fixed it.
- **Give a helper function a name of three or more letters.**
  On a Mac whose zsh profile loads git aliases, a one- or two-letter name such as `g`, `gp` or `ll` can already be an alias.
  zsh then rejects the whole command with `defining function based on alias`, so nothing in it runs
  ([#7235](https://github.com/Morrison-Lab/ai-config/issues/7235), fixed there by renaming the helper to `glq`).
  No hook checks this, because the shell's own error names the alias.
  - **Do:** name it `get_checks() { ...; }`.
  - **Don't:** name it `g() { ...; }`.
- **No bash-only builtins.**
  `mapfile`/`readarray` are undefined in zsh ---
  `mapfile -t arr < <(cmd)` fails with `command not found: mapfile`. Iterate the
  glob/list directly instead, e.g. `for d in skills/*/; do s=$(basename "$d");
  …; done`, rather than slurping into an array first. This matters double for
  **skill command blocks**: the user's local shell is zsh too, so a command
  block I write into a skill gets run under zsh --- keep it bash/zsh-portable.
  (A `mapfile` loop in the link-skills draft failed this way; PR #71.)
- **Process substitution breaks in a pipeline.**
  `diff <(a) <(b)` works alone but fails under zsh once it feeds a pipe, with `/proc/self/fd/N: No such file or directory` --- and a downstream `grep -c` then reports a false `0`.
  Bash runs the same line fine, so it survives review.
  Use temp files instead.
  See [`memories/zsh.md`](zsh.md), "A process substitution feeding a pipeline fails under zsh".

## Monitor scripts: don't pipe a `grep -q` into another `grep` -- `-q` suppresses stdout too

`grep -q` is silent by design -- it exits 0/1 and prints nothing, even on a match (unlike `-l`,
which prints the matched filename, or `-c`, which prints a count -- only `-q` produces zero
stdout). Piping its (empty) stdout into a second `grep -qi "..."` therefore ALWAYS sees an empty
input and ALWAYS fails to match, regardless of the actual content -- e.g.
`gh pr checks N | grep -qv "pending" | grep -qi "^check-name.*(pass|fail)"` silently never fires,
looping until the `Monitor` call's own timeout kills it, with no error to signal the mistake (the
loop just runs quietly and "times out" looking like slow CI rather than a broken filter). Test the
condition directly against the ORIGINAL command's output instead of chaining greps:
`line=$(gh pr checks N | grep "^check-name"); ! echo "$line" | grep -qi pending && echo "$line"`.
More generally: before arming a `Monitor` loop, mentally trace what each pipe stage's STDOUT
actually contains -- a `-q` flag upstream of a later stage that reads stdout (or `-l`/`-c`
replacing the original content with just a filename or count) is
the tell. (Sparta gii-ffdb93 session, 2026-07-14: caught only by comparing the monitor's silence
against a manual `gh pr checks` call showing the check had already resolved.)

## Bash tool cwd persists across calls --- an easy trap when juggling sibling repo checkouts

The Bash tool's working directory carries over from one tool call to the
next within a session (per its own tool description), not just within a
single multi-line script. When a task touches several sibling repo
checkouts in the same session (e.g. `rme`, `epi204`, and their shared
`macros` submodule, each at its own path), a command issued without an
explicit `cd` silently runs wherever the *previous* call left off --- not in
the repo the command's own text implies. This produced several
wrong-directory mistakes in one session: a `git log --oneline -1` meant for
`epi204/macros` instead reported `epi204`'s own root HEAD, and a `git push`
meant for `epi204` silently ran again in `rme` and printed
"Everything up-to-date" (which reads like a real, if uninteresting, result ---
not an obvious error --- so the mistake wasn't visually distinct from success).
When issuing single-line Bash calls across multiple repo checkouts in the
same session, either prefix every command with an explicit `cd
/path/to/repo &&`, or use `git -C /path/to/repo <command>` for read-only
checks --- don't rely on remembering which directory the last call left you
in. (Session sliding the `macros` submodule pin in `d-morrison/rme` and
`ucdavis/epi204`, 2026-07-04.)

**A parallel batch is the same trap in its sharpest form.**
Two Bash calls composed into one message read as independent,
but they share the one persistent shell and run serially,
so the first call's `cd` decides the second call's repo.
A verification command labeled for repo B, batched after a sibling that
`cd`'d to repo A, returns repo A's clean status and HEAD under repo B's
label --- plausible output, wrong subject.
(Post-compaction verification batch, 2026-08-12: an ai-config
`git status` check ran in the sparta checkout this way, and its output was
initially read as the ai-config answer.)

**Confirm that a request belongs to the active session before acting on it.**
An unrelated repository, pull request, file, or feature name can be pasted
into a session by mistake.
Before searching, editing, or reporting on it,
compare the request with the active workspace and task; when the mismatch is
complete, ask whether the user intended a different session or repository.

- **Do:** state the active repository/task and confirm the intended session
  before investigating a request that has no plausible connection to either.
- **Don't:** treat a completely unrelated request as a prompt to search other
  repositories or mutate the current checkout.

(2026-08-31: an `abridge` MR session began investigating a `hac.sap` pull
request after a URL was supplied without its repository context.)

**In an AGENT / subagent thread the cwd behavior INVERTS -- it RESETS to the
project root between Bash calls, so a `cd` does NOT persist.**
The main-session persistence above is a property of that tool;
an Agent thread's Bash tool resets the working directory to the project root
before every command (the harness states this outright: "Agent threads always
have their cwd reset between bash calls ... please only use absolute file
paths").
The danger is a compound command like `cd /some/dir && <destructive cmds>`
where the `cd` target is wrong: without `set -e`, a failed `cd` does NOT abort
the command -- the shell prints its error and the remaining commands run in the
RESET cwd (the project repo), so file overwrites, commits, and pushes silently
execute in the WRONG repository.

- **Do:** open every directory-dependent multi-step Bash command with `set -e`
  and use absolute paths, so a bad `cd` aborts the chain instead of running
  elsewhere.
- **Don't:** chain `cd /x && <writes>` in an agent thread without `set -e` --
  a failed `cd` leaves the writes running in the project repo rather than
  stopping.

**A main session has been measured RESETTING**, so don't infer persistence
from being in a main session.
Read the printed `Shell cwd was reset` line, per [`git-worktrees.md`](git-worktrees.md).
That line is not guaranteed: an MCP disconnect and reconnect can reset a main
session's cwd with nothing printed, leaving a failing relative-path command as
the only tell --- worded differently by each tool.
`sed`'s `No such file or directory` names a file, so it reads as the file being
missing rather than the directory being wrong --- re-run under `cd` first.
(2026-08-16, ai-config: `sed -n '393p' memories/github.md` produced exactly that
message, `git diff origin/main...HEAD` a different one, and both worked under `cd`.)

(2026-08-03: `cd /tmp/rpt-test && cat > .github/workflows/... && git commit &&
git push` ran in the `gha` repo -- clobbering a workflow file on a stray branch
-- because the `cd` target was wrong and there was no `set -e` to stop the
chain.)

## `kill -0` reports an unreaped zombie as alive, so a "wait until it is gone" loop spins

When a test or a helper needs a **reliably dead PID** --- to exercise a
liveness check's dead branch, say --- the obvious construction is to spawn a
process, kill it, and poll `kill -0` until it fails.
That poll does not measure whether the process is dead.
It measures whether the process has been **reaped**, and those are different
events separated by however long the parent takes to collect the exit status.
A killed child that nobody has waited on is a zombie, and `kill -0` succeeds
on a zombie.

The gap is set by who the parent is.
Orphan the child first --- spawn it from a shell that then exits --- and it is
reparented to PID 1, so the reap latency becomes a property of whatever PID 1
happens to be in this container rather than of your code.

Measured 2026-08-12, `uname -sr` = `Linux 6.18.5-fc-v20`, PID 1 =
`process_api` (a Firecracker init, per `ps -o comm= -p 1`):

| construction | result |
|---|---|
| orphan, kill, observe immediately | `stat=Z`, `ppid=1`, and `kill -0` returns **0** |
| orphan, kill, poll `kill -0` until it fails | 151 to 161 polls, **1.79s to 1.95s** (3 trials) |
| `wait <pid>` from a shell that never owned it | `wait: pid N is not a child of this shell`, rc **127**, zombie unreaped |
| spawn, kill, and `wait` in **one** shell | `wait` returns 143, `kill -0` fails immediately, ~3ms (3 trials) |

Read the second row as the correction to the intuition, in both directions.
PID 1 here **does** reap, so the loop terminates rather than hanging forever ---
but it burns roughly two seconds doing nothing, and during that window every
`kill -0` answers "alive" about a process that has already died.
A helper that treats that answer as authoritative reports a dead process as
live, which is exactly backwards for a staleness check.

The third row is the trap worth knowing separately, because `wait` looks like
the fix and is not: it fails outright on a non-child, and reaps nothing.
The last row is the working form --- spawn, kill, and `wait` inside a single
shell, so that shell is the parent and the reap is synchronous.

Treat PID 1's identity and its reap latency as volatile, per
[`timestamp-volatile-claims`](../shared/writing/timestamp-volatile-claims.md):
both are properties of this container image rather than of Linux, and a
subreaper or a different init changes the second row's numbers or removes the
reap entirely.
Re-run `ps -o comm= -p 1` before relying on any of it.

- **Do:** spawn, kill, and `wait` in one shell when a test needs a PID that is
  reliably gone.
- **Do:** bound any `kill -0` poll and treat exhausting the bound as a result,
  not as a hang, per
  [`fail-fast`](../shared/principles/fail-fast.md).
- **Don't:** read `kill -0` succeeding as the process being alive --- it
  succeeds on a zombie, which is the one state a liveness check most needs to
  tell apart from alive.
- **Don't:** `wait` on a PID this shell did not spawn; it exits 127 and leaves
  the zombie in place.

## An UNQUOTED Bash-tool heredoc delimiter executes backtick spans inside the body

Writing a markdown file through `python3 - <<PY` (unquoted delimiter, chosen so a shell variable would interpolate) lets the shell run command substitution INSIDE the Python source: a markdown code span (a filename in backticks) inside a Python string literal was executed as a shell command (`command not found` on stderr) and replaced with its empty output, so the written file carried an empty link text --- `[](reddit-access.md)` --- with no error in the file itself.
The corruption was caught only by grepping the emitted file.
(Measured 2026-08-23, Windows 11 / Git Bash local Claude Code session.)

Same backtick-hazard family as `CLAUDE.md`'s "PowerShell CLI Command Safety" section (double-quoted command arguments), and the sibling of its "Tool transport collapses doubled backslashes" entry (QUOTED heredocs);
the unquoted-delimiter case was written down nowhere.

- **Do:** use a quoted heredoc delimiter (`<<'PY'`) whenever the body carries backticks or dollar signs, pass dynamic values in via a separately-exported environment variable or a placeholder substitution, and grep the emitted file for the expected spans afterwards.
- **Don't:** choose an unquoted delimiter for the convenience of variable interpolation when the body carries markdown code spans --- each backtick span becomes a command substitution and vanishes silently on success.

**Second occurrence, 2026-09-04, with the rule above loaded (ai-config#3230).**
The payload this time was not a file but twenty-one forge bodies (one issue, ten PR bodies, ten claim comments).
A Python script under `python3 - <<PY`, unquoted to interpolate one scratchpad path,
filed issue ai-config#3219, opened PRs #3220 through #3229, and posted their claim comments.
Every backtick span in those bodies ran as a shell command and was replaced by its empty output,
so #3219 read `The branch records ... in and performs no such audit`,
each code span deleted so that the two spaces flanking it met
(the quote here shows one space, since the reflow script collapses a doubled one).
All twenty-one were repaired by PATCH from a quoted-delimiter rerun,
with the path passed as `export S=...` and read by `os.environ['S']`.

Two things the first case did not draw out.
The shell printed the substitution errors
(`fix/3110-three-rounds-reflect: No such file or directory`, `check-links.py: command not found`)
to stderr in the same tool result as the script's own output.
The shell printed them at heredoc expansion, before Python started,
but a foreground tool call returns only when the command ends,
and this one command both composed and posted:
issue #3219 was created at 21:16:48Z and the last claim comment at 21:17:12Z,
so the lines were readable only once all twenty-one bodies were live.
Those stderr lines are a detector usable before posting only when composing and posting are separate tool calls,
or a dry run precedes the batch.
The detector is one-sided:
it fires only when a substituted command fails and prints;
a backtick span or `$(...)` naming a command that succeeds quietly, and any `$VAR` expansion, are substituted and print nothing to stderr,
so silence proves nothing and the read-back in the next sentence stays required.
And a loop that posts to a forge should read one posted body back before posting the rest,
since the first body is where the corruption shows.

`hooks/no-backtick-in-unquoted-heredoc.py` now refuses the command itself (2026-12-25):
an unquoted heredoc whose body holds a backtick no backslash escapes.
It leaves `$VAR` and `$(...)` alone, since those are how a wanted expansion is written,
so a literal dollar sign in an unquoted body is still yours to catch.

- **Do:** compose the bodies in one tool call and post them in a second,
  and treat `command not found` or `No such file or directory` on the first call's stderr as the payload probably having been substituted,
  so the second call never runs.
- **Do:** read one posted body back before a script posts the rest of its batch.
- **Don't:** read those stderr lines as noise from an unrelated command and let the loop run on.
- **Don't:** read an empty stderr as a clean payload, or post a whole batch and read the bodies afterwards.

## A blocked compound `cmd1 && cmd2` Bash call blocks BOTH halves, not just the flagged one

A PreToolUse hook fires on the **whole** Bash invocation before any of
it runs, not per `&&`-joined segment, so a commit-then-push call
blocked by a push guard never ran the commit either.
The trap: retrying with just the guard's override on a NEW call
containing only the push pushes whatever HEAD already was, since the
commit from the blocked call never happened.
On an empty-commit branch claim this is silent -- `[new branch]`
prints either way -- until a downstream symptom (`gh pr create`
refusing "No commits between main and the branch") surfaces it.

- **Do:** verify state (`git log -1`, `git status`) after any blocked
  compound command, before assuming the unblocked half ran.
- **Do:** re-run the FULL original command after fixing what the
  guard flagged, rather than splicing an override onto one segment.
- **Don't:** assume earlier stages executed just because a later one
  is what the guard named.

(2026-08-27, `Morrison-Lab/ai-config#2412`: an empty claim commit for
a hook-registration PR silently never happened this way; caught only
because `gh pr create` refused on a zero-commit diff.)

## Nesting your own `&` inside a `run_in_background: true` Bash call reports "done" instantly, not when the backgrounded work finishes

`command > file 2>&1 &` under `run_in_background: true`
double-backgrounds: the tool waits for the SHELL to exit, and the
trailing `&` makes that shell exit immediately having detached the
real work -- so the notification and captured output land long before
the command has produced more than its first few lines.
Tell: a "completed, exit 0" notification whose output looks
implausibly short, especially beside the SAME command minus the `&`
still running minutes later with fuller output.

- **Do:** pass a plain foreground command (no trailing `&`) under
  `run_in_background: true` --- its own backgrounding is sufficient.
- **Do:** write a long render or test run as one plain command, with its
  environment variables inline:
  `LANG=C.UTF-8 quarto render chapters/x.qmd --to html > /tmp/render.log 2>&1`.
- **Don't:** add your own `&`/`nohup`/`disown` on top --- the two
  mechanisms race, and the tool's own notification wins, falsely.
- **Don't:** wrap the command in `( ... ) &`, in `eval`, or in a chain of
  `export VAR="$(...)"` steps.
  Such a render waited about four hours on an approval prompt nobody saw
  ([ai-config#5701](https://github.com/Morrison-Lab/ai-config/issues/5701), 2026-11-16),
  and a worker restart kills a job started with a shell `&` without a notice.

(2026-08-27, same session: `python3 -u scripts/test_hooks.py > log 2>&1
&` reported complete in seconds with a 3-line log; the identical
command without the trailing `&` ran to a real completion minutes
later with the full ~45-suite output.)

## A backgrounded compound command's reported "exit code" is the LAST command's, not the target's

`run_in_background: true` on `<script> > log 2>&1; echo "EXIT=$?"` reports
the notification's own "exit code" as the status of the whole compound
command --- which for a `;`-chain is the status of the LAST command, `echo`,
and `echo` always succeeds.
This is not the pipe-masking bug `hooks/warn-status-read-after-pipe.py`
guards against: there is no `|` here, and the in-shell `$?` read is correct
at every point --- the log's own `EXIT=2` line is right.
The mask is at the harness/notification layer: trusting the tool's own
reported exit code for a *compound* command instead of reading what the
command itself wrote to the log.

- **Do:** parse the log's own status line (`grep '^EXIT=' log`) for a
  chained background command, never the notification's "exit code" field.
- **Do:** run a single command with no trailing `; echo ...` under
  `run_in_background: true` when only that command's own exit status
  matters --- the tool then reports its exit code directly.
- **Don't:** trust a background-task notification's "exit code" for any
  compound (`;`-joined) command --- it reports the LAST command's status,
  same as a foreground shell would.

(2026-09-14: `script.py > log 2>&1; echo "EXIT=$?"` run under
`run_in_background: true` notified "exit code 0" while the script had
exited 2 on a missing PyYAML; the log's own `EXIT=2` line was correct and
unread.
Nearly led to filing a fail-open bug against a script that had failed
correctly.)

## `$TMPDIR` can be empty in the Bash tool

On a Windows 11 machine `$TMPDIR` was empty in the Bash tool (2026-09-02), so `> "$TMPDIR/x"` became `> /x` and failed at the filesystem root.
The message named a permission problem, not an unset variable ([ai-config#2995](https://github.com/Morrison-Lab/ai-config/issues/2995)).
A Linux cloud container has it set to `/tmp` (2026-12-25).

- **Do:** write to the session's scratchpad path, or create a directory with `mktemp -d`.
- **Do:** write `"${TMPDIR:?}/x"` in a script that needs the variable, so an unset one stops with its name.
- **Don't:** write `"$TMPDIR/x"` on a machine where you have not read the variable.

## A doubled backslash in a `--jq` filter can collapse too

The collapse described in [`heredoc-backslash-collapse`](../shared/coding/heredoc-backslash-collapse.md) is not limited to heredocs.
On the same machine `test("\\*\\*Claude finished")` reached `jq` with single backslashes, and `jq` refused the filter with `invalid escape`.

- **Do:** use a filter with no backslash, such as `startswith("**Claude finished")`, or `test("[*][*]Claude finished")` when it must be a pattern.
  `([^0-9]|$)` stands in for a word boundary after a number.
- **Don't:** add more backslashes until the filter passes.
