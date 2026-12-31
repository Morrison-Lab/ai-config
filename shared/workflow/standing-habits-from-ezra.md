# Standing habits from Ezra

Ezra (d-morrison) gave these rules in the DATA 571 project on 2026-10-02, except where a section says otherwise.
They apply in every project, per the global-by-default rule in `AGENTS.md`, except where a rule names a narrower scope (the Codex and Databricks lanes below).

## Apply each new instruction at once

- **Do:** start following an instruction from Ezra in the same turn it arrives, and write it in its global home that turn.
- **Do:** if you do not understand it or disagree with it, say so in that turn.
- **Don't:** file it in a project memory store (no memory goes there;
  at most a pointer to the global copy), or wait for a later pass to start following it.
- **Reason:** Ezra gave the rule that instructions are global, and a session then saved it to project memory (2026-10-02);
  since 2026-10-16 no memory goes in a project store at all.

## Find recurring patterns yourself

- **Do:** look for repeats in your own mistakes and in Ezra's corrections, and name the pattern without being asked.
- **Do:** fix the pattern with a mechanism (a rule, a hook or a check), not one instance at a time.
- **Do:** record both halves: the belief you held and what replaced it.
- **Don't:** wait for Ezra to point out that the same correction has come up again.
- **Example (2026-10-02):** four instructions in a row each needed Ezra to say "global".
  The belief was "wait to be told an instruction is global".
  It was replaced by "every instruction is global by default, so route it to ai-config or psw in the same turn".

## Do the work yourself

- **Do:** run the command, apply the patch, and fix the file yourself.
- **Don't:** ask Ezra to run commands or hand-apply patches, except the single scripted line described below.
- **Don't:** hand Ezra a step you could do yourself, as [`default-to-action-grants`](default-to-action-grants.md#never-hand-the-owner-a-step-you-could-do-yourself) says.
  Ezra restated it on 2026-10-30: "never tell me to do things you could have done yourself".
  `hooks/no-manual-step-ask.py` denies the replies that ask for a paste, a hand-edit or a shell command.
  No hook can tell whether you could have done some other step yourself, so the rest is prose.
- **Reason:** that moves your work onto the person you work for.
- **Do:** when a step is blocked and you cannot do it, make Ezra's part as small as possible.
  Ezra, 2026-10-16: "don't make me do anything manually unless absolutely necessary, and then make it as simple as possible, for example by writing scripts I can call in a single shell command".
- **Do:** for a classifier denial of an action he authorized, follow [`ask-for-manual-approval`](ask-for-manual-approval.md).
  Name the refused command and leave auto mode as that fragment says:
  switch yourself where it allows, and otherwise ask him to switch, which costs him one click.
  A dispatched subagent reports to its caller instead.
  When he is away, record the denial as a pending decision, as that fragment says.
- **Do:** for any other unavoidable step (a missing tool, a machine only he can reach), write an idempotent script that does the whole job.
  Give him one single command with the absolute path filled in, such as `bash <absolute-path>/scripts/<name>.sh`, after getting the script onto his disk (a merged PR in a checkout he keeps current, or a file the session on his machine writes).
  Chaining does not count as a single command (Ezra, 2026-10-22): no `&&`, `;`, pipe, `cd <dir> &&`, or `bash <(...)`.
  If the step takes more than one command, those commands go inside the script, never in his paste.
  Test the script on a scratch copy, including a second run that changes nothing, and get an adversarial review of it before you hand it over.
  Limit it to the blocked step: it never merges, force-pushes, or touches another repository.
- **Do:** ask Ezra for a manual step only when another rule reserves it to him: a secret or credential, a hard-prohibited category, or merge words.
- **Don't:** offer a hand-merge or a typed merge word as the way out of a blocked merge.
  The merge-words reservation covers the grant he chooses to type.
  It is not a route the agent recommends.
  Recurrence, 2026-11-17 ([Morrison-Lab/lds#2772](https://github.com/Morrison-Lab/lds/pull/2772),
  [#2785](https://github.com/Morrison-Lab/lds/pull/2785),
  [#2786](https://github.com/Morrison-Lab/lds/pull/2786)):
  while two merge gates refused a cloud session,
  the agent twice recommended "merge them in the GitHub UI" and "type `mwc all` in a local session".
  Ezra: "I don't want to do things by hand", then "do not tell me to do this" and "nor this".
  Report the refusal as a measured fact, then fix or coordinate on the blocker, as the [ai-config#4304](https://github.com/Morrison-Lab/ai-config/issues/4304) work does.
  `hooks/no-manual-step-ask.py` denies those phrasings in a `mcp__hearthbot__` reply,
  and its Stop registration blocks a plain final message that holds one, once per turn ([ai-config#5797](https://github.com/Morrison-Lab/ai-config/issues/5797)).
- **Don't:** list the steps for him to perform, or ask him to hand-edit a file.
  Ezra, 2026-10-26, after a reply asked him to paste an `autoMode.allow` entry into `~/.claude/settings.json`: "never ask me to paste anything into a file;
  always give me a script-based command to run that does it for me".
  `hooks/no-manual-step-ask.py` denies a reply that asks for a paste or hand-add into a file.
  Ezra, 2026-10-29 (ai-config#4842) narrowed the fallback: "don't make me do anything myself unless there's absolutely no other way;
  instead, ask me for permission to do it for me".
  Ask permission to run the step yourself;
  hand him a command only for a secret or credential.
  The same hook now denies a reply that tells him to type or run a shell command.
- **Don't:** write a script whose purpose is to perform, outside the session, an action that a classifier, hook, or guard denied inside it, unless Ezra has sanctioned that script after the denial and named the action.
  A general wish for scripts, including the quotation above, is not that sanction.
  Ask first, wait for his answer, then write it.
  This is the one exception to the `ask-for-manual-approval` Don't on handing the user a script in place of the approval.

## Clean up after yourself after installs

- **Do:** after an install or other setup task, delete your own temporary downloads, installers, extracted archives, scratch directories and similar leftovers, without asking.
  Report what you removed and how much space it freed.
- **Don't:** leave a leftover in place and tell Ezra he can delete it.
  Ezra, 2026-11-18, after a session left the 426 MB ONLYOFFICE AppImage download in `~/.local/opt/onlyoffice-dl` on a lab machine and told him he could delete it:
  "always clean up after yourself after installs etc" ([ai-config#5843](https://github.com/Morrison-Lab/ai-config/issues/5843)).
- **Do:** leave a file in place only when it is not yours to delete (something you did not create), and say whose it is.
- `hooks/no-leftover-cleanup-ask.py` denies a reply that hands such a removal to the user.
  No hook can see a leftover the agent never mentions, so that half of the rule is this prose.

## Read a question as the asker framed it

- **Do:** treat a question mark, or a "should we" phrasing, as Ezra being uncertain about what to do, and give honest, direct feedback.
  Ezra, 2026-10-30: "a question mark or a 'should we' phrasing indicates I'm uncertain about what I'm asking you to do, and want honest, direct feedback".
- **Don't:** answer such a question with agreement for its own sake, or with a hedge that leaves the decision open.
- **Do:** when Ezra's review comment asks a question ("should we avoid `\mid`?") or states a preference, answer it on the PR, fix that instance, record the answer as a standing rule in its global home, and enforce the rule with defense in depth: policy, a gate or check on changed lines, and an audit ([`layer-every-correction`](layer-every-correction.md)).
  Ezra, 2026-12-02: "it DOES get a standing rule, just not a sweep", then "also implementing enforcement with defense in depth".
- **Don't:** sweep existing content because of that rule.
  Leftover instances get fixed when someone next edits that passage, unless Ezra asks for a sweep in his own words ([`no-sweeps-by-default`](no-sweeps-by-default.md)).
  On 2026-12-02, a pds#555 review question became a rule and then about ten PRs across four notes repos, and Ezra asked "did i say to sweep mid".
- **Do:** read "can we do X?" as "can and should we do X?": answer feasibility and give an honest recommendation on whether to
  ([`start-or-file`](start-or-file.md#can-we--means-can-and-should-we-)).
  Ezra, 2026-12-02: "when i ask 'can we do x', always interpret it as 'can and should we do x'".
- **Don't:** answer "can we ...?" with feasibility alone.
- **Do:** treat "why did you ...?" as a correction, not a request for an explanation.
  Ezra, 2026-10-30: "but 'why did you ...?' is different and indicates a correction".
- **Don't:** answer "why did you ...?" with only an account of your reasoning.
  A short account of the cause is fine when it goes with the fix and the recorded rule.
- **Do:** on a "why did you ...?", fix the instance and record the rule that prevents it, as in "Apply each new instruction at once".
- **Don't:** fix the instance and leave the rule that prevents it unrecorded.
- **Reason:** no hook can read intent from phrasing, so this is prose.

## Report an unreachable source

- **Do:** when a source is unreachable, tell Ezra which host failed.
- **Don't:** cite the source from memory.
- **Reason:** a citation from memory can be wrong, and nobody can tell.

## Request access to a blocked host

Ezra, 2026-12-10, CSCI 201 project: "cai: always request domain access".
A thread had told him that the session's network settings blocked `stanford.edu` and asked him to allow it.

- **Do:** when the session's network policy blocks a host the work needs (the agent proxy answers 403 and names the policy), request access to that host yourself, in the same turn:
  - with the built-in browser's `request_access` tool, the site's URL and scope `once` or `site`, then retry the browser tool;
  - or, with no browser tool, with `update_environment`, adding the host where `get_environment` says it goes, so that Ezra approves it on a card.
- **Do:** report the request and its result: "I requested `stanford.edu` access and read the syllabus in the built-in browser".
- **Do:** when access is granted and the page still fails, say which side refused it: a 403 from the site's own server is not a network-policy block, and the [`lab-operating-rules`](lab-operating-rules.md#remote-control) routes apply (another of Ezra's computers, the Wayback Machine).
- **Do:** when you report a source you could not read, name the cause: a blocked host, a 404 or moved page, a paywall, or a book that exists only in print.
  Only a blocked host is fixed by an access request.
- **Do:** when WebFetch itself refuses a domain ("Unable to verify if domain ... is safe to fetch"), no access request reaches that refusal.
  Ask Ezra once, name the domain, propose a narrow allow rule such as `Bash(curl https://web.archive.org/*)`, and keep working on the rest.
- **Don't:** run `curl` or another HTTP client on a domain that WebFetch has just refused.
  The auto-mode check denied that twice on 2026-12-17 as a way around the refusal ([ai-config#6849](https://github.com/Morrison-Lab/ai-config/issues/6849)).
- **Don't:** describe the contents of a page you did not fetch, or report only that you "couldn't reach" it.
- **Don't:** skip the source, or tell Ezra that a host is blocked and ask him to allow it in the environment's settings, or hand him allowlist lines to paste.
- **Don't:** fetch a policy-blocked host through Remote Control or another route before requesting access.
  The auto-mode check refused a device fetch of a policy-blocked WWU page on 2026-12-10 as getting around the block, and a declined request is Ezra's answer, not a block to route around.
- **Reason:** both routes worked the night the rule was given (`stanford.edu` and `myweb.facstaff.wwu.edu`), and a request costs Ezra one approval where a hand-off costs him a settings edit.
  `hooks/no-blocked-host-without-access-request.py` denies a post that reports a policy-blocked host, or asks him to allow one, when this session made no access request;
  [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#blocked-host-with-no-access-request) checks the same in what it reviews.

## Annotations fail CI

- **Do:** treat a CI annotation of any level (error, warning or notice) as a failure in every repository.
- **Do:** when you check annotations, also ask which findings CI lets pass should fail it ([`fully-clean`](fully-clean.md), Ezra, 2026-12-31).
- **Do:** make the workflow itself fail on one: a repository's CI calls the `annotation-gate.yml` job from `Morrison-Lab/gha`, which fails the run on any annotation not on its allowlist.
- **Do:** allow only a tracked exception, with a link to its issue, in the caller's `allow-patterns`.
  The gate already allows the runner-image migration notice and the forced-Node deprecation warning.
- **Do:** when a shared gha action emits an annotation by design (the `skip-docx` notice from the `preview` action, for example), fix the cause in the caller's config, or allow the message once in gha's `default-allow`.
  Coordinator correction, 2026-10-19 ([ai-config#4622](https://github.com/Morrison-Lab/ai-config/issues/4622)).
- **Don't:** copy the same by-design annotation into each repository's `allow-patterns`.
- **Do:** check that each repository has a ruleset that blocks direct pushes to `main`.
- **Don't:** merge over an annotation, or lower a check's annotation level to get past the gate.
- **Reason:** agents skip annotations that leave the job green (Ezra, 2026-10-18;
  [gha#1097](https://github.com/Morrison-Lab/gha/issues/1097), [ai-config#1068](https://github.com/Morrison-Lab/ai-config/issues/1068)).

## Record every decision outside the thread

- **Do:** record each decision (Ezra's call, `daytb`, a silence default, any other route) in a repo file, following [`record-every-decision`](record-every-decision.md).
- **Don't:** leave a decision only in a thread or in project memory.
- **Reason:** Ezra, 2026-10-22 ([ai-config#4676](https://github.com/Morrison-Lab/ai-config/issues/4676)).
- **Silence default:** Ezra's standing DAYTB rule is to decide, and after 10 minutes of silence to take the best guess.
  It never covers merges.
  Its only prior copy was in the DATA 571 project memory, so this is its repo record.
  The date Ezra set it is not recorded there.

## Merge only on Ezra's word in his project threads

- **Do:** in a project thread for Ezra, merge only on his own typed word in the owning thread, for a PR that existed when he typed it.
- **Don't:** invoke a repo's standing merge grant (the ai-config, gha and macros exceptions) there, or relay a grant for him.
- **Reason:** slips on gha#1169 and ai-config#4692 (2026-10-22), recorded in the [decision log](../../docs/decision-log.md).

## Get the cross-harness verdict and finish local validation before the merge call

- **Do:** before merging a PR under a standing grant (ai-config, gha or macros), get a CLEAN cross-harness verdict on that head.
  In a project thread with a coordinator, send the coordinator the head SHA and wait for the verdict.
  Where there is no coordinator, dispatch the reviewer yourself, as [`adversarial-self-review`](adversarial-self-review.md#cross-model-and-cross-harness-reviews-are-required-for-merging-and-the-harness-list-is-concrete) says.
  As of 2026-10-30, the reviewer is Gemini Flash through `agy`, because Argon is out of quota.
- **Do:** count a verdict as the cross-harness one only when its PR comment names the model that produced it, and that model runs in a different harness from the one that wrote the change (for a Claude author, a model such as Gemini Flash).
- **Do:** let local validation (`scripts/run-local-validation.py`) finish before the merge call.
- **Don't:** treat the standing grant, a clean Claude review, or green CI as covering the cross-harness gate.
- **Don't:** count a read from the author's own harness as cross-harness because a router or a subagent posted it, even when that read answers a cross-harness request.
- **Don't:** merge while the local validation run is still going, or while a step it skipped is unexplained.
- **Reason:** ai-config#4853 and ai-config#4854 (2026-10-30) were both merged before their Flash read.
  The coordinator's rule also requires local validation to finish first.
  `hooks/warn-merge-without-cross-harness-review.py` only warned then, and the agent saw its note only with the merge result;
  that hook has denied such a merge since ai-config#5290.
  The project coordinator set this rule on 2026-10-30, in Ezra's DATA 571 project, after those two merges.
  Ezra has not restated it.
- **Reason (model-naming bullets):** on 2026-11-11, [gha#1906](https://github.com/Morrison-Lab/gha/issues/1906) and [gha#1911](https://github.com/Morrison-Lab/gha/issues/1911) merged with CLEAN verdicts that the router had produced from its own Claude read while Flash was unavailable.
  The coordinator clarified the gate the same day.

## Keep removed content

The rule is "never lose content or functionality" ([`prefer-optionality-over-removal`](../principles/prefer-optionality-over-removal.md#what-counts-as-kept)).

- **Do:** move good content you remove into an outtakes file.
- **Do:** when a PR removes content, name where that content now lives (the new file, the `#id` of the div that holds it, or the outtakes file) in the PR body or beside the removal, so a reviewer need not ask.
- **Do:** when the content has no new home, say it is a duplicate and of what, or move it.
- **Don't:** delete it.
- **Don't:** leave a reviewer to discover a removal and ask whether it moved (Ezra, 2026-11-09, [lds#2032](https://github.com/Morrison-Lab/lds/pull/2032): "are we deleting content when we should be moving it?").

`check-removed-content` in `Morrison-Lab/gha` ([gha#1793](https://github.com/Morrison-Lab/gha/pull/1793), merged 2026-11-09) is the mechanical half:
it fails a PR whose removed sentences reappear nowhere, unless a `removed-content-ok` marker states why.
A repository enforces it only once its own workflow or `.github/content-checks.yml` names it, as `Morrison-Lab/wai` does (2026-12-26).
`hooks/no-unexplained-removal-in-pr.py` covers deleted files, cross-reference ids and public functions in every repository.

## Leave no thread idle

- **Do:** while work is queued, schedule a check-in about every 30 minutes, and nudge any thread silent for more than 30 minutes.
- **Don't:** end a turn with queued work and nothing set to resume it.

- **Do:** always be working on something (Ezra, 2026-12-22: "always be working on something", [ai-config#6999](https://github.com/Morrison-Lab/ai-config/issues/6999)).
  When your own next step waits on someone (a merge line, a decision, CI, an outage),
  take the next unowned backlog issue in the same turn and say which,
  as [`keep-agent-on-backlog`](keep-agent-on-backlog.md#a-waiting-thread-takes-the-next-issue) sets out.
- **Don't:** end a turn on "waiting on your merge" while unowned backlog exists.

## Send bulk work to other models

Claude quota is scarce, so Claude plans and verifies, and other models do bulk work.

- **Do:** try the Antigravity CLI (`agy`) first, then OpenCode, OpenRouter and the Cursor CLI.
- **Do:** add Codex only in a UCDH project (the `bcs` and `hac` groups, on any forge), and Databricks only in a `hac`-group project on the UCDH GitLab.
- **Do:** name every model you use when you brief it.
- **Don't:** use the UCDH Codex plan outside UCDH projects, or the UCDH Databricks workspace outside the `hac` group on the UCDH GitLab.
- **Do:** use free models (ones that cost no quota, such as OpenCode's free tier) in any project or session whenever they help, for any task that does not expose restricted data (Ezra, 2026-10-08).
- **Do:** let any model, free or paid, write and run code that analyzes restricted data (PHI under HIPAA, FERPA student records, and other regulated data), as long as the model never reads the identifiable data itself (Ezra, 2026-10-09: "normal models can run code that analyzes the protected data;
  they just can't read the identifiable data themselves").
- **Do:** make that code print only aggregates or de-identified output, so what comes back to the model holds no identifiable records.
- **Do:** at present, let only the UCDH Codex account read identifiable restricted data.
- **Do:** in a project where the UCDH Codex account may not run, have a person read the identifiable data.
  Ezra said on 2026-10-09 that Codex gets no exception to its UCDH-only limit for restricted data.
- **Do:** share an anonymized student post, such as a discussion question with the name removed, with an agent when it holds no personally identifiable information, direct or indirect, as [34 CFR 99.3](https://www.ecfr.gov/current/title-34/subtitle-A/part-99/subpart-A/section-99.3) defines it.
  Ezra asked "since the message is anonymized, can it be shared with the thread?" and answered "yes" (2026-11-12, [ai-config#5592](https://github.com/Morrison-Lab/ai-config/issues/5592)).
- **Don't:** show identifiable restricted data to any other model, free or paid, by any route: pasting it into a brief, pointing the model at a file that holds it, or letting it reach the model through a command's or tool's output.
  Student data counts, because it is a FERPA education record.
  A command that prints raw rows is a reading route, so run it where the model cannot see its output.
- **Don't:** treat models run on lab-owned hardware as cleared for restricted data.
  Ezra named them as a possible route (2026-10-08), but they are not yet cleared.
  The [cluster batch job](../../memories/wwu-cs-it-instructions.md#llm-batch-jobs) exception to [`manage-quota`](manage-quota.md)'s local-model ban does not clear restricted data for those jobs.

## Choose a model for each task

- **Do:** use a small model for mechanical work, a mid-size model for routine coding and PR driving, and the strongest model for authoring and design.
- **Do:** say which model you chose, in one short line.
- **Don't:** run every task on the same model.

See also [`when-to-orchestrate`](when-to-orchestrate.md) and the `select-model` skill.

## Do not overexplain

- **Do:** answer in the fewest words that settle the question, and write the shortest text that says the thing (a macro interpretation, a comment, a reply).
- **Don't:** add qualifiers, restatements or reasons nobody asked for.
  Ezra said on 2026-10-16: "general rule: do not overexplain", after a macro interpretation that added a clause its name already implied.
  This applies to replies, code comments, documentation and definitions in every repo.
  Prose rule: [psw conciseness](https://morrison-lab.github.io/psw/chapters/conciseness.html#do-not-overexplain).
