BLOCKED: the merge gate did not judge {target}: {problem}

The merge gate can read no transcript in this session, so it runs `check-pr-fully-clean.py {num} -R {repo}` itself on head {sha}, and its time ran out before there was a verdict.
This refusal says nothing against the pull request, so there is nothing in it to fix.

What to do:

1. Run the gate's own command yourself, and read its answer:
   `python3 {checker} {num} -R {repo} --annotations-base auto --annotations-read all`
2. If it passes on this head, send the same merge again, in a later step.
   If the reason above says to merge from a new session, do that instead.
   Any annotations it read are kept on disk, which can shorten the gate's next run.
3. If it lists a problem, fix that first.
4. If the gate runs out of time again, tell the user and report it on ai-config#7759.

Never send the checker and the merge in one batch of tool calls: the merge does not wait for the answer (ai-config#7491, ai-config#7492).
