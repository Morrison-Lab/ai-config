[hook: no-unvalidated-hook-push] `scripts/run-local-validation.py` failed on exactly this commit's content (ai-config#7783).
These steps failed and have not passed since:

{steps}

Fix them and commit, then push in a separate command.
If the cause was outside the commit, such as a missing package, fix that and rerun the steps with `--only REGEX` matching their names, in a command of its own and with no untracked files in the checkout: a pass clears the step.
A step that reads the PR body, such as the one for the `skill-impact:` line, needs it in the environment: put `PR_BODY="$(cat <body file>)"` before that rerun.
Read the run's summary line, not the exit code of a command that ends in `echo`.
If a step cannot pass on this machine for a reason unrelated to the branch, prefix the push with ALLOW_UNVALIDATED_HOOK_PUSH=1 and name that step in your reply.
