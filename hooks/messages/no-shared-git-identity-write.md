Refused: this writes `{key}` to the git identity that every session on this machine commits under.
Another session would then commit under the wrong name, and nothing would fail.
For a scratch repository, set the identity on the one command:
`git -c user.name=Test -c user.email=test@example.com commit ...`,
or put `GIT_AUTHOR_NAME`, `GIT_AUTHOR_EMAIL`, `GIT_COMMITTER_NAME` and `GIT_COMMITTER_EMAIL` before it.
To give the command a config file of its own, put `GIT_CONFIG_GLOBAL=<scratch file>` before it.
If the user asked for this write, put `{override}=1` before the command and say why
(shared/workflow/assign-subagent-worktrees.md).
