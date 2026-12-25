# Peer and subagent worktrees

Worktree behaviour where a **second session** is involved: a dispatched subagent, a peer Claude Code session, or a reviewer reading a tree you also write to.
Split out of [`git-worktrees.md`](git-worktrees.md) at the 1250-line memory-file gate (the ai-config#694 pattern).

That split is itself the fix for ai-config#3449: `git-worktrees.md` sat one line under the cap, so no satellite of it could carry the one-line "Moved to" stub the corpus convention requires, and every future satellite hit the same wall.

Single-session worktree mechanics --- `worktree add` and `worktree remove`, `checkout -B` in a linked worktree, pushing by refspec, where a `cd` lands --- stay in [`git-worktrees.md`](git-worktrees.md).

Write every cross-reference by name, never by position.
A section here and the section it answers now sit in different files, so "above" and "below" are false the moment either moves --- and they stay present while becoming false, which is why a content comparison cannot catch them.

## A quiet worktree is not evidence the session working it has stopped

Ordinary worktree mechanics assume nobody else is working in the tree, so a
peer worktree that has gone quiet reads as one that is finished with.
This section is about telling that apart from a peer worktree that only
*looks* dead, before you edit it, delete it, or reassign its branch.
The operative rule --- ask the agent, never infer --- is restated in
`CLAUDE.md`'s "Subagent worktrees are assigned" section; this section carries
the evidence and the case record behind it.

`git status --short` reporting nothing uncommitted, and `git log
origin/<branch>..HEAD` reporting nothing unpushed, both answer a question
about a **moment**: is anything sitting here right now that a snapshot would
show.
Neither answers "is anyone working here".
A session between edits, or paused mid-thought, produces the identical
snapshot to a session that finished and walked away, and nothing in either
command distinguishes the two.

`ListAgents` not naming a session is the same shape of gap, not a stronger
signal.
It reports what the harness currently tracks, and a session can be alive and
simply not be one the listing surfaces --- so absence there is not proof of
absence in fact, any more than a clean `git status` is.

**The `idle_notification` timestamp check is sound in form and only as good as
the timestamp you compare it against.**
Comparing a teammate's last `idle_notification` against your own most recent
message to it is the right check --- a notification timestamped before your
last message is stale, not evidence the teammate has gone quiet since.
But that check has an input you supply, and if the timestamp you are comparing
against is itself invented rather than read, the comparison inherits the
error: a fabricated "now" can make a live, recent notification look stale, and
the conclusion --- "this session has gone quiet" --- is then built on a number
nobody measured.
`Morrison-Lab/ai-config#1453` owns that defect and its fix (derive every
timestamp you reason about, don't extrapolate from one you derived earlier);
what matters here is the interaction, not the fix: a fabricated figure feeding
straight into a **liveness** decision is a sharper failure than feeding into
an ordinary status recap, because the decision it distorts is exactly the one
this section is about.

**One step earlier than the timestamp: the field's own semantics are not
established anywhere in this corpus, so a correct timestamp comparison still
does not settle liveness on its own.**
An `idle_notification` carries an `idleReason` such as `"available"`, and
reading that as "this session has stopped working" is an inference this
corpus has never verified.
`"available"` describes a session that is not currently blocked on a tool
call --- which is exactly what a session sitting on a backgrounded `gh run
watch` looks like from the outside, since the watch runs and reports without
occupying the foreground.
So the timestamp check above can be run correctly, against a real,
non-fabricated timestamp, and the result still says only when the notification
was sent --- never what sending it actually meant.
Read `idleReason` as an unglossed field rather than as a verdict, and treat a
liveness question it seems to answer as still open.

**Two more direct ways the same misreading arrives, both concluding "dead" on
evidence that only shows "quiet right now".**

- A worktree read clean via `git status --short`, with no unpushed commits and
  no `ListAgents` entry, was judged finished, and a second session began
  editing a file inside it.
  The Edit tool's own read-staleness guard refused: `File has been modified
  since read`.
  The worktree's owner had started editing between the read and the write.
  What actually prevented the clobber was that guard, not the judgment that
  produced the edit attempt --- worth naming plainly, since crediting your own
  care for a tool's backstop is how the next read of a clean worktree gets
  trusted a little more than it should.
- A worktree instead sat with real uncommitted work (38 insertions) for over
  nine hours, with no `ListAgents` entry for it, and was judged dead on that
  basis.
  It was alive, and replied within a minute once asked directly.

Both readings used the same evidence --- a snapshot plus an absent listing ---
and reached opposite, both wrong, conclusions.
That is the tell that the evidence does not discriminate: it produced "quiet
but alive" and "quiet and abandoned" from the identical two facts.

**A `pgrep` for a dispatched subagent's id is the one detector here that cannot produce a true positive, and it reads as the strongest.**
The evidence above fails to *discriminate*: a clean `git status` or an absent `ListAgents` entry is at least capable of describing a live agent and a dead one differently.
A process-table query keyed on the agent id is not.
What was measured is that `pgrep -f <agentId>` returned empty while the agent was demonstrably still working, so the empty result is not evidence of anything.
Two explanations fit --- the agent runs in the dispatching process and owns no process of its own, or it owns one whose command line never carries the id --- and **this session did not establish which**.
The practical conclusion is the same under both, which is why the detector can be ruled out without settling the mechanism: it returns empty mid-run and equally empty an hour after the agent finished.
The negative carries no information whatever, and a process table feels like ground truth in a way a status field does not --- which is what makes the reading confident rather than tentative.

Note the mirror with [`shell.md`](shell.md)'s self-match deadlock, since the two point opposite ways and the remedy differs.
There `pgrep -f` matches **too much**, including the waiter itself, and reports a false "still running".
Here it matches **nothing that ever existed**, and reports a false "stopped".
Anchoring the pattern fixes the first and does nothing for the second.

**The transcript's modification time does settle it**, without spending an agent spin-up on a question a file stat answers.
An agent writes to its own transcript as it works, so a recent mtime is positive evidence of life.

```bash
ls -laL "$transcript"; date "+%H:%M:%S"
```

Two details, both measured rather than assumed.
Take the clock reading in the **same command**, per [`timestamp-local-recaps`](../shared/workflow/timestamp-local-recaps.md), since "recent" is a comparison and the second half of it expires.
And pass `-L`, or resolve the path first: the harness's `tasks/<agentId>.output` entry is a **symlink** into the projects directory, and a bare `ls -la` on a symlink reports the link's own mtime rather than the transcript's.

Never read the transcript's **contents** to check liveness.
It is the full subagent JSONL and reading it overflows the reader's context, which is a far larger cost than the question is worth.

- **Do:** stat the transcript (`ls -laL`) and take a clock reading in the same command, when you want liveness without messaging the agent.
- **Do:** ask the agent directly when the mtime is old, since an old mtime is a snapshot again and lands back in the non-discriminating class above.
- **Don't:** read an empty `pgrep -f <agentId>` as the agent having stopped --- it returns empty either way, so it is not a finding.
- **Don't:** `ls` the `tasks/` path without `-L` and read the result as the transcript's mtime.
- **Don't:** read the transcript itself to find out whether the agent is alive.

(Measured 2026-09-18.
A session dispatched an adversarial reviewer, then armed a wait loop keyed on `pgrep -f <agentId>` and emitted "review agent process no longer running" on the empty result.
The agent was running: its transcript was 2.2 MB and had been appended to in the same minute the check was made, and it went on working afterwards.
The empty `pgrep` was correct about the process table and said nothing about the agent.)

**A harness-reported failure is not a snapshot, and there the question is what
to salvage rather than whether the agent is alive.**
Everything above concerns evidence that cannot discriminate --- a quiet
worktree, an absent listing --- where the remedy is to ask.
A `task-notification` carrying `status: failed` is a different kind of signal.
It comes from the harness rather than from an inference of yours, so asking
buys nothing and costs an agent spin-up aimed at a process already gone.

The useful discovery is that a failed agent has often already pushed.
An agent that stalls during its verification or reporting phase can have
committed and pushed everything first, so the work sits safe on the remote
while the *report* about it is what was lost.
The report is also the only part that felt like the deliverable, which is why
the failure reads as total.
Reading it that way leads to redoing work that already landed, and a redo can
diverge from what was actually pushed.

Four reads settle what survived, before touching anything:

```bash
gh pr view <N> --json headRefOid --jq .headRefOid   # what the remote has
git -C <worktree> rev-parse HEAD                    # what the worktree has
git -C <worktree> status --short                    # uncommitted
git -C <worktree> log --oneline @{u}..HEAD          # committed, unpushed
```

A matching remote and local head, an empty status, and an empty unpushed range
together mean the work landed in full and only the reporting was lost.
Then finish the remainder yourself rather than resuming the agent, and verify
its changes against the tree rather than against its commit message --- the
verification step is precisely the one that did not run.

- **Do:** treat a harness `status: failed` as authoritative about the process,
  and check what was pushed rather than asking a dead agent.
- **Do:** re-verify a failed agent's work against the tree, since the checks it
  was about to run are the missing ones.
- **Don't:** redo work on the assumption a stalled agent lost it --- pushing
  early is the whole point, and it usually worked.
- **Don't:** apply the ask-don't-infer rule here.
  That rule governs evidence which cannot discriminate, and a harness failure
  signal discriminates.

(Morrison-Lab/ai-config#1696, 2026-08-19: an agent addressing six review
findings stalled on a 600s watchdog, its last line reading "Now the full check
suite before a single push".
It had already pushed --- remote head, worktree HEAD, and an empty unpushed
range all agreed --- so the six fixes were intact and only the check suite, the
disposition comment, and the re-review dispatch remained.
Those were finished directly, and the PR merged as `f5059a84` after a clean
second round.)

**Long-stalled uncommitted work in a container-local worktree is still a real
problem, and the fix is to ask, not to infer.**
Uncommitted state in a worktree survives nothing --- not a container
restart, not a reclaim, not the session that made it forgetting to push.
So a worktree sitting on real, unpushed edits for hours is genuinely worth
resolving rather than leaving alone indefinitely.
The tension is real: leaving it risks losing work if the container churns,
and touching it risks clobbering work in progress.
The resolution is not to infer an answer from indirect signals that cannot
support one --- it is to ask the session directly (`SendMessage` to its id, or
the equivalent for a peer Claude Code session) and act on the reply.
One message costs a round trip.
A clobbered edit costs another session's unpushed work outright, with no
recovery path once it is gone.

- **Do:** treat a clean, in-sync `git status` in another session's worktree as
  a statement about that instant, never as a statement about whether anyone is
  still working there.
- **Do:** treat `ListAgents` not naming a session as "not tracked here", not as
  "does not exist".
- **Do:** ask the session directly before editing or reclaiming a worktree
  that has sat with real uncommitted work for an extended stretch --- and
  before concluding it is dead just because it has sat quietly.
- **Don't:** derive an `idle_notification` staleness comparison from a
  timestamp you extrapolated rather than measured; see `#1453` for that half.
- **Don't:** read `idleReason` as a liveness verdict; a correct timestamp
  comparison still leaves the field's own meaning unestablished.
- **Don't:** credit your own judgment when a tool's built-in guard is what
  actually stopped a clobber --- name the guard, so the next read of a clean
  worktree gets checked rather than trusted.

(`Morrison-Lab/ai-config`, 2026-08-13, in the multi-teammate session that went
on to merge #1452 as `fcc09f00`: a dispatched teammate's `idle_notification`s
at `16:08:59Z` and `16:10:24Z` were judged stale against status recaps timestamped
roughly `16:13Z` and `16:20Z` --- timestamps that had themselves been
extrapolated rather than re-derived, per `#1453`.
Separately, that teammate's worktree read `git status --short` clean and
in-sync, with no `ListAgents` entry, and was judged finished; editing
`shared/workflow/fully-clean.md` inside it was refused by the Edit tool's
staleness guard mid-edit, because the teammate had started editing the same
file between the read and the write.
Later the same worktree sat with 38 uncommitted insertions for over nine
hours with no `ListAgents` entry, was judged dead, and replied within a
minute once asked --- it then reclaimed the PR itself.
A fourth instance came from a different source: the team-lead session's own
review message on the PR recording all this, which read the agent writing
this entry as idle roughly three minutes after it dispatched the review run
that produced round 1, on the strength of an `idleReason: "available"`
notification --- and named the notification's own semantics as unverified
only once the writer pointed out the watch had, in fact, been running the
whole time.
A separate event in the same session sharpens the point.
The backgrounded `gh run watch` notification arrived about twelve hours after
the run it reported had finished
(run `31768015085`: created `03:50:33Z`, finished `03:57:09Z`,
notification received about `15:47Z`).
The PR sat clean and unreported for half a day
because a correctly running mechanism produced a long, uninformative quiet stretch,
with nothing wrong at either end.
Waiting on the notification was the mistake;
the ask was `gh run view <id>`, which reports the run's state at once.
Recorded here as evidence about the field rather than about a worktree,
since nothing about it involved git state --- the mechanism is identical to
the first two instances, and the correction came from a message rather than
from a diff.)

**A `Claude-Session:` commit trailer names the exact session that authored a commit, which is the one instrument that identifies a peer rather than inferring one.**
The rule above says `ListAgents` silence means "not tracked here" rather than "does not exist".
That is right, and it leaves you with no way to say who *is* there.
Git history does.
A remote session's commits carried a `Claude-Session:` trailer holding that session's own URL in the one case observed here, so where the trailer is present, comparing it against your own settles authorship instead of suggesting it.
The trailer may be absent, which is why its ABSENCE settles nothing --- the third signature below is exactly that case.

```bash
git log -1 --format='author=%an <%ae>%n%b' origin/<branch> \
  | grep -E 'author=|Claude-Session|Co-Authored-By'
```

Three signatures, seen across four branches --- the first two measured, the third measured in its observables and inferred in its conclusion:

- **A `Claude-Session:` URL differing from yours** --- a concurrent *remote* session, named.
  Decisive, where `updated_at` movement is only a hint.
- **Your own `Claude-Session:` URL** --- your commit.
- **No trailer, authored by the human, with a `Co-Authored-By: Claude ...` line** --- consistent with a *local* Claude Code session, which commits under the human's git identity and injects no session trailer.
  This one prompts a question rather than settling it, unlike the other two: the same facts also fit a person typing the co-author line, or a remote session with the trailer suppressed.

The third signature misreads in both directions.
Read as human-authored it credits a person with an agent's work;
read as absent evidence it makes every local session invisible to a peer sweep.
The `Co-Authored-By:` line is what separates it from a genuinely hand-written commit, and it names the model too, so a `Claude Fable 5.1` co-author tells you a differently-configured session is active on that branch.

- **Do:** read the trailer off the branch tip before calling a PR yours, a peer's, or a human's.
- **Don't:** infer authorship from the GitHub login --- a local session, a remote session, and the person all push under the same account.
- **Don't:** read a missing `Claude-Session:` trailer as "not an agent";
  check for `Co-Authored-By:` before concluding that.

(Measured 2026-09-03 during a `gia` sweep on ai-config.
`ListAgents` reported no peers for the entire session while a peer demonstrably held ai-config#3023, whose tip carried a `Claude-Session:` URL differing from this session's.
ai-config#3089, #3100 and #3101 carried no trailer and the human's authorship, with `Co-Authored-By: Claude Opus 5` or `Claude Fable 5.1`.
An adversarial reviewer sent to settle the same question reported #3023 as human-authored with no trailer, which is why the query above names the trailer explicitly rather than leaving it to a general history read.)

## A cloud session cannot message the user's Remote Control session, even when `get_session` shows it connected

The "not tracked here" rule in "A quiet worktree is not evidence the session working it has stopped" has a sharper case that is not about peers at all.
A user in a claude.ai cloud session may offer a Remote Control session they have open on their own machine, for work only that machine can do: copying files off a local drive, or editing `~/.claude/settings.json`.
The cloud session can *see* that session and still cannot *reach* it.
The reverse direction works: a local session can message the cloud session.

`mcp__Claude_Code_Remote__get_session` reads the session record from the server, and it answered for the user's local session here.
`ListAgents` and `SendMessage` answer a different question: which agents this session can message.
Two walls stand between the cloud session and a local one.

The first is name resolution.
Sent by the session's title or by its raw `session_...` id, `SendMessage` failed with "No agent named ... is reachable",
and the target was absent from the cloud session's `ListAgents`, which is consistent with the error.
That failure was measured against two different local Remote Control sessions.

The second is the credential.
A second local Remote Control session sent the cloud session a message,
and it arrived as a `<cross-session-message from="bridge:session_..." from-name="<title>">` turn.
Sent to that exact `bridge:session_...` address, `SendMessage` got past name resolution and was refused:

> Failed to send to bridge:session_...: auth: this cloud session cannot message other sessions yet --
> its credential is accepted for its own work but not for delivering to another session,
> so a reply from here is not possible;
> say so in your response instead of retrying

(The ` -- ` stands in for an em dash in the original, since this repository keeps its source ASCII, and the id is elided.)

The refusal itself was measured.
That the credential is its cause is the error text's own account, not something tested separately.
The text says "cannot message other sessions", which reads as covering every other session;
only local Remote Control sessions were tried, so that wider reach is inferred from the wording.
The "yet" suggests the limit may be lifted later, so re-test before relying on it.

Messages flow the other way.
The message arrived, `from-name` the second session's title;
which address the local session used was not observed from here.
The cloud session's own `ListAgents` printed its name followed verbatim by "the name other sessions use to message it";
the name itself is replaced here by the placeholder `<name> [<ref>]`.
The cloud session could read the message that arrived, and could not answer it.

Not even the session record's inbound-messaging field settles reachability.
A read of the first local session's record showed `external_metadata.cross_session_inbound: "available"`, and `ListAgents` from the cloud session still listed nothing but its own subagents.
That field describes the target, and the credential refusal is about the sender.

This is also the case where this file's standing advice for a quiet peer, to ask the session directly (`SendMessage` to its id), has no route.
Two routes remain.
One is observation.
What was observed working from the cloud is polling `get_session`:
between two reads, `session_status` went from `IDLE` to `RUNNING`, `updated_at` moved, and the title changed.
Watching the forge for the PR the local session opens is the natural complement, since that is where its work lands.
The other is to have the local session send its reports to the cloud session, the direction that works.

A third wall sits behind the first two.
The cloud session runs in its own container, so it has no access to the user's `~/.claude/settings.json`.
That is inferred from where the session runs, not measured.
On that reading, a change to local settings (such as `autoMode.environment`) has to be made on the user's machine.

- **Do:** tell the user plainly, on the first failed send, that this session cannot message their Remote Control session, and say why:
  by name or id the target is not in this session's `ListAgents`,
  and by its `bridge:` address the send is refused on this session's credential.
- **Do:** hand them paste-ready instructions (the exact commands or the exact settings edit) to run in the local session themselves.
- **Do:** follow the local session by polling `get_session` (`session_status`, `status_bucket`, `updated_at`, title) and by watching the forge for the PR it opens.
- **Do:** when a report needs to reach the cloud session, have the local session send it there with `SendMessage`, addressed by the name the cloud session's `ListAgents` gives for itself.
- **Do:** (a recommendation, not measured as a whole) when work needs two-way messaging, run the session that sends instructions and collects replies (the coordinator) locally:
  a local session can message the cloud session and its local peers,
  while the cloud session was refused on every send it tried.
- **Don't:** read `get_session`'s `connection_status: "connected"`, or `cross_session_inbound: "available"`, as reachability from this session;
  neither gave the cloud session a route to the target when measured.
- **Don't:** retry `SendMessage` with other spellings of the target (title, `session_...` id, `bridge:session_...` address, a guessed name);
  all three spellings failed when measured,
  and the `auth:` refusal says a reply is not possible and not to retry.

(Measured 2026-09-28 in a claude.ai cloud session, ai-config#4064 and ai-config#4070, against two different local Remote Control sessions.
The first local session, tagged `remote-control-repl`:
the first `get_session` on it returned `connection_status: "connected"`, `session_status: IDLE`, origin `claude_code_cli`, and the session's default title (the machine name).
`ListAgents` listed only the cloud session's own subagent.
`SendMessage` failed with "No agent named '<title>' is reachable" by the session title and again by the raw `session_...` id.
A second `get_session` at 10:52 UTC returned `connection_status: "connected"`, `session_status: RUNNING`, `status_bucket: WORKING`, `updated_at` 10:51:12Z, `environment_kind: "bridge"`, tags `["remote-control-repl"]` and `external_metadata.cross_session_inbound: "available"`,
and the title had changed to "Settings merge and MCMC books PR" after the user pasted tasks into it (per the user).
`ListAgents` from the cloud session still listed only subagents.
The second local session, tagged `remote-control-sdk`, with `environment_kind: "bridge"`, the title "Local session cloud connectivity" and a different `session_...` id:
at about 11:25 UTC it sent the cloud session a message, which arrived as a `<cross-session-message>` turn from `bridge:session_...`.
`SendMessage` replies from the cloud session to it failed by title and by raw id with "No agent named ... is reachable",
and by the exact `bridge:session_...` address with the `auth:` refusal quoted in this section.)

## A subagent that has REPORTED COMPLETION can still be resumed, so its worktree is not yours to work in

The "A quiet worktree is not evidence the session working it has stopped"
section is entirely about concluding "dead" on evidence that shows
only "quiet" --- a clean `git status`, an absent `ListAgents` entry, an
`idleReason` nobody has glossed.
Its remedy is to ask the agent before touching its worktree.

This is the case where the agent has answered without being asked.
A dispatched subagent emits a completion notification, the orchestrator reads
it, and that is a far stronger signal than any of the above: it is the agent's
own report that it has stopped.
It is still not terminal.
The harness's own notification says so in as many words --- "the same task-id
may notify more than once", because the agent can be resumed and will then
notify again --- so a completion report bounds the past and promises nothing
about the future.

**The second-order effect is the expensive half, and it lands on the agent
rather than on you.**
Working in a completed agent's worktree puts your commits on its branch and in
its reflog.
When it resumes, it finds a commit it did not make, freshly pushed, on the PR
it claimed --- which is exactly the signature
[`claim-pr`](../shared/workflow/claim-pr.md)'s parallel-session check names,
and that check is sound.
So the agent applies a correct rule to a manufactured signal, concludes a live
session is racing it, stops pushing, and escalates a question to a user who is
not there.

Note which way this fails.
Nothing is corrupted and no work is lost, so there is no artifact to inspect
afterwards --- the cost is a stalled agent and a question nobody asked for,
which reads as the agent being cautious rather than as the orchestrator having
manufactured its evidence.

The fix is to keep the two working directories separate rather than to reason
harder about liveness.
Cut your own worktree off the branch and work there, and reclaim the agent's
only after deciding it will not be resumed.
Where you must work in its tree, say so **to the agent** before it resumes,
since a message is the one thing that can distinguish your commit from a
stranger's.

- **Do:** cut a separate worktree for your own commits on a dispatched agent's
  branch, rather than reusing the worktree it was given.
- **Do:** read a completion notification as "has produced a result", and nothing more.
  Not even that the agent is currently idle, which the second occurrence below measured it not to be.
- **Do:** tell the agent when one of its branch's commits is yours, so its
  parallel-session check has something to weigh.
- **Don't:** treat a completion report as licence to reclaim a worktree --- it
  is stronger evidence than silence and still not terminal.
- **Don't:** read the resulting "a parallel session is racing me" escalation
  as the agent malfunctioning; it is applying a correct rule to evidence you
  created.

(`Morrison-Lab/ai-config#1481`, 2026-08-15.
A sidecar UMS agent opened the PR and reported completion.
The orchestrator then addressed the review's one blocking finding from inside
that agent's own worktree, committing `4d8c6c7a` and pushing it.
The agent was resumed, found a commit it had not made --- correctly authored
`Claude <noreply@anthropic.com>`, already pushed, present in its own reflog ---
applied `claim-pr`'s parallel-session rule, declined to push, and asked which
of the two sessions should keep driving.
Its analysis was right at every step, including its verification that the commit it had not made was the better fix;
only its premise was false, and the orchestrator had supplied it.)

**Second occurrence, 2026-09-02, split out of the review of [ai-config#3023](https://github.com/Morrison-Lab/ai-config/pull/3023).**
The orchestrator dispatched a sidecar UMS agent, received its full final report, and treated that report as termination.
On the strength of that, it handed the agent's branch to a different session.
The agent then resumed and committed to that branch, which by then had an owner expecting to be its only writer.
`ListAgents` showed the agent `running` an hour after its report.

**The branch and the colliding commit were not recorded at the time, and that omission is the first lesson.**
The #1481 record above names `4d8c6c7a`, so a later reader can audit it;
this one has not been recovered, and no recovery was attempted while the reflog and `ListAgents` state were still live.
Capture the identifier while the incident is in front of you, because the narrative survives in memory and the sha does not.

It shares #1481's premise --- a completion report is not termination --- and inverts its actors.
There the orchestrator wrote into the agent's tree;
here the agent wrote into work the orchestrator had reassigned.
So the harm is not the one this section's heading names, and the entry sits here for the shared premise rather than for a shared shape.

The sharper reading of the tell is this.
This section says above that a completion report "bounds the past and promises nothing about the future", which is true and weaker than what was measured: the agent had not stopped at all.
So the report does not establish even that the agent is *currently* idle.

**Why no instrument was built is an OPEN QUESTION, not a settled negative, and two successive drafts of this entry got that wrong in the same way.**
The first draft claimed a hook "cannot enumerate live agents".
The second conceded that and then argued a `SubagentStop` ledger could not observe a resumption, which foreclosed the question again one step further in.
Both were caught in review, and the pattern is worth more than either claim: an entry explaining why something was not built is under steady pressure to sound decided, because "we considered it and it cannot work" reads as more rigorous than "we did not get to it".

What is actually known, as of 2026-09-02:

- The hook schema SUPPORTS `SubagentStart`, `SubagentStop`, `TeammateIdle`, `TaskCreated` and `TaskCompleted`, per [Claude Code's hooks reference](https://code.claude.com/docs/en/hooks) (read 2026-12-24).
  Schema support is not an observation that they fire, and nothing here has observed one.
  The list changes between releases, so read the reference again before building on it.
- `hooks/hooks.json` registers only `PreToolUse`, `Stop` and `UserPromptSubmit`, and `.claude/settings.json` adds `SessionStart`.
  None of the subagent events is used.
  That is a choice this corpus has not revisited, not a limit it has hit.
- A `SubagentStart`/`SubagentStop` pair is the obvious ledger, and the obvious objection is resumption.
  Whether the objection holds is UNMEASURED: it turns on whether a resumed agent re-emits `SubagentStart`, and on whether the resuming session runs these hooks at all.
  No recorded occurrence names the resuming session, so none of them settles it.

The measurement that would settle it has to vary the resuming session, or it answers only half the question.
Register a logger on all five subagent and task events --- they are keyed by name with no wildcard, so "log every event" is itself a step.
Dispatch an agent and let it report.
Resume it twice: once from the dispatching session, once from a SECOND session with its own hook configuration.
Record which session's log each event lands in.
Resuming only from the dispatcher holds the variable those occurrences turned on constant.
Until someone runs that, "no instrument was built" is the honest sentence and "no instrument is possible" is not.

Meanwhile the decidable slice upstream of the failure is already built: `hooks/flag-unassigned-worktree.py` warns on a write-capable `Agent` launch with no `isolation`.
It makes a missing worktree a deliberate choice rather than an accident --- it warns and never denies, by its own docstring, so it bounds nothing.
It does not make a dispatched agent's tree safe to reclaim, and #1481 is the counter-example --- the orchestrator committed `4d8c6c7a` from inside an agent's own assigned worktree.

One cheap check that works today is a message: `SendMessage` to the agent's id costs one call and answers the actual question, which is what the first `Do` bullet below says, and what the "Long-stalled uncommitted work in a container-local worktree" section says for a peer session.

- **Do:** ask the agent directly, rather than inferring liveness from a report, a quiet tree, or an absent `ListAgents` row.
- **Do:** record the branch and commit when a collision happens, so the case can be audited later rather than taken on trust.
- **Don't:** read a completion report as evidence the agent is even idle;
  measured three times, and on the last two the process was still running.
- **Don't:** write "no instrument is possible" when what is true is "none was built and the objection is unmeasured" --- two drafts of this entry made exactly that upgrade, and a durable record that forecloses a question stops anyone reopening it.

**Third occurrence, 2026-09-10, and the one that supplies a check independent of the agent's own testimony.**
A background `Agent` reported `status=completed` and signed off with "**Stopping Point**: Clean stopping point reached --- both PRs this session opened are merged, working tree is clean, no uncommitted changes, no open questions."
Its process was still alive, and still alive 8h57m later.

**Read the process state from the worktree lock, not from the agent.**
`isolation: "worktree"` locks the worktree it creates, and the lock reason names the dispatching process, e.g. `claude agent <name> (pid NNNNN start <date>)`.
Read it with `git worktree list --porcelain`, not the bare listing, which prints only the word `locked` and no reason.
Parse that PID and run `ps -o stat= -p <pid>`, reading the STATE rather than the exit code: a leading `Z` is dead.
A bare `ps -p <pid>` is not sufficient.
An unreaped child stays in the process table, so `ps -p` exits 0 over a process that has already gone.
That is the trap [`claude-code-bash-tool`](claude-code-bash-tool.md)'s entry on `kill -0` records, and for the same reason: both read the process table alone.
This is a distinct signal from `session-lock`'s registry (`ai-session.sh`'s `find_agent_pid` plus `kill -0`), which covers only the sessions that skill registers and never calls `git worktree lock`.

- **Do:** parse the PID from `git worktree list --porcelain`'s lock reason and run `ps -o stat= -p <pid>` before reclaiming a dispatched agent's worktree, treating both a `Z` state and empty output (exit 1, the PID fully reaped) as dead.
- **Do:** prefer that read over the agent's own sign-off, however explicit ("Stopping Point: Clean", `status=completed`), since the sign-off is a claim about its output rather than its process.
- **Don't:** use a bare `ps -p` or `kill -0` for this --- both report an unreaped zombie as alive.
- **Don't:** read a non-`Z` state as proof the *dispatching* process is the one still running;
  a reaped PID can be reissued to something unrelated, so compare start times over a long gap --- but convert first with `TZ=UTC ps -o lstart= -p <pid>`, because the lock records UTC while `ps -o lstart=` otherwise prints local time, and comparing them raw manufactures the very gap that would read as a reissued PID.
- **Don't:** treat this as closing the `SubagentStop`-ledger question recorded above;
  that question is about a *resumption* by another session, which a PID read cannot see.

(Two separate measurements, both 2026-09-10 on macOS 26.6.2, Darwin 25.6.0.
The incident: a worktree lock naming `pid 80565`, whose process read alive --- state `S`, never `Z` --- immediately and again 8h57m later.
The zombie behaviour is a synthetic reproduction rather than something that occurrence exhibited: a forked child calling `os._exit(0)`, left unreaped, exits 0 from `ps -p` and reads `Z` from `ps -o stat= -p`, reproduced independently by a reviewer on the same machine.
A bare `ps -p` shows it as `<defunct>` with no STAT column at all, which is why the state has to be asked for explicitly.
Reap timing and init identity are environment properties rather than properties of Unix, so re-measure under a different init, per [`timestamp-volatile-claims`](../shared/writing/timestamp-volatile-claims.md).)

## Switching a shared worktree's branch under a live dispatched reviewer breaks its reads

The "A subagent that has REPORTED COMPLETION can still be resumed" section is about the orchestrator writing into an agent's own, separate worktree.
This is the case one door down: the orchestrator's **own** worktree, shared with a dispatched read-only reviewer subagent that is mid-review of it, and the orchestrator switches that worktree's checked-out branch to go address a *different* PR's finding while the review is still running.

"Read-only" describes what the reviewer is permitted to do to the tree, not what the tree is permitted to do to the reviewer.
A `git checkout <other-branch>` in the shared directory changes every file the reviewer might read next, mid-flight, with no notice to the reviewer at all -- the same worktree, the same paths, different content underneath them.
The reviewer did not open a stale file, and it did not race the orchestrator for a lock;
the ground it was standing on moved.

The failure is not silent here, which is what makes it recoverable rather than merely a near-miss: the reviewer noticed its reads no longer matched what it expected to be reviewing and fell back to `git show <pinned-sha>:<path>` reads, which are immune to a later checkout because they resolve a path against a fixed commit rather than the working tree.
A reviewer that does not notice -- one that trusts a plain file read over a long review -- would silently review a mix of two branches with no error at all.

- **Do:** brief every reviewer of a shared worktree with the exact commit SHA it is reviewing, and instruct it to read via `git show <sha>:<path>` (or an equivalent pinned read) rather than plain file reads, so a later checkout in the same directory cannot move its ground.
- **Do:** hold branch switches in a worktree until every dispatched reader of it has reported back, when a pinned-read briefing is not practical.
- **Don't:** treat a read-only subagent as immune to the orchestrator's own checkout churn -- read-only protects the tree from the agent, not the agent from the tree.
- **Don't:** assume a reviewer will notice and recover the way this one did;
  build the pinned read into the brief rather than relying on the reviewer to catch a moving target.

(Measured 2026-08-27, `Morrison-Lab/gha`: the orchestrating session ran `git checkout <other-branch>` in its own worktree to address a different PR's review finding while a dispatched read-only reviewer subagent was mid-review of the previous branch in that same directory.
The reviewer noticed the tree had changed mid-flight and fell back to `git show <pinned-sha>:<path>` reads to finish the round.)

**Second occurrence, 2026-09-09: the trigger is any write to the tree, not `git checkout`.**
Recorded in [`shared/workflow/adversarial-self-review.md`](../shared/workflow/adversarial-self-review.md), since the rule it yields binds the dispatcher rather than the worktree.

**Third occurrence, 2026-10-05: a peer *session* switched the primary checkout, and the commit landed on its branch.**
Two Claude desktop sessions shared `~/Documents/GitHub/lds` with no worktree for either, against AGENTS.md "Worktree isolation".
One session opened lds#411 from `claude/statquest-videos`.
The other then checked out `claude/geeksforgeeks-links`, its own PR stacked on #411, in that same directory.
When the first session came back to fix a review finding, it ran `git pull`, edited, committed and pushed without checking the branch.
The fix went onto the peer's branch, along with a merge of `main`, and the peer then found two commits in its tree that it hadn't made.
It did no harm only because the peer's branch was stacked on #411, so it would have received the same change anyway.
The recovery was to cherry-pick the commit onto the right branch from a fresh worktree, leave the peer's branch unrewritten, and tell the user.
In that session the ai-config plugin had not loaded (see `claude-code-settings.md`, "A plugin synced from claude.ai mid-session"), so none of the worktree hooks were active to catch it.

- **Do:** cut a worktree for your branch before your first edit, even in a checkout you expect to have to yourself.
- **Do:** when you did work in a shared checkout, run `git branch --show-current` immediately before every commit and push, and compare it with the PR's head branch.
- **Don't:** rewrite a peer's branch to undo a stray commit;
  copy the commit to your own branch and report it.

## An unisolated subagent's live edits get read by a dirty-tree check as YOUR uncommitted work

The rule to set `isolation` on every `Agent` call is stated in
[`CLAUDE.md`](../CLAUDE.md) and warned about by
[`hooks/flag-unassigned-worktree.py`](../hooks/flag-unassigned-worktree.py),
and its stated rationale is about agents organizing their own directories and
about the two directions of liveness misreading.
Neither names the consequence measured here, which is the one that can cause
damage rather than confusion.

A dispatched agent working in the session's **primary checkout** leaves its
in-flight edits in the tree the session's own tooling inspects.
A repo-wide dirty-tree check --- a `Stop` hook, a pre-push guard, a wrap-up
sweep --- cannot tell whose edits those are.
It reports uncommitted changes and prescribes the ordinary remedy: commit and
push them.

That remedy is correct for your own work and **actively harmful** for an
agent's.
The measured case: an adversarial reviewer was asked to confirm that each new
test fails when its corresponding fix is reverted, so it was doing exactly
that --- mutating the implementation --- when the `Stop` hook fired.
Committing and pushing on that instruction would have shipped the reverted fix
under a commit message claiming the opposite, and closed the issue with the
bug intact.

Three things make it hard to catch from the inside.
The hook's report is accurate: the tree *is* dirty.
The prescribed action is the one that is right almost every other time it
fires.
And the agent is behaving correctly --- running mutations is what it was asked
to do --- so nothing looks like a fault to investigate.

The tell is a diff you did not write.
Read it before acting on any dirty-tree report, and check
[`ListAgents`](../CLAUDE.md) for a live subagent before touching any path that
report flags:
a running agent's mutation must be left alone until it finishes and restores,
per this file's own "A quiet worktree is not evidence the session working it
has stopped".

- **Do:** read the actual diff on a dirty-tree report, rather than acting on
  the report's summary.
- **Do:** check for a live subagent before committing, reverting, or stashing
  anything you do not recognize.
- **Do:** decline the hook's instruction, and say why, when the uncommitted
  delta is another agent's scratch state.
- **Don't:** dispatch a write-capable agent into the primary checkout ---
  which is what puts its state where a whole-repo check will claim it.
- **Don't:** read "my own work is committed" as making a dirty tree safe to
  clear; the danger is the extra content, not the missing content.

(Measured 2026-08-30 on `Morrison-Lab/gha#755`.
The reviewer's mutation reverted `normalize_bullet_markers`'s fix --- one line
--- while the session's own three commits were already safe.
The hook fired on that single line.
The prior instance in [`CLAUDE.cases.md`](../CLAUDE.cases.md) records the same
unassigned-isolation slip with no harmful consequence available; this is the
consequence.)

## A read-only `cd` into a peer's worktree, or a REFUSED checkout, can arm `no-unshipped-commit.py`

Sibling to the "An unisolated subagent's live edits get read by a dirty-tree check as YOUR uncommitted work" section, same family (a repo scan drawing a conclusion from context that is not the session's own), different mechanism: `no-unshipped-commit.py` (unpushed commits, not uncommitted diffs) fired from inspecting a separate PEER worktree, not from working inside the primary one.

Measured 2026-09-04 on `ucdavis/hac.sap`: a session `cd`'d into a peer's worktree only to inspect it, exactly what [`CLAUDE.md`](../CLAUDE.md)'s "Subagent worktrees are assigned" section requires, and separately ran a `git checkout -B` that git refused (`fatal: ... already used by worktree`).
The hook then blocked `Stop`, reporting four of a live peer's unpushed commits (one a breaking `fix!:`) as this session's to push.

Filed as [ai-config#3272](https://github.com/Morrison-Lab/ai-config/issues/3272) (open; do not re-file).
Its own follow-up comment names the mechanism as it stood at filing time: a read-only visit and a failed checkout both registered as "touched."
**Do not cite that comment's function or variable names as current** --- `no-unshipped-commit.py` has since accumulated several unrelated attribution fixes per its own docstrings (ai-config#2422, #2737), so a name correct at filing time can already be stale;
re-derive from the live source before quoting internals, which is this entry's own near-miss on the first draft (an adversarial review caught fabricated names and a stale line range copied from the issue rather than re-checked against the code).
A re-read of the current `scan_transcript` found that a call containing only a `cd`/`checkout` with no `git commit` in it no longer contributes to the tracked branches or paths at all (the function's own docstring: "Visiting is not committing," ai-config#2422), so the plain read-only-`cd` trigger may already be closed.
Whether a *refused* checkout inside the same call as a real commit still registers (the command is read as text, with no exit-status check visible in that read) was not re-verified here.

Until the issue resolves, or its current state is re-checked:

- **Do:** inspect a peer worktree with `git -C <path>` reads (`status`, `log`, `rev-parse`), never a bare `cd`, as a general precaution regardless of this hook's current state.
- **Do:** re-read the hook's live source, not this entry or the issue comment, before asserting whether the bug still reproduces.
- **Don't:** comply with "push the branch" when the flagged worktree belongs to a peer confirmed live;
  publishing another session's unreviewed, possibly mid-amend commits is unsafe regardless of the trigger or whether the hook's report is accurate.

## An empty draft PR is not evidence that nothing was done

The "A quiet worktree is not evidence the session working it has stopped"
section is about whether you may **touch** a quiet worktree.
This is a step earlier: whether you should even **look**, and it can matter
even when the worktree's session has genuinely gone quiet.

`pr-on-claim` opens a draft PR from an empty commit at claim time (see
[`pr-on-claim`](../shared/workflow/pr-on-claim.md)), so a PR's own file and
line counts describe the branch **as last pushed**, not the branch as it
currently sits on disk.
Measured 2026-09-05 on `Morrison-Lab/ai-config#3168`: the PR showed 0 files
and 0 additions and had gone unupdated for 37 hours, which reads as
abandoned or not-yet-started.
Its branch's worktree, at a path outside any session's own scratchpad, held
**two unpushed commits totalling 366 insertions across 4 files** --- including
a security-relevant guard fix
(see the "An identity match with no id must poison rather than guess" section
of [`fail-fast`](../shared/principles/fail-fast.md)).
The owning session had exited without pushing.

So the forge's view of a PR and the working tree's view can diverge
completely, and the direction that matters is the dangerous one: real,
reviewed-or-not, security-relevant work can sit invisible to everyone reading
the PR, including a later session deciding whether that PR is safe to ignore
or safe to close.

The check that finds it costs two commands: `git worktree list` to find the
branch's worktree path, then `git log origin/<branch>..HEAD` and `git status
--short` run inside it.
An empty or stale-looking PR is a prompt to run that check, not a conclusion
that nothing is there.

- **Do:** run `git worktree list` and check the associated worktree's
  unpushed/uncommitted state before treating an empty or stale draft PR as
  abandoned, un-started, or safe to close.
- **Do:** treat a positive result from that check as the same magnitude of
  finding whether the PR looks empty or looks active --- the PR's own
  counters are the thing that was wrong, not a secondary signal.
- **Don't:** infer "nothing happened here" from a PR's file/line counts or
  its `updatedAt` alone; both describe the last push, not the branch.
- **Don't:** conflate this with the liveness question the "A quiet worktree
  is not evidence the session working it has stopped" section settles --- a worktree
  can hold real unpushed work whether or not the session that wrote it is
  still running, and this check is worth running either way.

## A delegated subagent shares the parent's working tree unless you isolate it, and isolation has a precondition

Two rules moved here from [`preferences.md`](preferences.md) at the 1250-line gate, kept in the bullet form they were written in.
They belong with the rest of this file: the first says the parent session is a colliding party in its own agent's worktree, and the second says the remedy both `gip` and `ultracode-merge-conflicts` prescribe can fail outright.

- **A delegated subagent runs in the parent session's working tree, so [`preferences.md`](preferences.md)'s "Use ONE worktree per branch/PR" rule governs your own agents, not only other sessions.**
  The remedy is already written down: [`gip`](../skills/gip/SKILL.md) says to
  give every subagent `isolation: "worktree"`, and
  [`ultracode-merge-conflicts`](../shared/workflow/ultracode-merge-conflicts.md)
  assumes the same parameter.
  Both frame the hazard as agents colliding with **each other** across a
  fan-out, though, so the rule reads as inapplicable when you launch exactly
  one agent and it has no siblings to collide with.
  It is not.
  The parent is a colliding party too, and a lone agent is fully exposed to the
  parent's own `git checkout` or cherry-pick in the shared checkout.
  An agent you launched also reads as part of your session rather than as a
  separate consumer of that checkout, which is why switching branches
  underneath it does not feel like switching branches out from under anybody.
  Nothing errors when you do.
  Every read the agent resolves through `HEAD` --- the working tree, the index,
  and `git show HEAD:<file>` alike --- silently becomes an answer about your
  branch instead of its own.
  The symptom is the expensive part: `git show HEAD:<file>` returns the
  pre-edit text, which is indistinguishable from the agent's own commit having
  been reverted, so it may redo finished work or report the work as lost, and
  both readings are wrong.
  Note what that command is **not**, because the obvious remedy does not fix
  it: `git show HEAD:<file>` already reads a committed blob and never touches
  the working tree, so switching from the tree to a commit changes nothing.
  What moved is the **ref**.
  `HEAD` follows the parent's `git checkout` or cherry-pick; a branch name does
  not.
  So name the branch --- `git show <its-branch>:<file>` and
  `git ls-remote origin <its-branch>` are unaffected by whatever `HEAD` now
  points at.
  - **Do:** pass `isolation: "worktree"` for a single delegated agent that will
    commit or change branches, not only for a fan-out of several.
  - **Do:** answer a suspected revert from the branch ref and the remote.
  - **Don't:** change branches in a checkout one of your own subagents is
    using, on the grounds that it is your session.
  - **Don't:** read a working tree that disagrees with a commit you just made
    as evidence the commit did not happen.
  (2026-07-31, ai-config: a subagent committing in `/home/user/ai-config` had
  the parent cherry-pick onto a new branch in the same checkout mid-run.
  The agent then read `git show HEAD:<file>` as its edits reverted, while its
  commit `8cc7ae3` in fact carried both files it had touched and its branch ref
  and `origin` both pointed at it.
  No `isolation` argument had been passed, which is the whole cause.)
- **That remedy has a precondition nobody states: `isolation: "worktree"`
  needs the *session's own cwd* to be inside a git repository, so it errors in
  a session whose cwd merely holds repos as subdirectories.**
  The Agent tool refuses with `Cannot create agent worktree: not in a git
  repository and no WorktreeCreate hooks are configured.`
  Both clauses of that message are separate preconditions, and a harness can
  fail the first while providing nothing to satisfy the second.
  The rule is not wrong, it is stated without its precondition, in both places
  a reader meets it: the "A delegated subagent runs in the parent session's
  working tree" bullet that precedes this one, and
  [`gip`](../skills/gip/SKILL.md)'s "give **every** subagent
  `isolation: "worktree"`".
  Read as written, each prescribes a parameter that errors here, which invites
  the reader to conclude isolation is unavailable and share the checkout after
  all -- the exact outcome that bullet exists to prevent.
  The explicit fallback gives identical isolation for two commands, so reach
  for it rather than standing down:
  `git -C <repo> fetch origin <default-branch>`, then
  `git -C <repo> worktree add --detach <path> origin/<default-branch>`.
  Resolve `<default-branch>` from the repo rather than assuming `main`, the way
  [`gip`](../skills/gip/SKILL.md)'s step 0 and [`ums`](../skills/ums/SKILL.md)
  both already do: hard-coding it dies with
  `fatal: invalid reference: origin/main` wherever the default is `master` or
  `develop`, which is precisely where a fallback is worth having.
  Each part of that pair is load-bearing, and the naive spelling
  `worktree add <path> <default-branch>` is wrong in more than one way at once.
  Use `git -C` rather than `cd`, because Bash's cwd persists across separate
  calls in a session, so a `cd` here silently carries into later ones.
  Name `origin/<default-branch>` rather than the bare branch, because a branch
  is meant to live in one worktree: `add <path> <default-branch>` refuses
  whenever that branch is checked out anywhere, which is this corpus's own
  session-start state, and which after the first subagent is every later one in
  a fan-out.
  Worse, that guard is not atomic, so a genuinely concurrent fan-out can slip
  several worktrees onto that one branch at once and lose the isolation with no
  error at all -- the loud refusal is the good outcome here.
  That same substitution fixes the stale-base trap in one stroke, since
  `fetch origin <default-branch>` advances the remote-tracking ref while
  leaving the local branch where it was.
  And prefer `--detach` over a plain `-b <slug>`, because creating a branch
  *that tracks* a remote ref writes upstream config under a `.git/config` lock
  that concurrent subagents lose races on; the agent cuts its own branch inside
  the worktree afterward, which is what its brief already tells it to do.
  - **Do:** create the worktree explicitly with
    `git -C <repo> worktree add --detach <path> origin/<default-branch>` when
    `isolation: "worktree"` errors, and brief the agent with that path.
  - **Do:** base it on `origin/<default-branch>`, which sidesteps the
    already-checked-out refusal and the stale local base at the same time.
  - **Don't:** name the bare branch -- sequentially that refuses from the
    second agent onward, and concurrently it can silently share one branch
    across several worktrees instead.
  - **Don't:** hard-code `main` in either command, which dies outright on a
    repo whose default branch is named anything else.
  - **Don't:** read the isolation error as "isolation is unavailable here" and
    let the agent share the parent's checkout.
  - **Don't:** infer that the session's cwd is a repository from the fact that
    the work is in one -- a cwd holding several repos satisfies neither clause.
  (2026-08-01, this session: `git rev-parse --show-toplevel` in the default cwd
  `/home/user` returns `fatal: not a git repository`, with `ai-config`, `gha`,
  `qbt`, `qwt`, `rpt`, and `workflows` one level below it, and no
  `settings.json` exists at `~/.claude/` or `/root/.claude/` -- so both named
  preconditions are independently false here.
  The error text is quoted from the parent session's own attempt; this agent
  has no Agent tool and did not re-run it.
  The stale-`main` half was hit directly: `git worktree add /tmp/wt-ums main`
  checked out `a30a2e1` while `origin/main` was five commits ahead at
  `d0994c2`.
  The command shape was then measured on git 2.43.0, five worktrees per run
  against a throwaway repo whose local `main` sat five commits behind
  `origin/main`.
  `add <path> main` scored 0/5 with `main` checked out and 1/5 with it free,
  the rest refusing with
  `fatal: 'main' is already used by worktree at ...`.
  Run **concurrently**, as a fan-out actually launches, that guard races: three
  or four worktrees landed on `main` at once in every one of six rounds, a state
  the sequential path refuses outright.
  Nothing errors, and the isolation is gone -- one worktree committed, the next
  immediately read `main` at that new commit and stacked on top of it, which is
  the collision the parameter exists to prevent.
  `add -b <slug> <path> origin/main`, the form review suggested, scored 5/5
  sequentially but failed in four of five concurrent rounds with
  `error: could not lock config file .git/config: File exists` beside
  `unable to write upstream branch configuration`.
  `--detach` and `-b <slug> --no-track` each scored 5/5 in all five concurrent
  rounds, and the full flow -- detach, `checkout -b`, commit, five at once --
  scored 5/5 in three more, every worktree based on `origin/main` rather than
  the stale local ref.
  Those runs all used a repo whose default branch is literally `main`, which is
  why they are written that way here and why they did not surface the
  hard-coding: measured separately against one whose default is `develop`,
  `fetch origin main` returns `fatal: couldn't find remote ref main` and
  `worktree add --detach <path> origin/main` returns
  `fatal: invalid reference: origin/main`, while both succeed against
  `origin/develop`.)

## A deliberately unisolated sidecar still needs its VERIFICATION routed out of the tree

The file's other sections treat non-isolation as the lapse, and the remedy they prescribe is the `isolation` parameter.
Some sidecars are correctly unisolated, though, and for those the parameter is the wrong answer rather than the forgotten one.
A UMS pass is the clearest case: its whole product is edits that must land in the parent's working tree so the parent can review and commit them, and a worktree would strand exactly what it was dispatched to produce.

The hazard does not go away with the isolation, so it has to be closed some other way.
Measured 2026-09-17, during PR [#3737](https://github.com/Morrison-Lab/ai-config/pull/3737): a UMS sidecar was briefed with an explicit list of three files not to touch, because the parent was editing them.
It respected the list for its *writing* and broke it for its *checking* -- to verify a mutation-testing claim in the brief, it removed a conjunct from one of those three files in place.
Nothing about that felt like editing the file: it was a temporary probe it intended to revert, which is a different act from authoring, and the brief's prohibition reads as being about authorship.

So say where the checking goes, not only what the writing may not touch.
The two need separate sentences because a "do not edit X" line is heard as a constraint on the deliverable.

- **Do:** brief a deliberately unisolated sidecar to copy anything it wants to mutate, run, or break into a new directory from `mktemp -d` first, and name that as a separate instruction from the do-not-touch list.
- **Do:** give a sidecar that only reads and runs repository files `isolation: "worktree"`, since nothing it makes has to land in the parent's tree.
- **Do:** before you restore a file with `git show HEAD:<path> > <path>`, run `git status --porcelain <path>` on it and look at the diff.
  The restore discards any uncommitted change in the file, and a clean status afterwards does not show that there was none.
- **Do:** say in the launch why isolation was declined, so the decision reads as made rather than forgotten (`flag-unassigned-worktree.py` asks for exactly this).
- **Don't:** copy into a fixed name such as `base` in the session scratchpad.
  Every agent in the session shares the scratchpad, and an earlier agent may have left that name pointing at the checkout.
  On 2026-09-17 `cp -r` reported 170 files as "the same file", and a write to the "copy" changed the checkout ([ai-config#3753](https://github.com/Morrison-Lab/ai-config/issues/3753)).
- **Don't:** read a do-not-touch list as covering a temporary probe -- the agent that wrote the probe did not, and it was not being careless.
- **Don't:** reach for `isolation: "worktree"` on a sidecar whose deliverable is edits to the parent's tree;
  that strands the deliverable to close a hazard a scratch copy closes for free.

**The same probe produced a second lesson, and it is the more expensive one.**
Having been stopped from mutating in place, the sidecar re-ran its check against a copy of the hook placed outside the checkout -- and reported a baseline of six pre-existing failures that do not exist.
This suite resolves paths relative to the hook it is handed, so a copy outside the tree fails cases that have nothing to do with the mutation.
Re-run in the checkout, `origin/main` passes 310 of 310.
The number was plausible, it was reported as repository state, and it would have become a filed issue had it not been re-derived.
A scratch copy is the right instrument only when it is a copy of the *tree*, not of the one file under test --- see [`verify-the-right-artifact`](../shared/workflow/verify-the-right-artifact.md).

- **Do:** re-derive a sidecar's headline measurement in the checkout before acting on it, especially a baseline it reports in passing.
- **Don't:** accept a count of pre-existing failures from a run whose working directory you did not establish.

**The scratchpad is shared by every agent in the session, so a leftover directory from an earlier sidecar can alias the checkout it was copied from.**

The rule above tells a deliberately unisolated sidecar to copy anything it wants to mutate into the scratchpad first, and that reads as achieving isolation.
It does not, when a sibling already owns the path it picks.

Measured 2026-09-17 in a project-thread session on `Morrison-Lab/ai-config`.
A sidecar created `<scratchpad>/base` at 19:38.
A later reviewer at 21:36 copied `hooks/` and `scripts/` into that same `base`, and `cp` reported **170 files** as "are the same file".
A redirect into what that reviewer believed was its own scratch copy wrote through into `hooks/test-no-push-without-self-review.py` in the live checkout.

The aliasing is invisible to the agent doing the copying --- `cp`'s own message is the only signal, and it scrolls past --- and it is absent on a session's first run, so the pattern passes until it doesn't.

- **Do:** prefer `isolation: "worktree"` on any `Agent` call that will copy or run repo files;
  it costs nothing for a read-only reviewer and removes the class.
- **Do:** use a freshly created uniquely-named directory (`mktemp -d`) when copying anyway, never a fixed `base` or `head`, and `cp -rL`.
- **Do:** check `git status --porcelain <path>` before repairing a clobbered file with `git show HEAD:<path> > <path>` --- that restore destroys uncommitted work, and "restored, status clean" is what it looks like either way.
- **Do:** verify the tree independently after any such incident (suite count, mutation discrimination, all expected content present) rather than trusting the repair's own report.
- **Don't:** read "I copied it to the scratchpad" as isolation --- the scratchpad is per session, not per agent.
- **Don't:** reuse a scratchpad subdirectory another agent created, however idle it looks.

(Filed as [ai-config#3753](https://github.com/Morrison-Lab/ai-config/issues/3753).
This is the same `mktemp -d`-per-run discipline [`hook-mutation-testing.md`](hook-mutation-testing.md) prescribes for mutation-testing a guard, arrived at from the opposite direction: there the hazard is two batteries corrupting one copy, here it is two agents sharing one path.)

## A fixer's "done" can leave its edits uncommitted

On [ai-config#3257](https://github.com/Morrison-Lab/ai-config/pull/3257) a sonnet fixer subagent reported done after a Monitor call with its edits still uncommitted in its worktree, so the parent ran the suite and committed them itself (2026-09-04).

- **Do:** run `git -C <worktree> status --short` and `git -C <worktree> log origin/<branch>..HEAD` before trusting a fixer's report.
- **Don't:** push or re-review a fixer's branch on the strength of its summary alone.
