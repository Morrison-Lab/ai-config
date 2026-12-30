[hook: no-unvalidated-hook-push] The latest failed run of `scripts/run-local-validation.py` checked exactly this commit's content (ai-config#7783).
These steps failed:

{steps}

Fix them, commit, and push, or rerun

    python3 scripts/run-local-validation.py --changed --base origin/main

in a command of its own, without --only, --skip or --in-place: a run that passes clears this.
Read the run's summary line, not the exit code of a command that ends in `echo`.
If a step cannot pass on this machine for a reason unrelated to the branch, prefix the push with ALLOW_UNVALIDATED_HOOK_PUSH=1 and name that step in your reply.
