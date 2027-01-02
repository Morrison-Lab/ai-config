Refused: `{target}` is, or holds, this session's working folder, `{cwd}`.
Once that folder is gone, CC Safety Net refuses every later call except a lone `pwd`, and a subagent isolated in that folder cannot recover at all (ai-config#7643).

First run `cd` to another existing folder, such as the repository's main checkout, in a call of its own.
Then run this command again.

If the removal really is the session's last call, put `{override}=1` right before the command.
Rule: memories/git-worktrees.md.
