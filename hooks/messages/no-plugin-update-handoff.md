[hook: no-plugin-update-handoff] This message hands the person a plugin CLI command to run.
Ezra, 2026-12-08: "always do that instead of asking me to" (ai-config#6565).
Run the update yourself: call `start_remote_control` on each of his machines that serves Remote Control, with a brief that runs `claude plugin marketplace update Morrison-Lab` and `claude plugin update ai-config@Morrison-Lab`, and report which machines you updated.
If a machine cannot be reached, try the others first, then name each one you tried and what it returned (shared/workflow/lab-operating-rules.md#remote-control).
Then resend the message as a past-tense report, with no command for him to run.
