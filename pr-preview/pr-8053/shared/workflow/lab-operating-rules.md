# Lab operating rules (Ezra, 2026-10-23)

These rules came out of the coordinator's work with Ezra.
Each was kept only in project memory until [ai-config#4698](https://github.com/Morrison-Lab/ai-config/issues/4698), where Ezra asked that everything learned be recorded in a repo.
Where a condition can be detected, a hook enforces the rule, and this fragment is the reason the hook exists.
The rest are prose because no condition in the transcript can decide them.

## Merging

- A bare `mwc`, or plain words such as "merge when ready", is the merge grant for every ready PR in the thread's scope.
  Never ask Ezra to name PR numbers ("don't make me name each one").
  Enforced by `hooks/no-numbered-merge-word-ask.py` and `hooks/remind-plain-english-merge-word.py`.
- Never offer him a merge button or a manual step, and never ask him to paste, append, or hand-add text into a file.
  Ask his permission to do the step yourself (a decision card, an approval prompt, or a permission rule you ask to add), then run it.
  Hand him a command to type only for a secret or credential (Ezra, 2026-10-29, ai-config#4842: "don't make me do anything myself unless there's absolutely no other way;
  instead, ask me for permission to do it for me").
  This replaces the 2026-10-26 fallback of giving him one command that runs an idempotent script.
  Enforced by `hooks/no-manual-step-ask.py`, which denies a reply that tells him to type or run a shell command, unless the reply names a secret, token, password or credential.
- An `mwc <repo> <pr>` line, with or without a SHA, carries to a later head that only merged main, and `scripts/check-mwc-carry.py` decides that (see [`mwc`](../../skills/mwc/SKILL.md#an-mwc-carries-to-a-new-head-only-for-a-named-pr)).
  Never ask Ezra for a new line because a main merge moved the SHA.
  In a copy block, give only `mwc <repo> <pr>`, never the head SHA or title that `scripts/mwc-batch.py` prints beside it.
- CI-caller PRs land in batches (Ezra, 2026-11-19, a project decision card answered "Both", ai-config#5967).
  A CI-caller PR is an infra PR that changes a file under `.github/workflows/`, such as a repo's new caller of a gha check.
  Its merge can make every waiting PR in that repository merge main, because a new check never ran on their heads.
  So the runner merges clean CI-caller PRs together, once per `scripts/mwc-batch.py` sweep, never one at a time as each turns clean.
  In that sweep it first merges every content PR in that repository that already holds an mwc line and is fully clean;
  it never holds the batch for a line not yet given.
  After the batch, a waiting PR merges main only if the checker now refuses its head as stale or it conflicts, once, in one pass ([`batch-merge-and-resolve`](batch-merge-and-resolve.md)).
  A PR that is only behind by content merges on its current head: routine main merges are denied in every repository (Ezra, 2026-11-20, [ai-config#5988](https://github.com/Morrison-Lab/ai-config/issues/5988), [`sync-with-main`](sync-with-main.md)).
  `scripts/mwc-batch.py` lists CI-caller PRs as their own group, so the batch is visible in its report.
  - **Do:** hold a clean CI-caller PR until the runner's next sweep, and merge the batch after the repository's mwc-approved content PRs.
  - **Don't:** merge CI-caller PRs one by one, each forcing another main-merge round on every waiting PR.

## Deliverables and approvals

- Ask every multiple-choice question on a decision card (`request_decision`), never as a plain-text option list: "start now or file?", "which option?", lettered or numbered options (Ezra, 2026-11-18, ai-config#5826: "anytime you ask me a multiple choice question, can you use a multiple choice card?").
  This holds for every agent, coordinator and thread alike.
  A request to approve a step is such a question too, also when it is worded as a statement (Ezra, 2026-11-19: "where's the card").
  The one exception is a line that he must type for the auto-mode classifier, covered further down this list.
  Ask for that line directly ("Type this line to let me push:"), with none of the wordings below.
  A card's question and options show Markdown as typed, so name a PR in plain words there and put its link in `context`.
  The fixed merge card in [`ask-for-manual-approval`](ask-for-manual-approval.md) is different: it needs the whole pull URL in the question.
  - **Do:** post the card with "Approve the runner change?" and the options "Approve" and "Leave it".
  - **Don't:** write "I need you to approve X", "this would need your OK" or "your call: A or B" in a message.
  Enforced by `hooks/no-plain-text-choice.py`; an open-ended question with no fixed answers stays plain text.
- Keep an unanswered decision card last in its thread.
  A card moves when anything is posted after it.
  Ezra has tapped the wrong option because of that (2026-11-19): "sometimes a card moves while I'm clicking and I click the wrong choice".
  To post after a card, withdraw it with `close_decision`, make the post, then post the card again as the turn's last thread-visible call.
  His words: "if you want to post something after a card, delete the card and repost it last".
  Withdraw and re-post a card at most once, because each new card notifies him:
  a thread posted one card three times in a few minutes while chat hooks refused its status message (2026-12-04, ai-config#6487).
  **Do:** send the message and checklist update first, get them through every chat hook, and post the card last.
  **Don't:** update the checklist or reply under a card still waiting for an answer, or re-post a card a second time to fit a later message under it.
  Enforced by `hooks/no-post-under-open-card.py` (ai-config#5969);
  the reviewer layer is "Posts under an unanswered decision card" in [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md).
- Reprint a decision card or link to it whenever a message names it (Ezra, 2026-12-24: "always reprint cards or link to them").
  A card posted hours ago is far up the thread, so "my card in this thread" sends him searching for it.
  To reprint, withdraw the old card with `close_decision` and post it again last.
  To link, use the message form, `[the label card](#cmsg_<thread id>/cmsg_<card id>)`, since a link to the thread alone does not open the card.
  **Do:** answer "what's waiting on me?" by reprinting each open card.
  **Don't:** write "Tap my card in this thread" with no link.
  Enforced by `hooks/no-unlinked-card-mention.py`;
  the reviewer layer is "Items Ezra must act on without a link" in [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#items-ezra-must-act-on-without-a-link).
- An ask for a deliverable (for example "post the key") authorizes its whole follow-through, including re-uploads and replacements of the same item.
  Never ask again for each step.
  Enforced by `hooks/no-stepwise-approval-ask.py` (ai-config#4726).
- Never ask Ezra to send a grant he already gave a second time (Ezra, 2026-12-17: "always just give it to me directly").
  **Do:** act on his message, or attach it by id for the session that must act.
  **Don't:** write "send your merge grant again, worded as before".
  A merge line that names a new head's SHA is a new grant, not a repeat.
  Enforced by `hooks/no-stepwise-approval-ask.py` (ai-config#6881);
  the reviewer layer is "Grants asked for twice" in [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#grants-asked-for-twice).
- Decide reversible choices yourself, as `daytb` does.
  Ask only for a merge (plain `mwc`) and for an irreversible student-facing change.
- A decision-card tap is Ezra's word for the act the card named: its question, the option he chose and that option's consequence.
  So is a coordinator relay whose `<cited author="user">` entry is his card answer.
  Never ask him to type that act again ("sweep", "open the PR in X") after he tapped it (Ezra, 2026-11-18: "you're asking for too much work from me", ai-config#5839).
  The PR hooks read verified taps through `scripts/lib/card_answer.py`;
  a merge still needs his typed `mwc`, and card text never counts as one.
  A tap satisfies those hooks but not the auto-mode classifier of a Remote Control session, which sees the tap only as a relayed note.
  - **Do:** when that classifier, and not a hook, refuses a step on Ezra's device and [`ask-for-manual-approval`](ask-for-manual-approval.md) leaves only an ask, skip the card.
    Ask once for the typed line that names the step, in a fenced block.
  - **Don't:** post a card for such a step and then ask for the typed line as well.
    On 2026-12-04 the classifier refused a write on a lab host again after he tapped "Write the drop-ins", so he acted twice for one decision ([ai-config#6502](https://github.com/Morrison-Lab/ai-config/issues/6502)).
- When a thread is blocked only because its session predates a hook fix (a hook reaches only sessions started after the merge, from the synced plugin snapshot), restart the work in a fresh thread session instead of asking Ezra to type the old hook's word.
  The coordinator does the restart, with the blocked thread's state in the new brief.
  Collect every typed ask that is still unavoidable (a classifier line, an `mwc` line) into one post, in one fenced block, rather than one post per thread.
  Prose only: no hook can see whether another session's hooks are stale.

  - **Do:** hand the blocked work to a fresh session, which loads the fixed hook (the "Merge clean infra PRs (fresh)" runner replaced the old one on 2026-12-01 after [ai-config#6261](https://github.com/Morrison-Lab/ai-config/pull/6261) merged).
  - **Don't:** set the hook's override variable, such as `ALLOW_BASH_OVER_MCP`, to get past the old hook in the stale session.

- Any approval ask is one line that covers the entire remaining job.
- One approval ask per message.
  A bare "yes" covers only the primary ask, and any use of a credential or key (ssh key, token, secret) is its own single-question ask (Ezra, 2026-11-02, ai-config#4875).
  Enforced by `hooks/no-bundled-approval-ask.py`.
- Give every line Ezra must type or paste in a fenced code block of its own, never only in inline code, quotes or plain text, in every project and thread, the coordinator's project chat included: merge words (`mwc <repo> <pr>` or `mwc <repo> <pr> <sha>`, `merge 95 and 96`), classifier-clearing lines (`approve push of ...`, `approve editing ...`), `retry <repo>#<n>`, `merge anyway <pr>` and commands.
  The Claude app shows a copy button only on a fenced block (Ezra, 2026-11-15: "always give me the line with a copy button", ai-config#5667;
  restated the same day as "always give me lines in copy blocks" after a coordinator post asked for "merge 95 and 96" inline, ai-config#5685).
  A merge line that Ezra pastes back with its fence still grants, when the whole message is merge lines ([`mwc`](../../skills/mwc/SKILL.md), ai-config#7958).
  Enforced by `hooks/no-unfenced-typed-line-ask.py`, and checked by [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#typed-lines-without-a-copy-button).
- Routine pushed scripts (Canvas upload and replace, CI_RUNNER and variable scripts) are allow-listed in the user-level settings on the Mac and cf463-02, so the classifier does not demand typed phrases.
  Merge commands are never allow-listed.
  Ezra, 2026-10-25: "stop making me give so many manual orders".
- When a Remote Control step writes to an outside system or a secret store and is not allow-listed, ask Ezra once, in the thread that starts the session, for a message that names the action.
  A choice relayed from another thread did not satisfy the session's classifier, and his own message naming the action did (2026-11-11, [ai-config#5434](https://github.com/Morrison-Lab/ai-config/issues/5434)).

## Built output

- Reuse the CI-built PDF or HTML instead of rendering locally.
  Download it from the repo's `gh-pages` branch or the published site (for example an mlg exam under `solution/Exams/`).
  Canvas uploads always use the CI-built PDF.
  Render locally only when the source changed and CI has not built it yet.
  Enforced by `hooks/warn-local-render-when-ci-built.py` (a warning, ai-config#4724).
  Ezra, 2026-10-25: "isn't it already rendered in mlg ... remember that going forward".
- For a timed release to students, set the date in Canvas itself (a file's or assignment's "available from" date), not a scheduled task in the Claude desktop app.
  Such a scheduled task only fires while that app is open, and it only reminds.
  Canvas releases the item by itself, and students see the same date.
  Ezra, 2026-11-03, after a Midterm 2 practice-exam reminder was scheduled: "why not set the publication date in canvas?"

## Sources

- Never answer from memory when a source can be checked.
  Check it and cite what you read (Ezra, 2026-11-04, ai-config#4957).
  See [`check-sources-over-recall`](check-sources-over-recall.md).
  Enforced by `hooks/no-answer-from-recall.py`.
- Never decide a changing condition (quota, availability, runner state) from a note.
  Probe it live in the turn that acts on it, and date every note about one (Ezra, 2026-11-06, ai-config#5018).
  See [`live-state-over-notes`](live-state-over-notes.md).
  Enforced by `hooks/no-waiver-without-live-probe.py`.

## A pending check is never a person's step

A running, queued or cancelled check is never a step for a person
([ai-config#7988](https://github.com/Morrison-Lab/ai-config/issues/7988)).
A session that waits on CI under a merge grant keeps the wait itself,
as the "Never make Ezra the trigger" bullet under Remote Control requires:

- Read each job's state, and compare its age with recent run times of the same workflow and with that workflow's `timeout-minutes`.
- Restart a run on the PR's current head that timed out, or that was cancelled by accident with no newer run in its place.
  [`cancel-superseded`](../../skills/cancel-superseded/SKILL.md) says which cancelled runs to leave alone.
- Keep a wake armed under the [loop limits](persistent-pr-loop.md#cap-every-unattended-loop-when-you-arm-it),
  or rely on Auto-fix where that file says to.
  `send_later` warns against endless check-ins, and a pending check is still a good reason for another one.
- Merge once the PR is [fully clean](fully-clean.md), under the grant already given,
  or hand it to the project's runner thread where that thread owns merges.

A pending check alone gives the person nothing to do.
Reports that other rules require, such as a loop reaching its limit, still go to them,
as do decisions and guard refusals, with the exact refusal quoted.

On 2027-01-01 a cloud thread on lds#4507 scheduled a check-in marked "last attempt",
then asked Ezra to press the merge button once the preview build finished, while Ezra was away.

- **Do:** write "the preview build is still running, so I check again at 08:22 PT and merge when it is green".
- **Don't:** schedule a "last attempt" and ask the person to merge when the build finishes.

## Remote Control

- Never ask Ezra to type "go" in a Remote Control session.
  Start a fresh session on an already approved environment with the brief as its opening task.
  Enforced by `hooks/no-manual-step-ask.py`.
- Never make Ezra the trigger for your own next step ("tell me when to re-check", "say when and I'll merge").
  Schedule the re-check with `send_later` or rely on the PR-activity subscription, fix failures, and merge under a given `mwc` when a PR is fully clean (ai-config#4955).
  Enforced by `hooks/no-manual-step-ask.py`.
- Never ask Ezra to start or run Remote Control, or `claude remote-control`.
  He has given standing permission to start it yourself on cf463-02 and the XPS
  (2026-10-15, [`fetch-untrusted-files`](fetch-untrusted-files.md)).
  Ezra, 2026-10-29: "you can run remote control yourself", "you should have known that".
  Call `start_remote_control`; ask only for a prompt the box itself raises or for cf463-02 sudo.
  Enforced by `hooks/no-ask-to-start-rc.py` on hearthbot replies, thread messages and forge comments.
- Give a running Remote Control session new work by calling `start_remote_control` again with the full brief in `instructions`.
  It reports the same running session and delivers the brief, while `send_message` to that session is refused.
  Never ask Ezra to type or relay text to the session (ai-config#6864).
  Enforced by `hooks/no-manual-step-ask.py`.
  - **Do:** call `start_remote_control` again, then say what you asked the session to do.
  - **Don't:** "Please paste this into the Remote Control session."
- A failed start ("device did not pick up") is retried once before anything is reported.
- Never say something could not be opened from the cloud: open it from one of Ezra's computers instead (Ezra, 2026-12-04: "never say you can't open something from the cloud;
  always use one of my computers instead").
  Start a Remote Control session on cf463-02, the Mac or the XPS, read it there, and report which computer read it.
  Enforced by `hooks/no-cloud-unreachable-excuse.py` on hearthbot replies, the send_message relay, and forge comments, PR and issue bodies.
  A host blocked by the session's own network policy comes first: request access to it ([`standing-habits-from-ezra`](standing-habits-from-ezra.md#request-access-to-a-blocked-host);
  Ezra, 2026-12-10: "always request domain access"), and use another computer only when the site's own server refuses the page.
- When GitHub refuses a step from the cloud (a 403 on a ruleset, Pages or repository-settings call) or the step needs Ezra's own credentials, run it on his computer through Remote Control instead of handing it to him
  (Ezra, 2026-12-17: "do it for me, using local if needed", then "remember this option").
  Start the session yourself on the Mac or another approved computer, with a brief that names the exact call, its target and the read-back to report.
  Hand him the settings steps only after Remote Control is unavailable on every computer or he declines the approval card, and say which.
  First use: the annotation-gate rulesets of ai-config#5408, whose cloud PUT got 403.
  Enforced by `hooks/no-settings-handoff-after-403.py` on hearthbot replies and relays.
  - **Do:** "The cloud call got 403, so I made the change with `gh` on your Mac and read it back."
  - **Don't:** "The ruleset PUT is refused here, so please add the check in Settings, Rules."
- When one computer is unavailable, try another before reporting a blocker (Ezra, 2026-12-04: "when one computer is unavailable try another").
  "Unavailable" means offline, asleep, not serving, failing to pick up after the retry above, unable to reach the host the work needs, or missing a tool or credential the work needs.
  "Computer" means any machine that can run the step: a Remote Control device (the Mac, the XPS, cf463-01, cf463-02), a cloud session, a runner in another pool, or another cluster head.
  List the candidates live (`list_devices`, `list_start_targets`, the runner list), start the work on the next one that can do the step, and say which computer you moved to and why.
  Report a blocker only after every candidate has been tried, and name each one with its result.
  `hooks/no-single-computer-blocker.py` denies a project post that parks work on one computer and names no other.
  `hooks/handoff-ask-needs-why.py` denies a reply or relay that calls a computer unreachable when nothing this turn looked ([ai-config#4918](https://github.com/Morrison-Lab/ai-config/issues/4918)).
- When the computer the step needs serves no Remote Control folder, reach it through a device thread before asking Ezra anything
  (Ezra, 2026-12-09: "remember this solution in the future ... and try it before bothering me").
  `start_remote_control` with a folder on that computer does not start there: the app starts the session on a computer that does serve one
  (three starts named a folder in the Mac home directory and ran on the lab box, 2026-12-08 and 2026-12-09, CSCI 201 project).
  A thread asks the coordinator with `message_coordinator` to start a new thread on that computer's device id in `remote_control` mode, with the full brief and Ezra's messages attached;
  the coordinator does it directly.
  The device id is in the coordinator's device list even when `list_devices` in the thread shows no folder for it.
  Ask Ezra to turn on Remote Control or add a folder only after that device thread has failed, and say what it returned.
- Check where a started session runs before you trust it: the status wake names its `environment_id`, and `list_devices` maps that to a computer.
  If it is not the computer the brief named, stop it before it changes anything and take the device-thread route above.
  Put a guard in the brief too: have it run `uname -a` and `hostname` first, and stop and report if it is on the wrong computer.
- Say in every brief that could start on a cluster head (login) node what to do there: submit the work to the queue, or, if it has to be interactive, get a session on a compute node, and run nothing else on the node itself
  (Ezra, 2026-12-23: "don't compute on cluster login nodes", "or better, submit jobs to the queue").
  Any `/home/` folder counts, since `csci-lab-head` shares its paths with the cf463 desktops, and so does a start with no folder.
  If the session lands on a head and the work belongs on another computer, stop it and start it there.
  Enforced by `hooks/flag-rc-device-mismatch.py`.
  - **Do:** "If this computer is a head node, put the steps in a script and `condor_submit` it."
  - **Don't:** "Clone the repo and run the checks", with nothing about a head node.
- Update the ai-config plugin on Ezra's computers yourself;
  never hand him the command (Ezra, 2026-12-08: "always do that instead of asking me to", [ai-config#6565](https://github.com/Morrison-Lab/ai-config/issues/6565)).
  After an ai-config change merges that a session on his computers needs, list his devices live (`list_devices`) and start Remote Control on each one you may start it on (the computers the standing permission above names, and any other computer whose folder he has already approved).
  Have each session run `claude plugin marketplace update Morrison-Lab` then `claude plugin update ai-config@Morrison-Lab`.
  That updates the user-scope install only.
  Have each session also read `~/.claude/plugins/installed_plugins.json` and, for every project-scope ai-config entry, run `claude plugin update ai-config@Morrison-Lab --scope project` from its `projectPath`:
  inside that repository a project-scope copy is the one that loads, and on 2026-12-09 the Mac's user scope was current while ten project copies were two to four months old.
  Report which computers you updated and the pin each now holds.
  A computer that serves no approved folder goes through the device-thread route above first.
  One that still cannot be reached falls under the rule above: name it and what it returned, and say that it still runs the old pin.
  Never give him the update command for it.
  Enforced by `hooks/no-plugin-update-handoff.py` on hearthbot replies and relays.
  - **Do:** "Updated the plugin on the lab box (now ce0ddcd);
    the laptop serves no Remote Control folder, so I updated it from a thread started on its device (now ce0ddcd too)."
  - **Don't:** "The plugin is updated on one of your two computers;
    run the update command on the other."
- Update every pin on a computer, not only the user-scope one (Ezra, 2026-12-09: "fix it for me", "and make sure it can't happen again").
  A repo whose `.claude/settings.json` enables the plugin gets a project-scope install per clone, which a session there loads when its record comes before the user one,
  and `claude plugin update` moves only the scope it is given, from the folder it runs in.
  Run `python3 scripts/update-plugin-pins.py` from the plugin root: it updates the marketplace, then each pin from its own `projectPath` with `--scope project`, and reports folders that no longer exist without deleting them.
  `warn-stale-plugin-pin.py` lists stale pins in other folders at every session start, and `scripts/wire-user-config.py` and `scripts/wire-repo-config.py` set `autoUpdate: true` on the Morrison-Lab marketplace entry, since Claude Code leaves third-party marketplaces off by default.
- When the named computer serves no Remote Control folder, never start Remote Control anyway: the server falls back to a computer that does, usually cf463-02 (Ezra, 2026-12-09: "remember this solution in the future ... and try it before bothering me").
  Ask the coordinator to start a thread on that computer's device id (`start_thread` with `computer=<device_id>` and no device argument) and work from that thread, without asking Ezra.
  That link gives the thread folder access, computer use and a shell in a Linux VM on the computer, but not the computer's own `claude` CLI or `~/.claude`, so a step that needs those (a plugin update) still needs a Remote Control folder on it:
  ask Ezra once, in one line, to add one under Settings, Claude Code, Remote Control, after the computer-linked route has been tried.
  `hooks/flag-rc-device-mismatch.py` denies a start whose folder belongs to a different computer than the brief names, and flags an answer that names only other computers.
  To reach a cluster computer from the Mac, name it as the ssh destination ("ssh to" and its name), and the hook does not count it as the starting computer.
  - **Do:** "The Mac serves no Remote Control folder, so I asked for a thread linked to it and am working there."
  - **Don't:** call `start_remote_control` with a `/Users/...` folder for the Mac and report the update done after it starts on cf463-02.

## Denied steps

- A denied push or tool call: retry once unchanged.
  Never route the change through another session.
  A dispatched subagent, on a classifier denial, reports the refused command and its stated reason to its caller, and never switches permission modes itself;
  other sessions follow [`ask-for-manual-approval`](ask-for-manual-approval.md).
  Device consent cards are a security boundary, so use environments already approved.
  Not hookable: a denial is not visible to a hook after the fact.
- When you ask Ezra to do a step that was yours to do, such as pressing merge after a classifier blocked yours, the ask says why no other way works and lists every way you tried, each with its result
  (Ezra, 2026-11-21: "when you ask me to do something you were supposed to do yourself, you must tell me why no other way would work", then "and tell me all the ways you tried").
  Try the other routes first: retry the denied step once unchanged, use another tool or API, start a fresh session, or fix the check that blocked you.
  A decision card is too short for both, so post them in a message in the same turn.
  This holds for a thread and for the coordinator.
  Enforced by `hooks/handoff-ask-needs-why.py` ([ai-config#6068](https://github.com/Morrison-Lab/ai-config/issues/6068)).
- A claim that a step cannot be done ("no other way to commit", "can't push") names every alternative you checked, each with its result, in a reply and in a relay to the coordinator or a thread.
  A claim about committing or pushing names the GitHub API tools (`mcp__github__push_files`, `create_or_update_file`) among them, since they commit without local git
  (Ezra, 2026-11-22: "why not use tools to commit", then "dont bs me", after the coordinator relayed that a thread had "no other way to commit").
  If a checked route works, use it instead of making the claim.
- Before any claim reaches Ezra that his input is needed (a decision card, a hand-off, "waiting on your approval"), launch a separate subagent briefed to refute it adversarially by finding a route that does not need him.
  Send the claim only if it finds none, and say what it checked.
  The coordinator runs its own check before relaying a thread's claim
  (Ezra, 2026-11-22: "you must adversarially check every claim that my input is needed").
  The same night's false claims were "no other way to commit", when the GitHub API tools could commit, and "waiting on your approval", when the thread was not stuck.
  Enforced by `hooks/handoff-ask-needs-why.py`, which reads the turn for a subagent whose brief asks for that refutation ([ai-config#6075](https://github.com/Morrison-Lab/ai-config/issues/6075)).
  The turn runs from the person's own last message: a wake the person did not trigger, such as a thread's reply or a subagent's handback, does not end it.
  So in a coordinator one check can cover hours of later claims.
  Run a fresh check for each new claim, since the hook can only tell that some check ran.
  If the auto-mode classifier denies the check and its one unchanged retry, send the claim saying that the adversarial check was denied ([ai-config#6370](https://github.com/Morrison-Lab/ai-config/issues/6370)).
  In a message to a thread or the coordinator, "you" is that Claude, so a hand-off there is not a claim of Ezra's input.
  The hook also fires on a status line such as "which needs your merge once its preview renders", even for a content PR whose merge is Ezra's by standing rule.
  In a status list, give the PR's own state ("preview still rendering"), and make the ask only once the work is ready and the refutation has run (Morrison-Lab/lds#3188, 2026-11-25).

## Questions and decisions

- Ask Ezra one question at a time, never a list.
  Not yet hookable: tracked in [ai-config#4698](https://github.com/Morrison-Lab/ai-config/issues/4698).
- When Ezra says `daytb`, take the coordinator's recommendation.
  It never covers merges.
  Covered by the `daytb` skill.

## Resolving threads

- Before resolving a thread because its work or open question moved to another thread, post one line in it saying why, with a link to the thread that took the work over, as you would when closing an issue as a duplicate.
  A thread resolved without a word looks like a dropped question.
  Ezra, 2026-11-12, after a coordinator resolved a thread that still held an open question: "should the coordinator post a message in the resolved thread explaining why it was resolved, like we would do when we close an issue as a duplicate?"
  ([ai-config#5572](https://github.com/Morrison-Lab/ai-config/issues/5572)).
  Not yet hookable: a thread session cannot see the coordinator's resolve and post tools, so a deny hook on a resolve with no pointer posted waits on checking them (follow-up in ai-config#5572).

## Actions budget

- Public repos run Actions for free.
  On private repos, rerun only a PR that is about to merge, and never run mass syncs.
- Confirm a billing failure from the check-run annotations before reporting it.
  A job that fails in about two seconds is usually billing, not code.
  Not hookable: it depends on a live GitHub state.
- **Never wait for hosted minutes.**
  Once a billing refusal is confirmed, move the job in the same turn (Ezra, 2026-12-25: "never wait for github minutes", [ai-config#7500](https://github.com/Morrison-Lab/ai-config/issues/7500)).
  `hooks/no-wait-for-hosted-minutes.py` denies a post, or a reminder an agent sets for itself, that says to wait.
  - **Do:** send R checks, tests and renders to the WWU cluster through gha's [`condor-batch`](https://github.com/Morrison-Lab/gha/blob/main/.github/actions/condor-batch/action.yml) action.
  - **Do:** in a private repository, run small API jobs and AI reviews on `private-runner`.
  - **Do:** make a macOS or Windows job manual (`workflow_dispatch`), so it blocks no pull request.
  - **Don't:** report work as "waiting for minutes", or schedule a reminder for the billing reset.
  - **Don't:** leave a required check that only a hosted machine can satisfy.

## Recording what is learned

- Facts Ezra pastes (emails, permissions, grants) go into a repo or library file in the same turn.
  A fact left only in chat is lost.
- A turn that writes project memory must also reach a repo: a hook, check or fragment, a filed issue or PR, a `Mechanism: <url>` line, or `memory only: <reason>`.
  Enforced by `hooks/no-memory-only-learning.py`.
- A procedure that worked goes into at least one skill in the same turn, not only memory or a fragment ([`write-know-how-into-skills`](write-know-how-into-skills.md)).
  A `memory only: <reason>` line does not excuse a procedure.
  Its hook is not built yet; [ai-config#6435](https://github.com/Morrison-Lab/ai-config/issues/6435) tracks it.
- Every correction Ezra makes becomes a hook or failing check.
  Enforced by `hooks/no-user-correction-without-mechanism.py`.

## Asking for a merge word

- Ask for `mwc` only once the whole stack is ready: green on every head (all checks, paged) with a clean review of each head.
  Post that as one line when it is true, not before.
  Not hookable: readiness depends on live GitHub state.
- When the question is whether to merge a content PR, give the typed merge line in the same turn as the card, in a fenced block in a message before it.
  A tap is not merge permission, so a card alone makes him act twice, as on Morrison-Lab/lds#3710 (2026-12-04, [ai-config#6517](https://github.com/Morrison-Lab/ai-config/issues/6517)).
  - **Do:** give the `mwr` line when the open item is a review finding you rebutted, since the checker refuses that merge under `mwc`.
  - **Don't:** write a card option that says he will type the merge line afterwards.
