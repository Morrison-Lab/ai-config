When starting a **new** piece of work, go **issue-first**: before branching, editing, or opening a PR, make sure a tracking issue exists.
Search the tracker first with a qualifying all-state search, not an open-only listing;
if no existing issue covers the task, **file one** (`gh issue create` / `glab issue create`), then proceed.
Never jump straight into a PR without a tracking issue behind it.

On GitHub that search is `gh issue list --state all --search`;
on GitLab it is `glab issue list --all --search` (glab has no `--state`).
Not `--state open`: a closed issue for the same bug is the duplicate an open-only search cannot see, per [`check-open-prs-before-duplicating`](check-open-prs-before-duplicating.md).
`hooks/warn-pr-create-without-dupe-check.py` warns (never blocks) when a `gh issue create` / `glab issue create` runs with no such query earlier in the session.
It prompts the search;
it does not judge the terms ([`grep-is-not-coverage`](grep-is-not-coverage.md)).

**Read the newest issues too, since an empty search does not show that no issue exists.**
On 2026-12-30 a search for `math_comments` returned nothing,
and a second issue was filed for a defect that an issue 79 minutes older already named in its title as `math_comments.mjs` ([ai-config#7797](https://github.com/Morrison-Lab/ai-config/issues/7797)).
Why the search missed it is not known.
On GitHub, `python3 scripts/find-filed-issue.py -R <owner>/<repo> <keyword>...` runs the search and then lists the newest issues without using the search index.
Without an ai-config checkout, read the titles from `gh api 'repos/<owner>/<repo>/issues?state=all&sort=created&per_page=50'`, which returns pull requests too;
on GitLab, read `glab issue list --all`.

- **Do:** read the newest titles before you file, even when the search came back empty.
- **Don't:** write "no existing issue" on the strength of one search.

Before filing an issue about a page or file, run `git fetch origin` and list that path on `origin/<default-branch>`, and say in the issue what the listing showed.
A stale checkout filed ids#180 for a page already merged in ids#166, and `warn-stale-issue-edit.py` only fires at the first edit, after the issue exists ([ai-config#5225](https://github.com/Morrison-Lab/ai-config/issues/5225)).

Before filing in a fork, read `gh api repos/<owner>/<repo> --jq .has_issues`.
GitHub turns Issues off on a fork by default, and filing there fails with `410 Issues has been disabled in this repository`.
In a repository we administrate, turn them on yourself with `gh api -X PATCH repos/<owner>/<repo> -F has_issues=true`, which can be undone the same way.
A cloud session that cannot change repository settings runs that command through a [Remote Control](lab-operating-rules.md#remote-control) session on one of Ezra's computers, and does not ask Ezra to do it ([ai-config#5322](https://github.com/Morrison-Lab/ai-config/issues/5322)).
Never change this setting in a repository someone else administrates.

The issue is the durable record of intent, scope, and "done" criteria --- it gives reviewers context, lets the PR auto-close it via `Closes #N`, and keeps the work discoverable even if the PR stalls.
Skip only when the task is already tracked by an open issue.
A closed match is not a skip: surface it and confirm before re-doing the work.

A freeze on new work never stops filing: file the issue and leave it unclaimed ([`freezes-allow-filing`](freezes-allow-filing.md)).

## `/defer-issue` files and stops; `/st` files and starts

Ezra approved this mapping (2026-10-17):

- [`/defer-issue`](../../skills/defer-issue/SKILL.md) (alias `/di`) files the issue and **stops**.
- [`/st`](../../skills/st/SKILL.md) files the issue, or finds the existing one, and **starts the work**.
- "File it" and "file an issue" in Ezra's own words do what `/defer-issue` does, and the issue gets the label `file-only` ([`start-or-file`](start-or-file.md#file-it-means-file-only), Ezra, 2026-12-29).
- With neither a shorthand nor those words, the default is to **start the work**, matching the bias to action.

## A task that builds on existing work

When the task naturally builds on an existing issue or PR, file the new issue and then:

1. Mark the new issue **blocked by** the existing one in GitHub's issue relationships field.
   All relationship kinds: [`github-relationships`](github-relationships.md).
   Prefer the packaged command where `gh` has it (v2.94.0 or later, per the gh changelog of 2026-06-10): `gh issue edit <new> --add-blocked-by <existing number or URL>`.
   Otherwise use the REST call `POST /repos/{owner}/{repo}/issues/<new>/dependencies/blocked_by` with the body `{"issue_id": <id>}`, where `<id>` is the blocking issue's numeric `id` (from `GET /repos/{owner}/{repo}/issues/<n>`), not its number.
   A PR is also an issue there, so either form works for a blocking PR.
2. Either wait for the lower-level issue or PR to finish, or open a PR stacked on it when that is feasible.
   [`stack-prs`](../../skills/stack-prs/SKILL.md) holds the decision gate and the mechanics.

Independent work stays unlinked and branches from `main`.

## A capped `--state all` listing can hide most OPEN issues behind closed ones

`gh issue list --state all --limit N` (or `--search` with no `--limit`, whose
own default is 30) applies the row cap to the OPEN+CLOSED population
together, without ever sorting by state --- the plain listing orders by
creation/update time, and the `--search` form orders by relevance, but
neither puts every open issue ahead of every closed one.
A repo with many closed issues can fill the entire cap with closed rows,
leaving barely any of the currently open ones visible --- and a truncated
result is indistinguishable from "no duplicate exists", the same shape of
failure [`recheck-review-findings`](recheck-review-findings.md) already names
for a review filtered by author login.

Measured on `Lacaedemon/sparta`, 2026-09-19:

```
gh issue list --repo Lacaedemon/sparta --state all --limit 200 --json number,state --jq '[.[]|select(.state=="OPEN")]|length'
# -> 13
gh issue list --repo Lacaedemon/sparta --state all --limit 200 --json number --jq 'length'
# -> 200
gh issue list --repo Lacaedemon/sparta --state open --limit 300 --json number --jq 'length'
# -> 62
```

200 rows returned 13 open issues while 62 were actually open --- 49 open
issues invisible to the capped listing.

**The literal command this file prescribes reproduces the same gap, no
synthetic example needed:**

```
gh issue list --repo Lacaedemon/sparta --state all --search "fix" --json number,state --jq 'length'
# -> 30 (the default cap; no --limit was given)
gh issue list --repo Lacaedemon/sparta --state all --search "fix" --json number,state --jq '[.[]|select(.state=="OPEN")]|length'
# -> 10
gh issue list --repo Lacaedemon/sparta --state open --search "fix" --limit 300 --json number --jq 'length'
# -> 12
```

The 30-row window therefore hid two of the twelve open matches for "fix".

**`--state all` is still correct, and this is not an argument against it.**
A closed duplicate is exactly the case `--state all` exists to catch, per the
paragraph above it in this file.
The trap is in *how* the mixed listing gets read afterward: capping a
combined population and filtering by state client-side is what hides the
open rows, not the decision to include closed ones.

**The fix keeps the same `--state all --search` shape and just stops trusting
a capped result.**
Raise `--limit` well past any plausible match count and re-run the identical
query --- the row budget then covers both states at once, with nothing to
crowd out:

```
gh issue list --repo Lacaedemon/sparta --state all --search "fix" --limit 300 --json number --jq 'length'
# -> 256 (12 open + 244 closed --- well under the new 300 cap, so this run is
# no longer truncated; a returned count that still equals the limit means
# raise it again)
```

This is deliberately the least surprising fix, because it stays inside the
exact command shape `hooks/warn-pr-create-without-dupe-check.py` already
requires for its own discharge check (`--state all` plus a non-empty
`--search` value, no `is:`/`state:` qualifier) --- so raising the limit is a
compatible repair, and switching to a state-scoped query is not: a query
carrying `is:open`/`is:closed`, or an explicit `--state open`/`--state
closed`, is exactly what that hook's `RX_OPEN_CLOSED_QUALIFIER` treats as
*disqualifying* a search from counting as the required all-state check, on
the same reasoning this file's opening section already states --- a
state-scoped search cannot see the other state's duplicate, so it cannot
discharge a check whose whole point is seeing both.

A state-scoped `is:open`/`is:closed` query still has a legitimate, narrower
use: confirming, after a capped `--state all` result looked suspicious,
whether the truncation specifically ate an *open* match:

```
gh issue list --repo Lacaedemon/sparta --search "fix is:open" --json number --jq 'length'
# -> 12 (matches the uncapped ground truth)
```

Treat that as a diagnostic step, not a replacement --- it does not by itself
satisfy the dupe-check requirement above, so keep (or repeat, at a wider
limit) the `--state all --search` form as well.

- **Do:** treat a returned row count equal to the limit (or the unset default
  of 30) as a truncation signal, not a total, and re-run the same
  `--state all --search` query at a wider limit before concluding "no
  duplicate" --- the general form of this check is already in
  [`metacognitive-monitoring`](metacognitive-monitoring.md) ("Don't: read a
  query returning exactly `--limit N` rows as a complete answer") and
  [`grep-is-not-coverage`](grep-is-not-coverage.md) ("a capped result whose
  hit count equals the cap is a truncated result"); this section is that
  rule applied to `gh issue list`'s specific mixed-state cap.
- **Do:** use a state-scoped `is:open`/`is:closed` query only to diagnose a
  suspected truncation, alongside the required all-state search, never in
  place of it.
- **Don't:** read `--state all`'s inclusion of closed issues as the defect
  --- it is deliberate and correct; the defect is capping the mixed result
  and trusting a client-side state filter over it.
- **Don't:** switch a duplicate-check search to `is:open`/`is:closed` or
  `--state open`/`--state closed` to dodge the truncation --- that both
  reintroduces the exact closed-duplicate blind spot this file's opening
  section already rules out, and stops satisfying
  `hooks/warn-pr-create-without-dupe-check.py`'s own discharge check, which
  requires exactly the all-state shape this fix preserves.

A related but distinct pitfall: [`memories/gh-cli.md`](../../memories/gh-cli.md)
documents `gh pr list --state merged` plus a low `--limit` missing a recent
merge because the page is not sorted by merge time at all --- a single-state,
sort-order failure rather than this section's mixed-state, cap-position one.

(Morrison-Lab/ai-config#3808, 2026-09-19: measured independently against
`Lacaedemon/sparta` as part of a proactive UMS pass, reproducing the
originating session's numbers rather than taking them on trust.)

This rule settles *whether* something is tracked, not *where* it goes.
An item whose deliverable is a decision rather than a diff belongs on the
discussion board instead, per
[`choose-issue-or-discussion`](choose-issue-or-discussion.md) --- so read "file
one" here as "file one in the right venue", which for actionable work is the
tracker.

## Search the tracker before implementing a capability request

When the user asks to add or implement a capability, grant, or policy directly,
do not jump straight to writing code or authoring an issue without searching first.
An existing open issue or PR may already track the request,
carry the user's intended scope, or establish an agreed allowlist.
Implementing without searching the tracker duplicates work
and often leads to an implementation narrower than what was already specified.
See [`grep-is-not-coverage`](grep-is-not-coverage.md).

When the issue is a **bug report**, include a minimal reproducible example
(a reprex --- <https://reprex.tidyverse.org/>) whenever you can. A reprex is
what a maintainer needs to confirm and fix the bug, and it's what they'll ask
for anyway, so providing it up front saves a round trip. The `reprexes` skill
helps reduce the problem to a minimal, self-contained example.

When filing an issue that contains a list of independent subissues, file each
subissue as a child issue linked under the parent (GitHub sub-issues feature:
`mcp__github__sub_issue_write` in remote sessions, or `gh api` with the
sub-issues endpoint in local sessions).

**That splitting rule has teeth, and they are worth stating: a PR's
`Closes #N` closes the whole issue, including every item in it the PR never
addressed.**
Read as tidiness, the rule is easy to skip when the second item feels like a
footnote.
The actual consequence is that GitHub cannot partially close an issue, so the
residual items are not deferred and not reopened --- they are silently gone,
and nothing in the merge, the PR, or the closed issue reports that anything
was dropped.

It is worse than an ordinary lost to-do, because a closed issue is *evidence
that the work was handled*.
A later reader searching the tracker finds it closed and reasonably concludes
every item in it was dealt with, so the loss is not merely silent but
actively misleading.

So before writing `Closes #N`, re-read #N and confirm the diff covers all of
it.
When it doesn't, either split the remainder into its own issue first, or
reference the parent with `Refs #N`, which links without closing.

- **Do:** split at filing time, or at the latest before the closing PR merges.
- **Do:** use `Refs #N` when a PR advances an issue without completing it.
- **Don't:** let `Closes #N` ride on an issue whose scope is wider than the
  diff.

(Morrison-Lab/ai-config#847, 2026-07-29: an issue was filed carrying a
primary bug and a secondary note, and the PR fixing the first said
`Closes #847`.
The second item survived only because the maintainer asked about it before the
merge, which is not a mechanism; it was split into #852 and shipped as #853,
and both PRs merged within the following half hour.
The splitting rule directly above already existed and was simply not applied
when #847 was filed, which is the argument for stating its consequence rather
than only its instruction.)

## A correction from the user can already be someone else's task

The user may give the same instruction to several sessions within minutes.
A correction made in the middle of your task feels like work only you know about, so the search is easy to skip.

- **Do:** search issues and pull requests in every state for the correction's own keywords before you file or build, as for any other task.
- **Don't:** treat a correction as work that nobody else can have started.

(2026-09-01, [ai-config#2941](https://github.com/Morrison-Lab/ai-config/issues/2941): two sessions got the same instruction about Fable subagents.
The second filed #2929 twelve minutes after #2927, and built #2931, a hook with the same file name as #2930.
PR #2930 merged first, so #2931 was closed after a paid review.)

## A closing keyword plus #N closes #N even when the sentence negates it

GitHub's parser matches `KEYWORD #N` as a substring.
It does not read the rest of the sentence.
A line that says the keyword is not being used still closes the issue
when the keyword sits next to the number.
The squash commit of #1718 closed #1717 that way, and the hook that commit
shipped stayed unregistered until #2275 / #2294.

**A sentence that DEFERS the close is the same hazard, and it carries no
negation for the rule above to catch.**
Measured 2026-09-07 on `ucdavis/bcs#982`, whose body read "... follow in a data
PR that closes #923".
That promises a *later* pull request will close the issue.
It closed the issue on #982's merge, and nobody noticed for two days --- the
data PR was then opened by a session that reasoned carefully about writing
`Refs #923` rather than `Closes`, never queried the issue's state, and reported
it open in three successive recaps.

The deferral shape reads as safe precisely because the rule above says "even
when the sentence negates it", so a sentence with no negation in it scans as
out of scope while being exactly as dangerous.
Choosing between `Closes` and `Refs` is also reasoning about an issue you have
not looked at: query the state (`gh issue view N --json state`) before
asserting it anywhere.

- **Do:** keep the number off the keyword (`Refs #N`, or "the closing
  keyword was not used for #N").
- **Do:** phrase a deferral so the number never touches the keyword --- "a
  later data PR will close it (#N)".
- **Do:** query an issue's state before writing `Closes` or `Refs`, or before
  reporting it open.
- **Don't:** write a sentence that places a closing keyword next to #N
  in order to say you are not using it.
- **Don't:** read a sentence as safe because it names a future PR as the one
  that will do the closing.

`hooks/warn-deferred-closing-keyword.py` is this rule's mechanism, added on the
third occurrence: it warns when a closing keyword sits next to an issue
reference mid-line inside a sentence carrying a deferral or negation cue.
A bare `Closes #N` line never fires.
It is scoped to a pull-request description, an issue description, and a commit
message, because those are the only three surfaces GitHub's parser reads --- a
plain comment may carry `closes #N` all it likes and closes nothing.

The hook only sees text about to be posted,
so it cannot catch a close that already happened.
`python3 scripts/audit-closing-keyword-closes.py -R <owner>/<repo>` is the retroactive half:
it reads each closed issue's recorded closer,
reuses the hook's sentence heuristic on that closer's description and merge commit,
and reports how many issues it examined beside the ones it flagged.
Its first run, on `Lacaedemon/sparta` on 2026-09-22, examined 650 closed issues and flagged 6.
In 5 of the 6, the closer's own text disclaimed or deferred the close,
yet each issue still read as finished work.
Triage then reopened one and re-closed two as not planned,
so a later run of the same command reports fewer.

See [`ardi.cases.md`](ardi.cases.md), "A negated closing-keyword sentence
still closes the issue", and
[`github-closing-keywords.md`](../../memories/github-closing-keywords.md).

## Deferring a request out of the current change is allowed, and the tracking issue is what allows it

The rule at the top governs work you are about to start.
Its mirror governs work you are declining to start now: a request that arrives
while a change is already in flight, and that would grow that change past what
it set out to do.
Such a request may be deferred, on your own judgment, **provided the deferred
item is filed as an issue in the same reply**.
The permission and the condition are one rule rather than two.
An untracked deferral is not a deferral, it is dropping the request in the
vocabulary of scope discipline.

**The requests this covers come from the user, which is what makes it worth
stating.**
A reviewer's finding already has a Defer disposition, per [`ardi`](ardi.md)'s
ARD step, and a request the user explicitly defers already routes to
[`defer-issue`](../../skills/defer-issue/SKILL.md).
Neither reaches the commonest case, where the user asks for something adjacent
mid-review and the standing instinct treats any direct request as
automatically in scope for whatever happens to be open.
A request can be genuinely wanted and genuinely out of scope for the current
PR at once, and saying so is a service rather than a refusal.

**It is a grant of latitude and not an instruction to defer.**
The default is unchanged: do what was asked.
What the grant removes is the bind a mid-flight request creates, where
responsiveness and scope discipline pull opposite ways and doing everything
asked is the only move that reads as cooperative.

**File the issue so it stands alone**, by this fragment's own standard.
The conversation that produced the request will not survive it, so an issue
reading "do the thing we discussed" defers nothing and only moves the loss
somewhere harder to notice.

**Say which parts you deferred and why, in the same reply.**
This is the near-miss, and it reads as compliance from the inside: three
things were asked, two were done, the reply describes the two, and nothing
states that a third existed.
A silent partial delivery is indistinguishable from having done the whole
thing, so the user finds out what was dropped only by rereading their own
request.
Name the deferred item, give the reason, and link the issue.

### The boundary with technical debt

[`dont-incur-technical-debt`](../principles/dont-incur-technical-debt.md) says
a filed issue records debt rather than paying it, and that a defect you have
already diagnosed inside your own diff is yours to fix now.
Nothing here softens that, and the two rules read as contradictory until the
boundary is drawn.

That fragment supplies the discriminator, so use its question:

> Does the diff I am about to push contain the thing I just diagnosed as
> wrong?

When it does, the request is not out of scope, it is the scope, and no issue
number buys it out.
This rule covers work **adjacent to** the diff instead: pre-existing prose the
change never authored, a broader sweep the change happens to touch one
instance of, a follow-on improvement that would be welcome later.

- **Do:** defer an out-of-scope request on your own judgment, and file the
  tracking issue in the same reply that declines it.
- **Do:** name each deferred item, its reason, and its issue, so a partial
  delivery is visible as partial.
- **Do:** ask the technical-debt question first, and fix rather than defer
  whatever the current diff itself introduced.
- **Don't:** treat a request as in scope merely because the user made it
  directly.
- **Don't:** defer without filing --- an untracked deferral is a dropped
  request, and it reads as scope discipline while being the opposite.
- **Don't:** read this as a reason to defer; the default is still to do what
  was asked.

(Directive from the user, 2026-08-09: "cai: it's ok to defer out-of-scope
requests from me; just make sure to track them in issues".
It came mid-review on `UCD-SERG/serocalculator#654`, a Quarto
methodology-vignette formalization, where adjacent requests kept arriving in
quick succession --- convert propositions to theorems, sweep the chapter for
overclaims, reformat multi-equality display equations --- several of them
touching prose the PR had never authored.)

## Break a big task into sub-issues before you start

Size the task before the first edit, whether it came as a prompt or as an issue
([ai-config#4264](https://github.com/Morrison-Lab/ai-config/issues/4264), Ezra: "before starting work, plan the work").
It is big when any of these holds:

- it has two or more results that could each be reviewed and merged alone;
- its diff would go over the repository's pull-request size cap;
- one part cannot be written until another part's result is known.

A big task gets a plan first:

1. Write the end result and its "done" criteria on the parent issue.
2. File one sub-issue for each separately mergeable result, and attach it to the parent
   ([`github-relationships`](github-relationships.md)).
   Record "blocked by" where one part needs another.
3. Split a sub-issue that is itself big in the same way, until each leaf fits one pull request.
4. Work the leaves that nothing blocks, most basic first, in the priority order the project uses.
   Give independent leaves to separate agents where that helps ([`use-subagents`](use-subagents.md)).
5. After each merge, reread the plan and correct what the work showed to be wrong.
   Close the parent when its own "done" criteria hold, and not only because its sub-issues are closed.

A task that is not big needs no plan and no sub-issues.
Do not file a sub-issue for a step that only makes sense inside one change, such as "add tests".

- **Do:** split "add a check and use it on every site" into the check, then one sub-issue for the callers, blocked by the first.
- **Don't:** start the first edit of a five-part request with the other four parts written down nowhere.
- **Don't:** split one small fix into sub-issues to look organized.

## Scope that grows while you implement

The section on deferring covers a request the user adds.
This one covers work that you discover: halfway through, the change turns out to need something the issue or plan does not mention.
Decide which of three kinds it is before you write it:

1. **The agreed result needs it, and the result stays the same.**
   Do it, and add it to the issue or plan file so that the written scope matches the change.
2. **The agreed result does not need it.**
   File it as its own issue and leave it out of this change.
3. **It changes the result, the design the user chose, or something hard to undo.**
   Stop that part, update the issue or plan file, and ask the user to approve the new version.
   Keep working on the parts that the question does not affect.

A defect in your own diff is none of these: fix it now, as the technical-debt boundary says.

- **Do:** compare the discovery with the written "done" criteria, not with your memory of the conversation.
- **Do:** ask once, with the changed scope written out and an option you recommend.
- **Don't:** widen the change and explain it afterwards in the pull request.
- **Don't:** ask for approval of the first kind, which the user already gave.

([ai-config#2056](https://github.com/Morrison-Lab/ai-config/issues/2056).)

## Label an agent-filed issue with its authorship and its model

Every issue an agent files into a repo we administrate carries two disclosure labels: `ai-authored`, saying an AI wrote it, and `model:<model-id>`, naming which one.
Add both in the command that creates the issue, not as a follow-up edit.
The same command sets a third label, the priority ("Set the priority when you file", at the end of this section).

The labels exist because the issue body cannot say it.
[`disclose-agent-authorship`](disclose-agent-authorship.md) puts a marker line on every agent-posted forge *comment* and explicitly excludes an issue body, so an agent-filed issue discloses nothing at all.
It is filed under the account holder's credentials, so the API reports `type: User` and a `MEMBER` or `OWNER` association, and a reader who finds it later cannot tell it from an issue the maintainer typed.
A label closes that without touching the body, and `gh issue list --state all --label ai-authored` then answers the question for the whole tracker at once.
The model label is separate because it makes a second sweep possible: which model wrote an issue is what a later reader needs when one model turns out to have been systematically wrong about something.

[`label-agent-filed-issues`](label-agent-filed-issues.md) carries the mechanics: the `gh`, `glab`, and MCP forms, how to normalize the model id, creating the labels in a repo that lacks them, and what to do where you cannot.
`hooks/warn-unlabelled-agent-issue.py` warns (never blocks) when an issue is created with no `ai-authored` label, or with no priority label.

- **Do:** pass `--label ai-authored --label "model:<model-id>"` in the creating command, beside the priority label.
- **Do:** normalize the model id to its canonical form first, so one model maps to one label.
- **Do:** file the issue and report the gap when the labels cannot be created.
- **Don't:** put the disclosure in the issue body instead --- that is the one place [`disclose-agent-authorship`](disclose-agent-authorship.md) rules out.
- **Don't:** collapse the two into one label --- a combined `ai-authored:<model-id>` answers the model question, but finding AI-authored issues at all then costs one query per model spelling.

### Set the priority when you file

An agent-filed issue in a repo we administrate also carries one of `P1`, `P2` or `P3` in the creating command.
Ezra, [ai-config#3140](https://github.com/Morrison-Lab/ai-config/issues/3140): "when filing issues, assign priority level, task size, and all other applicable fields and labels (in repos we're members of)".
[`triage-backlog`](triage-backlog.md) defines the three priorities, and `P2` is the default.
Set the issue type, the parent issue and any other field the repo uses in the same step.

The filer knows why the issue matters, and the weekly triage pass has only its title to go on.
An issue filed without a priority waits for that pass.
A pass on 2026-11-11 found 190 open issues in this repo with no priority label ([ai-config#5306](https://github.com/Morrison-Lab/ai-config/issues/5306#issuecomment-6793833134)).

`hooks/warn-unlabelled-agent-issue.py` warns when a create carries none of the three priority labels.
The reviewer layer is [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md)'s check of the issues a PR files.

- **Do:** pass one of `--label P1`, `--label P2` or `--label P3` in the creating command.
- **Don't:** file an issue with no priority and leave the choice to the weekly pass.
