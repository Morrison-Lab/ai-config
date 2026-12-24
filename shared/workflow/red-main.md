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
