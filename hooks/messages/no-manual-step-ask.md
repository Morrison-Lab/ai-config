[hook: no-manual-step-ask] This message asks the user for hand work: {what}.
Do it another way: ask the user for permission to do the step yourself (a decision card, an approval prompt, or a permission rule you ask to add), then run it.
Only a secret may be handed back to the user (ai-config#4842).
For a Remote Control session, start a fresh one on an already approved environment with the brief as its opening task (no 'go' to type).
For the agent's own next step (a re-check, a merge under a given mwc, a retry), schedule it with send_later or rely on the PR-activity subscription, and report the state instead of asking the user to say when (ai-config#4955).
For the next open item, start it now, or have the coordinator start it, without waiting for "next" (ai-config shared/workflow/keep-agent-on-backlog.md, "Always be working on something").
For a GitHub admin step a cloud thread is refused (creating an org repository, a ruleset), start a Remote Control session on Ezra's computer with the step as its brief (ai-config shared/workflow/repo-templates.md, shared/workflow/no-cant-from-session-excuses.md).
For a merge, ask for plain `mwc`.
For a file edit, write an idempotent script, test it, ask permission, and run it yourself (no pasting, no command for the user to type).
For a denied step, retry once unchanged.
See shared/workflow/lab-operating-rules.md; ai-config#4698.
