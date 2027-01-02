# Lessons for writing and changing hooks

Satellite of [`hooks.md`](hooks.md), split when that file reached 1,240 of its 1,250 lines ([#1306](https://github.com/Morrison-Lab/ai-config/issues/1306)).
[`hooks.md`](hooks.md) keeps the catalog, the numbered design sections, and the checklist for adding a hook.
Each section here is one lesson from one incident, so read the headings and open the one that matches.

## Resolve a hook's own directory with `realpath`, never lexical `abspath`

A hook that reaches a sibling script or a data file computes its own directory from `__file__`.
`os.path.abspath()` is the obvious call and is wrong here, because it collapses `..` **lexically** --- purely as text, without consulting the filesystem.

That difference is invisible until a symlink sits in the path, and this corpus puts one there by construction.
An ai-config checkout carries `.claude/skills` as a symlink to its own `skills/`, and a hooks-only skills-directory plugin (since removed, ai-config#3950) registered every hook as `${CLAUDE_PLUGIN_ROOT}/../../hooks/<name>.py`.
The harness resolved `CLAUDE_PLUGIN_ROOT` to `<checkout>/.claude/skills/ai-config-hooks`, the interpreter walked that `../../` **through** the symlink and opened the real file, and the hook ran normally --- so nothing about the failure looks like a path problem.
`abspath` then collapses the same `..` against the symlink's own path and reports the hook's directory as `<checkout>/.claude/hooks`, a directory that exists and holds only `session-start.sh`.

Measured 2026-09-13 in a worktree, against the real registration path:

```
exists (fs-resolved): True
abspath dirname : .../.claude/hooks
realpath dirname: .../hooks
sibling via abspath exists : False
sibling via realpath exists: True
```

The blast radius is the whole `hooks/` tree, not one guard.
Across the 18 non-test hooks that carried it, 19 sites computed a path from `__file__` this way: 17 resolving the hook's own directory to reach a sibling or a data file, and 2 (`monitor-open-prs.py`, `no-unmonitored-pr.py`) resolving the hook's own file to re-exec it.

The test suites carry a second, separate half, and the first sweep missed it.
Counted by the checker's own AST semantics against `main` at `e388e906` on 2026-09-14, 34 suites were affected: 16 carried a lexical call on `__file__`, 26 carried one on their `sys.argv` *subject*, and 8 carried both.

That census was first reported as 31 / 16 / 23 / 8, and the three missing suites are the sharpest instance in this whole record of the class the rest of it is about.
The instrument used to derive the number had a blind spot in exactly the half being counted: `_self_bound_names` followed one hop of name binding from `__file__` and had no equivalent arm for `sys.argv`, so `HOOK = sys.argv[1]` followed by `os.path.abspath(HOOK)` was invisible to it.
Three live suites carried that shape while the gate read clean, and the count inherited the gap silently --- a number derived by an instrument is only as scoped as the instrument, and stating the instrument does not make the number trustworthy if the instrument is what is wrong.
An external reviewer found two of the three; fixing the arm surfaced the third.
The ref is pinned and dated because `main` moved during this branch's review and took the count with it --- the 31st suite arrived with `no-mutation-in-read-only-reviewer.py`, and is swept here too.
The subject count is the larger one because more suites resolve a subject at all, which is a property of the pre-existing population rather than of any sweep --- at that same ref, counting every call the checker recognizes as either lexical or resolving, 25 suites resolved a subject against 23 resolving `__file__`.
(Those two figures predate the `sys.argv` binding arm and are therefore lower bounds, like the census above was.)
The first sweep did convert only the `__file__` half, but of the *hooks*: it converted no suite's resolution spelling (it did edit one suite, to add the regression cases).

A first attempt at that measurement counted the literal `realpath` spelling and reported 0 and 1, which is wrong under this branch's own `_RESOLVERS = {"realpath", "resolve"}` --- the true figures for symlink-safe resolution at that ref are 2 and 8, since `Path(x).resolve()` is realpath-equivalent and seven suites already used it.
Stating the instrument and then silently narrowing it one sentence later is the failure this very paragraph warns about, committed inside it.

The subject half breaks for the same reason, and matters for a specific one.
Measured on `test-guard-slide-major-tag.py` before the sweep, invoking it through the registration path raised `FileNotFoundError` on `<checkout>/.claude/hooks/guard-slide-major-tag.py`, a path that opens fine when it is not collapsed lexically.
Running a suite against the real registration path is the natural way to reproduce this by hand, and under the lexical spelling the suite cannot run at all.
Both halves are swept, and `scripts/check-hook-file-resolution.py` covers both.
`no-push-without-self-review.py` was the visible one only because it fails closed --- with its detector unreachable it fell into degraded mode and denied any push-shaped command, including a heredoc whose body merely *quoted* a push line while writing an issue body, leaving `ALLOW_UNREVIEWED_PUSH=1` as the only way to run anything.
A hook that loads part of its detector from a sibling can fail the other way, silently: `no-empty-promise.py`'s `_sibling()` caught a bare `Exception` --- the error actually raised was a `FileNotFoundError` out of `spec.loader.exec_module` --- and returned `None`, and the hook then returns 0 on every input when the sibling's `visible_prose` is missing, so the guard was off with nothing said.
Measured the same day in the layout above --- `sibling loaded: False` under `abspath`, `True` under `realpath` --- for that hook;
the remaining sites were fixed by inspection rather than each measured.
Later, ai-config#2018 moved `no-empty-promise.py`'s loader to the shared `scripts/lib/sibling.py`, which still returns `None` but says why on stderr.

`realpath` resolves symlinks before collapsing `..`, and is identical to `abspath` wherever no symlink is involved, so it strictly widens the set of layouts that work.
It was already the idiom in the newer hooks (`no-commit-chained-to-push.py`, `warn-heredoc-doubled-backslash.py`).
Read that as an incomplete sweep rather than as a style that had not reached them yet: this exact symlink-resolution failure was diagnosed and fixed under [#2681](https://github.com/Morrison-Lab/ai-config/issues/2681) in `plugins/ai-config/claude-hook-adapter.py`, whose comment says "resolving any symlinks via realpath" and whose test is named `test_symlink_invocation_resolves_repo_root_to_find_hooks_json`.
The corpus had already paid for the lesson in an adjacent file and did not carry it into `hooks/`, which is the transferable part: a path fix belongs to every site that is *reached* the way the broken one was, not to the file where the symptom appeared.

That phrasing is the scope, and it is narrower than "every site that computes a path" on purpose.
`scripts/` still holds lexical `abspath(__file__)` sites and they are deliberately left alone.
The reason is not that hooks never reach into `scripts/`.
15 non-test hooks do, counting by AST over `hooks/*.py` any `"scripts"`/`"scripts/..."` path literal or `from scripts.* import`, on this branch's merged tree on 2026-09-14 -- most of them adding `scripts/lib` to `sys.path`, plus `flag-clean-claim-over-findings.py` importing `check-pr-fully-clean.py` and `warn-new-line-breaks-on-push.py` running the vendored line-break checker.

That number took three attempts and then went stale on a merge, which is the more useful thing to record.
A first pass grepped for a hand-listed set of call shapes and found none, and asserted the exclusion on it.
A second corrected it to three by grepping for a path literal on the same line as a call.
Only counting by AST, with the criterion stated, gave a number that reproduces --- and the criterion has to be stated, because counting `scripts.*` imports as well as path literals is what separates the union from the path-literal-only count.
That gap was 14 against 13 at the third attempt and is 15 against 14 on this branch's merged tree;
the gap is the durable part, and the two numbers are not, which is why they carry the ref and the date above.
That is [`grep-is-not-coverage`](../shared/workflow/grep-is-not-coverage.md) twice in one paragraph, in the sentence whose whole job was correcting the first instance.
A fourth attempt was needed after the merge: it was 14 until `main` added `no-mutation-in-read-only-reviewer.py`, which reaches `scripts/lib`.
So a derived count over a moving population needs its ref and its date attached, not only its criterion --- the neighbouring suite count was pinned that way and survived the merge, and this one was not and did not.

The exclusion survives anyway, for a reason that does not depend on the count: every path by which a hook reaches `scripts/` is already fully resolved.
Thirteen of them compute that root as `realpath(__file__)` (or `realpath(_SELF)`) after this sweep;
the other two take it from git --- `warn-new-line-breaks-on-push.py` from `git rev-parse --show-toplevel`, and `warn-generated-file-stale.py` by running with `cwd` set from the same `rev-parse`.
A `scripts/` file opened through an already-resolved path has no `..` left to collapse, so `abspath` and `realpath` agree inside it.
Widen the checker the day something under `scripts/` is reached through a path that is *not* already resolved, and not before.
Sweeping them would be churn dressed as thoroughness.
`scripts/check-hook-file-resolution.py` is the instrument, hard-gating in `validate.yml`: the condition is one AST walk over `hooks/*.py` and `plugins/ai-config/*.py`, the remedy is one word, and the corpus had already paid for the lesson twice without sweeping.

**A set named for a behaviour invites membership by resemblance to the name.**
`_LEXICAL` in the checker meant "collapses `..` without consulting the filesystem", and `absolute` was put in it because it reads like `abspath`.
It does not collapse: CPython documents `Path.absolute()` as performing "no normalization or symlink resolution", and measured against this corpus's own registration path it preserves the `..` for the OS to walk and lands on a path that exists.
So it belongs with `realpath`, and the gate had classified two constructs with identical behaviour oppositely --- while already permitting `os.path.dirname(__file__)`, which is safe for exactly the same reason.

The cost is one a hard gate cannot absorb: rejecting `ROOT = Path(__file__).absolute().parent`, correct code that cannot cause this bug, under a message telling its author to do what they had already done.
Two test cases were pinning the wrong belief, which is why it survived several review rounds --- a case asserting the wrong answer is stronger than no case, because it makes the error look checked.

The deciding question is one command per candidate, and it was run for none of the three.
Not "read the docs": a behaviour-named set has a membership test *by construction*, so the test is available whenever the set is.

**Correcting one member is not re-deriving the set, and that is the sharper half.**
Removing `absolute` was right and left the set still wrong in the other direction:
`relpath` was missing.
`posixpath.relpath` calls `abspath()` on both operands, and `os.path.relpath("a/b/../c/d.py")` returns `a/c/d.py` --- collapsed as text, with no such directory on disk.
It was missed because it reads as being about *relativeness* rather than about normalization,
which is the same resemblance-to-the-name reasoning that put `absolute` in.
It is live in the tree, and an external round found it immediately after the `absolute` fix landed.

**Because the definition is executable, the set need not be maintained by judgment at all.**
`scripts/test_check_hook_file_resolution.py` now derives it:
run every `os.path` callable against a probe carrying `..`, keep the ones that collapse it, subtract `_RESOLVERS`, and assert `_LEXICAL` equals the result.
Measured, that yields `{abspath, normpath, realpath, relpath}` minus the resolvers.
Both historical errors fail it --- adding `absolute` gives 53/55, dropping `relpath` gives 52/55 --- so neither direction can recur silently.
That is the general move:
a set named for a behaviour has a membership test by construction, so derive the membership rather than curating it.

- **Do:** derive a behaviour-named set's membership in a test, rather than maintaining the list by hand.
- **Do:** re-derive the whole set after correcting any one member, since the reasoning that admitted a wrong member also excludes right ones.
- **Do:** suspect a member that resembles the set's name more than it resembles the other members.
- **Don't:** add to a behaviour-named set by category resemblance.
  `absolute` reads like `abspath` and behaves like `realpath`;
  `relpath` reads like neither and behaves like `abspath`.
- **Don't:** treat a passing case as evidence the member belongs;
  a case can pin the wrong answer as firmly as the right one, and two of them did.

- **Do:** write `os.path.realpath(__file__)` in any hook that resolves its own directory to reach a sibling or a data file.
- **Do:** test such a hook through a symlinked path, not only from the checkout --- a suite that runs it from `hooks/` cannot see this at all, which is why the 308 cases this guard had before the two added here all passed over a live session-wide lockout.
- **Don't:** read "the hook ran, so its path is fine" as covering the paths it computes --- the interpreter resolved the path through the filesystem and `abspath` did not.
- **Don't:** diagnose this as a missing installation and add a second search path;
  the first path was simply computed wrong.

(Tracked as [#2981](https://github.com/Morrison-Lab/ai-config/issues/2981).
An earlier wave's snapshot branch `fix/2981-self-review-guard-sibling-import` treated it as a missing install and added a `.git`-rooted fallback search, which is why the root cause is stated here rather than only the remedy.)

## Evaluating multiple declare phrases across a message (#3761)

A guard scanning for terminal claims (`no-incomplete-check-enumeration.py`) must evaluate all claim phrases (`finditer`),
not only the first match:

- **Iterate all claims rather than stopping at the first:**
  A multi-sentence recap often covers several PRs sequentially.
  Stopping at the first match allows later unverified claims to slip past unchecked.
- **Enforce canonical BLOCK precedence across all hits:**
  If any claim in the message warrants a block (e.g. core declare vocabulary backed only by a short CI surface without a subagent or complete check),
  block the turn regardless of whether other claims in the message warn or are clean.
- **Union uncovered PRs across claims:**
  Collect missing PRs across all evaluated claim hits so the warning accurately enumerates the full set of unverified PRs.
- **Mutation testing for window bounds:**
  To ensure label windows (`_LABEL_WINDOW`) cannot be silently inflated to whole-message scope,
  test a message containing a covered claim followed by an unrelated PR mention (without a claim phrase) well outside the window.
  If the window is inflated,
  the unrelated PR is falsely swept into the claim's scope and triggers a coverage mismatch.
- **Compose multi-bucket warnings without cross-suppression:**
  When multiple claims in a message have distinct warning needs (e.g. coverage mismatch on one PR and subagent-only evidence on another),
  do not let one warning bucket suppress another or stop at the first entry.
  Compose all warning notices into the emitted `systemMessage` so every unverified claim is surfaced.

## A fixture's own padding can push its trigger outside the window under test (PR #3799)

`flag-cop-out-offer.py` scans only the last `TAIL_CHARS` (400) of a reply, and that bound creates two hazards rather than one.
The production side is already documented in the hook, in the comment above `STOPPING_POINT_RX` rather than beside the constant itself: a long stopping-point declaration displaces the real closing move, so the hook goes blind (ai-config#3694).
The two rounds that followed corrected the remedy rather than the mechanism, one for over-firing and one for a new blind spot (ai-config#3695).
The test side shares the mechanism and inverts the author.

Measured 2026-09-19 on the PR that added this lesson, ai-config#3799.
A fixture written to exercise a different property --- which output channel the hook reads --- appended filler after its offer phrase, putting that phrase past the 400-character tail.
The case asserted "no warning", got one for the wrong reason, and so passed against the exact commit it had been written to catch.

Nothing about the fixture looked wrong.
Re-reading it confirms the offer is present and the expectation is right.
Only running it against the pre-fix version separates a case that detects the defect from one that cannot reach it.

The general shape: **when the code under test bounds what it examines --- a tail window, a line cap, a first-N-matches scan, a time window --- a fixture's own bulk is part of its input.**
Padding added for realism can move the trigger out of scope, and every verdict that follows is the expected one.

- **Do:** put a fixture's trigger where the bound actually reaches, and prefer the shortest fixture that exercises the property.
- **Do:** run every new case against the version it was written to catch, and read a pass there as the case being vacuous rather than as the fix being unnecessary.
- **Don't:** read a green suite as evidence a new case is sound --- a case that cannot reach the defect is green for the same reason a correct one is.
- **Don't:** widen the bound to make a fixture fit;
  that re-admits whatever the bound excludes, which is the production-side fix this hook already rejected.

## Target PR scoping for hook evidence and warning diagnostics (#3838)

When a hook correlates transcript events (such as CI check readings, git pushes, or subagent reports) with claims made in assistant output:

- **Scope evidence to target PRs consistently across all claim vocabularies:**
  If a claim targets a specific PR, all evidence variables (`rel_last_partial`, `rel_last_push`, `rel_last_complete`) must be resolved with respect to that target PR across both core and secondary ("awaiting merge") vocabularies.
  Falling back to global unscoped indexes when `claim_pr_refs` is non-empty causes an unrelated PR's partial check to falsely convert a silent-allow claim into an unverified warning.
- **Pass scoped variables to warning formatters:**
  Ensure warning formatters receive the PR-scoped indices (`w_partial`, `w_push`, `w_complete`) rather than global indices (`last_complete`).
  Otherwise, diagnostic messages will cite events (such as an unrelated PR's complete read or a recent `git push`) from unrelated PRs as reasons why a claim is stale or uncovered.

## Windows command-line batch argument corruption and native launcher shimming (#3881)

When testing hooks or mocking commands on Windows:
- **`cmd.exe` strips `^` in unquoted arguments:**
  When `subprocess.run` invokes a `.cmd` or `.bat` file without `shell=True`,
  Windows CreateProcess wraps it in `cmd.exe /c`.
  `cmd.exe` treats `^` outside double quotes as an escape character,
  mutating `HEAD^{commit}` into `HEAD{commit}` and breaking git subcommands.
- **Generate native PE executables with ScriptMaker:**
  Instead of brittle batch files,
  use `from pip._vendor.distlib.scripts import ScriptMaker` (or `distlib.scripts`).
  Calling `ScriptMaker(None, d).make("cmd = module:func")` generates a genuine `.exe` launcher
  that forwards command-line arguments verbatim without shell interpolation or batch escaping quirks.
- **Only resolve `shutil.which` when PATH is customized:**
  In `_run_git`, resolving `"git"` via `shutil.which` unconditionally on Windows
  replaces `"git"` with the full system path (e.g. `C:\Program Files\Git\cmd\git.exe`),
  breaking unit tests that mock `subprocess.run` and expect `cmd[0] == "git"`.
  Only call `shutil.which` when `overlay.get("PATH") != os.environ.get("PATH")`.
- **Win32 path resolution collapses `..` lexically across directory symlinks:**
  Win32 `os.path.normpath` collapses `..` against the path text rather than
  traversing the physical symlink target's parent directory
  (`dir/symlink/../..` resolves to `dir` rather than `target/..`).
  Tests asserting symlinked plugin root traversal must guard with `os.path.exists()`
  on platforms without lexical traversal.

## PreToolUse denial emission hardening: distinguishing guard crashes from authorized pushes (#3756)

When a PreToolUse hook decides to deny an action (such as an unreviewed git push):
- **Distinguish pre-decision crashes from post-decision failures:**
  PreToolUse guards typically wrap inspection in a fail-open handler (`return 0`)
  so unhandled parser crashes or missing metadata do not wedge ordinary shell execution.
  However, once a denial decision is issued (`permissionDecision: deny`),
  any subsequent exception or write failure must fail closed (exit code 2) rather than failing open.
  Failing open after a denial decision silently converts a blocked command into an authorized one.
- **Save unpoisoned stdout fd at module initialization:**
  Inspecting Python scripts or external modules can inadvertently close stdout
  (e.g., via `open(True)` because `isinstance(True, int)` evaluates to True and opens fd 1).
  Save `_ORIGINAL_STDOUT_FD = os.dup(1)` during initial module load before running inspection helpers.
  In `deny()`, restore stdout with `os.dup2(_ORIGINAL_STDOUT_FD, 1)` or write directly to `_ORIGINAL_STDOUT_FD`.
- **Fail closed when stdout is completely unwriteable:**
  If stdout cannot be written or restored,
  log the full denial reason to stderr and exit with code 2.
  Harnesses (such as Claude Code) treat exit code 2 as a hook execution failure and block the tool,
  preventing a silent bypass when output streaming is broken.

## In-flight review detection in Stop hooks must be scoped per worktree and branch (#4109)

When suppressing the unpushed-commit Stop hook (`no-unshipped-commit.py`) because an adversarial review of HEAD is in flight:
- **Scope commit and dispatch attribution to target worktree and branch:**
  In multi-worktree or multi-branch repositories,
  an in-flight review dispatched for worktree A must never suppress the unpushed-commit block
  for unrelated, unreviewed commits in worktree B or on a switched-away branch.
  Matching working directory (`cwd`) alone is insufficient when branches are switched within the same worktree:
  track the checked-out branch at dispatch time (`dispatch_branches` from `branches_after`),
  and do not attribute a generic reviewer dispatch to a switched-away branch
  unless that branch was actually checked out at dispatch time or named in the prompt.
- **Track checked-out branches per directory/worktree, not globally:**
  A single transcript-wide `recent_branches` cursor is corrupted by interleaved commands
  running in different worktrees or checkouts (e.g. `git checkout -b branch` in `wt_b`).
  Maintain branch tracking keyed by normalized directory (`branches_by_dir`)
  so branch switches in one worktree directory never corrupt the tracked branch of another.
- **Correlate OMO flat-record tool results to reviewer dispatches:**
  In OpenCode flat-record transcripts (`tool_use` / `tool_result` records),
  track pending dispatches in a FIFO queue per tool name and match `tool_result` against `reviewer_call_ids`.
  Never treat arbitrary non-errored tool outputs with verdict-shaped strings
  as review verdicts without verifying dispatch correlation.
- **PowerShell environment prefix syntax for hook overrides:**
  When passing environment variables to `git push` (such as `ALLOW_UNREVIEWED_PUSH=1`),
  never use `$env:VAR=val; git push` in PowerShell.
  The semicolon `;` is detected as command chaining by `_is_plain_command`,
  which immediately rejects the push as non-plain.
  Use `env VAR=val git push` instead,
  which matches `COMMAND_WRAPPERS` in `_strip_env` and is evaluated as a single simple command.
- **Cross-platform absolute path resolution for Windows drive paths:** On POSIX/Linux systems, Python's `os.path.isabs("C:/path")` returns `False`.
  Helpers resolving `cd` targets (`resolve_cd_target`) must check Windows drive paths (`^[A-Za-z]:[/\\]`) as absolute across platforms before calling `os.path.join(cur_dir, target)`, preventing mangled joined paths (e.g. `/cur/dir/C:/path`).
- **Agent ID regex prefix consumption:** When extracting agent IDs from tool result text to construct `.meta.json` paths, patterns matching `agent_id:` must consume optional leading `agent-` prefixes (`(?:agent-)?([\w-]+)`), avoiding doubled prefixes like `agent-agent-<id>.meta.json`.
- **Attached key-value command flag parsing:**
  When extracting values from compound attached CLI flags like `--field=key=val` or `--raw-field=key=val`,
  never use `tok.split("=", 1)[1]`,
  which splits at the flag's own `=` delimiter and yields `key=val` rather than `val`.
  Use `tok.partition("key=")[2]` or `tok.rsplit("=", 1)[1]` to cleanly extract the target value across both attached (`--field=key=val`) and detached (`-f key=val`) spellings.

## `scripts/test_hooks.py` takes 15-20 minutes: save the log, and name a failing suite from its own `FAIL: hooks/...` line

Measured 2026-10-01 on host shiva (48 cores, load about 1.6): `python3 scripts/test_hooks.py` runs 108 hook suites serially and took 15-20 minutes.
A Bash call with `run_in_background` and `timeout: 600000` was killed before the run finished.
Its output had gone only to the task output file, so it was lost with the task.

- **Do:** launch it with `run_in_background: true` and `timeout: 1800000`, redirecting the full log inside the command to a scratchpad file: `python3 -u scripts/test_hooks.py > <scratchpad>/hooks.log 2>&1`, with no trailing `&` (see the double-backgrounding entry in [`claude-code-bash-tool.md`](claude-code-bash-tool.md)).
  Use `-u` to keep the log in order: redirected to a file, stdout is block-buffered while stderr is line-buffered, so without `-u` a failing suite's stderr dump can land above the still-buffered `FAIL:` summary line it belongs under.
  Then `grep -E '^FAIL: hooks/|^FAIL: [^ ]+ (now has|is in)|suites passed' <scratchpad>/hooks.log` lists every non-case `FAIL` line by path: failing suites, subject mismatches, and coverage failures.
- **Don't:** run it in the foreground or under a 10-minute timeout.
- **Don't:** pipe it straight into `grep` with no saved log: the per-suite detail needed to find which case failed is gone once the pipe closes.

Case, 2026-10-03: checking an old-based PR's merge with `main` in a cloud container, `scripts/test_hooks.py` alone ran more than 15 minutes.
The checks that answered the actual merge-result risk ran in seconds: `check-context-closure.py` (the AGENTS.md byte cap), `check-links.py`, `validate-skills.py`, `check-hook-catalog.py`, `gen-hooks-plugin.py --check` (since removed, ai-config#3950), `check_regex_patterns.py`, `check-memory-file-size.py --strict`, and the touched hooks' own test files.

- **Do:** check an old-based PR's merge with `main` using the checks for the surfaces it touches, and leave the full suite to CI.
- **Don't:** block on the full `validate.yml` step list locally when CI runs it anyway.

**Name a failing suite from its own summary line, `FAIL: hooks/test-<name>.py (exit N)` or `... (timed out after Ns)`, which states the path.**
After that line the runner dumps the suite's output, which can carry case-level `FAIL` lines (for example `PATHISH stays linear`).
Those case lines sit directly above the next suite's `RUN:` line, so they are easy to attribute to it.
They belong to the summary `FAIL` line above them.
Two other kinds of `FAIL` line belong to no suite that ran.
The suite loop prints `has no subject` and `has two subjects` for a test it skips, with no `RUN:` line, so such a line sits between the neighbouring suites' output.
The coverage check (`has no test` and two `KNOWN_UNTESTED` lines) runs after every suite, so its lines sit after the last suite and before the `N/M hook test suites passed` summary.

- **Do:** find the `FAIL: hooks/...` summary line first, then read the case lines beneath it for the detail.
- **Don't:** read the `RUN:` line beneath a `FAIL` as the suite that failed.
- **Don't:** attribute a subject-mismatch or coverage `FAIL` to whichever suite ran nearest it.

## Testing a hook that fires on regex phrase families

A hook that triggers on several regex phrase families can pass a suite while one family is dead, because another family already matches every fixture.

- **Do:** give every pattern at least one FIRES case that no other pattern matches, which proves each pattern is load-bearing.
- **Do:** add benign near-miss NO-FIRE cases for each family (the same words in a different sense).
- **Do:** strip code spans and fences, quotes, and system or pasted blocks before matching, and test one FIRES phrase inside each stripped region as a NO-FIRE.
- **Don't:** count a suite green because every FIRES fixture matched;
  a pattern shadowed by another is not tested.
- **Don't:** match against the raw message, where a quoted or pasted phrase fires the hook.



## Fixing a trust check in one hook: sweep the hooks that reimplement it (#4368)

`hooks/no-push-without-self-review.py` and `hooks/no-unshipped-commit.py` both decide whether a reviewer hand-back counts.
The Stop guard imports the push guard for most of its helpers, but it carried its own copy of the hand-back test.
The first push of #4368 fixed the forgeable marker match in the push guard only.
The review of that push found the identical regex still live in `handle_subagent_handback`, with a test asserting the old behavior.

Importing a module for some helpers does not mean every related rule goes through it.
So the place a fix lands says nothing about whether the defect is gone.
The decidable check is a grep for the literal being removed, across `hooks/` and its tests, before the first push.
The cure is delegation rather than a second edit, so the two hooks cannot drift apart again.

- **Do:** before pushing a fix to a guard's acceptance rule, grep `hooks/` for the removed pattern's distinctive literal (here `Subagent hand-back`) and fix every live copy in the same PR.
- **Do:** replace a reimplemented copy with a call into the module that owns the rule.
- **Don't:** treat a sibling hook that imports the guard as covered by the guard's fix.

## Dual-harness hook migration and adapter deduplication (#4323)

When wiring a pre-tool hook to support both Claude Code and Antigravity:
1. **Dual output schema:** emit both `decision`/`reason` (Antigravity) and `hookSpecificOutput` with `hookEventName: "PreToolUse"`, `permissionDecision: "deny"`, and `permissionDecisionReason` (Claude Code) in every return/print path.
2. **Payload format parsing:** handle both Claude Code's flat structure (`tool_name`, `tool_input`) and Antigravity's nested structure (`toolCall.name`, `toolCall.args`).
3. **Adapter deduplication:** in `claude-hook-adapter.py`, when mapping `run_command` -> `Bash`, exclude any hook directly registered in Antigravity's native `plugins/ai-config/hooks.json` (such as `enforce-mwc-review-gate.py`), preventing redundant double execution on every shell command.
4. **Auto-merge tools fail closed:** GitHub auto-merge tools (`enable_pull_request_auto_merge`) cannot verify review status for the future head commit at enable time and must deny immediately.
   Explicit merge tools (`merge_pull_request`) must resolve PR data and verify that `expectedHeadSha` matches `headRefOid`.
5. **Protojson unmarshaler compatibility:** Antigravity unmarshals hook output using strict Go protobuf `protojson`, which fails if unknown fields exist (`proto: unknown field "hookSpecificOutput"`).
   Under Antigravity (`is_antigravity = True`), output must strictly omit `hookSpecificOutput` and include only `decision` and `reason`.

- **Do:** emit dual-compatible output shapes (`decision` and `hookSpecificOutput`) in shared pre-tool hooks, omitting `hookSpecificOutput` when running under Antigravity.
- **Do:** filter out directly-registered Antigravity hooks in `claude-hook-adapter.py`'s `run_command` mapping.
- **Don't:** allow auto-merge tool calls without verifying head commit review status at merge time.
- **Don't:** emit unknown fields to Antigravity hook responses.

## A hook that defers to a guard's refusal copies the guard's scope (#4431)

On #4431 (fixing #3270), self-review rounds swung between two scopes for a `Stop` hook's hold.
Holding only the reviewed tip was too narrow and still deadlocked;
holding every checkout was then challenged as too broad.
The Claude review settled it by reading the guard: `no-push-without-self-review.py`, registered at the time, refused every push while the latest verdict was `needs_work`, so the `Stop` hook had to hold every checkout too.
The one carve-out is a branch whose tip has moved past the reviewed commit, as a descendant or with the reviewed commit in the branch's own reflog after an amend or rebase.
There the session has an action it can take, so the hook says to re-dispatch the reviewer instead.
The carve-out changes only that message, which `hooks/test-no-unshipped-commit.py` asserts.
The push guard still refused the unreviewed tip until a new verdict landed.

Each wrong scope looked plausible to a same-model reviewer, and only a trace against the guard's own refusal condition (`verify_review`) decided it.

- **Do:** read the refusal condition of the guard a hook defers to, and copy its scope into the hold.
- **Do:** where the session has an action available, change only the message to name that action, and keep the hold.
- **Don't:** scope a hold by intuition, such as "only the reviewed branch", without checking what the guard refuses.

## A `PreToolUse` guard on `git commit` must read each path from where the commit takes it (#4770)

`hooks/no-commit-with-conflict-markers.py` ([ai-config#4770](https://github.com/Morrison-Lab/ai-config/pull/4770)) judges what a `git commit` will record before it runs.
Its first version read every path from the index, and an adversarial review found false denies on exactly the commands that repair a bad state:
`git commit -am` and `git add -A && git commit --amend` were refused for markers the working tree had already removed.

The hook runs before the whole Bash command, so an earlier `git add` in the same command has not happened yet and the index still reads as it was.
Where the commit takes each path from:

- **The working tree:** paths `-a` stages, paths named on the command line, and paths an earlier `git add` in the same command stages.
- **The index:** everything else.
- **Under `--only`** (named paths without `-i`, git's default for named paths), the commit records the named paths and `HEAD` for the rest, so the earlier `git add`s in that command are **not** part of the commit.

Count a line only when it is added relative to every parent the commit will have:
`MERGE_HEAD` as well as `HEAD` during a merge, `HEAD`'s own parents under `--amend`, and the empty tree for a root commit.

- **Do:** resolve each path to the working tree or the index by the rules above, and diff against every parent of the commit to be made.
- **Do:** keep the repair commands (`git commit -am`, `git add -A && git commit --amend`) as must-allow cases in the hook's suite.
- **Don't:** read the index alone for a path the working tree will overwrite before the commit is written.
- **Don't:** count the earlier `git add`s of a compound command as committed under `--only`.

## A phrase detector that must exempt a completion clause: anchor the match, then look for breaks outside its span

Case: `hooks/flag-cop-out-offer.py` (ai-config#4962, #4979) took 12 review rounds.
Each round patched the clause-splitting regex for one false positive or false negative and opened the opposite one.
What ended the oscillation was a structural rule, not a sharper pattern.

- **Do:** start the match at the nearest trigger noun (a lookahead that forbids another trigger inside the span), and look for clause breaks (`. ; ? ! : ,` and `but/and/or/while...`) only outside that span, then test the surrounding clause for the completion wording.
- **Do:** make each trigger phrase-bound (`optional work`, `as a follow-up`), so a bare `optional` in "the parameter is optional" never matches.
- **Do:** reuse the sibling hooks' regexes (`flag-idea-without-issue.py`, `no-unfiled-finding.py`) for discharge detection, and fail open when they cannot load.
- **Don't:** widen or narrow one pattern per review round.
  The third round on the same pattern is the signal to restructure.

## A hook that parses git or shell commands must follow git's grammar and the user's git config

Three hook PRs in one wave surfaced gaps where a hook read a command differently from git or `gh`, through the issue it fixed or through review rounds before merge.

- **Working directory** (`hooks/guard-slide-major-tag.py`, fixed in [ai-config#5445](https://github.com/Morrison-Lab/ai-config/pull/5445)): `git ls-tree` paths and `git diff` pathspecs are relative to the current directory, so a run from a subdirectory compared no files and allowed the slide.
- **User git config** (the same hook and PR): `diff.noprefix` removes the `a/` and `b/` prefixes and `diff.mnemonicPrefix` replaces them, so a parser keyed on them found no files.
  `diff.relative` makes diff paths relative to the current directory and drops changes outside it, which running from the toplevel cures.
- **Short-flag clusters** (`hooks/no-unreviewed-pr.py`, fixed in [ai-config#5459](https://github.com/Morrison-Lab/ai-config/pull/5459) for [ai-config#1397](https://github.com/Morrison-Lab/ai-config/issues/1397)): the issue was a request that omitted `-X POST`, since `gh` sends POST once a field is given.
  Rewriting the parser also showed that `gh api -iX POST` and `-iXPOST` set the method inside a cluster, which the old exact `-X` and `-XPOST` token check missed.
- **Long-option prefixes** (`hooks/warn-one-sided-conflict-resolution.py`, added in [ai-config#5461](https://github.com/Morrison-Lab/ai-config/pull/5461) for [ai-config#5407](https://github.com/Morrison-Lab/ai-config/issues/5407)): git accepts any unique prefix of a long option, and uniqueness depends on the subcommand.
  `--t` abbreviates `--theirs` on `git restore` but is ambiguous on `git checkout`, which also has `--track`.

- **Do:** resolve the working directory from the hook payload, then run every git call from its `git rev-parse --show-toplevel`, and decide explicitly whether the hook fails open when that call fails.
- **Do:** pass `--src-prefix=a/ --dst-prefix=b/` to any `git diff` whose output the hook parses.
- **Do:** read short-flag clusters and unique long-option prefixes per subcommand, from `git <sub> -h` or `gh <cmd> --help`.
- **Do:** add each spelling (cluster, prefix, subdirectory run, non-default config) to the hook's suite as a must-catch case.
- **Don't:** test a hook only from the repo root under a default git config, with every flag spelled out in full.
- **Don't:** match a flag as a separate exact token, such as `-X`, when git or `gh` also accepts it inside a cluster or as a prefix.

## `handoff-ask-needs-why` checks each turn, not each claim

The hook denies a message_coordinator or post_message that says the user's input is needed unless an adversarial subagent ran in the same turn.
A check from an earlier turn does not count, so restating an old blocker ("still waiting on Ezra's reply") is denied again (2026-11-26, lds CI-queue thread).

- **Do:** when the blocker is unchanged, write "unchanged from my last report in this thread" rather than restating it.
- **Don't:** repeat a waiting-on-user claim without a fresh adversarial check in that turn.

A reason given for not acting trips it too:
"I did not merge it, since it is content and needs Ezra's word" was denied in a read relay (2026-12-02, lds#3501).
- **Do:** when the requester said not to act, cite that request ("As you asked, I did not merge it").
- **Don't:** explain a held merge by naming the user's needed word in a relay that asks nothing of them.

See also `scripts/check-text-encoding.py`, which flags bare `write_text` (give `encoding=`), and `skills/mwc/SKILL.md`, which names the `expectedHeadSha` pin the GitHub MCP `merge_pull_request` takes.

## `no-unlinked-session-mention` reads "coordinator" and "that thread" as session mentions

In a project thread, `hooks/no-unlinked-session-mention.py` refused two `post_message` drafts (the report that ai-config#6030 had merged, 2026-11-20).
It counts the bare word "coordinator" and the phrase "that thread" as mentions of a session that needs a link.
The second draft fixed only the first word, so the post was refused twice.

- **Do:** before resending, reread the whole draft for every word that names a session, a thread or the coordinator, and either link it as `[title](#cmsg_...)` from `list_threads` or reword it ("a resolve by id", "the resolved conversation").
- **Don't:** fix only the phrase the refusal quotes and resend, since the hook reports one phrase per refusal.

## Refuse a kind of pull request by its paths, and update the hook that judges the ask

[ai-config#8022](https://github.com/Morrison-Lab/ai-config/pull/8022) (2027-01-01) had to refuse psw pull requests that only add links to a book page.
Its first version compared the changed lines.
Independent review then found a link change that came through with a moved line, a renamed file, a companion pull request and a repeated line.
`book_needs_word` reads only the changed paths, so none of those shapes matters to it.

The same change could also have trapped a session.
`no-mwc-ask-for-infra-pr.py` calls the merge guard's functions to decide whether asking for a merge word is wrong.
It would have refused the ask for a pull request that the guard had just started to refuse.

- **Do:** when a rule covers every change to a kind of file, decide it from the changed paths, before any check that reads the diff.
- **Do:** when a guard starts to refuse something, run `git grep` for the other hooks that load it, and test that a session can still ask the user for what the guard now needs.
- **Don't:** patch a line comparison for each new diff shape that a reviewer finds.
