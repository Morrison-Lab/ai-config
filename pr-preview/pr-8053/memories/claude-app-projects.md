# Claude app and Claude Projects: device access and thread state

What a session on the user's own computer through the Claude app can reach, how to run unattended work through a user-approved Terminal-side queue worker, and how to tell what a Claude Project thread is actually doing.
Split out of `tools.md` when a 2026-10-02 append crossed its 1250-line gate.

## macOS privacy blocks the Claude app from network volumes; a Terminal tab can read them

On the user's Mac, a render that reads a file from a mounted network share (for example the S-drive at `/Volumes/biostatistics`) fails when run from the Claude app, because macOS privacy controls (TCC) deny the app access to network volumes.
The same command succeeds from a Terminal tab, which the user has already granted access (measured 2026-10-01 on the abridge manuscript render).

- **Do:** run the command in a Terminal tab, or ask the user to, when a Claude-app session gets a permission error on `/Volumes/...`.
- **Don't:** conclude the share is unmounted or the file is missing from that error alone.
- **Don't:** suggest granting the Claude app Network Volumes or Full Disk Access to get around this block.

## Unattended work: a user-approved Terminal-side queue worker

When the work must run unattended (the user asleep, approval prompts piling up), a Terminal tab per run does not scale.
The alternative is a worker that the user approves and starts in Terminal.
Terminal already has the access, the Claude app feeds the worker jobs, and the worker stops at a set expiry time.
Starting the worker is the user's decision to delegate Terminal's access to the Claude app's session.
The delegation is one the macOS privacy controls did not grant, so the organization's policy must allow the delegation, and the delegation is the user's call, not the agent's.
The worker has:

- a queue folder the session writes job requests into;
- an allowlist of job types, such as "render this project's manuscript";
- a pinned commit SHA that the user sets, so the worker runs only that commit and never the working tree;
- an expiry time, after which the worker exits.

The job request carries no shell commands, but the code at the pinned commit can still run anything, for example through R's `system()`.
The worker rejects any job that names a path or a git ref, because the session can write the repository and a reviewed commit is only enforceable when the worker, not the job, picks the code.
A job-type allowlist limits job types, not code.
A render executes the document's own R code with Terminal's full access, so the user must review the code at the pinned commit before approving.
That SHA pins only the repository: R packages, input data, `.Rprofile`, and `renv` fetches sit outside it.
It also does not pin the clone's own git config, hooks and filter drivers, which can run code during a checkout,
so the worker should check out from a clean clone that it controls, outside any path the session can write.
Moving the pin to a new commit needs a fresh review of the code at that commit.
The worker's code, its configuration, and the pinned SHA must live where the Claude app cannot write, or the session could change what runs.
The worker is also not a data-egress control.
Limits on what the worker writes back (a status and exit code, and the project's normal rendered outputs, never logs or intermediate files that can echo restricted data) rest on the user's review of the code at the pinned commit, not on enforcement.
Even aggregate outputs, such as a manuscript of aggregate results, can contain small cells that identify individuals,
so the user's review also covers how the rendered outputs suppress small cells and which folders they are written to.

The abridge render worker under `~/Library/Application Support/abridge-render-queue/` on the user's Mac reportedly follows this pattern.
The Claude Project's coordinator session (the session that routes work to threads) reported it on 2026-10-02, and this repo has not verified it: its existence, the queue folder, and the properties above are reported, not observed.
In particular, the separation of the worker's code and configuration from the queue folder is not verified.
That coordinator session also described the S-drive as holding PHI on 2026-10-02.

- **Do:** before proposing the worker, confirm (or ask the user to confirm) that the organization's data and IT policy permits it;
  the user's approval does not waive that policy.
- **Do:** propose the queue worker when a per-app gate blocks the Claude app from a resource the user already reaches from Terminal, and unattended work would otherwise stall.
- **Do:** let the user review the code at the pinned commit before the worker starts.
- **Don't:** copy row-level records, or anything the project treats as protected health information, into a local cache the Claude app can read.
- **Don't:** write rendered outputs with unsuppressed small cells to a location the Claude app can read.
- **Don't:** offer Network Volumes or Full Disk Access as the alternative (see the first section's Don't).

## Claude Projects: confirm a thread's own session state before saying it is running

In a Claude Project, a "remote control session active" notice inside a thread can belong to the coordinator session rather than to that thread's own session.
On 2026-10-02 one was read as "the thread resumed" when the thread was actually parked, and the user was told work was running when it was not.
The user chatting from their Mac also does not mean Remote Control is serving the folder the thread needs.

- **Do:** check `rc_session_status` for that thread (running, connected, served) before reporting that a device thread is working.
- **Do:** say plainly when a claude.ai setting or UI path is not visible, rather than guessing a menu path;
  on 2026-10-01 there was no visible way to remove a Library context folder, and a guessed path would have sent the user looking for a control that did not exist.
- **Don't:** infer a thread's state from a notice that names no session.

## Claude Projects: an idle Remote Control session is parked after an hour, not lost

The Claude desktop app stops a Remote Control session that has had no activity for about an hour, and resumes it within seconds when the next message arrives.
This is the app's `idleSweep`, not a network, suspend or out-of-memory failure.
The one-hour limit comes from a server-side config, so no local setting changes it.
Measured 2026-11-14 on cf463-02 ([ai-config#5672](https://github.com/Morrison-Lab/ai-config/issues/5672)): the long-lived runner was parked 12 times between 2026-11-07 and 2026-11-14, each logged as `idle sweep: ... idle for` about 3,600,000 ms followed by `stopping session (idle)`, and each time the session came back with an `attached` line 2 to 8 s after it was re-admitted (usually after `redispatch requested`;
once, after the 2026-11-14 11:20 park, through `admitted (resume, activity poll)` with no `redispatch requested` line).
A desktop app restart stops sessions too, logged as `stopping session (quit)`.
The log is `~/.config/Claude/logs/remote-control.log` on the device.

- **Do:** send the message and expect a short cold start;
  report the session as parked, not as a dropped connection.
- **Do:** check that log for `stopping session (idle)` or `(quit)` before reporting a device session as lost.
- **Don't:** restart the runner or add a keep-alive ping to keep it warm;
  a ping every 50 minutes would add about 29 turns a day (decided 2026-11-14, ai-config#5672).

## Claude Projects: practices the coordinator and threads follow

Recorded from the Machine Learning course project (2026-10-12 to 2026-10-16, with later dated additions), where the user asked for each.

- **Link both the PR and its thread** whenever a message names a PR: the full PR URL, and the thread as `[title](#cmsg_...)`.
- **Broadcast to every open thread, not a remembered subset.**
  When asked to tell "all relevant threads" something, list every non-resolved thread, read each one's latest status (including threads bucketed "completed", which can be stalled on a blocked merge), and then choose recipients.
- **Apply a bulk action to every thread, resolved ones included.**
  This is wider than the broadcast rule above.
  For an action such as moving every thread to another model, enumerate with `list_threads` (every page, every state, resolved threads included, since the action applies to all of them, not only open ones), act on each, and re-list to confirm none was missed.
  When the user says "all", do all of them, and never ask "do you want me to switch all of them?"
  (2nd occurrence of the broadcast rule's remembered-subset miss, 2026-11-12: the coordinator messaged threads one at a time from memory, missed some, then asked;
  Ezra: "obviously yes; this shouldn't have been a question".)
- **Read a thread's model with `get_session`; never report it from memory.**
  Call it on every thread before saying which model one runs, and check for a capability before saying it is missing
  ([`check-thread-models`](../shared/workflow/check-thread-models.md), 2026-11-12).
- **Know ai-config's skills and commands by name.**
  A coordinator or thread may not have the plugin's skill list in context, so read the `skills/*/SKILL.md` and `commands/*.md` frontmatter in ai-config (or the project's memory index of them) before saying what a named skill or command does.
  Run a skill the user names, such as `ums`, without asking what it is
  (Ezra, 2026-11-12: "UMS is a skill in ai-config;
  you should know the names of all the skills and commands in ai-config").
- **A thread starts its own Remote Control sessions.**
  Where the user has granted a device, call `start_rc_session` yourself and never ask the user to start a session or run a terminal command.
  The call takes only a message the user typed in the same thread
  (seen 2026-11-11 on Morrison-Lab/rme#1460).
  It refuses a decision-card tap, a message the coordinator relayed, and a project-chat message.
  When a thread will need the device after the user approves, ask for a typed reply in the thread instead of a decision card,
  so the approval also serves as the message the session starts from.
  Before sending a device work that needs WWU CS hosts (cf463-01, cf463-02, the HTCondor heads), check which devices are serving with `list_devices`.
  On 2026-11-12 only the XPS was serving.
  It sat on a home network with no VPN and resolved no internal WWU CS name,
  so a rebuild of `lds-ci.sif` (Morrison-Lab/gha#1645) could not run from it.
  If no device on the WWU network is serving, say so and offer the routes, rather than brief a device that cannot reach the host.
  The auto-mode check treats a relayed approval the same way for other writes.
  On 2026-11-30 it refused `git push`, `condor_rm` and a bulk `rm` after the coordinator relayed Ezra's "do it now" from the project chat.
  Ask for the typed reply in the thread, or give the user the one-line command, rather than retrying.
- **Check other threads and open PRs before writing a fix.**
  Before implementing in a thread, run `list_threads` and list the target repository's open PRs touching the same files.
  On 2026-11-30 a thread committed a `condor-batch` cleanup fix locally while another thread's PR with the same fix
  (Morrison-Lab/gha#2246) was open, and it merged before the first thread could push.
  This is a case of [`dont-reinvent-wheel`](../shared/principles/dont-reinvent-wheel.md): our own in-flight work counts as an existing solution.
  2nd occurrence, 2026-12-23: a thread opened [ai-config#7145](https://github.com/Morrison-Lab/ai-config/pull/7145) and only then, from its reviewer, learned that [ai-config#7048](https://github.com/Morrison-Lab/ai-config/pull/7048), since closed unmerged, already proposed the same removal.
- **A cloud thread can lose every tool call when too many sessions run at once.**
  On 2026-12-23 each call, including the ones that post to the thread, failed in the ai-config plugin's hooks,
  which reported that the session's cloud environment could not start because too many chats, tasks, or sessions were running.
  **Do:** schedule a wake before a long wait, and once calls are refused, stop after a couple of tries,
  state the next step in the turn's final text, and retry when something wakes the thread.
  When a scheduled wake fired unread during the outage, set a new one.
  **Don't:** keep retrying inside the same turn, or ask the user to close sessions: the refusals ended by themselves within about an hour
  ([ai-config#7153](https://github.com/Morrison-Lab/ai-config/issues/7153)).
- **Transfer GitHub issues from a device session.**
  GitHub has no REST endpoint for an issue transfer: it needs the GraphQL `transferIssue` mutation,
  and cloud sessions are refused GraphQL.
  Run `gh issue transfer` on the user's device instead.
  On the user's device, the auto-mode check blocked it as an "External System Write" until the user typed approval in the thread.
  A transferred issue keeps its sub-issue link to a parent in the original repository (rme#1460, 69 issues, 2026-11-11).
- **Check a PR preview yourself.**
  Open the deployed preview in Playwright Chromium and confirm the change, rather than handing the check to the user.
  A local `file://` render can differ from the `https` preview.
- **Never merge over a gate that looks wrong.**
  When `check-pr-fully-clean.py` fails on what looks like a false positive, get the input corrected or fix the checker, rerun, and merge only on a pass.
  Run the checker before the merge call, since the merge hook only warns.
- **The coordinator redirects a tangential task away from an in-progress thread** (Ezra, 2026-10-19, ai-config#4629).
  When the user gives a thread that is mid-task an irrelevant or tangential ask, the coordinator intervenes:
  it sends the ask to a more appropriate existing thread, or starts a new one, and tells the user where it went.
  The busy thread does not take the ask on.
  The coordinator holds itself to the same rule:
  before it routes a task to an active thread, it checks that the task falls within that thread's PR scope, and otherwise uses a separate or new thread (Ezra, 2026-10-19).
- **A thread flags a tangential ask to the coordinator instead of starting it.**
  If the coordinator has not already redirected it, the thread sends the ask to the coordinator and keeps working on its own task.
  A thread questions an instruction that seems too tangential or irrelevant to its current work, whether it comes from the user or the coordinator:
  it asks whether the instruction belongs in this thread and suggests a separate one, and does not quietly do the instruction (Ezra, 2026-10-19).
  Questioning is not refusing: the user decides where the task goes.
  An explicit "switch to this" from the user is the exception, as in [`dont-get-sidetracked`](../shared/workflow/dont-get-sidetracked.md).

## Project threads run the account-synced ai-config copy

Measured 2026-11-21 ([#6004](https://github.com/Morrison-Lab/ai-config/issues/6004), [#6060](https://github.com/Morrison-Lab/ai-config/pull/6060)): a project thread's hooks came only from the claude.ai account-synced copy under `~/.claude/plugins/synced/`, which was then as fresh as the account's last manual Sync, on 2026-11-12.
The project's cloud environment had a Setup script older than the plugin-install step, so `ai-config@Morrison-Lab` was not installed.
The stale `guard-slide-major-tag.py` denied two gha `v3` slides that `main`'s guard allows, and both waited on Ezra.

The `update_environment` approval card cannot be approved from the Claude phone app ("This request can't be approved here.
Review it on your computer."), and the service rejected the call twice that night.
`hooks/refresh-synced-plugin-copy.py` then installed the marketplace plugin when it was missing and overwrote the synced copy at each cloud `SessionStart`.

It was removed on 2026-12-14 ([#6720](https://github.com/Morrison-Lab/ai-config/issues/6720)) as the strongest suspect after cloud project threads stopped starting: one had every tool call refused because it "could not use the list of hooks from its machine", and later ones ended every turn in milliseconds with no plugins loaded.
The platform's own check is not visible from a session, so the cause is suspected, not proven.
In the project-chat session's container, the coordinator saw the claude.ai plugin sync's `.meta.json`, `manifest.json`, `.last-complete-round` and `.staging` beside the synced copy, which the hook had just overwritten with 1990 files.
Thread containers are reused, so an overwrite can persist into later sessions on the same container.

Threads still failed after the removal merged at 19:30Z ([#6721](https://github.com/Morrison-Lab/ai-config/pull/6721)).
After `AI_CONFIG_NO_SYNCED_REFRESH=1` was set in the environment, threads started, but every tool call was still refused with the same "list of hooks" message.
At about 20:33Z Ezra replaced the environment's Setup field, which held a stale full paste of `cloud-setup.sh`, with a draft of the stub that [#6729](https://github.com/Morrison-Lab/ai-config/pull/6729) later merged at 21:25Z.
The thread that drove the fix compared that draft, as Ezra quoted it in the project thread, with the merged [`setup-stub.sh`](../references/cloud-setup/setup-stub.sh).
Only the header comment and one fallback message differed.
The draft itself is not kept in this repository.
A fresh thread ran tools at 20:41Z.
Editing the field may have built a fresh container.
The stub also uninstalls the marketplace copy when `claude` is on the path and the uninstall succeeds, so that only the synced copy should register hooks.
Hook registration was not inspected.
Whether `AI_CONFIG_NO_SYNCED_REFRESH=1` was still set at 20:41Z is not recorded.
What ended the outage is not known.
Candidates are a fresh container, the stub's uninstall of the marketplace copy, the `AI_CONFIG_NO_SYNCED_REFRESH=1` setting, a difference between the stale paste and current `cloud-setup.sh`, and a platform-side change.
As of 2026-12-14, the ai-config plugin card has no **Sync** button.
The card showed a greyed **Update** marked "On latest version", and nobody compared the synced copy's files with `main` that day ([#6726](https://github.com/Morrison-Lab/ai-config/issues/6726)).

The outage came back on 2026-12-15, and the stale synced copy was confirmed then.
The account-synced copy on the Mac desktop app (`rpm/plugin_01LAYPd6WaTiVtPjhJtJ3Nk7`) had a `manifest.json` entry of `updatedAt 2026-12-08T21:25Z`, and its `hooks/hooks.json` still registered `refresh-synced-plugin-copy.py`.
Removing the hook from `main` therefore did not reach the account copy.
In the cloud, the coordinator's own `SessionStart` reported that it had overwritten the synced copy (1994 files) and installed `ai-config@Morrison-Lab`, which undid the setup stub's uninstall.
At that time the "R with ai-config" environment had no environment variables, so `AI_CONFIG_NO_SYNCED_REFRESH` was not set.
Three cloud threads that were already running had every tool call refused with "can't load its hook settings".
The old hook exits at once when `AI_CONFIG_NO_SYNCED_REFRESH` is set or `CLAUDE_CODE_REMOTE` is not `true`.
`AI_CONFIG_NO_SYNCED_INSTALL` only stops its fallback install of `ai-config@Morrison-Lab`.
It does not stop the overwrite (read at [a46dd72](https://github.com/Morrison-Lab/ai-config/commit/a46dd72c8)).
Ezra was asked to set both variables in the environment, though only the first stops the overwrite.
At 19:57Z Ezra pressed **Update** on the plugin card, which was active this time.
A minute later the Mac's copy showed `updatedAt 2026-12-15T19:57:15Z`, the old script was gone, and its `hooks/hooks.json` was byte-identical to `main`'s.
The [#6752](https://github.com/Morrison-Lab/ai-config/issues/6752) transcripts show what the refusal was: the session's hook list was "more than a session takes".
One copy of ai-config's hooks loads, and two copies of them, from the synced copy and the reinstalled marketplace plugin, do not.

The rules for a stale account copy:

- **Do:** after a hook is removed from `main`, have Ezra press the plugin card's **Update** in claude.ai so that the account copy picks up the change.
- **Do:** keep `AI_CONFIG_NO_SYNCED_REFRESH=1` in cloud environments until every account copy's `manifest.json` `updatedAt` is later than 2026-12-14T19:30Z, when the hook left `main`.
  It is the only switch that stops the old hook, and `main` no longer reads it.
- **Do:** check the account copy's age from the Mac desktop app, under `~/Library/Application Support/Claude/local-agent-mode-sessions/*/*/rpm/manifest.json`, before blaming `main`.
- **Don't:** take a fix on `main` for a fix in project threads: they run the account copy, which changes only when it re-syncs.
- **Don't:** load ai-config's hooks from two sources in one session, since the combined list goes over the harness's hook limit.

The rules for hook denies and startup failures:

- **Do:** when a hook in a cloud thread denies something `main` would allow, re-run `main`'s copy of the hook on the same state before treating the deny as real.
- **Do:** when cloud threads cannot start or load hooks, ask Ezra to quote the environment's Setup field, since a session cannot read it.
  Compare the quote with the current [`setup-stub.sh`](../references/cloud-setup/setup-stub.sh), and give him the file to paste if they differ.
- **Do:** when the synced copy looks stale, report the stale file and its `main` counterpart on [#6726](https://github.com/Morrison-Lab/ai-config/issues/6726).
  What an ungreyed **Update** does to the synced copy is untested.
- **Don't:** report a cloud outage fixed because a fix merged or an environment variable changed.
  Confirm it with a fresh thread that runs a tool.
- **Don't:** write under `~/.claude/plugins/synced/` from any hook or script.
- **Don't:** retry a rejected `update_environment` call.

## Remote Control threads cannot read cloud thread transcripts

A thread running over Remote Control cannot read a cloud thread's transcript: `read_cloud_session` refuses because the app cannot confirm the user started the session (measured 2026-12-14, [#6720](https://github.com/Morrison-Lab/ai-config/issues/6720)).

- **Do:** diagnose a broken cloud thread from ai-config's history and from what the coordinator saw in its own container, or ask Ezra to open the thread on claude.ai.
- **Don't:** retry `read_cloud_session` from a Remote Control thread.

## Claude Projects: the merge guard cannot see a merge grant given in a thread

Measured 2026-11-23 on [mds#865](https://github.com/Morrison-Lab/mds/pull/865).
Ezra tapped "Merge it" on a decision card in the thread and then typed "mwr mds#865" there.
`hooks/no-unauthorized-merge.py` refused the merge three times.
It reads a grant only from a typed user record, or from a record with `promptSource=sdk` and `origin.kind=human`, and a project-thread wake is neither.
The auto-mode classifier also denied `enable-mwc`.
The gap is tracked in [ai-config#6096](https://github.com/Morrison-Lab/ai-config/issues/6096), filed 2026-11-24 once a retry was accepted.
`hooks/no-unnamed-repo-pr.py` has the same gap: it denied this entry's PR after Ezra said "daytb" to opening it, because his words reached the thread only as a coordinator relay citing them.
Ezra merged the PR himself with GitHub's Merge button.
A decision-card tap does satisfy `hooks/no-unnamed-repo-pr.py`.
On 2026-11-24 a thread configured only for lds ran UMS for its quota-retry lesson,
and the hook denied the resulting ai-config PR twice.
The PR, [ai-config#6111](https://github.com/Morrison-Lab/ai-config/pull/6111) (the `self-review-fallback.md` quota-retry rule), opened once Ezra tapped a card naming ai-config.
The hook denied the PR even though the coordinator's note said ai-config was configured and other threads were opening PRs there.

- **Do:** when a thread's configured repo is not ai-config, post a decision card naming ai-config before opening a UMS PR there.
- **Don't:** take "other threads open PRs there" as evidence that this thread can.
  Read the hook's denial instead.

A link-only `.qmd` PR, [mds#882](https://github.com/Morrison-Lab/mds/pull/882), merged from the same thread under the standing "hyperlink changes count as infra" grant.
The steps were:

1. Run `check-pr-fully-clean.py` on a `build-pr-payload.py` payload.
2. Post a PR comment that starts `Annotation dispositions for head <sha7>:`, and rerun the checker with `--annotations-read` set to the ids that `batch-read-annotations.py` printed.
   That comment also needs a `Should fail CI: <answer>` line ([`fully-clean`](../shared/workflow/fully-clean.md)).
3. Run five `command -v` probes, each as its own command.
4. Make one opencode curl attempt (the classifier denied it, which counts as the attempt), and post a waiver note on the PR.
5. Merge through MCP with `allow_merge` and `expectedHeadSha`.

- **Do:** when a content PR's merge grant arrives as a card tap or a typed "mwr" in a project thread, tell Ezra in one line that the guard cannot read thread grants, and ask him to press Merge on the PR.
- **Do:** merge a link-only or id-only PR from a thread through the steps above, after reading the diff to confirm that it changes only links or ids.
  A pull request that changes a page of the psw book is the exception: ask Ezra for that merge ([policy](../shared/workflow/strict-merge-policy.md)).
- **Don't:** retry the guarded merge, or route around it with `enable-mwc`, once the guard has refused a thread grant.

Correction, 2026-11-28: the guard refused [lds#3346](https://github.com/Morrison-Lab/lds/pull/3346), which only adds `#def-bart` links, and it needed Ezra's typed merge line.
Until [ai-config#6063](https://github.com/Morrison-Lab/ai-config/issues/6063), `no-unauthorized-merge.py` classified a PR by its paths alone, so no `chapters/` PR passed its infra grant;
mds#882 got through on the `allow_merge` override, not on the grant.
The guard now reads the diff and passes a hyperlink-only PR with its head SHA pinned, and it passes lds#3346 at `bedccb1`.
It compares line for line, so a link change that rewraps its lines still needs the diff read and an override, as an id-only PR does.

- **Do:** merge a hyperlink-only PR through `mcp__github__merge_pull_request` with `expectedHeadSha`, and no `allow_merge`.
- **Don't:** tell a thread that a link-only PR merges under the grant without checking that the guard's diff test passes it.

Measured 2026-11-29 on [sds#661](https://github.com/Morrison-Lab/sds/pull/661).
The guard's line-for-line test refused a link whose text held `$` math, because `visible_text` split out the math before unwrapping links.
[ai-config#6230](https://github.com/Morrison-Lab/ai-config/pull/6230) fixed it.
`claude plugin marketplace update Morrison-Lab` and `claude plugin update ai-config@Morrison-Lab` then installed the fix.
The thread that wrote the fix kept running the hooks it loaded at start ([#5603](https://github.com/Morrison-Lab/ai-config/issues/5603)), so its guard still refused the merge.
The hook reported that the installed snapshot's gates would have allowed it.
A new thread started by the coordinator loaded the fixed guard and merged sds#661 at `5a423b2`.

- **Do:** after a guard fix merges, update the plugin and ask the coordinator for a short new thread to do the blocked merge.
- **Don't:** retry the merge in the thread that loaded the old guard.

## Claude Projects: stacking a generator PR into a link-only PR makes the base a content PR

Measured 2026-11-25 on [lds#3179](https://github.com/Morrison-Lab/lds/pull/3179).
That PR changed only links, so the "hyperlink changes count as infra" grant covered it.
[lds#3180](https://github.com/Morrison-Lab/lds/pull/3180) was stacked on it and merged into its branch.
That PR changed `tools/make_lab_stubs.py`, a `pre-render` step whose output students download.
The base PR then carried a content generator, which `shared/workflow/strict-merge-policy.md` keeps out of infra, so its merge needed Ezra's word.
An adversarial subagent found no route around that.

- **Do:** merge a link-only or id-only PR on its own before a content PR stacked on it merges into its branch.
- **Don't:** merge a stacked content PR into an infra-grant PR's branch and then report the base as covered by the grant.

A project thread's hooks refused two other moves in the same pass:

- `git switch -c` in the main checkout of a repository that has other worktrees.
  The form that worked was `git worktree add -b <branch> <dir> origin/main`.
- A `post_message` that wrote `lds#3179` as plain text in its Stopping Point line.
  Every artifact mention needs its own link, that line included.

## The UMS-before-resolve hook cannot read a cloud project thread's transcript

In a Claude Project cloud thread, `transcript_path` holds no readable conversation, so `hooks/require-ums-before-resolve.py` cannot see whether UMS ran.
Until ai-config#6763 it allowed the resolve with no message, and a CSCI 201 thread resolved on 2026-12-15 with no UMS pass.
It now denies the first resolve per session and thread with a reminder.
The retry passes.

- **Do:** run `resolve` (an alias of `wrap-up`) or `ums` before `set_thread_resolved`, and end the last reply with a `UMS executed:` line.
- **Don't:** read a resolve that went through as proof that UMS ran.

## A project thread's own calls are recorded for hooks to read

A cloud project thread keeps no transcript on disk, so a hook that needs evidence from the turn found none.
[`hooks/record-project-calls.py`](../hooks/record-project-calls.py) now writes each prompt and each finished Bash or MCP call to a file that [`scripts/lib/call_ledger.py`](../scripts/lib/call_ledger.py) manages ([#6772](https://github.com/Morrison-Lab/ai-config/issues/6772)).
`UserPromptSubmit` fires in a project thread for the person's messages and for turns the harness starts (measured 2026-12-28).
Hooks that read the record include `no-unfetched-pr-state-claim.py` and `no-merge-list-without-conflict-check.py`.
`no-unrequested-sweep-in-brief.py` and `no-unrequested-sweep-pr.py` read it too, only to choose between a warning and silence ([#7768](https://github.com/Morrison-Lab/ai-config/issues/7768)).

- **Do:** take the path from `evidence_path(payload)` in a hook that asks which calls ran this turn, and print the missing-transcript notice when it returns `None`.
- **Do:** check that the evidence a hook wants reaches the record, before making the hook deny on it.
  A call that another hook or auto mode refused never finishes, so it is not there.
  `handoff-ask-needs-why.py` and `no-mwc-ask-for-infra-pr.py` look for such a refusal, so they still print the notice.
- **Don't:** read a merge grant or any other permission from the record, since the thread can write it.

## Attach a repository before calling it unwritable

A project thread's repository list is not a limit: `add_repo` attaches any repository the user can reach, with push access, and saves it to the project.
On 2026-12-15 a thread told Ezra that ai-config "isn't one of the repos this thread can write to".
He answered "false; never say this again".
`add_repo` then attached it at once (ai-config#6763).

- **Do:** call `list_repos` and `add_repo` (push access), then write, when a lesson or fix belongs in a repository the thread has not attached.
- **Don't:** tell the user a repository is unwritable, out of reach or not attached as a reason to skip the work, before `add_repo` has refused it.

## A cloud session's hook list has an unpublished cap; 335 entries loaded and 359 did not

Over the cap, a cloud session refuses every tool call, even the call that would report the failure, with "its machine's list of hooks can't be used: they are more than a session takes" ([#6752](https://github.com/Morrison-Lab/ai-config/issues/6752), 2026-12-15).
The container's local Claude Code binary (`CLAUDE_CODE_VERSION` 2.1.42, checked 2026-12-16) holds neither that text nor a hook limit, while the broken sessions reported `claude_code_version` 2.1.348-ccs.
So the cap is probably enforced on the cloud host, and its number cannot be read in a container.
Measured: one copy of `hooks/hooks.json` loads (334 entries and 340,978 bytes at 84aa9de, 2026-12-15).
Two copies, the account-synced copy plus a marketplace install, do not.
So the cap lies above one copy and at or below two, by entry count, by bytes, or both.
One copy can fail too: on 2026-12-27 a thread with no synced copy ran `claude plugin install ai-config@Morrison-Lab` by hand, with `hooks/hooks.json` at 361,869 bytes, and within about 12 minutes every call was refused, through two worker restarts ([#7648](https://github.com/Morrison-Lab/ai-config/issues/7648)).
A new thread fails the same way, so installing during a session is not needed for it.
On 2026-12-30 at 22:38 UTC a thread started in an environment whose Setup script installs only `ai-config@Morrison-Lab`, with no synced copy.
It got the "more than a session takes" warning before its first call, and every call was refused (`claude_code_version` 2.1.359-ccs, [#7648](https://github.com/Morrison-Lab/ai-config/issues/7648)).
`hooks/hooks.json` then had 359 entries and 294,211 bytes, fewer bytes than the 342,216 that loaded on 2026-12-16 with 335 entries.
So a small file is not enough, and the number of entries is the best explanation: a limit above 335 and below 359, unless the host lowered its cap in between.
So `MAX_ENTRIES` (335) and `MAX_BYTES` are both the largest measured to load.
Since [#2406](https://github.com/Morrison-Lab/ai-config/issues/2406) the `PreToolUse` hooks are in `hooks/run-all.json` behind one entry, which cut `hooks/hooks.json` from 359 entries to 111.
On 2026-12-31 the same test passed with 112 entries and 79,268 bytes (1f43007): tools and hooks ran in the new thread at 03:46 UTC, and again at 07:43 UTC after its worker restarted ([#7648](https://github.com/Morrison-Lab/ai-config/issues/7648)).
So one marketplace copy loaded at that length in the one thread tested, and the exact limit is still unknown.
`scripts/check-hook-budget.py` fails `validate` when `hooks/hooks.json` goes over its `MAX_ENTRIES` or `MAX_BYTES`.
It guards ai-config's own list only, keeping it near the size known to load, so it cannot prove that the combined list of every source fits.

Each source of a second copy needs its own guard:

- the stale synced `refresh-synced-plugin-copy.py` (removed in #6721; the account copy must be **Update**d);
- an install left in a container's user state (`refresh-stale-plugin-pin-cloud.py` uninstalls it, #6759);
- a repository's own SessionStart hook that installs the plugin, such as lds's `.claude/hooks/ai-config-skills.sh`, which runs in a single-repository lds session.

- **Do:** make room by registering fewer entries (merge PreToolUse matchers, retire superseded hooks), since moving text to `hooks/hook-notes.json` cuts only bytes, and raise the budget only with evidence that a larger list loads after a worker restart.
- **Don't:** install `ai-config@Morrison-Lab` by hand in a running cloud thread: it can end the thread.
- **Don't:** install `ai-config@Morrison-Lab` from any hook or script when `~/.claude/plugins/synced/*/ai-config/hooks/hooks.json` exists.
