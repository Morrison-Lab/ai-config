This message links a comment, review, run or job that GitHub does not show at that address:

{links}

GitHub assigns the id, so read it from the answer of the call that made the record, and never type it from memory.
If you are posting that record in the same step, post it first, read the address the call returns, and send this message in the next step.
Otherwise find the record again, for example with `gh api repos/<owner>/<repo>/issues/<N>/comments`, and copy its `html_url`.

To mention a dead link on purpose, put it in backticks.
Rule: shared/writing/link-forge-artifacts.md.
