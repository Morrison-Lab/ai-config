BLOCKED: the merge gate can read no transcript in this session, so it ran `check-pr-fully-clean.py {num} -R {repo}` itself, and {target} did not pass on head {sha}.

{problem}

What to do:
1. Fix what the checker lists, or wait for the checks and the preview it names.
2. Run the checker yourself, read its answer, and only then send the merge, in a later step.
3. A waiver or a merge word from the user cannot be read here.
   If the user wants this PR merged as it is, they can merge it on GitHub.

Never send the checker and the merge in one batch of tool calls: the merge does not wait for the answer (ai-config#7491, ai-config#7492).
