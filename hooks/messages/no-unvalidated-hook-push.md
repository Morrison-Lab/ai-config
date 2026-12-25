[hook: no-unvalidated-hook-push] This is the first push of a branch that adds {hooks}, and no clean local validation covers this exact commit (ai-config#6320).
Commit, then run

    python3 scripts/run-local-validation.py --changed --base {base}

without --only, --skip or --in-place, fix what it reports, and push.
An untracked file in the checkout also counts as content, so remove or commit it first.
If a step cannot pass on this machine for a reason unrelated to the branch, prefix the push with ALLOW_UNVALIDATED_HOOK_PUSH=1 and name that step in your reply.
See shared/workflow/hook-first-push.md.
