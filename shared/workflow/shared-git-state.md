# Leave git state other sessions share alone

Worktrees isolate a branch, its index and its working tree.
They do not isolate everything git keeps per repository, and parallel sessions in one repository share the rest ([ai-config#5315](https://github.com/Morrison-Lab/ai-config/issues/5315)).
Nor do they limit what a command can reach: see [`isolate-agent-execution`](isolate-agent-execution.md).

## The stash stack

`refs/stash` is one stack for every worktree of a repository.
A bare `git stash pop` or `git stash apply` takes `stash@{0}`, which may be another session's work.
A clean pop applies it in your worktree and drops it, and the command exits 0 ([ai-config#1907](https://github.com/Morrison-Lab/ai-config/issues/1907), [#3584](https://github.com/Morrison-Lab/ai-config/issues/3584)).
`git stash` on a clean tree saves nothing and also exits 0, so a later pop in the same script restores someone else's entry ([`memories/git-stash.md`](../../memories/git-stash.md)).

- **Do:** answer a baseline question without the stack: `git worktree add --detach <dir> <ref>` or `git show <ref>:<path>`.
- **Do:** when you must stash, push with a unique message (`git stash push -u -m "<tag>"`), find your entry's SHA by that tag in `git stash list --format='%H %gs'` (no match means the push saved nothing), then `git stash apply <sha>`.
- **Do:** to drop it afterwards, find its current `stash@{N}` by its SHA in `git stash list --format='%H %gd'` just before `git stash drop`, since `N` shifts when another session pushes.
- **Don't:** run `git stash pop` or `git stash apply` without naming the entry, or name `stash@{0}` because you just pushed: another session may have pushed since.

`hooks/no-bare-stash-pop.py` denies a bare pop or apply in a repository with more than one worktree.
`ALLOW_BARE_STASH_POP=1` clears one command.

### Backing out of a conflicted `git stash apply`

When `git status` shows unmerged paths after `git stash apply <sha>`, the apply conflicted.
It keeps the stash entry.
It writes no `MERGE_HEAD`, so `git merge --abort` does not apply.

`git reset --hard` would discard the apply's changes, and the cc-safety-net hook denies it where that hook runs.
`git stash push` refuses while unmerged entries exist.
So stage the conflicted files as they are, conflict markers included, and stash them.
The tree returns to `HEAD`.
The new stash entry holds the whole apply result, with conflict markers in the conflicted files;
the original entry stays the real record of the work.

- **Do:** first pin the original entry to a branch (`git branch <name> <sha>`), so a drop by another session cannot lose it.
- **Do:** then run `git diff --name-only -z --diff-filter=U | xargs -0 git add --`, followed by `git stash push -m "<tag>"`.
- **Don't:** tell the user that clearing a conflicted apply needs their decision.
  This route needs none.

## The session's own working folder

In the main session, a successful `cd` outside a subshell into a working directory moves the session,
alone or ahead of another command:
later commands start there.
When that folder is then removed or moved, CC Safety Net (`cwd.session-unusable`) refuses every Bash, Read and Write call, and a restart comes back to the same deleted folder.
A cloud session locked itself out this way after a lone `cd` into a temporary worktree, with finished, unpushed branches in the container ([ai-config#7643](https://github.com/Morrison-Lab/ai-config/issues/7643), 2026-12-27).

- **Do:** work in a worktree with `git -C <tree>` and absolute paths, or, for a command that is not git, in a subshell, `(cd <tree> && <command>)`.
- **Do:** run `pwd` on its own before removing or moving a folder, and `cd` out in a separate call when it is inside that folder.
  Leave the folder the session started in where it is, since a `cd` elsewhere does not make its removal safe.
- **Do:** push a finished branch as soon as it is finished, not when its turn to merge comes.
- **Do:** when the folder is already gone, run `pwd` as a Bash call of its own.
  `hooks/run-cc-safety-net.py` lets only that call through,
  and in the main session Claude Code answers it by moving the shell to a folder that exists.
  A subagent isolated in the deleted worktree is not moved, so it reports to the agent that started it.
  Creating the folder again from outside unlocked one such subagent (2027-01-02, in a folder that was not a git worktree).
- **Don't:** `cd` into a temporary worktree, or any folder you will remove later, outside a subshell.
- **Don't:** ask the user to restart the session, or try another command, before that `pwd`.

`hooks/no-remove-working-folder.py` denies `git worktree remove` or `move`, a recursive `rm`, `rmdir` and `mv` when the target is, or contains, the session's working folder or the folder it started in.
It does not read `find`, `xargs`, PowerShell, an interpreter's delete call, a script file,
a path that comes from `$(...)`, or a variable the command's own text does not settle,
so check those by hand ([ai-config#7643](https://github.com/Morrison-Lab/ai-config/issues/7643)).

## Untracked scratch swept in by `git add -A`

An add-everything (`git add -A`, `git add --all`, `git add .`) stages whatever untracked files sit in the work tree, including ones another session or your own tooling left there.
A worktree-isolated agent's checkout under `.claude/worktrees/` holds its own `.git`, so it is staged as a gitlink that no clone can resolve ([ai-config#3884](https://github.com/Morrison-Lab/ai-config/issues/3884)).
The message file of `git add -A && git commit -F msg.txt` is staged before the commit reads it, so the commit ships its own message ([ai-config#3558](https://github.com/Morrison-Lab/ai-config/issues/3558)).

- **Do:** write a commit message file outside the work tree, in the session scratchpad or `/tmp`, and pass that path to `-F`.
  A file under `.git/` also stays out of the commit, since git never stages its own directory.
- **Do:** ignore `.claude/worktrees/` in every repository where agents run with worktree isolation, and name the paths you mean to add.
- **Don't:** run `git add -A` in a tree you have not just read with `git status --short`.

`hooks/no-add-sweeping-scratch.py` refuses an add that would stage an embedded repository, and a commit whose `-F` file is staged or would be swept in by an earlier add-everything on the same line.
`ALLOW_SCRATCH_ADD=1` clears one command.

## Edits left out of a push

A push sends commits, so an edit you never staged stays behind and CI tests half a change.
A commit on [mcs#181](https://github.com/Morrison-Lab/mcs/pull/181) split a page into new files and deleted the old ones,
but the page's own rewrite was not staged, so the pushed page still included the deleted files
([ai-config#5710](https://github.com/Morrison-Lab/ai-config/issues/5710)).

- **Do:** read `git status --short` before you push, and commit every edit that belongs to the branch.
- **Don't:** take a finished `git commit` as proof that all of the change is in it.

`hooks/no-push-with-uncommitted-branch-files.py` refuses the push when the branch also changes the uncommitted file,
or when the edit drops the name of a file the branch deletes or adds the name of one it adds.
`ALLOW_PARTIAL_PUSH=1` clears one push that leaves the edits out on purpose.

## The main checkout's branch

A repository's main worktree is the checkout other sessions, subagents and background jobs open by default, so its branch and index are shared even when everyone else works in a linked worktree.
A `git checkout -B <branch>` run from the wrong directory left the main checkout on a fixer's branch with a stale index ([ai-config#4233](https://github.com/Morrison-Lab/ai-config/issues/4233)), and a switch under a running subagent put a commit on the wrong branch ([ai-config#3204](https://github.com/Morrison-Lab/ai-config/issues/3204)).

- **Do:** give each branch its own worktree (`git worktree add <dir> <branch>`) and run its git commands there, with `git -C <dir>` or after `cd <dir>`.
- **Do:** after a `cd <dir>`, `cd` back to the main checkout in a call of its own before the worktree is removed.
  Once the folder a session stands in is gone, every later tool call fails until [a lone `pwd`](#the-sessions-own-working-folder) moves the shell ([#7643](https://github.com/Morrison-Lab/ai-config/issues/7643)).
- **Do:** to read the default branch without switching, run `git fetch origin main`, then read the ref: `git grep <pattern> origin/main -- <path>` or `git show origin/main:<path>` ([lds#3026](https://github.com/Morrison-Lab/lds/issues/3026), 2026-11-28, where a `git checkout --detach origin/main` was denied).
- **Do:** leave a checkout on its branch while a background job or subagent you started is still reading it.
- **Don't:** run `git switch` or a branch-changing `git checkout` in the main worktree of a repository that has linked worktrees.

The same damage can come from a linked worktree.
`git checkout -B <branch>` moves a branch that another worktree has checked out, where a plain `git checkout <branch>` refuses.
The other worktree then shows the new commits' files as staged deletions, although nobody edited it
(measured 2026-11-14 in a cloud session, [#5665](https://github.com/Morrison-Lab/ai-config/issues/5665)).

- **Do:** in a linked worktree, commit on a branch of its own, and push it to the pull request's branch with `git push origin <local>:<branch>`.
- **Do:** to repair the other worktree, first check that `git diff --stat '<branch>@{1}'` prints nothing there, where `<branch>@{1}` is the commit the branch named before its last move (`git reflog <branch>` lists earlier ones).
  Then run `git stash push -m "<tag>"`, which keeps the reverse diff in case it held real work.
- **Don't:** run `git checkout -B` or `git switch -C` on a branch that `git worktree list` shows in another worktree.

`hooks/no-switch-in-main-checkout.py` denies `git switch` and a branch-changing `git checkout` (a branch or other commit, a branch name only a remote has, `-`, `-b`, `-B`, `-d`, `--orphan`, `--detach`, also stuck or clustered as in `-qb`) in the main worktree while more than one live worktree exists.
Restoring paths (paths after `--`, `-p`, two or more names, one name that is no commit), a checkout of the current branch, and a remote-only name under `--no-guess` pass.
`ALLOW_MAIN_CHECKOUT_SWITCH=1` clears one command.
