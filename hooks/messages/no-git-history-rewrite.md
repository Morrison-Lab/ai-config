Refused: `git {name}` rewrites every commit it touches.
Force-pushing the result discards the base of every other clone and open pull request{extra}.
To undo one change, use `git revert`.
To drop a file from now on, use `git rm` in a new commit.
If a leaked secret is the reason, revoke it first, since a rewrite does not unpublish it.
If the user asked for a rewrite, run it in a fresh throwaway clone with `{override}=1` before the command,
and say why (shared/workflow/destructive-actions-catalog.md).
