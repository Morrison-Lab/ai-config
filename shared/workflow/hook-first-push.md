# Run these checks before the first push of a new hook

A pull request that adds a hook changes all of these files ([#5834](https://github.com/Morrison-Lab/ai-config/issues/5834)):

- `hooks/<name>.py`, and `hooks/messages/<name>.md` when its message has eight lines or more.
- `hooks/test-<name>.py`.
- `hooks/run-all.json` for a Python `PreToolUse`, `UserPromptSubmit` or `Stop` hook, and `hooks/hooks.json` for any other.
- The hook's rows in `README.md` and in [`memories/hooks.md`](../../memories/hooks.md).
- The writer rule, in a `shared/**/*.md` fragment, `AGENTS.md`, `CLAUDE.md` or a `skills/*/SKILL.md`.
- `docs/topic-map.md`, when the writer rule is a new `shared/` file or changes the opening of one (`python3 scripts/gen-topic-map.py` writes it).
- The reviewer rule, in [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md).
- One `skills/*/SKILL.md`, or a `skill-impact: none - <reason>` line in the pull request's description.

[ai-config#5117](https://github.com/Morrison-Lab/ai-config/pull/5117) took four pushes because scripts that decide each miss ran only in CI and review (2026-11-08).

- **Do:** before the first push of a hook that parses shell commands or prose, write a list of the forms an agent would really produce, and run the hook on each:
  wrappers (`sudo`, `uv run`, `{ ...; }`), options that take a value (`git --git-dir`, `make -C`), quoting, `bash -c`, absolute paths, negations, and synonyms.
  Add a test for each form that the hook gets wrong.
  [ai-config#6409](https://github.com/Morrison-Lab/ai-config/pull/6409) skipped the list and took 18 review rounds, nearly every one for one more form ([ai-config#6422](https://github.com/Morrison-Lab/ai-config/issues/6422)).
  A form outside the list is where [`avoid-rabbit-holes`](avoid-rabbit-holes.md) applies.
- **Do:** for a hook that reads posts or the messages they answer, put these forms on that list:
  every tool that posts a reply (`REPLY_TOOL_RX` in `scripts/lib/tool_names.py`), a harness line in front of the message, the deciding words inside a code span or quotation marks, curly apostrophes and quotation marks, and the hook's own example copied with its blanks unfilled.
  Run the other post hooks on that example too.
  Six review rounds on [ai-config#7728](https://github.com/Morrison-Lab/ai-config/pull/7728) each found a miss that this list, or the Don't on text the rule asks for, would have caught (2026-12-28).
- **Do:** run `python3 scripts/check-text-encoding.py` (every `open()` takes `encoding="utf-8"`), `python3 scripts/check-hook-output-shape.py` (a Stop hook's test parses the output and asserts `decision` and `reason`), and `python3 scripts/check-hook-catalog.py` before pushing.
- **Do:** parse a shell command with `commands` in `scripts/lib/head_commands.py`, and give programs that share a letter their own option table (`rg -E` takes a value, `grep -E` does not).
- **Do:** make a hook that denies on what a shell command would do accept one exact form of it, and skip every other form.
  State each limit in the docstring and pin it with a test, since a reviewer reports an unstated one as a defect.
  Starting from every form and taking out the ones that misfire does not end.
  [ai-config#7867](https://github.com/Morrison-Lab/ai-config/pull/7867) went through seven review rounds that way on 2026-12-31, since bash and zsh have no finite list of ways to change what a loop reads.
- **Do:** when a hook runs a search or quotes a file, name the file and never the matching line, since that line can hold a secret.
  The first reviews of two hooks found these on 2026-12-31 ([#3880](https://github.com/Morrison-Lab/ai-config/issues/3880), [#4804](https://github.com/Morrison-Lab/ai-config/issues/4804)).
- **Do:** make a test's fake `gh`, `glab` or other program exit 1 on a call it does not expect, so a hook that asks the wrong question fails its test.
  A reviewer asks which argument the fake would reject.
  `scripts/check-hook-test-argv.py` fails a test whose fakes all ignore their arguments ([#2458](https://github.com/Morrison-Lab/ai-config/issues/2458)).
- **Do:** make a fake that replaces a function, such as `run_gh`, record the `timeout` it gets and obey each option, and assert both.
  Then remove each time limit and each option from the hook in turn, and see a test fail.
  The first fake in [#8004](https://github.com/Morrison-Lab/ai-config/pull/8004) ignored `timeout`, and returned the archive's bytes whatever `binary` was.
  So its tests passed with the archive read's time limits removed, and that cost two review rounds (2027-01-01).
- **Do:** pass `ignore=shutil.ignore_patterns("__pycache__")` to every `shutil.copytree` in a test or script.
  The suites run in parallel, and a copy fails when another process renames a `.pyc` file under it ([#7865](https://github.com/Morrison-Lab/ai-config/issues/7865)).
  `scripts/check-copytree-pycache.py` fails a call without it.
- **Do:** block a Stop through `stop_notice` in `scripts/lib/agent_notice.py`, which blocks once per turn, keeps the temp sentinel out of the project, and shows the user the message.
- **Do:** add a hook to `QUIET_IN_CI` in `scripts/lib/ci_run.py` when all it asks for is a remark about the agent's own mistakes or learnings.
  Such a hook also runs in gha's review jobs, where the prompt is the workflow's template and the remark is posted on the pull request ([#7907](https://github.com/Morrison-Lab/ai-config/issues/7907)).
- **Do:** add a hook to `QUIET_IN_REVIEW` in the same file when its request does not fit a review, or when it reads the prompt as the user's own words.
  The `@claude` bot keeps such a hook, since it can carry a person's request ([#7913](https://github.com/Morrison-Lab/ai-config/issues/7913)).
- **Do:** run `python3 scripts/check-ascii-punctuation.py <hook>` too.
  Write a curly quote in a regex as the escape `\u201c`, which `re` reads inside a raw string.
  [#5686](https://github.com/Morrison-Lab/ai-config/pull/5686) went red on its first push because the glyph itself landed in the file (2026-11-15).
  2nd occurrence: [#6319](https://github.com/Morrison-Lab/ai-config/pull/6319), U+2019 in a regex and its test (2026-12-01).
- **Do:** run each checker on its own and read its exit status before any `| tail`.
  `check-hook-catalog.py` prints a clean-looking summary line on failure too (ai-config#5125).
- **Do:** write an alternation matcher in a README hook row with `\|` and no `[...]` character class, which the catalog checker's row regex cannot parse.
- **Do:** count a tool call as an event only when its paired `tool_result` carries no `is_error`, as `hooks/warn-red-own-pr-at-stop.py` does.
- **Don't:** in a hook that reads posts, count text that the rule itself asks for as evidence that the rule was met, such as a cause word inside the closing sentence the rule requires ([ai-config#7728](https://github.com/Morrison-Lab/ai-config/pull/7728)).
- **Don't:** trust that an escape typed in an edit reached the file as an escape.
  A Write or Edit call can turn it into the glyph, so print the line back with `cat -A`.
- **Don't:** assert a block by searching stdout for the word, or take state from `tool_use` blocks alone.
- **Don't:** keep a block-once marker beside the transcript.
- **Don't:** list a hook in `QUIET_IN_CI` or `QUIET_IN_REVIEW` that checks whether the reply is true, or that refuses a command.

Read the nearest sibling hook before writing the new one, since the reviewer will compare them.

Four more misses sent [#5615](https://github.com/Morrison-Lab/ai-config/pull/5615) through [#5618](https://github.com/Morrison-Lab/ai-config/pull/5618) to a second push (2026-11-13):

- **Do:** count the diff before pushing (`git diff --shortstat origin/main`), and keep the hook, its test, its README row and its rule section within 40 files and 1200 lines.
  Split first when over, since `hooks/no-oversized-pr-push.py` refuses the push.
- **Don't:** push a new hook, test, README row and rule section together without counting them.
- **Do:** run `python3 scripts/check-personal-identifiers.py` before pushing an edit to a shared rule, skill, hook or script, and move any machine name, home path or account into per-user configuration (`hooks/no-push-with-personal-identifiers.py` denies the push otherwise, ai-config#5187).
- **Don't:** report a head as final while `validate` is red on it.
- **Do:** edit one `skills/*/SKILL.md` in the same PR as a new hook or shared rule, or put `skill-impact: none - <reason>` in the PR body, because gha's `new-line-breaks` job fails a rule change with neither.
- **Do:** pass `encoding="utf-8"` to every text-mode `open()` in a hook test (`scripts/check-text-encoding.py`), and join a relative `git -C <path>` onto the session cwd in a hook that reads it.
- **Do:** add the `README.md` hook-catalog row in the same commit as the hook (`check-hook-catalog.py`).
- **Don't:** leave the row for the review round.
- **Do:** give every algorithmic check both a writer rule and a reviewer instruction, then commit and run `python3 scripts/check-check-has-instructions.py`.
  It diffs `origin/main...HEAD`, so before the commit it reports "no check added" and passes ([#5707](https://github.com/Morrison-Lab/ai-config/pull/5707) went red in CI that way, 2026-11-16).
- **Don't:** ship the writer rule alone.
- **Do:** change a `shared/**/*.md` fragment, `AGENTS.md`, `CLAUDE.md` or `skills/*/SKILL.md` as the writer rule, and a `.claude/agents/*.md` file as the reviewer rule, since `check-check-has-instructions.py` counts only those paths.
  [#5807](https://github.com/Morrison-Lab/ai-config/pull/5807) failed `new-line-breaks` once for lacking both (2026-11-18).
  3rd occurrence: [#6319](https://github.com/Morrison-Lab/ai-config/pull/6319) added two hooks with no reviewer section (2026-12-01).
  A rule missed three times needs a gate, so `hooks/no-unvalidated-hook-push.py` denies the first push of a new hook until local validation passed on that exact content ([#6320](https://github.com/Morrison-Lab/ai-config/issues/6320)).
- **Do:** commit, run `python3 scripts/run-local-validation.py --changed --base origin/main`, and push that commit.
- **Don't:** narrow that run with `--only` or your own `--skip`, or edit after it: neither run counts for the push.
- **Do:** after adding any file under `shared/`, run `python3 scripts/gen-topic-map.py` and commit `docs/topic-map.md`, which `validate` checks with `--check`.
- **Don't:** leave the regenerated topic map for CI to demand (#5807 failed `validate` on it).
- **Do:** run `python3 scripts/check_regex_patterns.py` on a new regex and flatten any nested quantifier (a repeat inside a repeat).
- **Don't:** leave a nested quantifier for CI to find.

When you change what an existing hook or checker accepts, other tests may still use the old input:

- **Do:** run `python3 scripts/run-local-validation.py --changed`, which picks every test that names or loads a changed file (ai-config#6413).
- **Don't:** run only the hook's own test file, or skip the test suites.
  [#7267](https://github.com/Morrison-Lab/ai-config/pull/7267) went red that way, on an example in `scripts/test_tool_names.py` that the hook no longer accepted (2026-12-24).

Changing an existing hook's event or matcher needs its catalog row updated, as a new hook does.
[#5631](https://github.com/Morrison-Lab/ai-config/pull/5631) widened a matcher from `Bash` to `.*` and failed `validate` on the row it left behind (2026-11-13):

- **Do:** after any edit to `hooks/hooks.json` or `hooks/run-all.json`, update the hook's `README.md` catalog row, and then run `python3 scripts/check-hook-catalog.py`.
- **Don't:** treat a matcher change as a one-line edit to one of those files.

Claude Code starts one Python process for each entry in `hooks/hooks.json` that matches a call, which was about 152 for a Bash call.
`hooks/_run_all.py` is now one such entry for each of `PreToolUse`, `UserPromptSubmit` and `Stop`.
It starts the hooks listed for that event in `hooks/run-all.json`, each in a forked copy of itself on Linux ([#2406](https://github.com/Morrison-Lab/ai-config/issues/2406), [#7843](https://github.com/Morrison-Lab/ai-config/issues/7843)).
It joins their answers and names a hook that crashed or ran out of time.
When it cannot run the list, it refuses a tool call, and it lets a prompt through and a turn end.

- **Do:** list a `PreToolUse`, `UserPromptSubmit` or `Stop` hook in `hooks/run-all.json`, with the plain `_live.py` command.
- **Don't:** add a hook for one of these events to `hooks/hooks.json`, unless it is a shell script, which the runner cannot start, or needs an `if` condition, which only Claude Code reads.
  `hooks/test-_run_all.py` fails a new one.

`hooks/_run_all.py` counts what each hook does on this computer, and `python3 scripts/report-hook-activity.py` reports it ([#5307](https://github.com/Morrison-Lab/ai-config/issues/5307)).

- **Do:** run that report before you retire a hook, merge two, or change a refusal to a warning, and give its counts and dates in the pull request.
- **Don't:** retire a hook only because the report shows it silent: a guard against a rare disaster is silent when all is well.

Each tool call waits for its hooks, so `scripts/check-hook-time.py` fails `validate` when the hooks of `hooks/run-all.json` use too much processor time on a plain Bash call or at the end of a turn ([#5307](https://github.com/Morrison-Lab/ai-config/issues/5307)).

- **Do:** have a hook leave before its costly imports and reads when the call is not one it judges, and run `python3 scripts/check-hook-time.py` after adding a hook.
- **Don't:** raise a budget in that check to make room for a slow hook.

On Windows, Python reads a piped standard input in the system's ANSI code page, not UTF-8.
A right double curly quote in a prompt then stops the hook's JSON parse, and the hook fails open ([#5468](https://github.com/Morrison-Lab/ai-config/issues/5468)).

- **Do:** register every Python hook as `python3 -X utf8 "${CLAUDE_PLUGIN_ROOT}/hooks/_live.py" <name>.py`.
  `scripts/check-hook-catalog.py`, which `validate` runs, fails on a Python command in any other form.
  `hooks/_live.py` runs the hook from a newer copy of `main` when a long-lived cloud session has one ([#6401](https://github.com/Morrison-Lab/ai-config/issues/6401)).
- **Don't:** register a bare `python3` command, or fix the encoding inside one hook, which leaves the rest broken.

A session is shown one refusal per call, so a post with three problems used to be sent four times ([#6839](https://github.com/Morrison-Lab/ai-config/issues/6839)).
`hooks/_run_all.py` puts the refusals of all the hooks on a call into one answer.

- **Do:** report every finding of one check in a single `permissionDecisionReason`, and let the runner add the other checks.
- **Don't:** merge several post checks into one hook so that they report together.

A GitHub MCP server can be registered under a name other than `github`, and its tools then have other names (`mcp__github-local__merge_pull_request`).
`hooks/forward-renamed-github-mcp.py` runs the hooks bound to `mcp__github__...` for those tools ([#6986](https://github.com/Morrison-Lab/ai-config/issues/6986)).

- **Do:** bind a hook on GitHub MCP tools to the standard `mcp__github__...` names, on `PreToolUse` or `PostToolUse`, with the plain `python3 -X utf8 "${CLAUDE_PLUGIN_ROOT}/hooks/_live.py" <name>.py` command, which is the only form the forwarder reproduces.
- **Don't:** add a second server name to a matcher or a script, which covers one computer and misses the next.

The forwarder does not run for a hook on another tool or event, such as `Bash` or `Stop`, so that hook's transcript still has the other names ([#7004](https://github.com/Morrison-Lab/ai-config/issues/7004)).

- **Do:** read the transcript with `for record in transcript_records(path):` from [`scripts/lib/transcript.py`](../../scripts/lib/transcript.py) in every new hook.
  After a compaction the file can repeat its earlier lines under the same `uuid`, and `transcript_records` gives each record once ([#4390](https://github.com/Morrison-Lab/ai-config/issues/4390)).
  `scripts/check-hook-transcript-reading.py` fails `validate` when a hook gains a loop of the one form that the check counts ([#5307](https://github.com/Morrison-Lab/ai-config/issues/5307)).
  When the import fails, fall back to no records and say so on stderr, as `no-empty-promise.py` does, instead of a second copy of the reader.
- **Do:** use `standard_lines` in `scripts/lib/tool_names.py` (`for line in standard_lines(fh):`) only where a hook needs the line number or the raw text.
  Raise its count in the baseline, give that reason in the pull request, and add a hook that looks there for a GitHub MCP call to `READERS` in `scripts/test_tool_names.py`.
- **Do:** when a hook gains any other import from `scripts/lib`, keep what it did before when that one file is missing, and say on stderr that the file is missing, as the hooks in `READERS` do.
- **Do:** test that fallback with a fresh import: delete the module from `sys.modules`, block the library, and import again.
  Then run the hook's own reader on a transcript in that state.
  `scripts/test_tool_names.py` has a working example of both.
- **Don't:** use `importlib.reload` for that test, or stop at "the hook still loads".
  A reload keeps the module's old names, so the test passes with the fallback missing ([#7031](https://github.com/Morrison-Lab/ai-config/pull/7031)).
- **Don't:** count a raw transcript line, or keep a hook's own set of seen `uuid`s.
- **Don't:** compare a name from a raw transcript line with `mcp__github__...`.
  `scripts/test_tool_names.py` fails on a hook that writes such a name in a string and reads a transcript with neither call, unless `EXEMPT` there gives the reason.
  It does not see a name put together from parts, or a second, raw read beside a standardized one.

A cloud session refuses every tool call when its hook list is over the host's unpublished cap, and two copies of ai-config's hooks are over it ([#6752](https://github.com/Morrison-Lab/ai-config/issues/6752)).
One copy has loaded at up to 342,216 bytes, and a thread with one copy of 361,869 bytes refused every call ([#7648](https://github.com/Morrison-Lab/ai-config/issues/7648)).
The number of entries is the best explanation: 335 entries loaded on 2026-12-16, and 359 entries in only 294,211 bytes were refused on 2026-12-30.
Since [#2406](https://github.com/Morrison-Lab/ai-config/issues/2406) a new `PreToolUse` hook adds nothing to that list, and a hook on any other event still does.
`scripts/check-hook-budget.py` fails `validate` when `hooks/hooks.json` outgrows its budget, and the reviewer checks for the same growth ([`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md)).

- **Do:** bind a hook that covers several named tools with one `|` matcher (`"Write|Edit|NotebookEdit"`, `"mcp__github__.*|Bash"`), which is one entry.
- **Do:** make room for a new hook by registering fewer entries (retire a superseded hook, or merge matchers), and run `python3 scripts/check-hook-budget.py` before pushing.
- **Do:** keep a `why` in either file to 1,000 characters, which the check enforces, and put a longer account, or a note on how the hook behaves, in `hooks/hook-notes.json` under the script's name.
  Nothing loads that file, so its text does not count toward the list.
- **Don't:** repeat the same entry under `Write`, `Edit` and `NotebookEdit`, which is three.
  The check fails that too, for `Bash` and pattern matchers as well ([#7232](https://github.com/Morrison-Lab/ai-config/issues/7232)).
- **Don't:** count on moving text to `hooks/hook-notes.json` to make room, since it cuts bytes and no entries.
- **Don't:** raise `MAX_ENTRIES` or `MAX_BYTES` without evidence that the larger list loads in a cloud session resumed after a worker restart.

- **Do:** split a shell command with [`scripts/lib/shellcmd.py`](../../scripts/lib/shellcmd.py) (`simple_commands`, or `simple_commands_with_scope` when a subshell matters), which knows heredocs and comments, and test a quoted operator, a trailing operator and an unbalanced quote.
  It returns `None` for a command it cannot read, and its docstrings list what it still misreads.
  `scripts/check-hook-shell-parsing.py` fails `validate` when a hook calls `shlex.split` or `shlex.shlex` itself and its count in the baseline does not cover the call ([#5307](https://github.com/Morrison-Lab/ai-config/issues/5307)).
- **Don't:** split on `&&`, `|` or `;` with a regex that cannot see quoting, as #5631 first did and broke on `rg "a|b" f` and `grep x f;`.

- **Do:** when a shell reader misses a kind of quoting (`$'...'`, a heredoc, a `#` inside a word), teach the one scan that already tracks quotes about it, and run each helper that may run twice on its own output in a test.
- **Don't:** add a second pass over the text for the new case, since the two passes disagree about where a quote opens (six review rounds on [#7894](https://github.com/Morrison-Lab/ai-config/pull/7894), 2026-12-31).

- **Do:** when a hook reads a command from the transcript, join lines that end in a backslash once, where the command is first read.
- **Don't:** join them in one of the functions that read it, which let `--help` on a second line count as a real run in [#7905](https://github.com/Morrison-Lab/ai-config/pull/7905).

- **Do:** when a hook judges a git command by reading local refs, test each command that fetches before it acts (`git pull`, `git fetch ... && git merge FETCH_HEAD`) on a repo that has not fetched the new commits, since there the local ref is stale.
- **Don't:** fetch in every test before running the case, which hid exactly that gap in #5990 until agy's second round.
- **Do:** when a hook runs a check script on the repository a `git push` command targets, decline the command if it sets `--git-dir`, `--work-tree`, `GIT_DIR=` or `GIT_WORK_TREE=`, as [`no-clobbering-push.py`](../../hooks/no-clobbering-push.py) does.
- **Do:** find the repository that holds the script by walking up from the directory the push runs in to the nearest one that contains the script, and run the script there (this walk-up is in [`no-push-with-personal-identifiers.py`](../../hooks/no-push-with-personal-identifiers.py), not in `no-clobbering-push.py`).
- **Don't:** probe only the push's own directory, which let a push from a subdirectory through, or patch each new redirect spelling in turn (git 2.43.0 answers an attached `-C<dir>` with `unknown option: -C<dir>`, measured 2026-12-24, so a push written that way never runs and needs no handling) ([#7243](https://github.com/Morrison-Lab/ai-config/pull/7243)).

A hook that parses a CLI's argv (`gh`, `glab`) needs the CLI's complete flag and placeholder table before its first commit.
The hook for [#5784](https://github.com/Morrison-Lab/ai-config/issues/5784) (branch `claude/5784-unnamed-repo-api-paths`) took four adversarial review rounds with 17 findings before its PR opened (session record, 2026-11-18), largely undeclared flags (`glab` `--form`, `--output`, `--placeholder`), placeholder forms, and endpoint forms (query string, fragment, full URL, leading `//`).

- **Do:** derive the flag table, the placeholder forms and the endpoint forms from the tool's own `--help`, docs and source before the first commit, and put that requirement in the implementer brief.
- **Don't:** write the parser from the flags the first test cases happen to use and let review rounds find the rest.

After its PR opened, [#5814](https://github.com/Morrison-Lab/ai-config/pull/5814) took three more adversarial rounds and five kimi-k3 rounds.
Its stacked follow-up [#5821](https://github.com/Morrison-Lab/ai-config/pull/5821) took four of each, the first of each on the branch before its PR opened, so only three kimi-k3 rounds are posted there (session record, 2026-11-18).
The defects found in those rounds were visible only in the CLI's source and argument parser:

- pflag short-flag clusters (`-iX POST`), attached `-R=value`, and `--` termination;
- glab's compound placeholders (`:group/:namespace/:repo`, in `internal/commands/api/api.go`);
- glab's `GITLAB_REPO` fallback (`internal/cmdutils/repo_override.go`);
- glab root persistent flags placed before the subcommand (`internal/commands/root.go`).

- **Do:** emulate the CLI's own argument parser, and read its source for the parser, the placeholder expansion, the environment fallbacks and the root persistent flags, before the first commit.
- **Don't:** take `--help` or the docs as the complete flag and placeholder table.

For a guard against a destructive command ([`destructive-actions-catalog`](destructive-actions-catalog.md)):

- **Do:** test it by feeding the hook a payload, or inside a throwaway repository made for that test.
- **Don't:** run the command it guards against in a real checkout, even one you expect the hook to refuse.
