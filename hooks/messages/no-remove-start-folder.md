Refused: `{target}` is, or holds, the folder this session started in, `{cwd}`.
The shell can be returned there, so a `cd` elsewhere does not make the removal safe.
Leave it in place while the session has shell work left (ai-config#7643).

If the removal really is the session's last call, put `{override}=1` right before the command.
Rule: memories/git-worktrees.md.
