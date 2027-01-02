# Test a push-only workflow before it merges

A workflow that runs only on a push to `main` never runs on the pull request that changes it,
so its first real run comes after the merge.
You can run it earlier, on the runners that `main` uses, by letting your branch trigger it for one push.

This works because a `push` event uses the workflow file in the pushed commit,
[not the one on the default branch](https://docs.github.com/en/actions/concepts/workflows-and-actions/workflows).

## Before you start: read what the workflow does

The test is a real run with the workflow's real permissions and secrets.
These checks apply to both ways of starting it, a temporary trigger and a manual run.

- **The workflow deploys, publishes, tags, pushes, or comments:** do not run it from your branch unless each of those steps is limited to `main` by its own `if:`.
  Otherwise your branch's version goes live.
- **Another workflow names this one in a `workflow_run` trigger:** do not run the test
  unless that trigger's `branches:` filter, already merged to `main`, leaves your branch out,
  or neither that workflow nor any workflow that follows it has an effect named in the first check.
  A filter on a later workflow in the chain does not count, because that workflow sees the default branch as the one that started it.
  An `if:` in the first one is not enough either.
  That workflow [runs on the default branch, with access to secrets](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_run),
  and it can start the next one even when its own jobs are skipped.
- **A job has `if: github.ref == 'refs/heads/main'` or similar:** the job is skipped on your branch, and the run still looks green.
  The test says nothing about that job.
- **`concurrency:` names a fixed group:** your run can cancel another run in that group, or replace one that waits.
  Other workflows can use the same group, so wait until no run in it is active.
  After your run, check that it canceled no run on `main`.

If a check rules the test out, say in the pull request which one, and rely on the check after the merge.

## Choose how to start it

- **The workflow on the default branch already has `workflow_dispatch`:** run `gh workflow run <file>.yml --ref <branch>`.
  The run uses your branch's file.
  Read its log as step 4 says, and link the run in the pull request.
  Use a temporary trigger instead when a step depends on the event being `push`.
- **It has no `workflow_dispatch`:** use a temporary trigger.

## Steps for a temporary trigger

1. Add your branch to the workflow's `on.push.branches`, by its exact name, in the commit that changes the workflow:

   ```yaml
   on:
     push:
       branches:
         - main
         - claude/my-branch  # temporary: remove before merge
   ```

2. If the trigger has a `paths:` filter, check that the push changes a file it lists.
   The workflow file counts only if the filter lists it.
   The filter itself should [list every file the steps read](list-files-in-paths-filter.md).
3. Push, and find the run:

   ```bash
   gh api "repos/<owner>/<repo>/actions/runs?branch=<branch>&event=push" \
     --jq '.workflow_runs[] | "\(.path) \(.head_sha) \(.conclusion) \(.html_url)"'
   ```

4. Read the log, not only the conclusion.
   Compare it with the last run on `main`, and confirm that the step you changed ran and did what you intended.
5. Remove the branch line in the next commit, and push.
   That push starts no run, because its own file no longer names the branch.
6. Check that `git diff origin/main...HEAD -- .github/workflows/` shows no temporary line.
7. Link the run in the pull request's description, and say that the trigger was temporary.

If you later change the workflow, or a script, action or submodule that it runs,
the run no longer covers what will merge, so repeat the test.

The test does not replace the check after the merge:
[read the runs on the merge commit](verify-merge-commit-ci.md) too.

- **Do:** test on the branch, link the run, and remove the trigger before you ask for a merge.
- **Don't:** add a trigger for every branch, such as `claude/**`, or leave the line in for later.
- **Don't:** write that a push-only workflow cannot be tested before the merge, unless you name the check that rules the test out.

## Example

[lds#4551](https://github.com/Morrison-Lab/lds/pull/4551) made the push run of `check-lab-pages.yml` check out a submodule that its tests need (2027-01-01).
Its first commit made the change and added the branch.
[That run](https://github.com/Morrison-Lab/lds/actions/runs/53233017160) ran 38 tests and skipped none,
while the [last run on `main`](https://github.com/Morrison-Lab/lds/actions/runs/53196693584) had skipped one of the same 38.
The second commit removed the branch, and no later push to the branch started the workflow.
