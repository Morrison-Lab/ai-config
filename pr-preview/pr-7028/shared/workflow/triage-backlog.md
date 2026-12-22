Triage the issue backlog on a fixed cadence, and treat closing an issue as not-planned as a normal outcome of that pass rather than as a failure to do the work.

Every open issue carries exactly one priority label, `P1`, `P2`, or `P3`, or is closed.
An unlabelled open issue is untriaged, and untriaged is a state the weekly pass ends.
An agent sets the priority when it files the issue ([`issue-first`](issue-first.md), "Set the priority when you file"), so the pass is the backstop for issues a person filed and for the ones an agent missed.

## Why a counterweight is needed

Two standing rules each generate issues and neither declines any.
[`report-mistakes-proactively`](report-mistakes-proactively.md) files every noticed mistake, however small.
`no-mistake-without-a-hook.py` turns every admitted mistake into a hook, and every hook then generates its own defect stream.
Measured 2026-09-03 across all 1,232 issues in this repo ([ai-config#3134](https://github.com/Morrison-Lab/ai-config/issues/3134)):
the open count went from 15 to 410 in six weeks,
73% of the open issues were agent-tooling self-maintenance,
67% had never been commented on,
and 14 issues in the repo's whole history had been closed as not-planned.
The close rate was not the problem.
It rose roughly sevenfold over the same period.
Filing rose faster, and nothing filed was ever declined.

## The pass

`scripts/triage-backlog.py` is the deterministic half.
It reads every open issue, assigns each one a disposition from its title and labels, and reports how many it examined alongside the per-bucket counts, so an empty bucket reads as a measurement rather than as an unrun rule.
The [`triage`](../../skills/triage/SKILL.md) skill runs it, reviews the plan, applies overrides, and performs the label and close operations.

The dispositions:

- **P1** --- blocks work now, merged bad state, or hides a failure: a guard that denies every call, a merge gate with a hole, a check that is inert where it is needed, a secret that is unset.
- **P2** --- an actionable defect or improvement with a workaround, which is the default.
- **P3** --- a directive with no acceptance criterion, a question, a reading assignment, or a nice-to-have.
- **not-planned** --- a test of the filing mechanism, an aphorism that belongs in `memories/preferences.md` rather than in the tracker, or an item nobody will schedule.
- **duplicate** --- the same title as an older open issue.

The heuristic is a proposal.
Read the P1 and not-planned lists in full before applying, and correct them with `--override`.
Reading all of P2 is not required: the default bucket is where a wrong guess costs least.

## The unattended half: labels only

`scripts/triage-backlog.py --apply --labels-only` adds priority labels and closes nothing ([ai-config#3147](https://github.com/Morrison-Lab/ai-config/issues/3147)).
It is the mode for a scheduled run, where nobody reads the plan.
A wrong priority costs one label edit, and a wrong close hides an issue.
A row the plan would close is left exactly as it is, so the attended pass proposes the same close again and a reader decides it.

`--ceiling N` adds one line to the summary that states the open count against `N`, the bound the backlog is meant to stay under ([ai-config#5306](https://github.com/Morrison-Lab/ai-config/issues/5306)).
The option has no default, because the number is the maintainer's to choose.
A run over the ceiling still exits 0, so the report never stops the labelling.
The count is the number of open issues the run read, before it closed any.
The run stops when the repository has `--limit` open issues (1000 by default) or more, so the count is never a truncated one.
ai-config's workflow and the [`triage`](../../skills/triage/SKILL.md) skill pass `--limit 10000`, because its backlog passed 1000 in November 2026 and the default stopped the weekly run from 2026-11-23 on ([#7026](https://github.com/Morrison-Lab/ai-config/issues/7026)).

In ai-config, `.github/workflows/triage-backlog.yml` runs this mode every Monday at 07:00 UTC, and on a manual dispatch.
It calls the shared workflow [`triage-backlog.yml`](https://github.com/Morrison-Lab/gha/blob/v3/.github/workflows/triage-backlog.yml) in `Morrison-Lab/gha` ([gha#1900](https://github.com/Morrison-Lab/gha/issues/1900)), which runs gha's copy of the script.
The workflow's `script-drift` job fails when that copy and `scripts/triage-backlog.py` differ, so a change to either one is ported to the other.
That job also runs on a pull request that changes the script or the workflow file.
The job reads gha at the `v3` tag, so change gha's copy first: merge the gha pull request, wait for the `v3` tag to move, then merge the same change here.
The `label` job passes `--ceiling` only when the repository variable `ISSUE_CEILING` is set.
The plan, one row per issue with its priority and reason, goes to the run's log, and the counts go to the run's job summary.
A labelling step that fails before it counts puts its error in the job summary instead.
A run that stops before the labelling step says so in the job summary, and its error is in the log.
A real run prints no label commands, only what `gh` prints for each edit.
A manual dispatch has `dry-run` checked by default, and prints each label command in the log after the plan, without running it.
Clear the box to label for real.
A run over the ceiling stays green and carries a warning annotation with the ceiling line.
The script prints the ceiling line after the edits, so a run whose edit fails carries neither the line nor the warning.
The labels `P1`, `P2` and `P3` must already exist in the repository, because the script adds labels and creates none.
A real run checks for them first and stops before any edit when one is missing.
A dry run does not check for them.
Another repository gets the same scheduled pass by copying gha's caller stub, [`examples/triage-backlog.yml`](https://github.com/Morrison-Lab/gha/blob/v3/examples/triage-backlog.yml).

- **Do:** pass `--labels-only` in any run that no reader reviews before it applies.
- **Don't:** let a scheduled run close issues.

## Closing as not-planned is licensed

An issue closed as not-planned is still searchable, still cites its evidence, and can be reopened in one click.
An issue left open with no label and no comment is none of those things in practice: it is indistinguishable from the 300 beside it.
So the pass may close, on its own judgment, an issue that is a bare aphorism, a filing-mechanism test, or a duplicate, and should say in the closing comment which of those it was.
Anything else that looks unlikely to be scheduled gets `P3` rather than a close, because the judgment that it is not worth doing belongs to the maintainer.

## Fold, do not multiply

A hook or checker with a stream of near-identical defects gets one tracking issue with a checklist, not one issue per symptom.
`check-pr-fully-clean` accumulated 72 issues in ten weeks, 24 of them still open at the measurement above, and 22 issues lifetime were about a memory file approaching its line cap.
Under [`report-mistakes-proactively`](report-mistakes-proactively.md)'s dupe-check step, a new symptom of a tracked defect family is a comment on the family's issue, not a new issue.
A bare directive ("less is more", "question everything") is a preference, and its home is a memory entry.
It is filed as an issue only when it names a concrete change.

- **Do:** run the pass weekly, label every open issue, and close the bare, junk, and duplicate ones as not-planned with a one-line reason.
- **Do:** append a new symptom to the owning tracking issue when one exists.
- **Do:** read every P1 and every proposed close before applying the plan.
- **Don't:** leave an open issue unlabelled after the attended pass.
  The scheduled run leaves only the proposed closes unlabelled.
- **Don't:** close an actionable-but-unlikely item as not-planned.
  Label it P3 and leave the call to the maintainer.
- **Don't:** file an aphorism as an issue; record it in memory.

## Fix what an agent can fix

Closing is only one outcome of a pass.
A live issue that an agent can fix gets a small PR, up to the run's cap, rather than a skip.
"Still live" is the reason the issue is open, not a reason to leave it, and a drive that closes duplicates but opens no PR leaves the backlog's real work untouched (measured 2026-10-23: the first daily drive closed 3 issues and opened no PRs, skipping a mechanical file split).
An issue is skipped only when it needs the maintainer's hands: a credential, his own machine, or a decision only he can make.
The skip carries a comment that names which of the three it is.

- **Do:** open a small PR for a live issue an agent can fix, and cite the issue with a closing keyword.
- **Do:** comment on a skipped issue with what it needs from the maintainer.
- **Don't:** skip a live issue as "still live" or "needs design" when the change is mechanical or its design is stated in the issue.
