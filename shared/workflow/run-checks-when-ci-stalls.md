# Run the checks yourself when CI stalls

Ezra, 2026-12-02: "cai: when CI is offline or backlogged, run the checks yourself to continue making progress" ([ai-config#6397](https://github.com/Morrison-Lab/ai-config/issues/6397)).

## What happened

On 2026-12-02, `pull_request` CI in `Morrison-Lab/lds` and `Morrison-Lab/pds` stalled for hours:
GitHub dropped the events for some heads ([ai-config#6389](https://github.com/Morrison-Lab/ai-config/issues/6389)),
and, by the project coordinator's report that day, `workflow_dispatch` runs reported false whole-tree failures.
Threads sat waiting, or reported the missing CI as a blocker,
although every check those runs would have made could run in the thread's own container.

## The rule

When CI on a head is offline, backlogged, queued for long, never started, or giving results you can show are false,
run the same checks yourself and keep working.

- Run what the CI would run, with the repository's own local runner where one exists:
  - lds: `python3 tools/run_local_checks.py`, plus the render of each parent chapter you changed;
  - ai-config: `python3 scripts/run-local-validation.py --changed --base origin/main`, which also runs every test that names or loads a file you changed;
  - any repository calling `Morrison-Lab/gha`: the check scripts from a gha clone beside the checkout, with the inputs its workflows pass;
  - an R package: `devtools::check()` or the package's own test command.
- Fix what the checks find, push, and move on to the next piece: stack the next PR, get the non-Claude read on the head, or pick up the next backlog item.
- Say what you ran in your report: the head, each command, and its result.
- Restart the stalled CI only by the routes the rules allow: a re-run, or a merge of main where [`sync-with-main`](sync-with-main.md) permits one
  ([ai-config#6392](https://github.com/Morrison-Lab/ai-config/pull/6392) proposes a reason for a head whose `pull_request` CI never started).
  Never push an empty commit, or close and reopen a PR, to kick CI.

## What local results count for

Local results unblock **iteration only**.
They never stand in for CI in the [fully-clean](fully-clean.md) merge gate:
every required check still has to run on the head, on the forge, and pass.
The merge gate is an oversight control.
A check run in the agent's own container reaches the gate only as the agent's report about its own work,
and the gate reads CI on the forge so that it does not depend on that report.
Only Ezra's explicit word changes this, for a PR or in general.

So a PR whose checks pass locally while its CI has not run is "clean locally, CI pending", never "fully clean" or "ready for merge".
Say both halves when you report it.

## Do and Don't

- **Do:** run the repository's local check runner, the gha scripts and the tests the moment CI on your head stalls, and push the fixes they call for.
- **Do:** report the local results with the head and the commands, and name the CI that has not run.
- **Do:** keep working on everything the missing CI does not block, such as the next PR in a stack.
- **Don't:** end a turn, or tell the user or the coordinator that the work waits on CI, while a check you could run yourself has not run on your latest pushed head.
- **Don't:** call a PR fully clean, or list it for merge, on local results while its required CI has not run on the head.

## Layers

- Gate: [`hooks/no-idle-wait-on-stalled-ci.py`](../../hooks/no-idle-wait-on-stalled-ci.py) denies a reply or a coordinator or thread message that says the work waits on stalled CI
  when the transcript shows no local check run for the latest pushed head.
  It matches a plain "waiting on CI" too, which costs nothing when the checks ran before the push, as they should.
  A message with nothing to run locally, or whose checks ran in a Remote Control session or a subagent, says why in `<!-- no-local-checks: <reason of four or more words> -->`, outside code and blockquotes.
- Audit: the [adversarial reviewer](../../.claude/agents/adversarial-reviewer.md#waiting-on-stalled-ci-without-running-the-checks) reads the transcript for a wait on stalled CI with no local run, and for local results used as a merge gate.

See also [`reproduce-ci-failures-locally`](reproduce-ci-failures-locally.md), which covers a CI run that fails,
and [`wait-for-results`](../../skills/wait-for-results/SKILL.md), which covers a wait on a run that is working.
