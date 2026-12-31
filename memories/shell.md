# Shell and Bash scripting

## Background process waiters: `pgrep -f` matches its own command line (self-match deadlock)

`pgrep -f "<name>"` matches every process whose full command line contains `<name>`, including any shell or loop that is itself waiting on or searching for `<name>`.
Because the pattern is a substring of the searcher's own `argv`, this causes silent failure modes with no error messages:

1. **Stale "still running" readings**:
   A waiter like `until ! pgrep -f "job.sh"; do sleep 10; done` never terminates because its own command line in the process table contains `job.sh`.
   Subsequent status checks using `pgrep -f "job.sh"` confirm the process is still running even hours after the target script finished.
2. **Deadlocks across scripts**:
   A sequence guarding a step with `while pgrep -f "task.sh"; do sleep 3; done` blocks indefinitely if an earlier waiter (`until ! pgrep -f "task.sh" ...`) remains alive, even though the original `task.sh` exited.
3. **Self-inflicted process termination**:
   Running `pkill -f 'pgrep -f "task.sh"'` matches the executing shell itself and terminates the calling session mid-command (a 128-plus-signal exit status) before any cleanup or follow-up runs.

Recurrence, 2026-09-28 (a cloud session on `Morrison-Lab/pds`, no ai-config loaded, ai-config#3948): `pkill -f probe2.mjs; cat > probe3.mjs <<EOF` killed its own Bash call (exit 144), so the heredoc never wrote and the next step failed on a missing file.
Minutes later, `for p in $(pgrep -f 'scripts/test_hooks.py'); do [ "$p" != "$$" ] && kill $p; done` killed its own background task the same way: `$$` excludes the shell, not the command-substitution child whose argv carries the pattern.
Evidence recorded on ai-config#2915.

Recurrence, 2026-10-03 (an ardia sweep): `pkill -f run_validate.py; ...` matched the wrapping `bash -c` process, so the tool call died with exit 144 and the rest of the command never ran.

- **Do:** run `pkill` in its own call, or use a pattern the calling command line does not contain, such as `pkill -f '[r]un_validate'`.
- **Don't:** chain `pkill` with other work in one call using a literal pattern taken from that same line.

### A waiter's condition must be false when it starts

A loop such as `until grep -q "Reviewed-Commit" "$transcript"; do sleep 10; done` ends at once when the text is there already, and its end then reads as "the work finished".
On 2026-09-22 the reviewer's own instructions, which sit in its transcript, held those words, so a session reported a verdict that nobody had written ([ai-config#3880](https://github.com/Morrison-Lab/ai-config/issues/3880)).

- **Do:** run the condition once before the wait and see it fail, then wait for something only the finished job writes, such as a marker file.
- **Don't:** wait for a word that the job's prompt, its command line or an earlier run can also put in the file.

`hooks/no-satisfied-waiter.py` runs the loop's `grep` and denies a wait that is over before it starts.
It reads only a plain `grep` on a named file, so check `[ -f marker ]` and pipes yourself.

### Robust remedies

- **Poll a done-marker file**:
  Write a sentinel file on completion and poll for file existence rather than process inspection:

  ```bash
  # inside the background script:
  ... ; touch "$SP/job.done"

  # inside the waiter:
  until [ -f "$SP/job.done" ]; do sleep 5; done
  ```

- **Kill by PID, not pattern**:
  Store `$!` or read a recorded PID file, then target the process hierarchy explicitly:

  ```bash
  kill -9 "$pid"; pkill -9 -P "$pid"
  ```

- **Anchor `pgrep -f` when unavoidable**:
  Anchor to the interpreter binary (`pgrep -f "^bash .*<name>"`) or exclude the current shell process to avoid self-matching.

(Measured 2026-09-01 during the [`serocalculator#668`](https://github.com/UCD-SERG/serocalculator/pull/668) session, documented in [ai-config#2915](https://github.com/Morrison-Lab/ai-config/issues/2915).)

### Two worktrees make the pattern non-discriminating, and the cwd filter does not exclude you

The bullets above already give the remedies: kill by PID,
and where a pattern is unavoidable, anchor it or exclude the current shell.
This section is what several worktrees of one repo add to that,
and the first half of it is an elaboration of "exclude the current shell process"
rather than a new fix.

**The pattern cannot tell the worktrees apart.**
Cutting a new worktree does not change a script's path within the repo,
so `pkill -f "scripts/run-local-validation.py"` matches every worktree's run of it,
a peer's live one included.
That holds for a *relative*-path invocation, which is the usual shape.
Launching by absolute path instead gives each worktree a distinct command line ---
a different technique from the regex anchoring the bullet above prescribes,
and one that solves a different problem:
anchoring constrains where in a string a match may occur,
while an absolute path makes the whole argv unique across worktrees.
Note that a relative-path *pattern* still matches an absolute-path invocation,
since the absolute path contains the relative one as a substring.

**Filtering the candidates by working directory does not exclude your own caller.**
`pgrep` on Linux (procps-ng) excludes its own PID and nothing else,
so a caller whose argv carries the pattern is itself a match ---
and its working directory is your worktree by construction,
which is exactly what such a filter accepts.
Run this from one of two throwaway directories standing in for worktrees,
with a long-running process carrying `$pattern` started in each:

```bash
loop='for pid in $(pgrep -f "$pattern"); do
  printf "pid=%s cwd=%s self=%s\n" "$pid" "$(readlink /proc/$pid/cwd)" \
    "$( [ "$pid" = "$$" ] && echo YES || echo no )"
done'

# A: the pattern reaches the caller through the environment
( cd /tmp/wtA && pattern="$PAT" bash -c "$loop" )

# B: the pattern is expanded into the command text itself
( cd /tmp/wtA && bash -c "pattern='$PAT'; $loop" )
```

```
A: pid=777 cwd=/tmp/wtB self=no
   pid=781 cwd=/tmp/wtA self=no

B: pid=777 cwd=/tmp/wtB self=no
   pid=781 cwd=/tmp/wtA self=no
   pid=788 cwd=/tmp/wtA self=YES    <- the caller, wrongly accepted by a cwd filter
```

**The caller matches only when the pattern's literal text sits in its own command line**,
which is the whole of the rule and is easy to state wrongly.
In A the caller's argv holds the eight characters `$pattern`, never the value,
so `pgrep -f` cannot match it and no `self=YES` row appears.
In B the shell expanded the value into the command before `bash` ever saw it,
so the caller carries the pattern and matches.
Invocation *form* is a consequence rather than the rule:
`sh script.sh` and a script on stdin keep the pattern out of argv for the same reason A does,
and a `bash -c` whose pattern is interpolated puts it in.
So one clean test proves nothing about the next invocation,
and the safe assumption is that the caller may be in the list.

`pgrep -A`/`--ignore-ancestors` drops row B's third line and keeps the first two.
BSD and macOS document the opposite default:
`pkill.1` in both `freebsd/freebsd-src` and `apple-oss-distributions/adv_cmds`
states, under `-a`, that "the current pgrep or pkill process and all of its ancestors are excluded".
So confirm which polarity your platform has
rather than carrying either assumption across.

**A report that a kill happened is a state claim about someone else's process.**
The natural follow-up to "I may have killed your run" is to tell the peer to re-run,
and acting on that without checking is backwards:
if the run survived, the advice destroys it.
Re-read the peer's process table before recommending or acting on any such remediation.

- **Do:** pair a `/proc/<pid>/cwd` filter with `pgrep -A`,
  or with an explicit `$$`-and-ancestors exclusion.
- **Do:** re-query a peer's process state before acting on any report that a kill succeeded, including your own.
- **Don't:** run `pkill -f` against a script path more than one worktree can run.
- **Don't:** conclude the caller is safe from one test ---
  an invocation whose argv omits the pattern hides the hazard rather than ruling it out.

(Measured 2026-09-09 on `Morrison-Lab/ai-config`, three worktrees deep:
an agent ran `pkill -f "scripts/run-local-validation.py"` to clear its own stale run
and reported it may have caught a peer's.
The peer's run was alive 90 seconds later,
so whether that `pkill` hit an earlier run or missed on timing was never established ---
the *mechanism* is confirmed, the damage on that occasion is not.
Tracked as [ai-config#3427](https://github.com/Morrison-Lab/ai-config/issues/3427).)

## End a background watcher at a clock time, not after a number of checks

A watcher that runs 720 checks, one a minute, lasts 12 hours only while the machine stays awake.
Sleep pauses the count, and the checks take time themselves, so the watcher outlives the time you reported.
Compute the end time once, and compare the clock to it after each check that fails:

```bash
end=$(( $(date +%s) + 12 * 3600 ))
until check_once; do  # check_once succeeds when the awaited state arrives
  if [ "$(date +%s)" -ge "$end" ]; then
    echo "Stopped at the deadline; the awaited state has not arrived."
    break
  fi
  sleep 60
done
```

A local watcher does nothing while the machine sleeps, and one that the session's own background tool started ends when the session ends.
A watcher with a clock deadline that sleeps past its end time checks once more after the machine wakes, then stops.

- **Do:** end a watcher at a clock time, and say in the report that gives that time that the watcher pauses while the machine sleeps, and that it ends with the session if the session's own background tool started it.
- **Don't:** use a number of checks as a time limit on a machine that can sleep.

(Measured 2026-12-27 on a MacBook: a watcher of 720 one-minute checks, reported as lasting about 12 hours, was still running about 18 hours later.
Tracked as [ai-config#7784](https://github.com/Morrison-Lab/ai-config/issues/7784).)

## Heredocs in chained terminal commands are unreliable

Multi-line heredoc-style commands in chained terminal commands get garbled or silently fail.
Always write multi-line content to a temp file first, then reference it:

```sh
cat > /tmp/msg.txt << 'EOF'
line 1
line 2
EOF
git commit -F /tmp/msg.txt
```

Never inline heredocs in chained commands.
Applies to git commit messages, MR descriptions, and any other multi-line content passed to CLI tools.
Write the message file before the gate chain that ends in the commit.
When the write sits after the gates, a failing gate skips it, and a later `git commit -F` run on its own then fails on the missing file ([ai-config#3154](https://github.com/Morrison-Lab/ai-config/pull/3154), 2026-09-03).
(Learned during HACtions MR !37.)

**A literal, predictable `/tmp/<name>.txt` like the one in the example above is not a safe destination for this, because `/tmp` is shared across every concurrent session on the machine.**
A second, unrelated session can pick the same obvious filename (`msg.txt`, `patch.diff`) at the same time, and whichever session writes last silently wins --- the first session's `git commit -F` then commits the *other* session's content with no error at any step.
Use the session's own scratchpad directory instead: the system prompt's "Scratchpad Directory" section names the actual, session-specific path (a long `/private/tmp/claude-<pid>/<sanitized-cwd>/<uuid>/scratchpad` form --- see [`claude-code.md`](claude-code.md), "The scratchpad directory path's trailing UUID is a usable stand-in for the harness session id"), so two sessions cannot collide on it by construction.
Substitute that literal path in place of `/tmp` above;
there is no standard environment variable that already holds it.

- **Do:** write a commit-message (or any other multi-line CLI-input) file to the exact scratchpad path the current session's system prompt names, not to a bare `/tmp/<name>` path.
- **Don't:** use a plain, predictable `/tmp` filename for content another concurrent session could plausibly also choose --- the collision is silent, and the resulting commit looks normal until someone reads its body.
- **Don't:** assume a `$SCRATCHPAD`-style variable already holds the path --- it doesn't, and a script that references one silently writes to the wrong place (or fails outright) when the variable is unset.

(Measured 2026-09-04: `git commit --amend -F /tmp/msg.txt` picked up a different concurrent session's message from the same shared path, silently replacing the intended PR's subject and body.)

**The scratchpad is also the answer to a second, independent hazard, and the collision argument above cannot reach it: an unignored message file written inside the worktree is staged by a blanket `git add -A` and committed.**
(`git add -A` skips ignored paths, so a newly created, untracked scratch name covered by `.gitignore` or `.git/info/exclude` escapes this.
An ignore rule does nothing for a path already tracked, which is what a file shipped by an earlier round has become.
Do not rely on either way: a per-PR scratch name is ad hoc and no repository ignores it by default.)
Note what the blanket staging means: [`preferences.md`](preferences.md) already forbids `git add -A` outright, because it sweeps unrelated in-flight edits into the commit.
So this hazard is a second consequence of a command the corpus had already ruled out.
Staging only the source paths you edited prevents it independently of where the file lives.
Note the limit of that.
Explicitness alone is not the safeguard, since `git add msg.txt` names an explicit path and stages the message file.
The safeguard is naming only the files the change itself touches.
A destination `git add` cannot reach is the stronger half, because it makes the mistake unavailable rather than merely avoidable.
Note what the reasoning above would permit.
It rejects `/tmp/msg.txt` because `/tmp` is shared, so a path nobody else can write --- a file in the worktree you alone are driving --- satisfies every word of it.
That path is the dangerous one.

The failing shape is one command:

```sh
git add -A && git commit -F msg.txt && rm -f msg.txt
```

`git add -A` stages `msg.txt` before `git commit` reads it, so the file enters the tree.
The `rm` afterwards removes only the working copy.
Nothing turns red.
On the occasion measured below, the checks passed and the push succeeded;
the staging is invisible to both by construction, since neither inspects the committed file set for scratch.
The `rm` does leave a trace, and it is a weak one: an unstaged deletion (` D msg.txt`) that reads as ordinary scratch cleanup, and that a later `git add -A` silently records.
So the durable evidence is in the commit rather than in the status.

That silence is what makes it worth stating separately from the collision case.
A wrong commit *message* is visible the moment anyone reads the commit;
a stray file in the repo root is visible only to someone looking for it, and it ships.
Deleting the file afterwards feels like the cleanup that makes the pattern safe, which is why the shape survives review --- the delete is real, and it runs one step too late.

A path outside the worktree is immune by construction rather than by discipline: `git add` cannot reach it, whatever flags it is given.
So the same substitution the bullets above prescribe fixes both hazards at once, and no second rule is needed.

- **Do:** pass `git commit -F` an absolute path under the session scratchpad, so no `git add` invocation can stage it.
- **Do:** audit the round's commits one by one, in every worktree the round touched:

  ```sh
  name=msg.txt   # the repository-relative path, bound before the pipeline
  git log --diff-filter=A --name-only --format= origin/<default-branch>..HEAD | grep -qxF -- "$name"
  ```

  Bind `name` rather than inheriting it.
  `--format=` emits blank separator lines, and an unset variable expands to an empty pattern, so `grep -qxF` matches one of those blanks and the audit reports success without having found anything.
  Two nearer answers both miss the case that matters, which is a file added in one commit and removed by a later cleanup commit.
  `git ls-files` reads the current index.
  A three-dot `git diff` compares the merge base against the final tree, so an add and a later delete cancel.
  Only walking the commits sees a path that was ever added.
  `-F` is what makes `grep` match the name literally rather than as a regex, so a scratch name carrying a metacharacter cannot match the wrong path or miss the tracked one;
  quoting the pattern does not do that, and `--` is separately needed so a leading `-` is not read as an option.
- **Don't:** write the message file into the worktree and rely on deleting it --- the delete runs after the staging that captured it.
- **Don't:** read "the path is private to me" as sufficient;
  that answers the collision hazard and not this one.

(Measured 2026-09-10 on `Lacaedemon/sparta`: the shape above shipped a stray `msg.txt` to three PRs in one turn --- [#1555](https://github.com/Lacaedemon/sparta/pull/1555), [#1556](https://github.com/Lacaedemon/sparta/pull/1556) and [#1560](https://github.com/Lacaedemon/sparta/pull/1560) --- because the same command was reused for each.
A reviewer caught it on one;
the other two were found only by grepping `git ls-files` afterwards.
Tracked as [ai-config#3558](https://github.com/Morrison-Lab/ai-config/issues/3558), which also proposes the guard: refuse a commit whose staged set contains the file passed to `-F`.)

## Writing robust bash scripts (recurring review findings)

Lessons the reviewer flagged across the `session-lock` PR (Morrison-Lab/ai-config#38) ---
pre-empt these when authoring shell, especially under `set -euo pipefail`:

- **`mktemp` + rename: add a cleanup trap.**
  A process killed between `mktemp` and the `mv` orphans temp files forever.
  Pattern: `tmp=$(mktemp -- "<dir>"/.tmp.XXXXXX); trap 'rm -f "${tmp:-}"' EXIT; ... > "$tmp"; mv -f "$tmp" "$dest"; trap - EXIT`.
  Quoting alone isn't enough here: a `<dir>` value starting with `-` (e.g. `-cache`) makes the whole substituted template start with `-`, and `mktemp` parses that as an option regardless of quoting (verified: `mktemp "-cache"/.tmp.XXXXXX` fails with "unknown option -- c";
  `mktemp -- "-cache"/.tmp.XXXXXX` correctly treats it as a path instead).
  Belt-and-suspenders for `SIGKILL` (trap can't fire): a prune path that sweeps `find "<dir>" -maxdepth 1 -name '.tmp.*' -type f -mmin +60 -delete` --- without `-maxdepth 1 -type f` it recurses into subdirectories and can delete unrelated `.tmp.*` files nested below `<dir>`, not just this script's own orphans (see the reference implementation, the `find` prune inside `prune_stale()` in `skills/session-lock/scripts/ai-session.sh`, which includes both flags).
  Those two flags bound depth and type, not ownership: `.tmp.*` is a generic pattern, so in a directory shared with other processes (bare `/tmp`, most of all) the prune can delete another process's live temp files that happen to match.
  The reference implementation is safe because its `$REG_DIR` (`"$COMMON_DIR/ai-sessions"`) is reserved for that script alone.
  Point `<dir>` at a script-reserved directory like that, or --- when the directory must be shared --- put a script-specific prefix in the `mktemp` template and the glob alike (`.myapp.tmp.XXXXXX` -> `'.myapp.tmp.*'`), so the sweep can only ever match this script's own files.
  Separately, **`--` does not fix this for `find`** the way it does for `mktemp`: GNU `find`'s own path-vs-expression parser still reads a dash-prefixed argument as an expression even after `--` (verified: `find -- "-weird"` fails with "unknown predicate `-weird'`).
  Make sure `<dir>` itself never starts with `-` --- prefix a relative one with `./`, or use an absolute path, before it reaches `find`.
  Separately, the `-name` glob must match the `mktemp` prefix you chose,
  or it silently misses every orphan (`.tmp.XXXXXX` -> `'.tmp.*'`;
  mktemp's bare `tmp.XXXXXX` default -> `'tmp.*'`).
- **`grep -qxF "$var" file` silently fails to match when `$var` starts with `-` --- unlike `find` above, `--` DOES fix it here.**
  A value beginning with `-` (a Claude session-project directory name, which encodes a filesystem path with every `/`, `.` and `_` mapped to `-`, e.g. `-Users-ezramorrison-...`) is parsed as an option by `grep`, so the match silently fails even though the file provably contains that exact line (verified: `grep -qxF "$var" file` returned no match;
  `grep -qxF -- "$var" file` matched).
  This is the opposite of the `find` case just above --- there `--` does NOT help because `find`'s own expression parser still reads a dash-prefixed argument as an expression after it;
  for `grep`, `--` is the ordinary POSIX end-of-options marker and works as documented.
  Don't generalize either finding to the other command: always pass `--` before a variable operand to `grep`, and separately verify the target of `<dir>` itself for `find`, per the bullet above.

  (Self-hit during a `clean-git` session, 2026-09-10: a safety filter meant to skip live sessions' worktrees under-matched silently because of this, reading a genuinely live session's registration as absent.)
- **`printf '%s' "$text" | grep -Fq -- "$needle"` can fail open under `set -o pipefail` when `grep -q` exits before `printf` finishes writing.**
  When `$needle` matches an early line of a multiline `$text` and `grep -q` exits `0` immediately on the first match, `printf` can receive `SIGPIPE` (`141`) on subsequent writes after the read end closes, making the pipeline return `141` under `pipefail` and inverting an `if printf ... | grep -Fq` secret-detection check (`HACtions !69`, caught by pre-push adversarial review 2026-10-19).
  Write outputs to a file and run `grep -Fq -- "$needle" "$file"` directly (and serialize large JSON bodies with `jq -Rs '{body: .}' < "$file"` rather than `jq --arg`, which hits Linux's 128 KiB `MAX_ARG_STRLEN` limit).
- **`git archive "$sha"` honors `.gitattributes` `export-ignore` and `export-subst`, so it is not an exact tracked-tree snapshot.**
  When staging a clean, `.git`-free checkout of a commit for an isolated reviewer or tool, `git archive` omits `export-ignore` paths and expands `export-subst` placeholders (`HACtions !69`, 2026-10-19).
  Use a throwaway index file (`GIT_DIR="$repo/.git" GIT_INDEX_FILE="$tmp_idx" git read-tree "$sha"` followed by `GIT_DIR="$repo/.git" GIT_WORK_TREE="$dest" GIT_INDEX_FILE="$tmp_idx" git checkout-index -a -f`) to materialize the exact tracked blobs without archive attribute transformations.
- **Bounds-check value-taking flags before `shift 2`.**
  In a `set -e` arg parser, `--flag` as the last arg makes `${2:-}` expand to "" but the following `shift 2` fail (count out of range) -> script aborts with a cryptic error.
  Guard with the `set -u`-safe presence test:
  `--flag) [ "${2+set}" = set ] || die "--flag requires a value"; V="$2"; shift 2 ;;`
  (`${2+set}` -> `set` when `$2` is present even if empty, `""` when absent.)
- **Never interpolate shell vars into a `python3 -c` / `awk` program string.**
  Pass them as arguments: `python3 -c '...sys.argv[1]...' "$val"` (not `"...'$val'..."`)
  --- keeps code and data separate and avoids quoting/injection breakage.
- **Declare loop-local vars once** in the function's top `local` line;
  bash `local` is function-scoped, so re-declaring inside loop bodies is redundant.
- **bash 3.2 (macOS default) compatibility:** indexed arrays, C-style `for ((...))`, and `${2+set}` all work;
  **associative arrays do NOT** (4.0+).
  Parse key=value records with `while IFS='=' read -r k v; do case "$k" in ...`.

## Git Bash on Windows: empty `python3 - <<EOF` and long chained `gh` loops hang

Measured 2026-10-15 on a Windows XPS box.
A `python3 - <<EOF` with an empty body and a long chained `for ... gh ...` loop each hung the Bash tool.

- **Do:** write the script to a file in the scratchpad (Write tool) and run it with `run_in_background`, then read its output.
- **Don't:** feed `python3 -` an inline heredoc, or chain many `gh` calls in one foreground loop.

## A `while read` loop's own stdin can be silently stolen by a command in its body

`while read -r x; do <cmd using $x>; done < <(source)` (or `< file`) hands
the loop's file descriptor 0 to every command in the body, not just to
`read`.
If the body runs something that reads stdin with no explicit redirect of
its own (`cat`, `ssh` without `-n`, `ffmpeg`, `python3 -`, or `gh api --input -`),
that command consumes whatever lines
are still buffered on the loop's stdin --- so the loop appears to run to
completion, exits cleanly, and reports nothing wrong, while having
actually processed only the lines that arrived before the first
stdin-reading child ran.

A `gh api` call with no `--input -` leaves the loop's input alone.
Measured 2026-12-25 with gh 2.89.0 over three input lines: a plain `gh api rate_limit` in the body ran three times, and the same call with `--input -` ran once.
Redirect it anyway, since whether a given command reads stdin is easy to misremember.

- **Do:** redirect every other stdin use inside the loop body explicitly
  (`< /dev/null` for a command that reads none, or its own `< file`), so
  nothing but the loop's own `read` ever touches fd 0.
- **Do:** count iterations against the source's own line/record count when
  a `while read` loop's correctness matters, rather than trusting a clean
  exit.
- **Don't:** hand-build a `while read` loop over a maintained instrument's
  own job when one already exists and owns its input internally --- see
  [`derive-dont-enumerate`](../shared/workflow/derive-dont-enumerate.md)'s
  "Which local checks predict CI is itself a derivable set" section, whose
  `scripts/run-local-validation.py` has neither this bug nor the
  hand-picking one it documents.

(2026-09-14: a hand-built `while read -r cmd; do $cmd > "$log" 2>&1; done <
steps.txt` loop, run over the 104 distinct `python3 scripts/...` commands
grepped out of `.github/workflows/validate.yml`, silently executed 27 of them
--- a child command read from the loop's own redirected stdin and consumed
the remaining lines.
Count the unit carefully: 104 is the number of *commands*, not of jobs.
`validate.yml` defines four jobs and no matrix, so a reader checking "104
jobs" against the workflow finds four and has grounds to distrust the whole
record.
`run-local-validation.py`, the maintained instrument for exactly this task,
was available the whole time, derives its own list the same way, and has
neither bug.)

## Git Bash process substitution fails for a native-Windows consumer

In Git Bash on Windows, `<(...)` works for msys-native consumers and fails only when the consumer is a **native Windows binary** that has to reopen the msys `/proc/NNNN/fd/N` path.
Measured 2026-09-10 on Git Bash 2.37.2.windows.2: `cat <(cat f)`, `wc -l <(printf ...)` and `grep -c a <(printf ...)` all exit 0, while `git hash-object <(printf 'x\n')` exits 128 with `fatal: could not open '/proc/20068/fd/63' for reading`.
`git commit -F <(...)` fails the same way, reporting `could not read log file` --- so the error text comes from the consuming tool rather than from the shell, and grepping for a remembered message finds nothing.
Write the content to a real file and pass the path.

[`zsh.md`](zsh.md) records a different failure of the same construct, under zsh on Linux, with an explicit non-reproduction on macOS;
[`claude-code-bash-tool.md`](claude-code-bash-tool.md) points at that entry rather than adding a third measurement.
Two unrelated platform failures of one construct is the argument for suspecting it early rather than diagnosing it again.

- **Do:** write the content to a file when the consumer is a native Windows binary (`git`, and anything else not built against msys).
- **Do:** grep for the construct rather than for an error string, since the message belongs to the consumer.
- **Don't:** conclude process substitution is unavailable in Git Bash --- test it with `cat` and it works.

## An argv split on operators alone leaves a compound body's keyword at `argv[0]`

`scripts/lib/shellcmd.py`'s `simple_commands` --- and the hand-rolled copies under `hooks/`, whose bodies its module docstring records as identical --- cuts a command line at the characters in `_SHELL_OPS = set("();|&")`.
Derive the population rather than reading a number off that docstring.
It states 8 and 7 for two commands that both return 9, measured 2026-09-15:
`grep -rlF '_SHELL_OPS = set("();|&")' hooks/` and
`grep -rl "def _simple_commands" hooks/`.
The stale docstring is
[ai-config#3680](https://github.com/Morrison-Lab/ai-config/issues/3680), and
it means [ai-config#3178](https://github.com/Morrison-Lab/ai-config/issues/3178)'s
migration inventory is short.
That models operators, not compound commands, so a body's keyword stays attached to the command it heads.
Measured on this branch:

```console
$ python3 -c "import sys; sys.path.insert(0, 'scripts/lib'); import shellcmd; print(shellcmd.simple_commands('if [ -d w ]; then cd w; echo hi; fi'))"
[['if', '[', '-d', 'w', ']'], ['then', 'cd', 'w'], ['echo', 'hi'], ['fi']]
$ python3 -c "import sys; sys.path.insert(0, 'scripts/lib'); import shellcmd; print(shellcmd.simple_commands('while true; do cd w; done'))"
[['while', 'true'], ['do', 'cd', 'w'], ['done']]
```

`then` and `do` are `argv[0]`;
the word that decides what the piece does sits one position further in.
`else`, `elif`, and a `{` group opener arrive the same way, and so do environment-assignment prefixes (`GIT_DIR=/other git reset --hard`).
Only the body's **first** command carries the keyword, which is why a spot check on a two-command body reads as fine.

The consequence is a rule about how to read the split, and it is sharpest when a check is being **narrowed**.
An over-broad check that scans every token has an obvious repair --- test the command word --- and `argv[0]` is the obvious spelling of it.
That spelling is wrong in the fail-open direction: a piece whose head is a keyword reads as an ordinary command whose verb is `then`, so the `cd` or the `git` behind the keyword is never seen.
Skip the prefix first and read the token at that index.

Measured 2026-09-14/15 on `hooks/flag-reset-hard-uncommitted-work.py` ([ai-config#3645](https://github.com/Morrison-Lab/ai-config/pull/3645)).
`_may_change_repository` had scanned every token, so a bare `.` path argument in `git add .` matched the POSIX spelling of `source`, and `sh -c "git add . ; git reset --hard"` lost the local file list the scan exists to give it.
Testing `argv[0]` instead would have made `then cd /other` read as stationary, which is the direction that reports another repository's work as this one's.
The landed form calls `_lead_index(argv)` --- skip assignments and lead words, then read the command word --- and both callers in that hook share it.

- **Do:** skip assignment prefixes and lead words before reading a command word out of this splitter's argv.
- **Do:** ask what a narrowed check now MISSES, against the tokenizer's actual output rather than an idealized argv, whenever an over-detection is being repaired.
- **Don't:** read `argv[0]` as the command word --- the splitter never removed the keyword heading a compound command's body.
- **Don't:** answer an over-detection with the first narrowing that removes it;
  a narrowing moves a check toward silence, which is the direction a guard cannot afford.

## A command in a fenced block is addressed to the USER's shell, not your Bash tool's

Two shells coexist on this machine and they are different programs.
The `Bash` tool runs Git Bash;
the user's terminal, per the session's own environment brief, is **Windows PowerShell 5.1**.
Which one a command has to satisfy is decided by **where the command goes**, not by which one you last used.

- **Measured 2026-09-15, Windows 11 Pro 26200.**
  The environment brief for that session said `Shell: PowerShell (primary)`, and listed the relevant constructs as errors in as many words: `&&` is a parser error, inline `VAR=value cmd` prefixes do not exist, Unix paths do not resolve.
  The reply nonetheless handed the user this, in a fenced block, to paste into their terminal:

  ```console
  $ cd /d/GitHub/ai-config/.claude/worktrees/ums-media-type-guard && ALLOW_UNREVIEWED_PUSH=1 git push -u origin ums/cross-drive-media-type-guard
  The token '&&' is not a valid statement separator in this version.
  ```

  Three incompatibilities in one line --- `&&`, the MSYS `/d/...` path, and the env-var prefix --- each of them separately named in a document that was in context the whole time.
  The correct form is `Set-Location D:\GitHub\...; $env:ALLOW_UNREVIEWED_PUSH='1'; git push ...`.

  The belief that produced it was "I am composing a shell command", where the shell in mind was simply the one the tool calls had been using all session.
  Nothing in the act of writing a fenced block prompts the question "whose shell is this for?", which is why the rule was available and not consulted: the brief is read at session start and the command is composed hours later.
  This is the same family as [`shared/writing/examples-are-scanned.md`](../shared/writing/examples-are-scanned.md) --- a fenced block has a consumer you did not picture --- reached from the shell side rather than the scanner side.

  - **Do:** ask "whose shell runs this?" before writing any fenced command in a reply, and write it in the **user's** shell dialect.
  - **Do:** translate at the boundary --- `;` for `&&`, `$env:VAR='v'; cmd` for the prefix, `D:\...` for `/d/...`, `2>$null` for `2>/dev/null`, `@'...'@` for a heredoc.
  - **Do:** say which shell a block is for when it is deliberately Git Bash, since nothing else in the block says so.
  - **Don't:** carry the dialect of your own `Bash` tool calls into a block the user will paste --- the tool you used is not evidence about the terminal they are sitting in.
  - **Don't:** treat the environment brief as read-once orientation.
    It states the target shell, and that fact is needed at composition time, not at session start.

## Mechanism

[`hooks/warn-bash-command-for-powershell-user.py`](../hooks/warn-bash-command-for-powershell-user.py) is this entry's guard, and what it is *not* keyed on is the interesting part.

The obvious trigger --- a fenced block containing `&&` while the user runs PowerShell --- fires four times over the 120 transcripts under `~/.claude/projects` for three true positives (all one incident, re-issued) and one quoted session.
The discriminator that suggests itself, suppressing when the surrounding prose is retrospective ("failed", "the error was", "I handed you"), marks **all four identically, the true positives included**, because the offending message also discussed a failure at length.
Suppressing on it would have removed the only real incident and kept nothing;
firing on it is the [ai-config#2997](https://github.com/Morrison-Lab/ai-config/issues/2997) pattern, a guard that fires on the explanation of the mistake it polices.

What separates the two classes is the **shape of the block**, not the prose around it.
A command handed over to be pasted is short, carries no prompt, and shows no output;
a quotation of a failure shows its prompt, or the error beneath it, or runs long.
At a bound of eight non-blank lines the corpus yields three firings, all the same genuine directive, and no false positives --- and the corrected PowerShell form of that very command, which also appears in the corpus, is silent.

Say plainly what that does and does not establish, because the first draft of this entry overstated it and adversarial review caught the figure.
The corpus holds **one** incident across 500 readable assistant messages, so it shows the matcher is quiet on the other thirteen fenced messages in it and nothing about the false-positive rate.
The real evidence is the constructed negatives in the hook's suite --- a Dockerfile `RUN` line, a Make recipe, a git alias, a CI step, a session prompted `user@host:~$`, a heredoc merely named in a comment --- every one of which fired against the first implementation and is now pinned as a case.
The line bound is defence in depth rather than a measured ceiling: after quote and comment masking were added the firing count is flat at three for every bound, including unbounded.

The same PowerShell 5.1 limitation is recorded for two other consumers, from their own angles: [`opencode-bash-windows.md`](opencode-bash-windows.md) for OpenCode's shell and [`delegation.md`](delegation.md) for agy's.
What is new here is *which* consumer a fenced block in a reply is addressed to.

- **Do:** when a prose-context discriminator looks necessary, check whether a structural one exists first --- prose framing marked a directive and a post-mortem identically here.
- **Don't:** quote a failing command in a bare short block;
  show it with its prompt and its error, which is both the honest presentation and the one the guard reads as a citation.

## The heredoc backslash collapse has a second stage when the heredoc writes code

[`heredoc-backslash-collapse`](../shared/coding/heredoc-backslash-collapse.md) records the collapse itself: a doubled `\\` inside a Bash-tool heredoc body can arrive as a single `\`, even with a quoted delimiter.
Its worked cases are regexes, where the damage is a pattern that still compiles and matches the wrong thing.

A heredoc that writes a **Python generator script** adds a second stage, and the two compose in a way neither one predicts.
The script is itself Python, so a `\n` that survives the collapse is then read by Python's own string literal:

```console
$ cat > /tmp/gen.py <<'EOF'
block = """    line_start = body.rfind("\\n", 0, m.start()) + 1"""
EOF
```

The transport collapses `\\n` to `\n`, and the non-raw `"""..."""` turns that into a REAL NEWLINE.
The generated file gets a line break where the source was meant to say backslash-n, and the result is a syntax error or, worse, a string literal that silently spans lines.

Measured 2026-09-14 on Windows MINGW64 while generating `plugins/ai-config/enforce-mwc-review-gate.py`.
`grep` on the written file showed `line_start = body.rfind("` with the rest of the line gone.
It happened a second time the same session, in a heredoc patching a test file, after the rule had already been read once --- which is the fragment's own "having read this rule is not the check" point, measured twice in one session.

**How much of a doubled escape survives, measured.**
A probe written through the same Bash-tool heredoc, reading back both the source line and the value:

| typed | backslashes in the source | Python value |
| --- | --- | --- |
| `a\nb` | 1 | a real newline |
| `a\\nb` | 1 | a real newline |
| `a\\\\nb` | 2 | backslash then `n` --- the intended one |

So the collapse is one pairwise halving, applied once, and quadrupling cancels it.

**Three forms, two of them portable.**

- The **Write tool** with a raw string, `r` plus triple quotes, is the cleanest: its content is JSON-encoded on the way to disk, so nothing collapses, and a raw literal keeps `\n` as two characters.
  This is the form to reach for when generating code.
- A **placeholder** in a heredoc: write `@BS@n`, and end the literal with `.replace("@BS@", chr(92))`.
  No escape sequence is ever typed, so there is nothing to collapse.
- Quadrupling produces the right literal in the table above, and is still the wrong remedy.
  It encodes the collapse into the source, and the fragment above records that collapse as a property of the ENVIRONMENT, absent on a GitHub Actions Linux runner and in a Linux remote container.
  So it is correct exactly where the collapse happens and wrong everywhere else: on a transport that does not collapse, the same four backslashes arrive as four and Python reads two.

**`repr()` doubles a backslash, so the readback needs halving before it is a count.**
This is how the table above was first published with the wrong numbers, and it is worth more than the numbers are.
`repr()` is the right instrument --- it is the only thing that separates a real newline from a backslash and an `n` --- and its output is itself escaped, so a source line holding ONE backslash prints as two.
Reading the printed count as the actual count reports no collapse at every level at once, which is internally inconsistent in a way the surrounding prose can state and the table cannot.
Count the characters in the file instead, with `cat -A` or a `.count(chr(92))`, and use `repr()` for the question it actually answers.

**Print `repr()` of the written line, not the line.**
A terminal renders a real newline as a line break and a backslash-n as `\n`, and at a glance in a diff the two look like ordinary formatting.
`repr()` is what separates them.

- **Do:** generate code with the Write tool and a raw string, or with a placeholder substituted via `chr(92)`.
- **Do:** read back the written line with `repr()` before trusting it.
- **Don't:** type a doubled backslash in a heredoc that writes a Python string literal --- two interpreters get a turn at it, not one.
- **Don't:** answer a collapse by adding more backslashes.

## Process listings print argv, and argv can hold another process's secret

Any listing that prints a process's command line copies whatever credential that command line carries into the tool output, and so into the transcript.
Argv is readable by any process that can see it in `/proc`, which on a default Linux mount (no `hidepid`, one PID namespace) is every process on the host, so this includes processes your session did not start.
Handling a secret carefully in your own code does not prevent it: the leak happens at the inspection step.

Case, 2026-09-13 ([ai-config#3626](https://github.com/Morrison-Lab/ai-config/issues/3626)): a liveness check on a background probe,
`ps -eo pid,etime,command | grep -E "itpm2|curl" | grep -v grep`,
printed the probe's `curl -H "Authorization: Bearer <token>"` argv, so a live Databricks OAuth token reached the transcript.
The token came from a shell variable, which is the recommended form.
The `command` column printed it anyway.

Measured 2026-10-08 on Linux procps, against a background process carrying a marker in its argv.
These print argv: `ps <pid>` (a dashless PID switches to BSD output), `ps aux`, `ps -aux`, `ps -ef`, `ps -eo pid,args`, `ps -O rss -e` (`-O` adds to the default columns, which include `command`), `ps -e --context`, `ps -e -o%a` (its leading part only: the `%a` column is fixed-width), `pgrep -af`, and `top -bc` when the line is wide enough (`-w 512`).
These do not: `ps -e`, `ps -eo pid,etime,comm`, `ps -p <pid>`, `pgrep -f`, and `top -b`.
BSD `c` swaps argv for the executable name in every column, so `ps axc`, `ps -ef c` and `ps -e -o pid,args c` print none.
The `top` rows hold for a default config only: `-c` reverses the toggle remembered in the toprc rather than setting it, so under a toprc that saved it on, `top -b` prints argv and `top -bc` does not.
BSD `e` prints each process's environment, which is no safer, and does so even with `c` (`ps axce`) or an explicit format (`ps axe -o pid,comm` printed 13 environments).
macOS `ps` and busybox `ps` print argv for more forms than procps does, so treat any `ps` there as argv-printing.
On macOS and the BSDs `pgrep -lf` prints the full argument list too, where procps prints only the name, so use `pgrep -f` alone there.
The same listing run through `ssh host` or `docker exec` prints the remote host's or container's argv into the same transcript.
A shell's own `set -x` trace prints the expanded words too: `set -x; curl -H "Authorization: Bearer $TOK"` traces the token.

- **Do:** test liveness with `pgrep -f <pattern>`, which prints PIDs only, and get detail with `ps -o pid,etime,comm -p <pid>`.
- **Do:** keep your own secrets out of argv: pass them on stdin, in a file (`curl -H @file`, documented as `<header/@file>` in curl 8.5.0), or in an environment variable that nothing echoes.
- **Don't:** run `ps <pid>`, `ps aux`, `ps -ef`, `ps -O <col>`, `ps -o args`/`command`/`cmd`, BSD `ps ... e`, `pgrep -a`, `pstree -a`, `top -c`, or `cat /proc/<pid>/cmdline` on a host where any process may carry a credential in argv.
- **Don't:** turn on `set -x` around a command that expands a secret.
- **Do:** when you must measure a listing (a review, a fact-check), print only a count: `ps axe -o pid,comm | grep -c PATH=`, never the matched lines.
  Use a marker process that keeps its argv, `sh -c 'sleep 90; :' marker`.
  `bash -c 'sleep 90'` can exec `sleep` directly and drop the marker.
  Stop it with `kill $!` from the shell that started it, not `pkill -f marker`, whose pattern is in the caller's own argv (see the `pgrep -f` self-match section at the top of this file).
- **Don't:** brief a subagent to measure listing behaviour without that count-only rule.
  Case, 2026-10-08 (this entry's own review): a reviewer told only to measure ran `ps axe -o pid,comm | grep sleep`, which printed the container's environment, a session token included, into its transcript.

[`hooks/flag-argv-printing-process-listing.py`](../hooks/flag-argv-printing-process-listing.py) warns, without blocking, on the procps `ps`, `pgrep`, `pstree`, `top` and `/proc` forms above, including through `xargs`, `ssh`, `docker exec`, and `$(...)`.
It does not read `set -x`, and it models procps rather than macOS or busybox `ps`.
Its docstring lists the forms it cannot see, such as `eval "$cmd"`.

## Stop a process by its own handle, not by image name

The `pkill -f` sections above cover a pattern that matches the caller,
and the "Kill by PID, not pattern" bullet in the first section already says to use a recorded PID.
This section adds the case where a name matches other sessions' processes,
and the harness handle (`TaskStop`) that fits a background task.

Case, 2026-10-03 (Windows, Claude Code desktop app, Git Bash, a `lds` session):
to stop a `python3 -m http.server` it had started as a harness background task,
the agent ran `taskkill //F //IM python3.exe //FI "WINDOWTITLE eq *"` with stderr discarded (`>/dev/null 2>&1; true`).
Filtering on image name can select every `python3.exe` on the machine,
concurrent sessions' included.
The command matched nothing here,
why it matched nothing was not established,
and the discarded output left the agent unable to tell what it had done.
It then stopped the server correctly with the harness's `TaskStop` on the background task's own id.
No issue tracks the incident itself;
`hooks/warn-kill-by-name.py` warns on the four forms that name a program ([ai-config#4267](https://github.com/Morrison-Lab/ai-config/issues/4267)).

- **Do:** stop a process you started by its own handle: `TaskStop` on the background task id.
- **Do:** otherwise use a PID captured at launch, as that bullet says, and pass each tool the PID kind it takes.
  In Git Bash, `kill` takes the MSYS PID and `taskkill` the Windows PID (unverified here).
- **Do:** keep a kill command's output visible, so a no-match, an access error, and a success read differently.
- **Don't:** kill by image name (`taskkill /IM`, `killall`, `Stop-Process -Name`), or by a name-only `pkill` pattern, when a process you did not start could match it.
- **Don't:** discard the output of a kill command (`>/dev/null 2>&1; true`).

An anchored `pkill -f` pattern (above) stops the self-kill only.
It remains the fallback when no handle exists and the pattern is specific to your own command line.

## Locating a just-downloaded file: sort by recency and search publisher IDs, not expected names

A browser saves a download under the publisher's identifier, not the title.
Springer books arrived as `978-0-387-76371-2.pdf` (the ISBN) and `b98952.pdf` (the DOI suffix), so a filter on the title or author surname (`grep -i "liu|sorensen"`, `mdfind` on author names) matched neither, in the very folder that had just been listed.
The empty result then read as "the file is not on this machine", which was a claim about the machine drawn from a claim about the filter.

- **Do:** when locating a file someone just downloaded, list the target folders sorted by modification time, newest first (`ls -lt <dir> | head`), and search by the DOI suffix or ISBN as well as the title.
- **Don't:** report a downloaded file as absent after filtering only by the names you expected.

This is not decidable by a hook: whether a search used the right terms is a judgment about its inputs, not a property of the command.
It is a memory entry only.

(2026-10-07, two Springer books downloaded in a browser;
reported missing after a title/author search, found under their ISBN and DOI-suffix names.
[ai-config#4358](https://github.com/Morrison-Lab/ai-config/issues/4358).)

## `run-local-validation.py` leaves temporary hook files while it runs

Its mutation and fixture suites write `hooks/tmp_mut_*.py` and `hooks/tmp*.py` into the checkout and delete them at the end.
A `git add -A` while a run was still going in the background committed a 298-line temporary file on [ai-config#5676](https://github.com/Morrison-Lab/ai-config/pull/5676)'s branch.
It was dropped before the push (2026-11-14).

- **Do:** let the run finish, or stop it, before staging, and stage named paths.
- **Don't:** run `git add -A` in a checkout where `run-local-validation.py` is still running.

## Run `run-local-validation.py --changed` in the background in a cloud session

A diff that touches `hooks/` makes the run sweep every hook test, which takes longer than a foreground Bash call is allowed.
On [ai-config#5974](https://github.com/Morrison-Lab/ai-config/pull/5974) a foreground `timeout 500` run was killed twice in the hook-test sweep (exit 143) with nothing reported (2026-11-19).

- **Do:** start it with the Bash tool's `run_in_background`, wait for its exit notice, and read the table.
- **Don't:** wrap it in a foreground `timeout` and then report "no failure before the timeout" as a local pass.

## A new `validate.yml` step avoids expressions the local run cannot resolve

`run-local-validation.py` treats a `run:` step that still holds a `${{ github.* }}` expression as not runnable, and `scripts/test_run_local_validation.py` plus the dogfood test over `validate.yml` fail when a real step lands in that state (2026-12-22, a step added for [ai-config#7103](https://github.com/Morrison-Lab/ai-config/pull/7103)'s check).
`${{ secrets.GITHUB_TOKEN }}` and `${{ github.token }}` can be supplied locally.
`${{ github.event.* }}` cannot, except the two forms the script substitutes itself: the `github.base_ref || github.event.repository.default_branch` base-branch expression and `github.event.pull_request.base.sha`, both read as `--base` (ai-config#4015, ai-config#5656).

- **Do:** pass the value a new step needs through a plain script argument or a flag with a local default, and run `python3 scripts/run-local-validation.py --list` to see the step's status before pushing.
- **Do:** give a step that diffs against the base `origin/${{ github.base_ref || github.event.repository.default_branch }}`.
- **Don't:** write `${{ github.event.* }}` into a new step's `run:` body when the script can read the value another way.
- **Don't:** give it `github.event.pull_request.base.sha`, which can be older than the `main` the checked-out merge holds,
  so lines from other merged pull requests count as added ([ai-config#7412](https://github.com/Morrison-Lab/ai-config/issues/7412), 2026-12-25).

## A hook test that adds a check updates its printed total and guards the hook's crash

2026-12-23, ai-config#7123: OpenCode flagged two non-blocking findings in a new check inside `hooks/test-flag-unassigned-worktree.py`, and the scorer counts a review with a non-empty `findings` list as not clean, so both needed a fix and a new CI cycle.
The check bumped `wrong` but not the hand-written `total`, and it parsed the hook's stdout with a bare `json.loads`, so a crashing hook raised a traceback instead of one counted failure.

- **Do:** raise the `total` formula in the same edit that adds a check, and wrap a direct `subprocess.run` parse in `try/except (ValueError, KeyError)` that falls back to text naming the exit code and stderr.
- **Don't:** leave the pass count to be noticed by a reviewer, or let a hook crash surface as a traceback.

## A hook that judges shell loops keeps state per loop, not per command

`simple_commands` returns a flat list, with `do`, `done` and `if` as leading tokens.
The first version of `hooks/no-tight-github-polling.py` kept one loop, sleep and call state for the whole list, and the agy review of [ai-config#5974](https://github.com/Morrison-Lab/ai-config/pull/5974) found five false positives and false negatives from it (2026-11-19), fixed in [ai-config#5976](https://github.com/Morrison-Lab/ai-config/pull/5976).

- **Do:** open a frame at each `while`, `until` or `for` (also after `do`), judge it at its own `done`, and treat a value under `if` as conditional.
- **Don't:** sum `sleep` or GitHub calls across the whole command, or record only the first loop keyword.
- **Do:** when a closing inner frame passes values to its parent, apply the parent's guards to them too: an inner loop under an `if` passes its calls but not its sleep (agy on 856027e1, 2026-11-19).
- **Don't:** guard only the direct `sleep` path and let the same value reach the parent unguarded through a child frame.

## A hook that parses Bash commands reuses `scripts/lib/shellcmd.py`

[ai-config#5678](https://github.com/Morrison-Lab/ai-config/pull/5678) first matched `gh api .../update-branch` with a hand-written command-position regex and quote scanner.
Three review rounds later, the cross-model review still found a path inside another command's quoted body, a `#` comment, and a backslash-newline continuation handled wrong (2026-11-15).
Porting the hook to `shellcmd.py`'s `shell_c_expansions` and `simple_commands`, and matching whole argv tokens, fixed all three, also covered `bash -c` and `sudo -u x`, and shrank the diff.
This adds to the [hook checklist](hooks.md#5-adding--modifying-hooks-checklist).

- **Do:** `ls scripts/lib/` before writing any shell parsing in a hook, and import `shellcmd.py` to tell an executed command from quoted text.
- **Don't:** write a new command-position regex or quote and comment span scanner for a hook.

A hook that tracks shell state across commands (a `cd`, an `export`) needs two more things from the same library.
[ai-config#5679](https://github.com/Morrison-Lab/ai-config/pull/5679) read `argv[0]` for `cd` and `export` from flat `simple_commands`, and two cross-model review rounds found both gaps (2026-11-15).
First, a `cd` after `{`, `then`, `builtin` or `command` was missed.
Second, a `cd` inside `( ... )` leaked into the parent shell.

- **Do:** skip leading `SHELL_KEYWORDS` and the `builtin`/`command` prefixes before reading the command word, and keep the state per scope from `simple_commands_with_scope`.
- **Don't:** model `cd` or `export` from `argv[0]` of flat `simple_commands`.
