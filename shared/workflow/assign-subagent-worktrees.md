# Subagent worktrees are assigned, and an incident never silently repeals a decision

Moved whole from [`CLAUDE.md`](../../CLAUDE.md#subagent-worktrees-are-assigned-and-an-incident-never-silently-repeals-a-decision) to keep it out of the
always-loaded context; that section keeps the rule's one-sentence core and a
link here.

Two rules, one incident, and the second is the general form of the first.

**Assign the worktree on the `Agent` call.** Set `isolation` yourself rather than leaving each subagent to organize its own working directory, and brief every agent you isolate to stay inside the worktree it was given and to **push early** --- a pushed commit survives anything that happens to a working tree.
Deciding that a particular agent does not need one is fine.
Leaving it unmarked is what is not.
`hooks/flag-unassigned-worktree.py` mechanizes exactly this.
It warns, and it refuses the launch when the session is on a branch other than the default one with uncommitted or unpushed work.
In Claude Code it lets one launch through there, `adversarial-reviewer`, because `hooks/no-mutation-in-read-only-reviewer.py` refuses that role's `git checkout`, `switch`, `commit`, `reset` and `stash` (ai-config#7137).

**Verify a dispatched agent's liveness before touching a worktree you did not just create --- never infer it from a snapshot.**
A clean `git status` and an unlisted agent both describe one instant.
Neither says whether the session working that worktree has actually stopped, and a quiet worktree can mean either "finished" or "between edits".
Ask the agent directly (`SendMessage` to its id, or the equivalent for a peer session) before editing or reclaiming its worktree, including one that has sat quietly for hours --- a long stretch is a reason to ask sooner, not evidence of abandonment.
[`memories/subagent-worktrees.md`](../../memories/subagent-worktrees.md) carries the case where both directions of that misreading --- read as live when quiet, read as dead when live --- happened to the same agent in one session.

**"Stay inside the worktree it was given" holds only while the agent works in the session's own repo.**
`isolation: "worktree"` places that worktree in the **session's primary repository**, never in a repository the brief happens to name --- so a dispatch into a different clone hands the agent a worktree of the wrong repo, and the instruction above is unfollowable as written.
`hooks/flag-unassigned-worktree.py` also warns when `isolation: "worktree"` is set and the prompt names an absolute path in another repository (ai-config#1594).
Name the target clone by path instead, and tell the agent to create its own worktree there off `origin/<default-branch>` --- resolved from that repo, never hard-coded, per `memories/subagent-worktrees.md`'s measured `fatal: invalid reference: origin/main` failure on a repo whose default is named otherwise.
Measured 2026-08-07.
[`memories/git-worktrees.md`](../../memories/git-worktrees.md) carries the evidence.
[`shared/workflow/challenge-the-assignment.md`](challenge-the-assignment.md) covers the general form --- a brief must not assert anything about the recipient's environment, which the author cannot query even in principle.

**`isolation: "worktree"` needs the session's working directory to be a git repository.**
Measured 2026-11-19, in a cloud session whose working directory (`/home/user`) was not a repository.
The call failed with `Cannot create agent worktree: not in a git repository and no WorktreeCreate hooks are configured`.
I had believed the option worked in any session.

- **Do:** when the session root is not a repository, launch without `isolation`, say in the launch message that you did so deliberately, and brief the agent to run `git worktree add` from the checkout, stay inside that worktree, and push early.
- **Don't:** retry the failing isolation call, or launch the agent unmarked.

**Brief agents to reach a worktree with `git -C`, never `cd <dir> && git`.**
A lone `cd` does not persist between a subagent's Bash calls, so the tempting brief is "run each command as `cd <worktree> && ...`".
Claude Code asks the user for permission on any line that joins `cd` and `git`, even in auto mode, because it guards that shape against bare-repository attacks (ai-config#6681, measured 2026-12-11 in a wave whose implementers put git prompts in front of Ezra).
`hooks/no-cd-plus-git.py` denies such a line.

- **Do:** brief `git -C <worktree> <subcommand>` for git, and `cd <worktree> && <cmd>` only for lines with no git in them.
- **Don't:** brief `cd <worktree> && git status`, or chain a `cd` and a git call with `;` or a newline.

**The general rule is the more valuable half.** When an incident makes you stop doing something you had decided to do, either re-argue the decision explicitly or fix the misuse --- never just change the behaviour.
A repealed decision changes no artifact, so review, tests, and hooks are all blind to it by construction, and the only detector is someone who remembers.
It is more dangerous than ordinary drift because the incident supplies an apparent reason, so from the inside it feels like having learned something rather than like lapsing.
If you cannot point at the message where a decision was reversed, it was not reversed.
It lapsed.

[shared/workflow/incidents-dont-repeal-decisions.md](incidents-dont-repeal-decisions.md)

## Never write the git identity at a shared scope

Worktrees of one clone share its config, and every agent on a machine shares `~/.gitconfig`.
One agent that runs `git config --global user.email ...` therefore changes the author of every other agent's next commit, with no error anywhere ([ai-config#3162](https://github.com/Morrison-Lab/ai-config/issues/3162)).
`hooks/no-shared-git-identity-write.py` denies such a write.
A test that needs an identity sets it on the throwaway repository it made, or in the environment of the one command.

- **Do:** write `git -C "$tmp_repo" config user.email test@example.com`, or prefix the command with `GIT_AUTHOR_NAME`, `GIT_AUTHOR_EMAIL`, `GIT_COMMITTER_NAME`, and `GIT_COMMITTER_EMAIL`.
- **Do:** say so in every brief whose agent will commit or run git tests.
- **Don't:** run `git config --global` or `git config --system` on `user.*`, `author.*`, or `committer.*` to get past "Please tell me who you are".
