# A red main after an agent's change is a request for the fix

When a check on `main` fails after a change an agent merged or enabled, fixing it is already requested.
Find the root cause and open the fix, without waiting for the user to say so.
Ezra set this rule on 2026-10-16, during the incident in [sds#249](https://github.com/Morrison-Lab/sds/issues/249).

This holds even when the failure is a pre-existing defect that a new check exposed.
The check exists to be green, so the defect it found is the work.

- **Do:** file or update the tracking issue first, so another session sees the work is claimed.
- **Do:** read the failing source lines, find the cause, and fix it at the root: a shared macro, a workflow, or the affected sources.
- **Do:** open the fix PRs, subscribe to them, drive them to [fully clean](fully-clean.md), and report the links.
- **Don't:** post "which fix do you prefer?" and stop.
  Pick the root-cause fix, say which, and keep going.
- **Don't:** treat the missing merge grant as a reason to wait on the fix.
  Merging still needs the user's permission (`mwc`, or an explicit instruction for that PR) where the repository has no standing grant, but opening the fix PR does not.
- **Do:** before merging the fix, fetch `main` and read what landed since the branch, since another session may have fixed the same failure.
  If it did, close your PR as a duplicate and close the issue against the passing run.
  On 2026-12-02, [gha#2286](https://github.com/Morrison-Lab/gha/pull/2286) landed the same check-derivations fix while [gha#2288](https://github.com/Morrison-Lab/gha/pull/2288) was finishing CI, and the merge call returned a conflict.
- **Don't:** resolve that conflict by merging `main` into a fix that `main` already carries.

Example: the new equation-render check found 80 "Double subscripts" errors on sds `main` ([sds#249](https://github.com/Morrison-Lab/sds/issues/249)).
The cause was one macro, `\vecf`, whose `\underset` output took the subscript.
The root-cause fix is one macro change in the macros repository ([macros#172](https://github.com/Morrison-Lab/macros/pull/172)) plus a pin bump in sds, instead of editing every affected equation.

## When your pull request waits on a red main

The condition you wait for is a green check on `main`, not the merge of the pull request you expect to fix it.
Another pull request can carry the same fix first.

- **Do:** name the check and wait on `main`: at each wake, read that check on `main`'s tip and the state of the tracking issue.
- **Don't:** watch only the pull request you expect to fix it.
  On 2026-12-22, [ai-config#6994](https://github.com/Morrison-Lab/ai-config/pull/6994) sat blocked for about four hours after [ai-config#7005](https://github.com/Morrison-Lab/ai-config/pull/7005) had fixed `main`,
  because its session watched only [ai-config#6992](https://github.com/Morrison-Lab/ai-config/pull/6992).

## Get a missing review while you wait

A check that is red on `main` too, or any other blocker outside your pull request, does not excuse a missing review.
If the review of the current head gave no verdict, start a new one now, not at the next branch update.
Then only the outside blocker is left, and you find out early about anything the review flags.

- **Do:** read why the last review gave no verdict, as [`self-review-fallback`](self-review-fallback.md) describes, and check that no review run of this pull request is unfinished.
  Look on the default branch too, where a run dispatched without `--ref` records its checks, since a second start repeats the first run's work or cancels it.
- **Do:** start the review with a trigger that needs no push, and read the repository's `.github/workflows/` for which one it has ([`automated-review-before-human`](automated-review-before-human.md#the-gate)).
  A session that acts as `claude[bot]` posts a `/review` comment where a job answers it, because its dispatch can fail.
  A session with a user's login can run `gh workflow run <review-workflow>.yml -R <owner>/<repo> --ref <PR-branch> -f pr_number=<N>`.
  Leave out `--ref` when the pull request comes from a fork or edits a file in `.github/workflows/`.
- **Do:** post a fresh `adversarial-reviewer` report after the first run with no verdict, before you start the next one.
- **Do:** when a bad credential stopped the review, skip the new run until the secret is repaired.
  When a usage limit stopped it, ask for a token switch, and try again after a short delay.
- **Do:** after two runs with no verdict, ask another vendor's reviewer.
  Then try the failed review once more while you wait, and stop there.
- **Don't:** write "the review will run with the next update" while a run could start now.
- **Don't:** start a review when your next step is a push, such as a merge of `main` that carries the fix.
  A review of the old head does not count, so the review belongs after the push.
  Start it then yourself where the push does not, as in a repository that only takes a dispatch.

On 2027-01-01, lds#4543 waited on a check that was red on `main` too, and its Claude review had twice given no verdict.
Its agent put the review off until the next branch update.
Another session asked for it at once, and the run it started came back clean ([ai-config#8025](https://github.com/Morrison-Lab/ai-config/issues/8025)).

`scripts/check-pr-fully-clean.py` says when every review check on the head has finished and no usable review came of it.
**Reviewer instruction:** flag a status report that names an outside blocker as the only one while the current head has no review verdict.
