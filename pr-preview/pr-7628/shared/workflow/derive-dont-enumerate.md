A brief that enumerates work items is a snapshot.
Before dispatching work scoped to a list --- PR numbers, issue numbers, files, hosts --- ask whether that set can grow or change while the work runs.
When it can, do not hand over the list.
Hand over the query that derives it, or run a sweep against the live set on a timer.

The failure this prevents is invisible by construction, which is why it needs a rule rather than more care.
Every agent does its job correctly on the list it was given, so no artifact reports a problem: the PRs that appear *between* the lists are covered by nobody, and coverage is a property of the **set** rather than of any member.
There is no file to grep, no check to go red, and no reviewer whose scope includes it.
Asking "did anyone drop something" cannot be answered by inspecting any of the things that were done.

Note the class this belongs to.
It is the same defect as a status reading that expires when a push lands, or a `mergeable` flag cached from before `main` moved: a fact about a moment, consumed later as though it were current.
[`fully-clean`](fully-clean.md) makes that point about one PR's verdict.
This makes it about the queue.

## The tell

A list is a snapshot whenever something other than you can add to it while you work.
Concretely, treat as derivable rather than enumerable:

- Open PRs and issues, in any repo where another session, a bot, or a human can open one.
- Failing checks, which a later push can add or clear.
- Files matching a pattern, where a merge can introduce another.
- Repos in scope, hosts in a fleet, or members of any set an API already enumerates.

A list is safe to hand over only when it is closed: a fixed set of inputs, frozen at a commit, that nothing can extend mid-flight.

## What to hand over instead

Give the recipient the derivation, not its result:

- **A query.** "Every open non-draft PR" beats "#937, #939, #943, #946", and stays correct when a seventh appears.
- **A predicate.** "Any PR idle past the threshold with an unaddressed finding" beats a list of the ones that were stalled when you looked.
- **A sweep on a timer.** When the work outlives a single pass, the set must be re-derived per pass, not carried forward from the first one.

When you genuinely must name specific items --- a stacked merge order, an exclusion --- say what the list is *for* and that it is a snapshot, so the recipient knows to re-derive rather than trust it.
The distinction is between a list used as an **index** of the work, which rots, and one used as a **constraint** on it, which does not.

A deferral is a list of this kind too: filing "the same fix belongs in X" claims X is the whole of the scope.
On [ai-config#3154](https://github.com/Morrison-Lab/ai-config/pull/3154) the deferral to [ai-config#3161](https://github.com/Morrison-Lab/ai-config/issues/3161) named one sibling skill, and a grep over `skills/*/SKILL.md` found four (2026-09-03).
Derive a deferral's population before filing it, and record the query in the issue.

## A derivation is still an enumeration of one pattern

Everything above treats the query as the safe end of the trade, and against the failure it targets it is: a query re-derives the set, so it survives whatever gets added while you work.
That is a claim about **time**, and it leaves the query's own **width** unexamined.

A `git grep` is an enumeration too --- of one pattern --- and it can come back short at the instant it runs, against a frozen corpus, with no concurrency anywhere.
The closedness test above answers **safe** for exactly that case: the inputs are fixed, the commit is frozen, nothing can extend the set mid-flight, and the derived list is still incomplete.
So the test clears a list it should not, which is the gap.

**The tell is that the search term names a command rather than an effect.**
An effect usually has more than one command that produces it, and a pattern built from one of them cannot match the others.
Before trusting a derived site list, ask how many distinct ways the corpus can express the thing being searched for, and search for the effect --- an endpoint, a field, a resulting state --- rather than for whichever spelling you reached for first.

Two things make this hard to catch afterwards.
The result is **non-empty**, so nothing about it invites suspicion; the too-narrow worry that a zero provokes never fires on a list of eight real hits.
And it survives both remedies the corpus already offers.
[`fail-fast`](../principles/fail-fast.md)'s "test the instrument against a known positive before trusting a negative" passes, because the pattern demonstrably matches --- every failure that section describes is a pattern that matched *nothing*, whereas this one matched most of the population.
Its "grep for the operation being guarded, not for the guard" passes too, one notch short: `add-reviewer` **is** the operation, and the grep still missed a site.

The general principle is [`metacognitive-monitoring`](metacognitive-monitoring.md)'s "an instrument's answer is only as wide as its input", and the conclusion already sits as a trailing caveat on [`address-every-comment`](address-every-comment.md)'s site-list rule --- "a differently-worded instance would not have matched".
Read those rather than re-deriving them.
What is added here is the tell, and the step from *the same idea worded differently* to *a different command with the same effect*.

- **Do:** ask how many commands produce the effect you are searching for, before treating a derived site list as the population.
- **Do:** search for the effect, alternating the spellings you know of when no single term covers them.
- **Do:** report the pattern beside the hit count, so the width of the derivation is checkable rather than implied.
- **Don't:** read the closedness test above as clearing a derived list --- it answers whether the set can grow, not whether your pattern found all of it.
- **Don't:** treat a non-empty result as evidence the pattern was wide enough; an incomplete match looks exactly like a complete one.

(Morrison-Lab/ai-config#1178, 2026-08-06: encoding a repo-scoped reviewer exception, `git grep -n 'add-reviewer d-morrison' -- skills/` returned eight hits across six files, including sites a reviewer's own enumeration had missed --- which is this fragment's rule working, and is why the list was trusted.
It also missed `skills/claude-agent-workflow/SKILL.md:118`, which requests the same reviewer as `gh api -X POST repos/.../pulls/$PR_NUMBER/requested_reviewers -f "reviewers[]=d-morrison"`.
A parallel session caught that site in `c9e70fc3` --- a PR-branch commit, squashed into `7a5b2ce0` --- and widened the sweep prescribed in `skills/request-pr-review/SKILL.md` to `add-reviewer d-morrison|requested_reviewers.*d-morrison`, so until then the incomplete pattern had been the corpus's own documented derivation.
The alternatives were already enumerated twice in the same repository: `hooks/no-unreviewed-pr.py` matches five command forms for this one effect --- `gh pr create --reviewer/-r`, `gh pr edit --add-reviewer`, a `-X POST` to the `requested_reviewers` endpoint, and two `request_copilot_review` tool names --- and `tool-mappings.yml` is an effect-to-command registry whose `REQUEST_COPILOT_REVIEW` row carries the REST form outright.
So the corpus's code already knew the effect had several spellings while the grep searched for one.)

### An identity has textual forms the same way an effect has commands

The tell above is stated for commands, and an **identity** decays the same
way: one owner, repo, plugin, or person is written in several textual forms,
and a sweep deriving its sites from one form cannot reach the others.
`owner/repo` is also `owner.github.io/repo` (the separator is a dot, so no
slash-anchored pattern can match it), also `plugin@owner` (the identity is a
suffix), also a bare `"owner"` key in a config block (the repo half is
absent entirely).
A rename sweep that derives from the slash form alone reports itself
complete over a corpus that still carries the identity three other ways.

The same session that produced this section's parent case also produced two
accepted review findings of this shape, in one afternoon:

- A quoting sweep derived its sites from `cli: gh api`, a **field** spelling,
  and missed the same command in a sibling `github_mcp:` field and embedded
  mid-value after `git log` (Morrison-Lab/ai-config#1476, round 1: 6 sites
  claimed, 8 real).
- An owner-rename sweep derived from the literal `d-morrison/ai-config` and
  missed the dead `d-morrison.github.io/ai-config` domain in `_quarto.yml`'s
  `site-url` --- a genuinely broken reference, not mere staleness, invisible
  to the slash form (Morrison-Lab/ai-config#1482, round 1).
  The broken plugin refs (`ai-config@d-morrison`) and marketplace key
  (`"d-morrison"`) had needed their own second pattern in the same sweep for
  the same reason.

So before publishing an identity sweep's site list, enumerate the identity's
**forms** --- path, domain, ref-suffix, bare key, and whatever the ecosystem
adds --- and run one derivation per form, reporting each pattern beside its
count.

- **Do:** list an identity's textual forms first, and derive per form.
- **Don't:** report an identity sweep complete from the form you swept;
  the other forms return the same confident non-empty result for whoever
  checks them next.

### A helper's call sites are a subset of the effect's sites

The section above says to search for the effect rather than for whichever
command produces it.
A repo that has already factored the effect into a named helper --- a
composite action, a wrapper script, a shared function --- offers a third
spelling that is neither the effect nor one of its commands: the helper's own
name.
Grepping for it returns a tidy list, every hit is genuine, and the list is
short enough to read in full, so nothing about it raises the width question.

What it cannot return is the site performing the effect **inline**, without
the helper.
That site exists because somebody needed the effect somewhere the helper did
not reach, so its conditions are the ones least likely to match the helper's
--- which makes it simultaneously the hardest site to find and the one most
likely to behave differently once found.

The fallback that feels more thorough is worse.
Reading the file and counting the steps whose **names** describe the effect
enumerates what an author called it rather than what the file does, and a
step performing the effect as a side errand is named after its main job.
So both enumerations that come to hand partition the file by something an
author chose, while the population is defined by what executes.

Derive from the primitive instead: the command, endpoint, or API call the
helper itself finally makes.
Grep for that **and** for the helper's name, and report both patterns beside
their counts, per the parent section.

- **Do:** grep for the primitive the helper wraps, not only for the helper.
- **Do:** expect the inline site to be the one whose conditions differ, and
  read it rather than assuming it matches the helper's.
- **Don't:** enumerate an effect from step names, headings, or any other
  authored label --- those partition a file by intent rather than by
  behaviour.
- **Don't:** read a short, clean, wholly-genuine list of helper call sites as
  the population.

(`UCD-SERG/shigella#44` and its PR `#46`, filed upstream as
[`Morrison-Lab/gha#778`](https://github.com/Morrison-Lab/gha/issues/778),
2026-08-31, while making one repo's `@claude` reviewer on-request only.
`Morrison-Lab/gha`'s `claude.yml` carries **four** review-dispatch sites.
Three call the `dispatch-review` composite, at lines 1223, 1291, and 1308 of
that file at `838011e`.
The fourth is an inline `gh workflow run "$REVIEW_WF" ... -f pr_number=` at
line 1532, inside the step named `Finalize PR for issue trigger`, whose main
job is opening the PR for an issue-triggered run.
Two of the four dispatch under no review-request condition at all: the
push-triggered one at 1308 and the inline one.
The set was undercounted twice before it was derived, once from the
composite's call sites and once from the step names, and each time the
resulting list was non-empty and plausible ---
[`grep-is-not-coverage`](grep-is-not-coverage.md)'s point that a real result
settles only what it matched.
Grepping `gh workflow run` across `.github/workflows/claude.yml` and
`.github/workflows/scripts/dispatch-review.sh` reaches the inline site and
the composite's own dispatch in one pass.)

## The weakest population of all is the files already open in front of you

The section above narrows a **query** that was too narrow.
It still assumes a query ran.
The commoner failure runs none: the population is whatever files this session
happened to open, and a convention gets asserted across a corpus from the six
files that were in view.

That reads as *more* rigorous than a grep rather than less, which is why no
prompt to check arrives.
A grep returns matching lines; opening six files returns six whole files you
actually read, so the evidence feels richer.
The width is the part that never gets stated, because a file you opened is a
file you already had a reason to think relevant --- so the set is selected by
the same belief it is then used to confirm.

The consequence is specific and one-directional.
Availability sampling returns **confirmations** and cannot return a
counterexample, since a file that disagrees is exactly the file no prior step
gave you a reason to open.
So the six agreeing files are not six pieces of evidence.
They are one piece of evidence about how you chose files, and the corpus can be
unanimous in your sample while a seventh file states the opposite.

**Derive from history, not only from the current tree.**
A tree-wide `git grep` fixes the availability problem and answers only "where
does this string appear now".
When the claim is about a convention --- what the corpus *says*, and since when
--- the deriving query runs over commits:

```bash
git log --all -S '<phrase>' --oneline              # commits that changed its count
git log --all -G '<alternative>' --oneline
git log --follow -S '<phrase>' --oneline -- <file> # one file, across renames
```

That widens the **time** axis: it reaches a phrasing that has since been
removed, and the commit that made the corpus disagree with itself --- neither
of which a snapshot of the tree can show.
It does not widen the **wording** axis.
`-S` and `-G` each take a string or regex you supply, so a variant written in
words you did not think of is as invisible to them as to `git grep`; inferring
its absence from an empty result is the inference
[`grep-is-not-coverage`](grep-is-not-coverage.md) forbids.
Two flags matter: without `--all` only the current branch's history is
searched, and a `-- <path>` limit does not follow renames unless `--follow`
is given, which git accepts for a single file only.
Publish the command beside the claim, per
[`challenge-the-assignment`](challenge-the-assignment.md), so the width is
checkable rather than implied.

- **Do:** run a tree-wide or history-wide derivation before asserting what a
  corpus does, even when you have read whole files rather than grep hits.
- **Do:** treat unanimity across a hand-picked sample as a fact about the
  sampling, and go looking specifically for a file that disagrees.
- **Do:** reach for `git log --all -S`/`-G` when the claim is about a
  convention over time rather than about the current contents, and run one
  pattern per wording you can name.
- **Don't:** count files you opened for another reason as a population ---
  they were selected by the belief under test.
- **Don't:** read "I read these in full" as covering more than "I grepped";
  depth per file and width across files are different measurements, and only
  the second one bounds a scope claim.

## The instrument

`scripts/pr-sweep.py` is this rule's deterministic half for the open-PR case.
It derives the live set for one or more repos and reports which PRs are stalled, with a configurable threshold:

```bash
python3 scripts/pr-sweep.py -R Morrison-Lab/ai-config -R ucdavis/bcs
python3 scripts/pr-sweep.py -R owner/name --stale-minutes 15 --json
```

It always reports what it examined, not only what it found, so a sweep that examined nothing is distinguishable from a clean one.
Per [`algorithmatize-checks`](algorithmatize-checks.md), "which PRs are stalled" has a numeric definition over data the API already returns, so it should not cost model reasoning.
The script is also an instance of [`deterministic-tools`](../principles/deterministic-tools.md): judging coverage by eye is exactly the recurring judgment task that fragment says should become a tool.

It is **read-only reporting, not authorization**.
[`ardi`](ardi.md) limits its monitoring mandate to PRs that pass `memories/reviewing-prs.md`'s scope test (opened by or assigned to the invoking user, explicitly requested by name, or authored by the GitHub Actions app (`github-actions`)),
and a PR appearing in this sweep does not bring it into scope.
Surface an out-of-scope stalled PR to the human, who can assign it or name it;
a claim comment per [`claim-pr`](claim-pr.md) does not bring it into scope.

[`pr-status-all`](../../skills/pr-status-all/SKILL.md) remains the richer per-PR dashboard.
This is the cheap standing sweep that says where to point it.

`scripts/pr-overlap.py` is its sibling, deriving the open-PR set the same way and answering the other set-level question --- which pairs of open PRs share a file:

```bash
python3 scripts/pr-overlap.py -R Morrison-Lab/ai-config
```

The split is worth keeping straight, because "stalled" is a property of each PR and "collides" is a property of the **pair**, so no per-PR sweep can reach it however carefully it is run.
The two do not examine the same population by default, though, and the difference is one inverted flag under a near-identical name: `pr-sweep.py` skips drafts unless given `--include-drafts`, while `pr-overlap.py` includes them unless given `--exclude-drafts`.
That is deliberate --- a draft's file set collides at merge time exactly as a ready one's does --- and it means running both with no flags yields different counts, so quote which one a figure came from.
[`batch-merge-and-resolve`](batch-merge-and-resolve.md) owns the collision rule and the boundary: an intersection sees collisions and never dependencies.

## Asserting the set is EMPTY is the enumeration that skips its own check

Everything above governs a set with members: hand over the query rather than the members, and watch that the query itself is wide enough.
A claim that the set has **no** members is the same defect, and it evades both of those remedies, because there is nothing left to derive over.

`CLAUDE.md`'s merge-order section already prescribes the derivation --- "'disjoint' is a claim about their file *sets*, so derive both sets and check the intersection before asserting it".
An intersection against an empty population is vacuously empty, so that rule reports itself discharged while never having run.
The population claim therefore sits **upstream** of every check the corpus offers here, and it is the one claim nothing prompts you to make with a command.

Two things keep it from being noticed.

**The conclusion is usually correct.**
Collisions are rare, so "nothing to collide with" is right most of the time, and being right is exactly what stops anyone examining the reason.
That makes this the shape [`fail-fast-guards`](../principles/fail-fast-guards.md)'s "A proxy that answers a narrower question passes the same way" describes: a test that is usually right, for a reason it never checked.

**A reviewer will not supply the missing half.**
The premise is about the *tracker* rather than about the diff, so it sits outside what a diff review reads at all --- which is [`fully-clean`](fully-clean.md)'s ratification case one step further out.
There a reviewer inherits the author's population and verifies its members;
here there are no members to verify, so a clean verdict says nothing whatever about the claim.

The tell is a first-person scope word: "no other PR **of mine**", "nothing else in flight", "the only open one".
Each names a population nobody counted, and "mine" is doing silent work --- it can mean opened by this session or held by this account, and those differ by however many sessions are running.

Derive the population first, then the intersection over it, and publish both counts.
`scripts/pr-sweep.py` above already derives the live open-PR set, and it reports what it examined rather than only what it found, which is the property this case needs.

- **Do:** derive the population before the intersection, and report both counts --- "10 open PRs examined, 0 touching this file" is checkable, and "no others are open" is not.
- **Do:** say which population a scope word covers --- this session's PRs, the account's, or the repo's --- since the three differ.
- **Don't:** assert a set is empty from recollection;
  emptiness is the one claim that makes the derivation rule vacuous rather than merely unsupported.
- **Don't:** read a correct conclusion as evidence the premise held --- a collision-free result is the usual case whether or not anyone counted.

(Morrison-Lab/ai-config#1435, 2026-08-12.
Its PR body closed with "No other PR of mine is open, so there is no merge-order constraint and nothing to collide with", and the review confirmed the PR clean without touching that sentence.
Ten PRs were open at merge time, eight of them under the same account.
The post-merge sweep derived each one's file set against its own merge base and found 0 of 10 touching `shared/writing/ambiguous-reference.md` --- so the conclusion held and its stated reason did not.)

## A qualifier clause is a second figure, measured somewhere else

The section above governs a population nobody counted.
This governs one that *was* counted, correctly, for the figure it was counted for --- alongside a second figure in the same sentence that was measured somewhere else.

A total usually arrives with a qualifier attached: "ten open, eight of them under the same account", "forty files changed, six of them generated".
The qualifier reads as a decomposition of the total, because that is what the grammar says, and nothing in the sentence tells a reader that the subset came from a different query than the total did.

**Deriving one number in a sentence discharges the feeling of having derived the sentence.**
That is the whole mechanism.
The total is the figure the claim was about, so it gets the query, the timestamp, and the care.
The qualifier is a detail added while writing, so it gets whichever number is nearest to hand --- and that number is frequently a real one, correctly derived, against a population that has since moved.

Both figures are then individually defensible, which is why re-reading finds nothing.
Only asking **which population each was measured in** separates them.

[`ardi`](ardi.md)'s pre-push checklist already carries the nearest rule, requiring every number in a PR body to be re-derived by command and stating that "a base figure owes its own derivation rather than riding on the delta's".
Read that rather than re-deriving it here.
Two things differ.
That rule is scoped to the **PR body**, the artifact nothing re-measures, whereas a subset figure in a shared fragment ships as prose and is read long after the tracker state it described.
And base-versus-delta is one instance of a general shape: any two figures in one sentence can name different populations, whatever their arithmetic relationship looks like.

- **Do:** run a separate query for a subset figure, and name the moment both figures were measured at.
- **Do:** treat a qualifier clause as a second claim owing its own derivation, rather than as a decomposition of the figure it follows.
- **Don't:** carry a subset count measured at one moment into a sentence whose total names another --- the two populations differ by whatever moved in between.
- **Don't:** read "I derived the number in this sentence" as covering the sentence.
  The figure you derived is the one you were thinking about.

(Morrison-Lab/ai-config#1437, 2026-08-12, review finding 1.
The case record directly above shipped reading "Ten PRs were open at merge time, seven of them under the same account", and now reads "eight of them".
The total was derived against #1435's merge instant, `21:50:27Z`, and was right.
The subset was not: at that instant `the repository owner` held eight of the ten (#1393, #1411, #1413, #1417, #1420, #1421, #1422, #1436), with `claude[bot]` holding #1427 and #1434.
Seven is the same-account count of a **different** population --- the nine PRs left after #1436 merged at `21:54:09Z`, four minutes later --- so it was a real figure, correctly derived, about a moment the sentence was not describing.
Re-derived here from `list_pull_requests` over `created_at`/`closed_at` rather than from the reviewer's own number, per [`metacognitive-monitoring`](metacognitive-monitoring.md)'s rule that a finding's conclusion is the sound half and its particulars are not.)

## A count and its label can disagree about whether the subject is a member

The two sections above both fail somewhere in the derivation.
One never derives the population at all.
The other derives two figures and measures them in different places.
This one derives correctly, once, and attaches the result to a claim about a different set.

A query returns a **population**.
A claim frequently quantifies over that population **minus the subject** --- the other PRs, the remaining files, everything else in flight.
Nothing in the query knows you meant to exclude yourself, so its answer is right about the set it counted and wrong about the set the sentence names.

**The tell is a scope word attached to a figure that came from a whole-population query.**
"Other", "remaining", "else", "besides", "the rest".
Each one silently subtracts the subject from the set being described, while the number beside it still includes the subject.

That is also the empty-set section's tell, and the two point at opposite defects.
There a scope word marks a population **nobody counted**, so deriving it is the whole fix.
Here the population **was** counted, so the scope word marks a correct count of the wrong set, and the fix is a subtraction rather than a query.

**Re-deriving the same total cannot catch this, which is what lets it survive a careful pass.**
The total is not the part that is wrong.
Running the query again returns the same number, so the check that would ordinarily settle a suspect figure confirms it instead.
[`ardi`](ardi.md)'s pre-push requirement to re-derive every number in a PR body is satisfied in full by a re-run that changes nothing.
So subtract the subject explicitly, or filter it out in the query, and state which population the figure counts.

**The cheapest check needs no query at all.**
A scope-word figure usually sits beside an enumeration of the same set --- a table, a list of numbers --- which is a second and independent statement of that count.
When a body carries both, they have to agree, and a figure that disagrees with the list under it is decidable by looking.

- **Do:** subtract the subject from a whole-population count before attaching a scope word to it, and name the population the figure counts.
- **Do:** compare a scope-word figure against any enumeration of the same set beside it, since the two state one count twice.
- **Don't:** read a re-derivation that returns the same total as confirming a figure labelled "other" --- the total is the half that was already right.
- **Don't:** reach for the empty-set section's remedy here;
  that one is discharged by deriving the population, and this one by subtracting from a population already derived.

(Morrison-Lab/ai-config#1455, 2026-08-13, review round 1, non-blocking.
Its "Merge order" section read "No constraint against the **5** other open PRs" and then listed four: #1452, #1422, #1420, #1393.
The finding, verbatim: "A live count shows 5 open PRs *total* including #1455 itself, so there are 4 *other* open PRs, not 5 --- an off-by-one in the population count."
Re-derived here from `list_pull_requests` over `created_at`/`closed_at` rather than from the reviewer's own number, per [`metacognitive-monitoring`](metacognitive-monitoring.md)'s rule that a finding's conclusion is the sound half and its particulars are not: at #1455's creation, `20:22:48Z`, the open set was #1393, #1420, #1422, #1452, and #1455 itself --- 5 total and 4 others, unchanged at the review's own `20:30:47Z`.

The coincidence that hid it is worth naming, because it is what makes the re-derivation useless here.
The figure was carried from PR #1454's body, which had read "all 5 open PRs examined" over a five-row table whose first row was `**#1454** (this)` --- correct there, as a total *including* the subject.
That PR merged at `18:14:51Z` and #1455 opened at `20:22:48Z`, so one subject replaced another and the total stayed 5.
Re-deriving the total at #1455's own moment therefore returns the very figure that was wrong.)

## A closed population inside one file still needs deriving, not guessing

Everything above governs external sets --- PRs, issues, files matching a pattern --- that can grow while the work runs.
A population confined to one file, frozen at the commit being edited, cannot grow out from under you the same way.
That makes it tempting to search for the specific members a sweep expects to be affected, rather than deriving the whole set --- and the temptation runs backwards, because a **closed** population, per the closedness test above, is exactly the one a derivation can enumerate completely.

A back-reference sweep that bumps one section's ordinal (fifth to sixth, say) has to update every downstream reference to the old count.
The natural query names the strings the sweep expects to be stale --- the old ordinal word, the old count phrase --- and that query is unsound by construction: it can only match text that still says the *old* value, so a section whose own back-reference was never in the search terms passes the sweep untouched and collides with the section just bumped.

The remedy is this fragment's own rule, applied to a smaller population: derive every ordinal and count-word the file contains with one query covering the whole class, and read the resulting sequence for internal consistency, rather than searching for the handful of strings predicted to need a fix.

- **Do:** enumerate every ordinal or count-word in a file with one query covering the whole class, before touching any of them.
- **Do:** read the resulting sequence for collisions and stale back-references across the whole file, not only near the edit.
- **Don't:** grep for the specific old strings a sweep expects to be stale --- that query cannot match a value it was never told to expect.
- **Don't:** treat a within-file population as exempt from this fragment's rule merely because it cannot grow while you work;
  it still needs deriving rather than guessing.

(Morrison-Lab/ai-config#1864, 2026-08-21, review comment [3834448521](https://github.com/Morrison-Lab/ai-config/pull/1864#discussion_r3834448521): a PR bumped `shared/workflow/verify-the-right-artifact.md`'s "interpreter's own defaults" section from "fifth" to "sixth adjacent artifact", correctly, but its own back-reference sweep grepped for `four recognizable shapes` and `a fifth adjacent` --- strings that, by construction, cannot match `sixth` or `The five above`.
The downstream section "A sixth: the fact that a check ran..." kept its stale ordinal and collided with the newly bumped one.
The author's own fix commit named the mechanism directly ([comment 3834476467](https://github.com/Morrison-Lab/ai-config/pull/1864#discussion_r3834476467)): "I grepped for the strings I *expected* to be stale...
Derive the population of ordinals; do not search for the ones you predict.")

## An enumerated summary of review findings inside a brief can suppress a valid rebuttal

The population inside one review comment is closed --- it will not gain a
finding while the subagent works --- so the closedness test above would wave
it through.
What breaks is different: enumerating the findings for the subagent, rather
than handing it the query that reads them, hands over your own summary of
what the review said instead of the review itself.

A brief that told a subagent "three findings: A, B, C" produced worse work,
in one observed case, than a brief that instead told it to run the deriving
command itself (`gh api repos/<owner>/<repo>/issues/<n>/comments | jq ...`)
and read the findings directly.
The subagent given the command used the freedom to REBUT one finding with
measured evidence, rather than complying with the summary of it it would
otherwise have had to take on faith.
A hand-summarized "three findings" is itself an assertion the receiving
agent has no way to check without re-deriving the same data --- the same gap
[`challenge-the-assignment`](challenge-the-assignment.md)'s brief-authoring
section names for a state or count claim, applied here to review findings
specifically rather than to file contents or a corpus fact.

- **Do:** brief a subagent with the command that derives the review
  findings, not with your own enumeration of them.
- **Do:** treat a subagent's rebuttal of a finding you summarized as a
  legitimate outcome of giving it the primary source, not as a failure to
  follow the brief.
- **Don't:** assume enumerating findings is safe merely because the
  population is closed --- closedness rules out the set growing, not the
  summary being wrong.

**The same shape recurs with no review comment in it at all: a brief can hand over an enumeration of a fixed schema, and the recipient inherits an incomplete one exactly as it inherits an incomplete finding-summary above.**

Review findings are one instance of a closed population that still needs deriving rather than summarizing;
a static specification --- a schema's set of element names, a config's list of valid keys, an API's set of fields --- is another.
Both are closed in the sense the test above means (nothing adds a member while the work runs), and both fail the same way: the enumeration was simply incomplete *when written*, the recipient has no way to tell a complete list from a truncated one, and every artifact built on it inherits the gap.

A brief listing 18 OOXML math structure tags, meant as the complete set an implementation had to handle, omitted `m:m`.
The list originated in scratch tooling that had never been checked against the schema itself, and was carried faithfully from there into an issue filed as the specification, and from there into an implementation that handled exactly the 18 tags named and no others --- each artifact agreeing with the one before it, because each inherited that source rather than checking it.
The fix that worked was not adding `m:m` to the list;
it was telling the recipient to re-derive the tag set from the schema instead of from the list, which turned up a second gap nobody had found by reading the list at all.

- **Do:** when a brief needs a fixed schema, config, or API's full set of names, point at the authoritative source (the schema file, the spec, the API reference) and ask the recipient to derive the set from it, rather than pasting the set you already have.
- **Don't:** trust an enumeration merely because it is long, specific, and already agreed with by every artifact that copied it --- agreement among copies is evidence about the copying, not about the source.

## Which local checks predict CI is itself a derivable set, not a remembered one

Everything above governs a set of **work items** --- PRs, issues, files,
findings.
The same failure recurs one level down, over a set of **checks**: which
local commands to run before a push, so CI comes back green on the first
try.
That list looks closed --- it is fixed by `.github/workflows/validate.yml`
at the commit you are pushing, not something a bot or a peer can add to
mid-task --- and the closedness test above would wave it through on that
basis.
What breaks is the same gap [`A derivation is still an enumeration of one
pattern`](#a-derivation-is-still-an-enumeration-of-one-pattern) names for a
search pattern: a hand-picked subset of the checks is a **narrower**
enumeration than the population, chosen from memory of which checks matter
rather than derived from what CI actually runs, and it is non-empty and
plausible in exactly the way that section says makes an incomplete match
invisible.

Picking checks by hand fails in the ordinary way: a check that exists locally
and is simply not chosen.
Two pushes on one PR each hit this, on a different check both times ---
`check-ascii-punctuation.py` first, then `gen-hooks-plugin.py --check` ---
because each pre-push pass reconstructed "the checks that matter" from
recollection of the diff rather than from the workflow file CI actually
reads.

`scripts/run-local-validation.py` is the instrument, and it already exists
for exactly this reason (ai-config#1940, ai-config#1262): it parses
`validate.yml` and runs every step it finds, rather than a curated subset,
and reports what it could not run locally and why, so a check it skipped is
visible rather than silently absent.
It runs the steps in a throwaway worktree holding the working tree as `git add -A` would stage it,
so a checker that lists `git ls-files` sees a new, unstaged file as CI will (ai-config#4910);
`--in-place` restores the old behaviour.

```bash
python3 scripts/run-local-validation.py                # every derivable step
python3 scripts/run-local-validation.py --only 'punctuation|hooks'   # scope a slow run
python3 scripts/run-local-validation.py --list          # show the derived plan without running it
```

**A fix sitting uncommitted in the working tree looks identical to a fix
that shipped, and this is the same substitution
[`verify-the-right-artifact`](verify-the-right-artifact.md) names for every
other artifact --- the local tree is an adjacent copy of what actually gets
pushed, not the thing itself.**
Running the deriving script against an uncommitted edit proves the edit
would pass, and says nothing about the commit that is about to leave the
machine.
Commit before the derived run, the same way that fragment's own "a local
composite is not yet the reusable-workflow chain" caution applies to
checking the wrong revision generally.

- **Do:** derive the pre-push check list from `scripts/run-local-validation.py`
  rather than reconstructing it from memory of the diff.
- **Do:** commit before running the derived list, so a pass proves something
  about the commit that will actually be pushed.
- **Don't:** hand-pick a subset of checks because the diff "obviously" only
  touches one of them --- that is the narrow-pattern failure this fragment
  already names, applied to a check list instead of a search term.
- **Don't:** trust a clean local run against uncommitted changes as evidence
  about what CI will see.

The same substitution happens one level up, when a conductor writes the pre-push list into an implementer's brief.
A hand-written list is the author's recollection of the checks that matter, passed to an agent that cannot tell what it omits.
The brief also owes the implementer the size cap, since the review round is the most expensive place to find it.

- **Do:** name `python3 scripts/run-local-validation.py` in an implementer brief in place of a list of validators.
- **Do:** state the size cap in [`small-prs`](small-prs.md) and say to measure `git diff --shortstat origin/main...HEAD` after the first commit.
- **Do:** say that a new check script or hook needs a writer instruction and a reviewer instruction, which `scripts/check-check-has-instructions.py` enforces.
- **Don't:** list validators by hand in a brief.
- **Don't:** leave the size cap for the review round to discover.

(Morrison-Lab/ai-config, 2026-11-18, a GIA session: the conductor briefed two worktree-isolated implementers with `check-mutation-anchors`, the full `test_hooks.py` and a `load_sibling` grep.
[#5781](https://github.com/Morrison-Lab/ai-config/pull/5781) then failed CI on checks the brief never named:
`new-line-breaks` (a long line with a mid-line semicolon)
and `check-unpinned-git-fixtures.py` (an unpinned `git init` in a new test).
The `validate` job stopped at the second under `bash -e`, before `check-check-has-instructions.py` ran;
that check also failed at commit `c90fdae`, where the new hook had no reviewer instruction:
`scripts/check-check-has-instructions.py --base origin/main` printed `FAIL: added check(s) hooks/no-unnamed-repo-pr.py without a reviewer instruction (.claude/agents/*.md)`.
It also reached 787 lines against the 300-line cap and needed a scope cut after a full review round.
[#5782](https://github.com/Morrison-Lab/ai-config/pull/5782) was the other implementer's PR, briefed the same way.)

(Morrison-Lab/ai-config, 2026-09-09, manuscript-review session: two
successive pushes on one PR each ran a hand-picked subset of local checks
and each failed CI on a check that was never in that subset --- first
`check-ascii-punctuation.py`, over a curly apostrophe inside a new hook's
regex character class; then `gen-hooks-plugin.py --check`, over the
generated plugin mirror left stale after registering that hook.
`scripts/run-local-validation.py` derives the full step list from
`validate.yml` and was available the whole time.

That availability is the sharp part.
[ai-config#1940](https://github.com/Morrison-Lab/ai-config/issues/1940),
the issue that built the script, records three occurrences of this same
hand-picking failure in a single session on 2026-08-22, and diagnoses one
of them in terms that apply unchanged here: the rule "existed, was loaded,
and did not fire".
The two failures above are the fourth and fifth, and they happened after
the instrument written in response to the first three already shipped.
So a further rule is not what this needs.
Read it instead as the case `deterministic-tools` names: once an
instrument exists, the remaining failure is not knowing the rule but
reaching for the instrument, and the only fix that generalizes is to make
the derived run the default pre-push action rather than a thing to
remember.

Sixth and seventh, 2026-09-10, on two consecutive PRs of one session.
The sixth is
[ai-config#3524](https://github.com/Morrison-Lab/ai-config/pull/3524),
failing the `Check the hooks-only skills-directory plugin is in sync` step ---
`gen-hooks-plugin.py --check`, the *same* check as the fifth occurrence above,
missed again with this section already written.

The seventh is
[ai-config#3528](https://github.com/Morrison-Lab/ai-config/pull/3528), which
went red twice on `Run hook-runner tests` --- `test_test_hooks.py`, enforcing a
no-bare-`python3` convention from ai-config#2098 that the author had never
read.
It is worth separating from the six before it, because it is not the
hand-picking this section describes.
What had been run was the new hook's own suite,
`hooks/test-warn-generated-file-stale.py` --- complete and correct *for the
artifact*, and passing honestly.
A file's own tests are written by whoever wrote the file, so they encode what
that author already understood, which is exactly the set of conventions they
were never going to violate;
the unread ones live in the suites that range over a whole *class* of file.
So the population narrowed here is not the check list but the class the checks
range over, and picking the artifact's own suite feels like having checked in a
way that picking three checks from memory does not.

The first draft of this very entry attributed both failures to #3528.
The step names above are what settled it, and they are the artifact to read:
`gh run view <id> --json jobs --jq '.jobs[].steps[] | select(.conclusion=="failure") | .name'`
names the failing step, where the job log's own `FAIL:` lines include ones
tests print deliberately.)

Eighth, 2026-09-15, across the eleven rounds that ran checkers within one fourteen-round review cycle, and it is recorded for two mechanisms rather than for the rule --- which by this point has been written, instrumented, and re-broken seven times, so an eighth statement of it would add nothing.
Each round ran an ad-hoc list of about eight checkers;
`ls scripts/check*.py` returns thirty-four, and `validate.yml` carries 104 `run:` steps.
`scripts/check-python-escapes.py`, a step in `validate.yml`, was RED for four rounds without being noticed.

**The documented instrument existed and was unusable on this platform, which is a different failure from not reaching for it.**
`run-local-validation.py`'s `run_step` spawns a bare `"bash"`;
on Windows `CreateProcess` finds `System32\bash.exe`, the WSL launcher, before `PATH`, so every derived step ran inside WSL, where `git` against a Windows worktree returns 128.
Thirteen of its fourteen reported failures were phantom.
Filed as [ai-config#3724](https://github.com/Morrison-Lab/ai-config/issues/3724).
So the sections above are satisfied in form --- the instrument exists, it was known, it was pointed at --- and the derived run still did not get used, because its output was not trustworthy enough on this machine to read closely.
A documented instrument that misreports on your platform is worse than no instrument, because it trains the reader to discount the one artifact that would have shown the red check, and a genuine failure then arrives dressed as the phantoms.
Note where that leaves the remedy the fourth and fifth occurrences reach for: making the derived run the default pre-push action does not help while the default is wrong here, so the platform defect outranks the habit defect and has to be fixed first.

**The tell that let the red check hide is worth naming on its own, because it survives every fix above.**
`check-hook-output-shape.py` had been printing the escape warnings ABOVE its own `OK:` line the whole time, and exiting 0.
The exit status was read; the lines above it were not.
A success line is a summary of a predicate in exactly the sense [`get-under-the-hood`](../principles/get-under-the-hood.md)'s third refusal shape describes, and an interpreter warning riding above it is outside what that summary covers.

**A local-versus-CI settings divergence was the first explanation reached for here, and it is wrong --- recorded because it is the plausible one.**
The strict filter `PYTHONWARNINGS="error::SyntaxWarning,error:invalid escape sequence::"` is set by `scripts/test_hooks.py`, not by any workflow file, and it is set unconditionally in `run_one_suite`'s environment --- so it applies the same way locally as in CI, and there is no laxer local setting to blame.
Nor does a suite raising `SyntaxError` under it vanish from the count: `run_one_suite` returns 1 on a non-zero exit, and the runner's `N/N ... passed` line is computed as `n_suites - suite_failures`, so such a suite is reported as a failure rather than silently dropped.
The escape hid by being a warning above a success line, which is the whole of the mechanism;
attributing it additionally to an environment gap would have been a second cause invented to explain what the first already covers.

- **Do:** read a checker's full stdout, not only its exit status --- a warning printed above a success line is invisible to `rc` by construction.
- **Don't:** reach for a local-versus-CI environment divergence before checking where the setting is actually set;
  a runner script can impose the same strictness on both, and this one does.
- **Don't:** count an instrument as used because it exists and was named;
  the question is whether its output was trusted enough to act on.

Ninth, 2026-10-08, on [ai-config#4398](https://github.com/Morrison-Lab/ai-config/pull/4398), and the population narrowed this time was **the workflow file's jobs**.
The pre-push pass ran every `run: python3 ...` step of `validate.yml`'s `validate` job, by hand.
The PR went red on `new-line-breaks`, a sibling job in the same file, whose blocking check step is `uses: Morrison-Lab/gha/check-new-line-breaks@...`.
Two gaps compounded.
The pass covered one job of the file, and a `uses:` step has no `run:` line, so even a scan of every job's `run:` lines skips it.
(Since then the same job has gained an advisory `run:` step, so it is no longer invisible to such a scan,
but its `uses:` step still is.)
`run-local-validation.py` already covers that job: it maps the `uses:` step to the vendored copy, `scripts/vendor/gha-check-new-line-breaks.py`, and runs it with the job's own `with:` inputs.
It also runs every sibling job's own `run:` steps against `--base` ([ai-config#5656](https://github.com/Morrison-Lab/ai-config/issues/5656)).
Export the PR description as `PR_BODY` when a step should read it, such as for a `skill-impact:` line.
When only that one job is wanted, scope the same derived run to it rather than retyping the job's `with:` inputs by hand:

```bash
python3 scripts/run-local-validation.py --base origin/main --only new-line-breaks
```

- **Do:** count every job in the workflow file, and every `uses:` step in each job, as checks when listing what CI runs.
- **Don't:** treat "every `run:` step of `validate.yml`" as the complete set;
  a `uses:` step of a composite action has no `run:` line to find, whichever job it sits in.

### A red job with one named failure is not evidence about its later steps

The occurrences above are about which checks get **run**, and whether their output is then read.
This one is about what a red run, once you have it, actually **tells** you --
and it is a derivation from how GitHub Actions executes a job, not a judgment
call.
A job's steps run in order, and by default a failing step stops the job: every
step after it is skipped and never reports pass or fail at all.
So a job that goes red on step 4 of 9 has said something about step 4, and
said nothing whatsoever about steps 5 through 9 -- not that they passed, not
that they failed, nothing.
Reading a single named failure as "only that one thing is wrong" treats
silence from the unexecuted steps as a clean bill of health, when it is not
even a report.

The same instrument this section already names, `scripts/run-local-validation.py`,
is also the remedy here: it runs every derivable step locally regardless of
whether an earlier one failed, so a local pass covers the steps CI's own
fail-fast job order would have hidden behind the first red one.
Where only CI's own run is available, treat a failure on step N as licensing a
claim about step N alone, and re-run (or read the workflow's `continue-on-error`
settings, where present) before asserting anything about N+1 onward.

- **Do:** read a CI failure as information about the failing step only, never
  about the steps after it in the same job.
- **Do:** run the full derived local check list (`scripts/run-local-validation.py`)
  rather than fixing the one named failure and re-pushing to find the next one.
- **Don't:** report "everything else passed" from a job that never ran the
  rest of its steps.
- **Don't:** treat a green re-run after fixing one step as proof the fix is
  complete -- it proves the run got further, not that nothing later is wrong,
  until the whole job goes green.

(Morrison-Lab/ai-config#3647, 2026-09-14: a pre-push pass ran nine local
checks chosen from a sense of which ones the diff touched, all green, then
pushed.
CI's `validate` job failed at `scripts/check-unpinned-git-fixtures.py`,
over a `git init -q` in a test fixture missing `-b main` -- a check on the
list `run-local-validation.py` derives from `validate.yml`, simply not among
the nine hand-picked ones.
The red run named only that one step; the near-miss was reading the rest of
the job as therefore fine, when the job's own fail-fast step order meant every
step after the fixtures check had not run at all.)

## In review

Flag a brief, a plan, or a skill step that hands an agent a hard-coded list of PR or issue numbers to work through, where the tracker could gain another before the work finishes.
Ask for the query instead.
This is [`avoid-hardcoding-external-data`](../coding/avoid-hardcoding-external-data.md) applied to work items rather than to documentation: that fragment's "prose enumerations rot unnoticed" section is the same argument about a different artifact, and its remedy is the same one --- replace the list with a pointer, rather than refreshing the list and resetting the clock.

- **Do:** hand over the query that derives the set, and re-derive it once per pass.
- **Do:** state the examined count alongside any finding count, so a sweep that examined nothing is distinguishable from a clean one.
- **Do:** before you call the rollout of a vendored file complete, find every copy with a code search over the organization for the file's name (`gh api -X GET search/code -f q='filename:<name> org:<owner>'`), and name each hit.
  The 2026-12-20 dependency-tree rollout covered five sites from memory and missed two more that held copies ([lads#25](https://github.com/Morrison-Lab/lads/pull/25), [itds#240](https://github.com/Morrison-Lab/itds/pull/240)).
- **Don't:** hand an agent a list of item numbers when something else can add to that set while the work runs.
- **Don't:** treat "every item on my list was handled" as evidence that everything was handled --- that is the claim the list cannot support.

(Morrison-Lab/ai-config#960, 2026-07-30/31: agents were dispatched with enumerated PR numbers, and one brief said "#937, #939, #943, #946 are already CLEAN --- leave them alone", which was true when written.
Both #943 and #946 gained an open review thread within minutes, and nothing was watching them for 73 minutes.
Then #953 and #954 were opened by other sessions afterward, so no brief contained them, and #954 sat with two failing checks for 26 minutes.
Later still came #957.
Running the sweep built for this issue at 07:35Z reported #943 and #946 stalled at 83.5 and 81.7 idle minutes with unresolved threads, and #954 stalled with a genuinely failing `validate` --- the three PRs no list contained.)
