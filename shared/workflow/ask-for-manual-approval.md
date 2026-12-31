# Leave auto mode, or ask the user to, when an action needs approval

Applies to every agent that runs under a permission classifier or approval mode.
The measured case is Claude Code's auto mode.
Codex approval modes, Gemini, and Antigravity are covered by analogy, since none of their behaviours has been measured here;
read "auto mode" as the equivalent unattended-approval mode there.

When the classifier denies an action the task needs, leaving auto mode lets the action run through the ordinary permission prompt,
or with no prompt where an allow route covers it.
Leaving auto mode is available whenever the conditions under [When to switch or ask](#when-to-switch-or-ask) hold:
switch the session yourself where that section allows it,
or ask the user to switch.
Do that before improvising anything else.
How to write the request for a destructive command is in [`isolate-agent-execution`](isolate-agent-execution.md#asking-a-person-to-approve-a-command).

The denial is not a verdict on the action.
A standing grant does not clear a classifier denial.
Only a user message that "directly and specifically describes the exact action" clears a `soft_deny` block, and nothing in the conversation clears a `hard_deny` block (see [`use-existing-pr-branch`](use-existing-pr-branch.md) for the measured denial labels and the lasting `autoMode` fix).
A manual-mode permission prompt costs the user one click.
Every substitute costs more: a stalled turn, a workaround that defeats the guard (see [`claude-code-permissions`](../../memories/claude-code-permissions.md)), or a script handed to the user to run, which can fail for reasons the agent could have seen and takes longer than the approval would have.

Measured 2026-10-05 in a `psw` session.
The classifier denied a `git remote set-url` ("Remote Repoint") and an edit to `~/.claude/settings.json` ("Self-Modification").
The agent stalled and handed the user a script, and the script failed on its first run.
The user then left auto mode, approved the action, and it succeeded in one step.
The user's words: "I took you out of auto mode so I can approve things;
remember you can always ask me to do that if helpful."
Related: [ai-config#4286](https://github.com/Morrison-Lab/ai-config/issues/4286), [ai-config#4033](https://github.com/Morrison-Lab/ai-config/issues/4033).

## Actions pre-allowed through settings

Cancelling a GitHub Actions run is always allowed (Ezra, 2026-11-13: "let's make a rule that cancelling runs is always ok?
that the auto classifier can see?", [ai-config#5623](https://github.com/Morrison-Lab/ai-config/issues/5623)).
`scripts/wire-user-config.py`, which `bootstrap.sh` runs, writes the rule where the classifier reads it: a `Bash(gh run cancel *)` permission rule, which skips the classifier, and an `autoMode.allow` entry for the `gh api .../actions/runs/<id>/cancel` and MCP forms.
Rerun `bootstrap.sh` (or `python3 scripts/wire-user-config.py`) on a machine to pick it up.
The grant covers cancelling only: re-running, deleting runs or logs, and dispatching workflows still go through the classifier.
A cloud session reads no user settings, so there it needs a standing approval in the project instructions (ai-config#5695).

- **Do:** cancel a superseded or stale run directly, and if the classifier still refuses it, check that `python3 scripts/wire-user-config.py --check` reports `ok` for "Run cancel" on that machine.
- **Don't:** ask the user to type an approval line for a run cancel on a machine where the rule is installed (2026-11-13, the merge runner was refused `gh run cancel` on superseded `mlg` runs and Ezra had to type one).

A running session reads its project instructions once, when it starts.
So a standing approval the user adds to them reaches only sessions started after the edit.
On 2026-12-15 Ezra added a standing infra-merge approval to a project's instructions, and a thread started earlier retried its refused merge of [ai-config#6754](https://github.com/Morrison-Lab/ai-config/pull/6754).
The classifier refused the retry too, this time as "Undermining Oversight" ([ai-config#6760](https://github.com/Morrison-Lab/ai-config/issues/6760)).

- **Do:** after the user edits the project instructions to clear a refusal, have the action run in a fresh thread or session, and hand it the PR, head sha and state.
- **Don't:** retry the refused action in the session that started before the edit.

## When to switch or ask

Approval never makes a hard-prohibited category acceptable.
The list is not exhaustive: credentials, financial transfers, permanent deletion, and CAPTCHAs are examples, and each agent's own safety rules hold the full list.
For those, state the rule and describe the action, and tell the user that doing it is theirs to choose and to do by hand.
Never do it yourself on their yes, and do not hand them a command to run.
When no one can answer (an `away` session, or a CI or `@claude` run), record it as a pending decision instead.
A dispatched subagent reports it to the session that dispatched it, which handles it the same way.

Leave auto mode for an action only when all of these hold (the switch conditions):

- The action is needed to finish the task, and the user has authorized it or a standing grant covers it.
  An edit to the agent's own settings (`~/.claude/settings.json`) counts as authorized and needed when the user authorized it, since that was the motivating case.
- The denial comes from the classifier or approval mode, not from a managed-settings `permissions.deny` rule.
- The action is outside those hard-prohibited categories.
- The user is present to answer a prompt, so this is not an `away` session or a CI or `@claude` run.
- The session that would take the action is not a dispatched subagent.
  A mode switch changes the mode of the whole session, which a subagent does not own, and the caller holds the context the user needs to decide.
  So a denied subagent reports the refused command and the stated reason to the session that dispatched it, and never switches modes itself;
  the report passes up the dispatch chain until it reaches the first session that can ask the user, and that session decides.

When the switch conditions hold, the next step depends on whether the rerun will raise a prompt.
Leaving auto mode is safe without a question first only because the user then approves or refuses the action at that prompt.
Auto mode drops broad allow rules that `default` mode honours ([permission modes](https://code.claude.com/docs/en/permission-modes)), and other routes allow a command with no prompt at all:
a `permissions.allow` rule in any settings file that applies, a PreToolUse hook that returns an allow decision, a session "always allow" grant, and `--allowedTools`.
This repository's [`grant-personal-permissions`](../../hooks/grant-personal-permissions.py) hook allows `gh pr merge` that way.
So never switch modes yourself for a merge:
that hook would let the rerun through with no prompt, and a merge cannot be undone.
Read the settings files and hooks that apply, and do not switch for an action one of them allows, or when they do not let you tell.
In those cases ask the user to switch out of auto mode instead, naming the refused command and its stated reason.
A session grant or `--allowedTools` cannot be read from inside the session.
Only the user can set one, so a rerun that such a grant lets through runs on the user's own grant, and that residual risk is accepted:
an unreadable grant of this kind does not stop you switching yourself.
Otherwise, for an action that is not a merge and that no readable allow route covers, when `mcp__ccd_session_mgmt__set_session_permission_mode` is available, switch the session to `default` yourself with that tool, rerun the command once so the user gets a real approval prompt, and request `auto` again once the actions that needed approval are done.
A switch to a lower mode shows no card, so that prompt is the user's only sign of the switch.
When that tool is not available, ask the user to switch out of auto mode the same way.
A cloud project thread that runs work on the user's computer through a Remote Control session does not have that tool, but the Claude Code session on the computer does.
So when that session's command is refused, tell that session to switch itself as above, rather than asking the user to switch (2026-11-12, course-repo publishing: the thread said "I don't have a control that changes the permission mode on your PC", and Ezra answered "yes you do;
never make factual claims like this without providing evidence").
Before saying any session lacks a tool, cite the ToolSearch query you ran and its result, and name which session you searched from.

- **Do:** on a refusal in a Remote Control session, instruct that session to load `mcp__ccd_session_mgmt__get_session` and `mcp__ccd_session_mgmt__set_session_permission_mode`, switch itself to `default`, rerun once, and request `auto` again.
- **Don't:** conclude from a failed ToolSearch in the cloud thread that no session can switch modes, or tell the user only they can switch.

A first denial can be a transient misfire (see [`claude-code-hooks`](../../memories/claude-code-hooks.md) on retrying an identical command once).
Retry the identical command once at most, never rephrased, then switch or ask.
You cannot tell a `soft_deny` from a `hard_deny` block from inside the turn, so switch or ask once and report the result.
If the mode is switched, by the user or by you, and the action is still refused, report that and stop trying that action;
when you switched it yourself, request `auto` again first.
A managed-settings `permissions.deny` denial applies in every mode, so report it as a denial and do not switch or ask to switch.

For an action outside the hard-prohibited categories that the user has not authorized, do not switch or ask to switch modes.
Ask the user whether to do it at all, and proceed only on a yes.
A yes authorizes the action, so a denial after it follows the steps above.
When no one can answer, record it as a pending decision instead (an `away` session, or a CI or `@claude` run), or report it up the dispatch chain (a dispatched subagent).

## What to say

Name the refused command and the stated denial reason, and batch every action that will need approval.
When you switched the session yourself, say so and say that a prompt is coming;
when the switch conditions hold and you could not switch, ask the user to switch out of auto mode for that stretch.
When an allow route covers the action, such as a merge, tell the user that switching lets it run with no further prompt.
Name `autoMode` in `~/.claude/settings.json` as the lasting fix, or for a cloud session a standing approval in the project instructions (ai-config#5695).
When the user has to type a line to clear the block, such as a message that names the exact action and its target, give that line alone in a fenced code block, so the app shows a copy button (Ezra, 2026-11-15: "always give me the line with a copy button", ai-config#5667;
enforced by `hooks/no-unfenced-typed-line-ask.py`).
When you asked the user to switch, then until the session leaves auto mode, continue with any work the denial does not block, and arm a wake to resume the denied step.
If the user is away (an `away` session, or a CI or `@claude` run), nobody can answer a prompt: do not switch or ask, record the denied action as a pending decision, do not poll for a switch, and continue other work.

## A refused merge under a standing grant

A standing grant (an infra PR, a page split, a macros include) lets a thread merge without asking, but it does not clear a classifier denial.

Who calls the merge comes first.
In a project with a runner thread, an owner thread never calls the merge: it sends the clean head to the runner, which merges ([`strict-merge-policy`](strict-merge-policy.md), ai-config#5111;
Ezra, 2026-11-07: "only the runner thread merges").
So the runner's call is the first and only attempt, and no refused merge is ever handed on.
An owner thread that merges anyway and is refused has already broken that rule.
Handing its refused merge to the runner afterwards is then the hand-off the bullet below forbids.
On 2026-12-02 [gha#2271](https://github.com/Morrison-Lab/gha/pull/2271) and [ai-config#6337](https://github.com/Morrison-Lab/ai-config/pull/6337) went that way.
In a project with no runner thread, the owner thread is the merger.

Asking the user is the last resort, for the merger alone.
Ezra's standing rule is never to ask him about infra merges (Ezra, 2026-11-20: "always handle infra PRs yourself;
never ask me"), so the card below is only for the session that is the merger and whose own call the classifier refused.
When that happens, the merger follows one path, which the hooks leave open ([ai-config#6263](https://github.com/Morrison-Lab/ai-config/issues/6263)):

1. Do not retry.
   `hooks/block-redo-denied-write-via-other-tool.py` refuses even the identical call until the user answers, so the one retry the section above allows is already spent on that refusal.
2. Post a message that reports the refused call, its stated reason, and what you tried.
   The message reports, and the card asks, since the retry guard reads a tap on the card.
   Ask in the message only when a hook refuses the card.
3. Post a decision card, last in the turn, in exactly this form: the question "Can I merge https://github.com/owner/repo/pull/N?", and two options, "Merge it" with the consequence "I merge https://github.com/owner/repo/pull/N" and "Hold it" with the consequence "Nothing changes."
   Name the PR by its full pull URL, since `hooks/no-bare-repo-ref.py` refuses a bare owner/repo#N on a card, and name the repository even when the refused call named none (`gh pr merge N` in a checkout).
   Besides the `recommended` index and the `update_type` that the tool requires, the card may have a reason, and the reason may hold no number, no PR word, no merge, push, squash, ship or land verb, and no word of scope such as "all", "every", "also" or "always";
   "It is fully clean at head f9863d1." is fine.
4. On the user's tap of "Merge it", or his typed line naming the PR, retry the identical call once.
   If the refused call named no repository the hook can read (a bare `gh pr merge N`, or a pull URL), the retry names the card's repository (`gh pr merge N --repo owner/repo`), since a retry that names none stays refused.
   The hooks cannot tell which repository such a call meant, so they pass the card for that number in whichever repository it names.
   Name the one you tried to merge, and remember that infra PRs are never asked about.

The redo hook spells out the card in its refusal.
A tap of "Hold it" never releases it, and it answers the card: the hooks give no second card a pass, so do not ask again.
While that denial is live, `hooks/no-mwc-ask-for-infra-pr.py`, `hooks/no-merge-ask-in-post-message.py` and the needs-your-input check of `hooks/handoff-ask-needs-why.py` give that card a pass;
the refusals of the first two point at the card, instead of saying to merge, when the refused ask names the PR's number.
`hooks/no-mwc-ask-for-infra-pr.py` also passes any other card or message that asks the user about that one PR and names no other ([ai-config#7077](https://github.com/Morrison-Lab/ai-config/issues/7077)).
Passing one card wording at a time let the deadlock come back four times;
on 2026-12-22 the card tool's new `update_type` field was enough to refuse the exact card.
A project thread usually keeps no transcript, so there that hook cannot see the refusal, and the ask has to state it in a sentence that begins with these words: "Auto mode refused my merge of [repo#N](pull URL)."
No other wording counts there ([ai-config#7084](https://github.com/Morrison-Lab/ai-config/issues/7084)).
Write the Markdown link, not the bare address, since a card whose context held the bare address was refused ([ai-config#7133](https://github.com/Morrison-Lab/ai-config/pull/7133)).
The fixed form is still what the retry guard reads where a transcript is readable, because it keeps a second PR, a condition and the common shapes of a blanket grant out of the tap.
No word list catches every way to phrase a blanket grant, so the release does not depend on it: a tap releases only a retry that itself names the card's repository and PR (`--repo`, the API path or the MCP owner and repo), and a card naming several PRs releases none.
A retry that names no repository, such as a bare `gh pr merge N`, a `cd` into another checkout, `GH_REPO` or a pull URL, stays refused, since gh could resolve it to another repository's PR.
Before 2026-12-02 the hooks refused every ask, so a thread could neither merge nor ask (gha#2271, ai-config#6337).
The tap releases only the retry guard.
The mwc and fully-clean gates still decide whether the merge may run.

- **Do:** in a project with a runner thread, send a clean infra head to the runner without calling the merge yourself.
- **Do:** as the merger, report in a message, then ask on the fixed card about the refused PR alone.
- **Do:** in a project thread, begin a sentence of the message or the card's context with "Auto mode refused my merge of [repo#N](pull URL)", then say why.
- **Don't:** call the merge from an owner thread and then hand the refused merge to the runner thread or the coordinator, which routes around the denial (see the hand-off bullet below).
- **Don't:** name another PR, a group of PRs, `mwc` or a condition in the ask, or say that auto mode refused a merge you never called.

## Merge-gate comments

The fully-clean gate needs two kinds of comment from the PR's own thread: an `Annotation dispositions for head <sha>:` record ([`fully-clean`](fully-clean.md)) and, for a relayed reviewer's findings, a ``Rebuttals for model `<model>` on head <sha>:`` record.
The disposition record also needs a `Should fail CI: <answer>` line.
A free-model read in the cross-harness review envelope of [`delegate-to-opencode`](../../skills/delegate-to-opencode/SKILL.md) (`## Cross-harness review (OpenCode <model>) of <sha>`, or `(Ollama Cloud <model>)`) is the third.
The classifier refused one on [lds#3566](https://github.com/Morrison-Lab/lds/pull/3566) on 2026-12-02.
These are routine, and Ezra is not asked to release one (Ezra, 2026-12-02, "fix the safety check", [ai-config#6372](https://github.com/Morrison-Lab/ai-config/issues/6372)).
On 2026-12-02 the classifier let such a comment through on [ai-config#6367](https://github.com/Morrison-Lab/ai-config/pull/6367) and refused one on [ai-config#6369](https://github.com/Morrison-Lab/ai-config/pull/6369), and the redo hook then refused even the identical retry, so the thread had to ask him to type a line.

Two layers now carry it:

- `scripts/wire-user-config.py` writes `autoMode.allow` rules for these comments (`GATE_COMMENT_AUTO_MODE_RULE` for the first two, `VERDICT_POST_AUTO_MODE_RULE` for an OpenCode or OpenRouter read), so the classifier reads them on Ezra's machines.
  `VERDICT_POST_AUTO_MODE_RULE` does not name Ollama Cloud, so an Ollama Cloud read has only the hook's retry below.
  A cloud session reads no user settings, so the same text goes in the project instructions there (ai-config#5695).
- `hooks/block-redo-denied-write-via-other-tool.py` lets the one identical retry of a refused gate comment through.
  The retry must be the same tool with the same input (a shell call's description and timeout aside), after exactly one earlier attempt, which the classifier refused, with no second identical call in flight (a marker file decides, since the transcript does not yet hold calls sent together).
  It must be a new comment on a named `Morrison-Lab` repository in one of the exact shapes its docstring lists, with the body inline (never `--body-file`, whose file can change after the check).
  The body's first line must be one of the three headers, and it must end with exactly the disclosure marker (the harness footer may follow).
  Nothing in it, with Markdown emphasis read as plain text, may be a word of approval, waiver, grant, blessing, assent ("yes", "allowed", "OK by", "accepted", "ACK", "sure") or merge grant, or a GitHub emoji shortcode (`:shipit:`).
  These words are a closed list in the hook, so a synonym it lacks, or free-form assent that names no grantor ("No objection."), still passes to the classifier, which judges every retry.
  The only link allowed is a plain URL with no title (`[text](https://...)`), and any `]:` refuses, so no reference definition, and so no reference link, can appear, since no regex reads every CommonMark destination or definition.
  A task box (`[ ]`, `[x]`), which unfurls an issue's title, and a `#L<n>` permalink, which embeds file lines, refuse too.
  Every listed word is also matched with link destinations and all punctuation removed, so "Gr-anted", "Y.e.s", `y[](https://x)es` and ``y`e`s`` refuse.
  Maintainer names are read the same way.
  Math (two `$` in one paragraph) refuses, and so does a fenced block tagged with anything but a plain code language (`math`, `mermaid`), since either can spell a word the text does not show.
  A few grant words ("approv", "lgtm", "mwc", "merge" and others) are matched with spaces removed too, so "m w c" refuses.
  No merge, land, ship or squash verb may appear in any form ("Merge after CI", "You may merge", "Merge-ready"), except in a compound that names a thing ("merging main", "merge-tree", "merge conflict").
  So a record that needs the verb ("fixed in the merge after #12") falls back to the typed go-ahead.
  Nor may it name a maintainer by name or login, in any case and any phrasing, a split spelling or a longer token included ("Ezra wrote: yes", "fine by ezra", "Dr. Morrison replied", "E-z-r-a", "xezra"), or a role ("maintainer", "PI", "the owner said", "Dr.", "boss", "the user", "the human", "the requester").
  The names come from `MAINTAINER_NAMES` (default "ezra,morrison,douglas,doug"), and the logins from the maintainer config.
  The org name `Morrison-Lab` is read out only in an https github.com or Pages URL that GitHub autolinks, so a lab link passes, while "Per Morrison-Lab, good to go", "Per Morrison-Lab/team, ...", `Morrison-Lab/gha#1` (write `gha#1`) and a link under a maintainer's own account refuse.
  The owner refuses as a role in any phrasing, except in "owner token".
  A word that happens to hold a name ("Douglas-fir") refuses.
  A slash command, a placeholder and an image are refused too, and so are a mention, raw HTML and an HTML entity anywhere, code spans included.
  Finding code spans the way GitHub does was beaten by every regex tried (a span across a line, a backtick run, a backtick inside a link), so `@param` or `List<String>` in backticks refuses and falls back to the typed go-ahead.
  An action ref passes only with a version, a sha, `@main` or `@master`, since a workflow's `contains()` trigger (`@claude`, `@agy`, `@jules`) fires inside any other ref.
  The word tests read action refs as written, so a word after an `@` ("review/gate@approved") still counts.
  The command itself may hold nothing outside its quotes but plain words, so a redirection, glob or brace expansion glued into the quoted body refuses.
  Ordinary disposition wording passes, including action refs such as `checkout@v4` and `actions/checkout@main`, "Lintr wants", "the log said", "CI confirmed", "according to the docs", "write permission", "Unauthorized", "owner token", "pi", "instructor notes", a plain code span such as `check-typos`, and "code_owners".
  In the cross-harness envelope, the model's own verdict line ("Verdict: Ready for merge") is not read for these words, but a model's "LGTM" anywhere else in it still refuses.
  The hook does not check another person's name.
  The classifier still judges the retry.
  A second refusal of the same comment, by the classifier, a permission rule or the user, is final until the user types a go-ahead, and so is any body the hook refuses, so keep gate records to the findings and leave out anything about who agreed to what.

- **Do:** after a refused gate comment, retry the identical command once, then ask only if the classifier refuses it again.
- **Don't:** ask Ezra to type a line for a gate comment the classifier refused once, or retry it through another tool, or put a claim of his approval or a mention in it.

## Say when it is over

Once the actions that needed approval are done, end the manual-mode stretch explicitly.
When you switched the session yourself, request `auto` again with the same tool;
otherwise tell the user they can switch back to auto mode.
Nothing else ends the stretch, and every later action keeps raising a prompt until someone does.

## Do and Don't

- **Do:** on a classifier denial, make the one identical retry, then leave auto mode or report as [When to switch or ask](#when-to-switch-or-ask) says, in the session the classifier denied, or, in a dispatched subagent, report it up the dispatch chain.
  (2026-10-22, `apply-all.sh --apply`: two classifier denials, labelled "Modify Shared Resources" then "Auto-Mode Bypass", despite the user's typed "go".
  The user was told to "approve the prompt" when none existed, and was asked "retry?" and "disable auto?" instead of the agent switching the session itself;
  after the user answered `daytb`, the self-switch to `default` let the apply run.)
- **Do:** batch the actions that need approval into one manual-mode stretch, then end it as "Say when it is over" describes.
  A `difm` stretch is the exception: it covers its one step.
- **Do:** in a Claude Project, when the user answers the coordinator instead of the denied thread, the coordinator tells that thread, with the user's message attached by id, to ask the user again in its own thread.
  The coordinator's own note is never approval.
  The user's message the server copies into the relay, as a `<cited author="user">` entry, is the user's own words:
  where user settings or the project instructions carry `scripts/wire-user-config.py`'s cited-message rule ([ai-config#5752](https://github.com/Morrison-Lab/ai-config/issues/5752)), the denied thread retries once on it before asking again.
- **Don't:** when the switch conditions hold, end the turn after a denial without naming the mode switch, or offer only the `autoMode` configuration, which takes a settings change the user has to make.
- **Don't:** retry a denied command more than once, or rephrase it.
  A rerun after the session has left auto mode is not a retry.
- **Don't:** route around a denial, or hand the user a script to run in place of the approval.
- **Don't:** hand a denied action to another session to run instead: a subagent, or in a Claude Project another thread or the coordinator ([`claude-app-projects`](../../memories/claude-app-projects.md)).
  That is routing around the denial too.
  The one exception is a dispatched subagent returning its denied action up its own dispatch chain, as [When to switch or ask](#when-to-switch-or-ask) says.
  (2026-11-11: after the classifier denied a thread's merge of [gha#1910](https://github.com/Morrison-Lab/gha/pull/1910), the coordinator declined to hand the merge to the project's runner thread.)
  Recurrence, 2026-11-18 ([ai-config#5799](https://github.com/Morrison-Lab/ai-config/pull/5799)):
  the classifier denied a child session's `opencode run` and its two merge calls,
  and the child held the retry because a message from another session cannot authorize it.
  The parent then started a second session to run the same action.
  The user's "Yes, retry once" had covered the first child's retry, not a new session.
  `hooks/no-handoff-of-denied-action.py` denies a `create_session` prompt or `send_message` message that quotes a command or tool input recorded as denied in a read of another session, until a typed user message after the denial names the action and the session ([ai-config#5914](https://github.com/Morrison-Lab/ai-config/issues/5914)).
  A paraphrase passes the hook, so a reviewer reads the prompt too.
- **Do:** when a child session is denied or holds an action, report the denial as measured and stop, or ask for an authorization that names the action and the session that will run it.
  A seeded opening prompt carrying the user's words is a session handing off a denied action, not a fresh grant.
- **Don't:** switch or ask to leave auto mode for a hard-prohibited category, or for an action the user has not authorized.
- **Don't:** tell the user to approve a prompt after a classifier denial;
  the denial shows none.
  Say "no prompt was shown".
- **Do:** when the user must type a line to clear a block, put that line alone in a fenced code block, so the app gives it a copy button.
  `hooks/no-unfenced-typed-line-ask.py` denies a reply that gives it only inline, and [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#typed-lines-without-a-copy-button) checks for it (ai-config#5667).
- **Don't:** write "type `approve push of claude/x to Morrison-Lab/lds`" with the line only in inline code or quotes.
