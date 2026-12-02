For a merge, a standing grant does not clear a classifier denial
(shared/workflow/ask-for-manual-approval.md),
and the infra-ask hooks let you ask while this denial is live (ai-config#6263):
post a message saying what you tried,
then a decision card whose option "Merge it" has the consequence "I merge {target}"
beside a "Hold it" option.
His tap releases this deny.
Do not hand the merge to another thread.
In a project with a runner thread, an owner thread sends clean heads to the runner
and never calls the merge itself,
so only the runner is ever refused and asks.
