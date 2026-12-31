---
name: cancel-superseded
description: "Cancel superseded CI pipelines."
user-invocable: true
allowed-tools:
  - Bash
---

# Cancel Superseded Pipelines

Cancel older pipelines on the same branch that have been superseded by a newer push,
freeing CI runners for the latest pipeline.

## Run the script

[`scripts/cancel-superseded.py`](../../scripts/cancel-superseded.py) does this on GitHub Actions and on GitLab CI:

```bash
python3 scripts/cancel-superseded.py                       # preview the current branch
python3 scripts/cancel-superseded.py --branch a --branch b # preview several branches
python3 scripts/cancel-superseded.py --execute             # cancel what the preview listed
```

It reads the forge and repository from the origin remote;
pass `--forge` and `-R` to override.
On GitHub, an active run is superseded when a newer run of the same workflow exists on a different head SHA.
A second run on the same SHA is a re-run or another event for that commit, and it is kept.
On GitLab, the newest active pipeline on the ref is kept and every older active one is superseded.
The preview is the confirmation gate, and a failed listing exits 2 rather than reporting nothing to cancel.

- **Do:** run the preview, read it, then rerun with `--execute`.
- **Don't:** hand-write `glab api` or `gh run cancel` loops for a routine cancel;
  the inline GitLab procedure this skill used to carry was replaced by the script.

## When to use

- After pushing a fix commit when an older pipeline on the same branch is still running
- When runners are busy and newer pipelines are stuck in `pending`
- When asked to "cancel old pipelines", "free up runners", or "cancel superseded"
- Proactively during ARDI loops when multiple pushes happen in quick succession

## Notes

- **Don't cancel across branches** — only cancel older pipelines on the *same* ref.
- **Don't cancel the review of a PR's current head**, even when two review runs are listed:
  starting the newer one may have cancelled the older one.
  `hooks/no-lost-review-run.py` denies such a cancel when you type it, and does not see the ones this skill's script makes ([ai-config#5699](https://github.com/Morrison-Lab/ai-config/issues/5699)).
- **Don't cancel `success` or `failed`** pipelines — they're already done.
- The `claude-review` job runs early and fast; the `check-package` job is usually
  what's hogging the runner. Canceling a superseded pipeline frees the runner for
  the newer one.
- **Re-dispatching after a mass cancel** (GitHub, lds queue logjam, 2026-11-20):
  re-run a cancelled run only when its `head_sha` is still the PR's head,
  and never when that head already has a dispatched CLEAN review,
  since the re-run repeats finished work.
  Re-run a few PRs at a time, closest to final first,
  and only while the queue stays short, so it does not refill.
  Never re-run a cancelled or queued run of a stacked PR whose base has since merged or been retargeted.
  A re-run replays the original event with its old base ref.
  It then fails at `git fetch origin <deleted base>` and leaves the review gates red, as on lds#2913 and lds#2922.
  Compare the run's `pull_requests[].base.ref` with the PR's current base, and skip the run when they differ or the run lists no PR.
  When the old base merged into main and was deleted, merge main into the PR instead, which starts a new `pull_request` event:
  `MERGE_MAIN_FOR=base:<old base> git merge origin/main`, the fourth case of [`sync-with-main`](../../shared/workflow/sync-with-main.md).
  The hook allows that case only for a base that main merged with a merge commit or a fast-forward.
  When the run lists no PR, or the PR was retargeted while its old base still exists or never merged, skip the run and do not use `base:`, which the hook denies.
  Push the PR's next real change, or ask the PR's owner, so a new event runs.
