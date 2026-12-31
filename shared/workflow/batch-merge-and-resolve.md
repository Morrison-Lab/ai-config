When several open PRs need syncing or conflict resolution, do them **together in
one pass**, not one at a time as each conflict flag appears.
Batch merge and resolve is the default, not a special-case recovery for when
serial chasing has already failed.

Worked-example case records for the rules below live in
[`batch-merge-and-resolve.cases.md`](batch-merge-and-resolve.cases.md), moved out of the auto-loaded context.

This is a third merge topology, alongside the two the corpus already covers.
[`sync-with-main`](sync-with-main.md) is one branch against a moving `main`.
[`ultracode-merge-conflicts`](ultracode-merge-conflicts.md) is many merge points
inside one orchestrated session.
This fragment is the **queue**: N independently driven PRs against one base that
moves while you drive them.
The unit of analysis is the set, and several of the properties below exist only
at the set level --- they are invisible to any amount of care taken per PR.

## Why serial resolution structurally cannot converge

The argument is quantitative rather than a matter of taste, so measure it rather
than judging it.

Two intervals decide it:

- **The base branch's merge interval** --- how often `main` moves.
- **The review round** --- how long from your push to a posted verdict at that
  head, including CI.

When the merge interval is **shorter** than a review round, per-PR conflict
chasing is a treadmill by construction.
You merge `main` in, CI starts, and `main` moves again before the verdict lands,
so the PR is dirty again at the moment it would otherwise have been ready.
Each lap costs a full CI cycle and a review round and converges on nothing.
Nothing reports this, because every individual lap looks like progress.

Both numbers are one command each, which makes this an
[`algorithmatize-checks`](algorithmatize-checks.md) case rather than a judgment
call:

```bash
# Merge interval on the base branch, over the last N landings.
git fetch origin main -q
git log origin/main --first-parent -10 --format='%ct' |
  awk 'NR==1{hi=$1} {lo=$1; n++} END{printf "n=%d span=%.1f min mean=%.1f min\n",
       n, (hi-lo)/60, (hi-lo)/60/(n-1)}'

# Review-round duration: your push to the review check completing.
gh pr checks <N> --repo <owner>/<repo> --json name,startedAt,completedAt
```

**Count first-parent commits, not merge commits.**
`git log --merges` returns nothing at all in a squash-merging repo, so a merge
rate measured that way reads as zero and silently argues that serial chasing is
fine.

## A `DIRTY` flag has two meanings, and only one is a defect

This is the operative half of the rule, because it decides what you do next.

- **Stale.** The PR's own content is clean; `main` has moved underneath it.
  Nothing about the PR is wrong.
  Staleness is resolved **once, at merge time**, and resolving it earlier buys
  nothing that lasts.
- **Defective.** The PR's own change genuinely disagrees with something that
  landed --- it edits a passage `main` rewrote, or duplicates work that merged.
  This needs a human decision and does not resolve itself.

Serial chasing treats every flag as the second kind.
That is what makes it expensive: a stale PR re-synced eagerly spends a CI cycle
and a review round to reach a state that will expire again within one merge
interval.

Tell them apart by asking whether the conflicting hunks are yours.
A conflict confined to regions your branch never edited is staleness.
A conflict inside your own added lines is a real disagreement.

- **Do:** batch the stale ones and resolve them in a single pass close to when
  they will actually merge.
- **Do:** treat a conflict inside your own hunks as immediate ARDI work,
  separately from the batch.
- **Don't:** re-sync a PR the moment its flag flips, when the merge interval is
  shorter than the round that re-sync will trigger.
- **Don't:** read `DIRTY` as "this PR is broken" --- most of the time it is a
  statement about `main`, not about the PR.

## Look for the PRs a merge will affect, and tell them

On 2026-12-30, [csci201#339](https://github.com/Morrison-Lab/csci201/pull/339) closed an issue and merged while three open PRs from another session worked on that issue.
Nobody had looked for them.
The session could not message the one that owned them, so it asked the user to pass the news on, and the user replied "why didn't you comment on those prs" ([ai-config#7863](https://github.com/Morrison-Lab/ai-config/issues/7863)).

Before you start on an issue, and again before you merge, look for open PRs that your change affects:

- a PR that names an issue yours closes;
- a PR that edits a file yours edits (`python3 scripts/pr-overlap.py -R <owner>/<repo>`);
- a PR that rests on a decision yours changes, which you find only by reading the ones above.

When two PRs rest on different decisions, find the later decision before you merge either one.

Then comment on each PR that your work affects and that another session or person is driving.
Say what changed, with a link, and what that PR now needs to change.
A PR comment reaches whoever picks the PR up next, even when you cannot message its session.
Comment without asking first when the PR passes the [scope test](pr-scope.md), and every PR opened under the user's own login does, whichever session or project opened it.
A PR that fails the test still gets a report to the user and no comment.

`scripts/check-pr-fully-clean.py` fails while an open PR names an issue this PR closes, neither names the other, and no comment there names this one.
It cannot see a shared decision with no shared issue, and it does not read what the comment says.

- **Do:** comment on the affected PR in the same turn that you find the effect, before you report it to the user.
- **Don't:** ask the user to relay the news to another session, or call the comment optional because you could not reach that session.
- **Don't:** push to the other session's branch in place of the comment.

## Look for conflicts right after a merge

GitHub sends no event when a pull request becomes conflicted, so look when a merge into its base is reported, whoever merged it.
Ezra merged a batch on 2026-12-25 and had to ask twice for the conflicts it caused ([ai-config#7441](https://github.com/Morrison-Lab/ai-config/issues/7441)).

- **Do:** after any merge into a base branch, read `mergeable_state` for each open pull request you drive there, and resolve every `dirty` one in the same turn.
  GitHub computes it lazily, so read again when it says `unknown`.
- **Don't:** wait for the user to ask, or trust a clean local merge of a file with `merge=union`:
  GitHub ignores that setting and reports the conflict, and the union merge dropped a closing brace from `references.bib` each time.

`hooks/remind-conflicts-after-merge.py` reminds when a notice says a pull request the session watches has merged.
It cannot see a merge the session is not told about.

## A conflict your sweep found is not a conflict your merge caused

The section above splits a `DIRTY` flag by whether the PR's own content is
wrong, which is a question about the PR.
There is a second question, about **you**: of the conflicts a post-merge sweep
turns up, only some were caused by the merge you just made.
The rest predate you --- a stale backlog collides on `DESCRIPTION`, a word
list, a directory deleted months ago --- and were conflicting before you
arrived.

Both axes are needed, because a conflict can be stale by that section's test
and still be yours.
Collapsing them prescribes one action for both, and on a repo whose PRs have
been open for months that means claiming and resolving other people's branches
for no reason.

Attribution is mechanical, and it runs **before** the claim rather than after.
Deletions and renames are what to intersect, because they are what breaks a
branch that still references the old path:

```bash
git diff --name-status -M "$merge^1" "$merge" | grep -E '^(D|R)'
```

A conflicting path in neither set can still be yours, because two PRs that change the same lines conflict too.
Compare the PR's head with the base before and after the merge:

```bash
git merge-tree --write-tree "$merge^1" <pr-head>   # exit 0: clean before the merge
git merge-tree --write-tree "$merge" <pr-head>     # exit 1: conflicts after it
```

Clean before and conflicting after means that your merge caused it, whatever the paths say.
[csci201#344](https://github.com/Morrison-Lab/csci201/pull/344), since closed, was such a case on 2026-12-30: the merge had only changed and added the files it conflicted on.
A path in neither set, on a PR that already conflicted before the merge, is drift.
The intersection subtracts as well as adds, which is the half a detector cannot
supply: a PR conflicting on a *similarly named* file that some older commit
deleted is exonerated outright, not merely deprioritized.
Settle that with `git log --diff-filter=D -- <path>`, noting that a shallow
clone answers "never deleted" for anything removed before its window
([`memories/claude-code.md`](../../memories/claude-code.md)).

**`git show --name-status <merge>` prints no file list at all on a true
merge**, and it is the natural command to reach for here.
A true merge has two parents, and `git show` defaults to the combined (`--cc`)
diff, which omits any path matching some parent --- on a clean merge that is
every path, so it yields an empty attribution set.
Grepping that output for `^[ADMR]` then returns 3, because `Merge:`, `Author:`
and `Date:` each begin with one of those letters.
A squash merge is an ordinary single-parent commit and is diffed normally, so
`git show` would serve there.
That is the reason to standardize on the `git diff` form: it is correct under
both merge styles, and which style produced the commit in front of you is a
property of the repo's settings rather than of the commit.
So its empty answer and its broken answer look alike, per
[`fail-fast`](../principles/fail-fast.md).
Use the `git diff <merge>^1 <merge>` form above.

Then match the response to scope, not only to cause.
A conflict you caused on a PR that fails `memories/reviewing-prs.md`'s scope
test is a report to the user naming the deletion or rename and where the
content went, and the PR is left untouched: no comment, no push.
On a PR that passes the test, [`sync-with-main`](sync-with-main.md) does
prescribe pushing the re-applied change to the sibling branch, and that fits
a CI workflow in a repo you drive.
It does not fit a release branch carrying an out-of-band process a push can
disrupt, which gets the report instead however it scores on the test.

- **Do:** derive the merge's own deleted and renamed paths, and intersect them
  with each conflict before claiming anything.
- **Do:** report both counts --- conflicts found, and conflicts caused --- so
  the gap between them is visible rather than implied.
- **Do:** report to the user rather than push or comment when a conflict you
  caused sits on a PR that fails the scope test.
- **Don't:** read a post-merge sweep's hit list as your work queue; on an old
  backlog most of it predates your merge.
- **Don't:** derive that path set with `git show` --- it reports nothing for a
  true merge, and a naive grep of its header reports three phantom paths.
  It happens to work on a squash merge, which is what makes reaching for it
  unreliable rather than simply wrong.

## A stacked PR is the one conflict that intersection cannot attribute

The section above is right about drift and blind in exactly one case, and it
is the case where the merge is unambiguously at fault.
A PR **stacked** on the PR you just merged conflicts on the paths that merge
**modified and added**, never on the ones it deleted or renamed.
So the intersection comes back empty, the rule reports drift, and the one hit
in the sweep your merge definitely caused is the one it tells you to skip.

The mechanism is the squash.
A squash merge writes a single new commit on the base branch, so the merged
PR's own branch commits never become ancestors of it.
A PR stacked on that branch therefore keeps its old merge base, and its diff
re-shows the merged content as though it were new.
Nothing in that requires a deletion or a rename, which is why a
deleted-or-renamed path set is the wrong instrument for it.

**The pre-merge check already exists and is scoped to the wrong trigger.**
[`memories/git-branches.md`](../../memories/git-branches.md) and
[`stack-prs`](../../skills/stack-prs/SKILL.md) both prescribe
`gh pr list --base <branch>` before merging, and both gate it on
`gh pr merge --delete-branch`, whose harm is the dependent PR being
auto-**closed**.
A plain squash merge passes no such flag, so neither rule fires, and the
dependent is orphaned regardless.
Omitting the flag does not help either in a repo that deletes merged head
branches on its own, since the branch goes away whatever you passed.

**The asymmetry is what makes this a rule rather than a call for more care.**
The merging party holds the information and pays none of the cost: the
dependent declares the dependency in its own body, and its base ref names the
branch.
The dependent's owner pays all of it and cannot prevent it.
`CLAUDE.md`'s three merge-order surfaces all sit on the **dependent** PR, so
not one of them is visible from the PR being merged.

So run the base query before **any** merge rather than before a
`--delete-branch` one, and treat a conflicting PR whose base was your merged
branch as caused by you whatever the intersection says.
[`cascade`](../../skills/cascade/SKILL.md) is the remediation once it has
happened.

**This is the merging party's half of a mechanism the corpus already covers
from the other side.**
[`use-existing-pr-branch`](use-existing-pr-branch.md)'s "A stacked PR reaches
that bloated state with no push of yours at all" section describes the same
squash-and-retarget from inside the **dependent** PR's own session, and owns
the recovery: read the diff and commit counts rather than resolving the
conflicts, since re-litigating already-merged content is what the apparent
conflict invites.
Neither section subsumes the other, and the split is the point --- one is a
pre-merge obligation on a party who will never see the symptom, the other is a
post-hoc recovery by the party who does.
Read that section when a PR of yours goes dirty for no reason you can find, and
this one before merging anything.

- **Do:** run `gh pr list --base <branch>` before merging any PR, not only one
  you are about to merge with `--delete-branch`.
- **Do:** exempt a PR stacked on your merged branch from the deleted-or-renamed
  intersection, since a squash orphans it without deleting anything.
- **Don't:** read an empty intersection as drift when the conflicting PR's base
  was the branch you just merged.
- **Don't:** rely on the merge-order surfaces to warn you --- every one of them
  sits on the dependent PR, which the merging party is not reading.

(Morrison-Lab/ai-config, 2026-08-16: PR #1504 was squash-merged as `41d82611`
with no check for dependents.
PR #1507 was stacked on its branch and said so in its own body.
The squash left `git merge-base --is-ancestor` reporting `#1504`'s branch tip
as unreachable from `main`, so `#1507`'s merge base stayed at `4a1e317b`, and
`git merge-tree` over that base reported 10 conflict markers where it had
reported none.
The attribution set is what settles the rule:
`git diff --name-status -M 41d82611^ 41d82611 | grep -E '^(D|R)' | wc -l`
returns 0, while `#1507` conflicts on `README.md`,
`scripts/check-hook-catalog.py`, and `scripts/test_check_hook_catalog.py` ---
paths that squash recorded as `M`, `A`, and `A`.
The remedy the existing rules prescribe was also inoperative: five of five
recently merged head branches whose PRs had closed were gone from
`git ls-remote --heads origin`, the sixth surviving only because an open PR
still used it, so this repo deletes merged head branches whatever
`--delete-branch` says.
The dependent was retargeted rather than closed, so the harm was the orphaned
base rather than the closure the existing rules guard against.)

## Independent per-PR checking cannot see pair collisions

Every PR can be individually clean against `main` while two of them conflict
with each other.
No amount of per-PR diligence finds this, because the comparison that would
reveal it is never made: each PR is checked against the base, and never against
its siblings.

The collision surfaces at merge time, on whichever PR merges second, as a
conflict its author did not create and has no context for.

### Start with the file-set sweep, then merge-tree what it flags

`scripts/pr-overlap.py` is this section's deterministic half.
It derives the open-PR set live for one or more repos and reports every pair sharing at least one file, alongside the number of pairs it examined:

```bash
python3 scripts/pr-overlap.py -R <owner>/<repo>
python3 scripts/pr-overlap.py -R <owner>/<repo> --strict --json
```

The two instruments answer different questions, and the file-set one is the cheaper and wider of the pair, so it goes first.
It flags many pairs `merge-tree` would call clean, since two PRs editing distant parts of one file share the file and still merge without conflict.
Run `merge-tree` on the flagged pairs to find which of them actually conflict.

Wider is not the same as a **superset**, though, and treating it as one would license stopping at whatever the sweep flagged.
A rename is the counterexample: GitHub's GraphQL API reports a renamed file by its new path only, so a PR renaming `foo.yml` and a PR still editing `foo.yml` would intersect empty while conflicting at merge time.
`pr-overlap.py` folds the pre-rename path back in from REST for exactly that reason, and a hand-run `gh pr diff --name-only` comparison does not.

One collision runs the other way, and is the reason the file-set sweep is not merely a cheap approximation of the conflict scan.
**Identical file sets** are often one change implemented twice, and when they are, both sides carry the same content and merge cleanly, so no conflict scan can see them at all.
Confirm the contents match before treating such a pair as a duplicate, since set equality is not content equality: two PRs editing the same two files differently have an identical file set and genuinely conflict.
That is why the script reports identical sets separately from partial overlaps rather than folding them together.

**When neither instrument is available, the fallback's *range* decides whether the intersection means anything, and the wrong one inflates it silently.**
`pr-overlap.py` needs `gh`, and so does the `gh pr diff --name-only` fallback beside it, so a session without `gh` reaches for raw git and has to pick a range.
`git diff --name-only <yours>..origin/main` is the natural-looking choice and is wrong: a two-tip comparison reports every file the two tips differ in, which includes **your own** changed files.
The intersection then comes back containing your entire file set, and the reading it invites --- that the base collides with everything you touched --- is the opposite of the truth, since those files are yours and the base has not touched them at all.

The failure direction is what makes it worth a rule.
An inflated intersection manufactures a merge-order constraint that does not exist, which `CLAUDE.md`'s "Surface merge-order constraints" section would then have you announce, draft-gate, or sequence around.
It is also self-corroborating: the paths it lists are real, they are genuinely in your diff, and every one of them checks out individually.

Take the other side's file list from the commits themselves --- `git show --name-only --format= <sha>`, or `git diff --name-only <base>...<head>` with three dots --- so the set is what that side changed rather than what the two tips differ in.
See [`git-diffing.md`](../../memories/git-diffing.md)'s "Picking the diff range" section for why the two-dot form behaves this way.

The zero this produces still needs the control the "Any conflict sweep needs a negative control" section below requires, and the wrong query above is **not** that control.
Swapping the query changes the input list, so its non-zero says nothing about whether the *correct* query can find a collision --- if the correct query returned empty for an unrelated reason (a mistyped SHA, a dropped `--format=`, a base that advanced by more than the one commit you looked at), the wrong query still returns your whole file set and still reads as discriminating.

Run the **correct** query against a base commit you already know touches one of your files, and confirm it comes back non-empty:

```bash
git diff --name-only origin/main...HEAD | sort > /tmp/mine.txt
git show --name-only --format= <known-colliding-sha> | sort > /tmp/known.txt
comm -12 /tmp/known.txt /tmp/mine.txt      # must be NON-empty
git show --name-only --format= <the-sha-you-care-about> | sort > /tmp/theirs.txt
comm -12 /tmp/theirs.txt /tmp/mine.txt     # the real question
```

The known-colliding SHA is usually free: any earlier commit on the base that touched a file this branch also touches will do.

- **Do:** derive each side's file list from that side's own commits, with `git show --name-only` or a three-dot range.
- **Do:** treat an intersection that contains your whole file set as a wrong-range symptom, not as a finding.
- **Don't:** use `git diff --name-only A..B` to derive a file-set intersection --- two-tip output carries your own files.
- **Don't:** announce a merge-order constraint off an intersection whose query has not been shown to find a collision it should find.
- **Don't:** treat the wrong query's large answer as a control --- a control varies the *input*, not the method, or it cannot tell a working query from a silently empty one.

(Measured 2026-08-28 while checking [ai-config#2529](https://github.com/Morrison-Lab/ai-config/pull/2529) against a `main` that had advanced by one commit.
The two-dot query returned all 9 of the PR's own files;
`git show --name-only` on the advancing commit returned its 2, and the intersection was empty.)

The script's own boundary is the one `CLAUDE.md`'s merge-order section already states, and it prints it on every run rather than only when it finds something.
An intersection sees **collisions** and never **dependencies**, so a PR asserting something another PR makes true is reported clean by construction.
A zero from it is not a merge-order all-clear.

Sweep the pairs directly:

```bash
git fetch origin "+refs/pull/*/head:refs/sweep/pr/*" -q
base="$(git merge-base refs/sweep/pr/<a> refs/sweep/pr/<b>)"
git merge-tree "$base" refs/sweep/pr/<a> refs/sweep/pr/<b>
```

Two mechanical facts about that command, both of which produce a confident false
all-clear if you do not know them:

- **The legacy three-arg form always exits 0**, whatever it finds.
  Keying a sweep on its exit status reports every pair clean.
  `git merge-tree --write-tree` does report conflicts by exit status, but it
  does not exist before git 2.38, and older git rejects the flag with **129**.
  Which direction that fails in depends on how the sweep reads the command.
  An exit-status sweep testing for non-zero reads 129 as a conflict on *every*
  pair, so it fails loudly and gets noticed.
  The grep form below fails quietly instead: the rejection goes to stderr and
  leaves stdout **empty**, so `grep -c` returns 0 and every pair reads clean.
  (Measured on git 2.53.0 against a known-conflicting pair: the legacy
  three-arg form exits 0, `--write-tree` exits 1, and an unknown flag exits 129
  having written nothing at all to stdout.)
- **Its conflict markers sit inside a unified-diff body**, so they are indented
  by the diff's own leading character.
  `grep -c '^<<<<<<<'` returns 0 on a genuine conflict.
  Match unanchored.

Check the git version before choosing the form, and grep rather than trusting a
status:

```bash
git merge-tree "$base" "$a" "$b" | grep -c '<<<<<<< '
```

**The two forms carry opposite signals, so pairing one form's command with the
other's test is a third way to a false all-clear --- and the likeliest one,
because each half is separately recommended.**
The bullets above establish that the legacy form needs the grep and
`--write-tree` needs the exit status.
Neither says what happens when they are crossed, and crossing them is the
natural mistake: `--write-tree` is what
[`resolve-conflicts`](../../skills/resolve-conflicts/SKILL.md),
[`ardi`](../../skills/ardi/SKILL.md), [`post-merge`](../../skills/post-merge/SKILL.md), and
[`wrap-up`](../../skills/wrap-up/SKILL.md) all reach for, while the grep is
what this fragment prints.

`--write-tree` emits **no `<<<<<<<` markers at all**.
On a conflict it writes the tree OID, the stage entries, and a
`CONFLICT (content): Merge conflict in <path>` line, so the marker grep returns
0 whether or not anything conflicted, and the unanchored-match fix above does
not help --- there is nothing to match.
The mirror error is equally quiet: the legacy form's status is always 0, so an
`rc`-keyed sweep over it reports every pair clean.

Pick one form and use its own test:

```bash
git merge-tree --write-tree "$a" "$b" >/dev/null 2>&1; echo "rc=$?"   # rc IS the signal
git merge-tree "$base" "$a" "$b" | grep -c '<<<<<<< '                 # grep IS the signal
```

If you must grep `--write-tree`, match `^CONFLICT` rather than a marker.

- **Do:** state which form a sweep used, next to the test it keyed on.
- **Don't:** grep `--write-tree` output for conflict markers, or read the
  legacy form's exit status --- each returns the clean answer unconditionally.

(Measured on git 2.50.1 against a two-commit synthetic conflict:
`--write-tree` exits 1 and prints a tree OID, three stage entries, and
`CONFLICT (content): Merge conflict in f.txt`, with zero `<<<<<<<` occurrences.
The legacy three-arg form on the same pair exits 0 and prints
`+<<<<<<< .our` --- diff-indented, as the bullet above says.
Hit live during a `post-merge` cascade scan on `ucdavis/bcs#536`, where a
`--write-tree` sweep reported `conflict_markers=0` for both open PRs; a
negative control against a known-conflicting pair is what exposed the grep as
vacuous, and the PRs happened to be genuinely clean.)

## Any conflict sweep needs a negative control

A matrix of zeros is indistinguishable from a detector that never ran.
This is not a hypothetical: all three failure modes above produce exactly that
matrix, and each looks like good news arriving from a real command.

So before trusting any zero, run the sweep against a pair you already know
conflicts, and confirm it reports the conflict.
Run the control **first**, not as a postscript, so a broken detector is caught
before its output has been read as a result.
Pair it with a known-clean control (a ref against itself) so the detector is
pinned in both directions.

**The known-clean half cannot stand in for the known-conflicting half, and it
is the one you will reach for**, since it needs no second branch and no prior
knowledge of anything that conflicts.
A ref merged against itself is clean by construction, so that control passes
whether the detector works or not.
That makes it the perfect impostor: it runs the real command, against real
refs, and returns exactly the clean result a working detector would --- so
running it alone produces the feeling of having controlled the instrument while
establishing nothing, which is the state this section exists to prevent.
Only a pair you know conflicts can show the detector is capable of reporting
one at all.

Report what the sweep **examined**, not only what it concluded.
`0 conflicts` is meaningless without `of N pairs examined`, and the count is
what distinguishes a clean queue from an empty loop.
Per [`fail-fast`](../principles/fail-fast.md), a check whose failure path and
whose pass path print the same thing is not yet a check.

- **Do:** run a known-conflicting pair through the detector before believing any
  zero it produces.
- **Do:** treat the self-merge as the optional second half of the control
  rather than the first, and say which halves you ran.
- **Do:** print the number of pairs examined alongside the number that
  conflicted.
- **Don't:** count a ref-against-itself run as having validated the detector
  --- it is the one input that cannot fail.
- **Don't:** key a `merge-tree` sweep on exit status --- the legacy form's status
  carries no information, and a rejected flag looks the same as a clean merge.
- **Don't:** report a zero matrix as "no collisions" when nothing established
  that the detector can produce a non-zero.

### A merge-simulation content check needs the same control, in a different shape

The section above validates a *conflict detector's* zero.
The same gap opens one step later,
when the question is no longer "did this pair conflict"
but "did the merge preserve a specific correction":
a scratch-merged result is checked for whether an earlier fix survived,
before that result is trusted enough to squash-merge a real PR.

A grep for the text a correction **removed** returns `0`,
and that `0` reads as "the correction is intact".
That grep is not the presence check the claim needs.
Absence of the old sentence is equally consistent with two different merges:
one where the fix survived,
and one where the whole passage, fix included, was dropped or never merged in.
An absence check cannot tell those two merges apart,
for the same reason the matrix of zeros above cannot tell a clean sweep from a detector that never ran:
the absence check was never confirmed capable of producing a non-zero.

The positive control here is not a known-conflicting pair,
since no conflict detector is in play.
The positive control is a grep for text the correction **added**.
A non-zero hit on the merged result confirms the replacement text is present,
and the absence check alone never confirms that.

- **Do:** pair every absence grep on a merge result (for text a correction removed)
  with a presence grep (for text that correction added),
  and require both to read as expected before trusting the merge.
- **Don't:** squash-merge on the strength of a zero count on removed text alone;
  that zero is equally consistent with the correction never having landed.

(Measured 2026-09-02 on `Morrison-Lab/ai-config`.
[#3029](https://github.com/Morrison-Lab/ai-config/pull/3029) was about to be squash-merged,
and its base predated the mid-file correction
[#3036](https://github.com/Morrison-Lab/ai-config/pull/3036) had made to `shared/workflow/pr-on-claim.md`.
A scratch worktree merged `origin/main`,
then [#3010](https://github.com/Morrison-Lab/ai-config/pull/3010), another PR queued for merge that day,
then [#3029](https://github.com/Morrison-Lab/ai-config/pull/3029),
and the session grepped the result for the sentence [#3036](https://github.com/Morrison-Lab/ai-config/pull/3036) had removed.
The count was `0`,
and the session read that as "correction intact".
A peer session pointed out that `0` is an absence check
and cannot distinguish "correction intact" from "whole passage dropped by the merge".
The positive control, a grep for "read a non-empty two-dot", the phrase [#3036](https://github.com/Morrison-Lab/ai-config/pull/3036) added,
returned `1` on the same scratch merge result.
That `1` is what confirmed the fix survived.)

## A `merge=union` driver makes the batch pass more necessary, not less

[`configure-gitattributes`](../../skills/configure-gitattributes/SKILL.md)
recommends `merge=union` for append-only log files, and it does prevent
conflicts.
Read that as a change in *where the cost lands*, not as a reduction in it.
Union resolves an append collision by keeping both sides, with **no conflict
raised and therefore nothing to review**.

So a union-attributed file raises the rate of silent defects exactly as it
lowers the rate of visible ones.
A queue whose changelog is union-merged will show fewer dirty flags and carry
more unreviewed splices, which is the opposite of what the quiet flags suggest.
Note also that GitHub's own mergeable indicator does not evaluate merge drivers
at all, so the platform's flag and a real local merge can disagree in either
direction --- see
[`ultracode-merge-conflicts`](ultracode-merge-conflicts.md), which owns that
fact.

## Six silent failure modes arrive through a merge nothing flags

The reason "no conflict" is not an all-clear.
All six landed through merges that left nothing in the PR diff to point at and no check turning red --- five in regions git resolved cleanly, and one through a marked conflict resolved the wrong way.

**Version parity.**
A clean merge of `main` can leave an R package's `DESCRIPTION` `Version:` at
*parity* with `main` rather than exceeding it, which is what `version-check`
requires.
There is no conflict, because neither side edited the other's line --- `main`
simply caught up.
Compare the two directly after every merge, per
[`sync-with-main`](sync-with-main.md)'s own version-parity rule.

**List-item splices.**
A clean merge can splice two Markdown bullets together by collapsing the blank
line between them.
Git resolves it as an ordinary insertion, and nothing turns red: as
[`sync-with-main`](sync-with-main.md) explains in the section that owns this
defect, `markdownlint`'s `blanks-around-lists` governs a list's **boundaries**
rather than the gaps **between** its items.
The result is a valid tight item that renders inconsistently beside its loose
neighbours.

**A branch-side fix, reverted line by line.**
A merge of `main` can restore a line the branch had deliberately changed, discarding the branch's fix.
In the measured case the region raised a real conflict marker and the manual resolution picked `main`'s side;
git's own heuristics can also resolve such a region cleanly, with no marker at all, when only one side appears to have changed it.
Either way the reversion is invisible afterwards: because the restored text is byte-identical to `main`'s copy, the reverted line produces zero diff against `main` and an ordinary PR-diff review cannot see it.
[`sync-with-main`](sync-with-main.md)'s "The same silent reversion happens one line at a time" section owns this case, including the pre-merge-tip-to-merge comparison that is the only check able to see it.

**A threshold breach that exists only in the sum.**
A file under a size, count, or coverage cap can take an append from two branches
that each stay under it and land over it once both merge.
Neither branch is at fault, and neither branch's checks can see it: each PR
measures the file as it would exist with only its own change applied, so the
breach is a property of the **combination** rather than of any member.
A pairwise `git merge-tree` sweep cannot find this either, since appends at different points in a file produce no textual conflict at all --- it shares that property with the identical-file-set duplicate described above.
The **file-set** half of the pair-collision section does flag the shared path, which is the cue to run the arithmetic below on it.
What no conflict scan above will report is the breach itself.

The instrument is arithmetic over three refs rather than a conflict scan:

```bash
lines() { git show "$1:$2" | wc -l; }
base="$(git merge-base "$a" "$b")"
echo $(( $(lines "$a" "$f") + $(lines "$b" "$f") - $(lines "$base" "$f") ))
```

Compare that projection against the cap **before merging either**, and note it
survives no reordering: both orders reach the same total, so this is not a
merge-order constraint that sequencing fixes.
One branch has to relocate its content, or the file has to be split first.

Two things make it worth checking rather than trusting CI.
The breach lands on `main`, so it goes red for **everyone** afterwards rather than for whoever caused it.
And the step that enforces a cap is not reliably the one named for it: a step labelled advisory may genuinely exit 0 while a self-test inside that same check's **test suite** asserts the real corpus complies and gates the job.
Grepping a workflow for what enforces a threshold can therefore find the advisory step and conclude wrongly.
[`review-verdict-pitfalls`](review-verdict-pitfalls.md) already owns the near half of this, in its case covering a check "designed to NEVER fail regardless of their own posted content, so their green color carries zero signal at all".
What the capped-file case adds is that the signal is not merely absent but **misdirecting**: a second step enforces the same threshold, so the advisory label is accurate about its own step and false about the job.

For the context-closure caps, `python3 scripts/check-context-closure.py --merge-result origin/main`, run on the PR branch after `git fetch origin main`, runs the size caps and the import check on the tree the merge would land (ai-config#4234), though not the growth ratchet, which needs `--baseline`.
It exits 2 on a conflict rather than measuring conflict markers.
For any other capped file, `git merge-tree --write-tree` gives the projection directly, because it prints the merged tree's id on its first line.
Both need git 2.38 or later and a freshly fetched base:

```bash
git fetch origin main
tree="$(git merge-tree --write-tree origin/main "$head")" || { echo "conflict or merge-tree failure"; exit 1; }
git cat-file -p "${tree%%$'\n'*}:AGENTS.md" | wc -c
```

A conflict, an error, or a count of 0 is not a pass;
expect a figure near the file's current size.
Measured 2026-10-02: [#4213](https://github.com/Morrison-Lab/ai-config/pull/4213)'s branch at 1c1e6592 held `AGENTS.md` at 31,941 of Codex's 32,768-byte cap, well inside it.
Meanwhile [#4215](https://github.com/Morrison-Lab/ai-config/pull/4215) merged and grew `main`'s copy to 32,627 bytes (45d60d0f).
`git merge-tree --write-tree 45d60d0f 1c1e6592` gives 33,029 bytes, over the cap, with no conflict;
the branch's own merge of `main` (d957ee2f) has the same tree.
The remedy was trimming the section on the merged branch, to 32,725 bytes (0ba906df).

- **Do:** re-run the byte count on the merge result immediately before merging any PR that grows a capped file, after every earlier merge in the batch.
- **Don't:** read the headroom figure in the PR's own CI output as current once `main` has moved.

**Clean auto-merge of independently grown logic (fail-open union).**
A merge uniting two independently developed versions of a file can be resolved
cleanly by git with zero textual conflicts, yet combine mechanisms that interact
pathologically or open silent loopholes.
Because git merges non-overlapping regions automatically, neither side's test
suite tests the cross-terms or combinations of both feature sets.
The resulting file passes both suites while failing open on inputs neither
side considered.
(Measured on PR [#2736](https://github.com/Morrison-Lab/ai-config/pull/2736):
merge `80398b90` auto-merged `scripts/check-pr-fully-clean.py` with zero conflicts
--- 359 lines from `main`, 109 from the branch --- yet the post-merge adversarial
review of the cleanly merged files (`scripts/check-pr-fully-clean.py` and
`scripts/pre-push-review.py`, commit `cea1a533`) returned five fail-opens across the
newly combined review-matching, payload-extraction, and disclosure-footer mechanisms.
See Pattern 28 in [`mistake-patterns.md`](../../memories/mistake-patterns.md).)

**A reference to a file the other side deleted.**
One side of the merge deletes or renames a file, and the other side adds text that links to it.
Git sees no conflict, because the two changes touch different paths.
Both parents were correct, and only the merged tree holds a dead link.
Measured in `Morrison-Lab/mln#18`: the branch deleted ten chapters while `main` gained a lecture that links to three of them.
The merge raised two conflicts, both in list files, and neither named the dead links.
Quarto does not fail a build over a link to a missing page, so the render stayed green too ([ai-config#3990](https://github.com/Morrison-Lab/ai-config/issues/3990)).

List what either side removed since the merge base, then search the merged tree for each name.
On a merge commit:

```bash
merge=HEAD
base="$(git merge-base "$merge^1" "$merge^2")"
LC_ALL=C comm -23 \
  <(git ls-tree -r --name-only "$base" | LC_ALL=C sort) \
  <(git ls-tree -r --name-only "$merge" | LC_ALL=C sort) |
  while IFS= read -r path; do
    git grep -nF -e "${path##*/}" "$merge" --
  done
```

The search uses the file's base name, because a relative link does not carry the full path.
A common name such as `index.qmd` therefore also finds links to other files, so read each hit.
A link written without its extension is not found.
In this repository, `python3 scripts/check-links.py` on the merged tree already covers relative links in Markdown files.

- **Do:** point each dead reference at the place the content moved to, which the deleting commit shows.
- **Don't:** delete the sentence that holds the reference, or the other side's new file, to make the merge consistent with your rewrite.

### The instrument lesson, which is the transferable part

A check keyed on **added lines** is blind to the splice by construction.
The defect is a *deleted* blank line, and the bullet itself is unchanged --- it
appears in the diff as context, not as an addition.
So the whole family of diff-scoped, added-line checks this corpus relies on
cannot see it, however carefully they are written.

[`sync-with-main`](sync-with-main.md) states the generalization this case fits,
and owns it:

> when a defect can be introduced by **deleting** a line, any instrument keyed
> on added lines is unsound.

Quoted rather than pointed at because the splice-delta instrument below is
unreadable without it.

The working instrument is a **splice delta**: a merge must not add a spliced bullet that neither side had.
The predicate itself is [`sync-with-main`](sync-with-main.md)'s own splice detector, reused unchanged;
only the delta framing around it is new.

```bash
pairs() { awk 'prev !~ /^[[:space:]]*$/ && /^[*+-] / {print prev "\t" $0} {prev=$0}' "$1" | LC_ALL=C sort -u; }
f=path/to/file.md
side() { if [ -n "$(git ls-tree --name-only "$1" -- "$f")" ]; then git show "$1:$f" | pairs /dev/stdin; fi; }
pre="$(git rev-parse HEAD)"
git merge origin/main
if [ ! -f "$f" ]; then echo "CHECK NOT RUN: no such file: $f" >&2; else
  new="$(LC_ALL=C comm -23 <(pairs "$f") <(cat <(side "$pre") <(side origin/main) | LC_ALL=C sort -u))"
  [ -z "$new" ] || printf 'merge introduced splice(s):\n%s\n' "$new"
fi
```

Each splice is recorded as the pair of lines it joins, and the merge is charged only with pairs that appear on neither side.
Both sides count, because a two-parent merge has two sides contributing bullets.
A baseline read from your own side alone charges the merge with every tight list arriving from `main` ([#1441](https://github.com/Morrison-Lab/ai-config/issues/1441) measured it: ours 3, `main` 4, merged 4, so the one-sided form reported a splice that was [#1434](https://github.com/Morrison-Lab/ai-config/pull/1434)'s own Do/Don't pair).
Comparing sets of pairs rather than counts is what keeps deletions from hiding a splice.
Any count baseline, such as `max(ours, theirs, ours + theirs - base)`, is loosened by every item either side deletes, and a splice of that size then passes unseen.
`side` prints nothing for a side the file is absent from, so a file new on one side is compared against the other side alone, while a bad ref still prints `git ls-tree`'s error instead of passing silently as an empty side.
Reading the sides from `pre` and `origin/main` rather than from `HEAD^1` and `HEAD^2` makes the check work the same way on a merge commit, a fast-forward, and a `--squash`, since the merged side is read from the working tree.
A mistyped path prints `CHECK NOT RUN` and nothing else, so silence means clean only when that line is absent too.
On a merge stopped on a conflict, run the final `if` block again after resolving, because only then does the working tree hold the final merged file.
The check's one blind spot is a splice whose two lines already form a splice on one side, such as a resolution that duplicates a tight pair.

The delta form matters because the **absolute** count is unusable here.
That predicate flags every second-and-later bullet of a deliberately tight list,
and this corpus writes tight lists constantly --- every Do/Don't block is one ---
so its absolute count is mostly false positives.
Measured on this repo's own `CLAUDE.md` at `8923d068`: **57 hits, none of them
splices**, which is why the level is worthless and the delta is not.
Taking the difference across the merge cancels the baseline, whatever it is, and
leaves only what the merge changed.
That is the general escape from a noisy predicate: a detector too imprecise to
report a *level* can still be sound reporting a *change*, provided the same
predicate runs on both sides.

- **Do:** re-check version parity and run a splice delta after any merge that git resolved without conflict.
- **Do:** write adversarial tests against the union of independently grown logic
  even when git auto-merges with zero conflicts.
- **Do:** convert a noisy absolute-count check into a before/after delta rather
  than discarding it.
- **Do:** project a capped quantity as `a + b - base` across every pair of open
  branches that append to the same file, before merging either.
- **Don't:** treat "no conflict" as an all-clear --- the defects in this section
  arrive *through* clean merges, not around them.
- **Don't:** rely on an added-line-scoped check to catch a defect whose cause is
  a deleted line.
- **Don't:** read two green PRs as evidence their merge is green, or reach for a
  merge order to fix a breach that both orders reach.

## A merge can delete the detector, and the suite then passes for that reason

The six modes above are defects a merge introduces into the *content*.
This one is a defect a merge introduces into the *instrument*, and it inverts
what a green suite means: the cases that would have failed are the cases the
merge removed, so the run is green **because** of the damage rather than
despite it.

Measured on this repo, 2026-09-24: merge `57f44a05` dropped 77 lines from
`hooks/test-no-stale-pr-status.py`, ten of them check rows, while every line of
`hooks/no-stale-pr-status.py` those rows covered still shipped.
Both sides of the merge were green, the PR was clean, and nothing reported that
ten assertions had stopped running.
The loss surfaced only when the merge's own diff was read, rounds later.

It is not the deleted-line blind spot stated above, and the remedy there does
not reach it.
That one is about a *check* scoped to added lines missing a defect a deletion
caused.
The defect was still in the tree there, and a wider scope would have found it.
Here there is nothing in the tree to find.
The evidence that anything is wrong is an absence, and the only artifact
carrying it is the merge itself.

The delta idea behind the splice check above transfers, with the assertion count
as the quantity: **a merge must not run fewer cases than either parent did.**
Check out each of the three commits into a throwaway worktree and run the suite
there, so the suite and the hook it drives always come from the same commit:

```bash
for ref in "$MERGE^1" "$MERGE^2" "$MERGE"; do
  d="$(mktemp -d)"; git worktree add -q --detach "$d" "$ref"
  printf '%s  ' "$ref"; (cd "$d" && python3 "$SUITE" "$HOOK" | tail -1)
  git worktree remove -q --force "$d"
done
```

Take the total from the suite's own report rather than by grepping the file for
`check(`, since a row can sit in the file and never be reached.
The bound is necessary and not sufficient: it catches a merge that loses cases
outright, and says nothing about one that keeps the count while gutting what a
case asserts.

- **Do:** compare a suite's own reported total across a merge and both its
  parents, whenever the merge touches a test file.
- **Do:** state a deliberate deletion in the merge's message, so a real drop is
  distinguishable from this one.
- **Don't:** read a green suite after a merge as evidence the merge was safe ---
  a merge that deletes cases is green for the wrong reason.
- **Don't:** count cases by grepping the source; count what the run reports.

## The recovery has a silent failure mode of its own, and no merge produces it

The modes above arrive *through* a merge nothing flags, and the batch pass
below re-checks them per merge for that reason.
This one is not a sixth member of that set, and must not be looked for the same
way: the merge behaved, and the damage is in what you typed next.
Its trigger is a **hand-written recovery**, so check for it after any resolution
you performed by copying content in, whether or not a merge was involved.

The shape is `git show <old-commit>:<path> > <path>` --- reaching back to a
commit where the file was in the state you want, and taking the whole file.
It is attractive precisely when a resolution has gone wrong and a known-good
copy exists, and it reads as a targeted fix because the *reason* for it is
targeted: one registration entry, one row in a table, one flag.

What it actually performs is a whole-file revert to that commit.
Every other change the file has taken since --- including everything the merge
you are in the middle of just brought in from the base --- is discarded, and
nothing reports it.
There is no conflict, because the write happens after the merge; there is no
red check, because a registration file that lost an entry is still valid; and
the deletion is invisible to any added-line-scoped check, which is the same
blindness the instrument lesson above names.

**Edit the file you have, rather than replacing it.**
The content you want to keep is already in the working copy; what you need is
one hunk from somewhere else, so apply that hunk and change nothing else.
Where a merge is in progress the index carries the material to rebuild from ---
`:1:`/`:2:`/`:3:` for base, ours and theirs while a path is conflicted, and
`git show :<path>` for a path git already resolved.
Note that `git show :<path>` reads stage 0, which holds *your* staged content
once you have staged anything, so it is a record of what you did rather than of
what git computed.

**The conflict stages exist only for a CONFLICTED path, so a count delta cannot read its inputs that way for a file git merged cleanly.**
This is the trap the two sections meet in.
The count delta is prescribed for exactly the silent, cleanly-resolved loss that has nothing red to point at, and the stage refs are the obvious place to get its three inputs --- but a path git resolved on its own has no stage 1, 2 or 3 at all.

**Git says so, loudly, and the check is what throws the message away.**
This is the part worth getting right, because the obvious reading blames the wrong component.
`git show :1:path/to/file.md` on such a path exits **128** and prints:

```text
fatal: path 'path/to/file.md' is in the index, but not at stage 1
hint: Did you mean ':0:path/to/file.md'?
```

Nothing about that is quiet.
What silences it is the counter wrapped around it: the fatal goes to **stderr**, a `2>/dev/null` in the helper discards it outright, and without `pipefail` the pipeline reports `grep`'s status rather than `git show`'s.
So the diagnostic is destroyed by the measurement, which is [`fail-fast`](../principles/fail-fast.md)'s no-silent-failures rule pointed at one's own instrument rather than at the code under test.
Measured 2026-09-08 while syncing a PR: a `## ` heading count over a cleanly auto-merged `CLAUDE.md` came back `base=0 ours=0 theirs=0 merged=136`, which reads as catastrophic loss and is a count of nothing at all --- and the helper that produced it carried exactly that `2>/dev/null`.
The absurdity is what caught it;
a subtler file would have produced a wrong number that looked ordinary.

Take the three inputs from the COMMITS instead, which works whether or not the path conflicted:

```bash
FILE=path/to/file.md                     # the merged path being counted

# While the merge is still UNCOMMITTED, MERGE_HEAD names theirs.
BASE=$(git merge-base HEAD MERGE_HEAD)
THEIRS=MERGE_HEAD

# Once the merge has COMMITTED, MERGE_HEAD is gone -- see below.
# BASE=$(git merge-base 'HEAD^1' 'HEAD^2'); THEIRS='HEAD^2'; OURS='HEAD^1'

cnt() { git show "$1:$FILE" | grep -c '^## '; }   # no 2>/dev/null: let it fail loudly
echo "base=$(cnt "$BASE") ours=$(cnt HEAD) theirs=$(cnt "$THEIRS") merged=$(grep -c '^## ' "$FILE")"
```

Define `FILE` before running it.
An unset one is not an error you will see: `git show "HEAD:"` succeeds, prints a **tree listing**, and `grep -c` returns 0 for every call --- reproducing the very row of zeroes this passage exists to warn about, from the snippet meant to cure it.

**`MERGE_HEAD` exists only while the merge is uncommitted, which is narrower than it sounds.**
A merge with no conflict ANYWHERE commits itself immediately and deletes the ref, so `git merge-base HEAD MERGE_HEAD` then fails with `fatal: Not a valid object name MERGE_HEAD`.
The mid-merge form therefore applies when some OTHER path in the same merge conflicted and is holding the merge open --- which is the common case for this instrument, since you are usually here resolving a batch.
After the merge commits, the merge commit's own parents carry the same information: `HEAD^1` is ours, `HEAD^2` is theirs, and their merge-base is the base.
Both forms are in the snippet above.

Pair the count with a set difference, which localizes what a bare count cannot: every heading present in ours or theirs must appear in the merged file.
A count delta and a set difference fail on different things --- a count survives one line dropped and one added, and the set difference names which line went.

- **Do:** take the count-delta inputs from the commits --- `merge-base`/`HEAD`/`MERGE_HEAD` mid-merge, or `HEAD^1`/`HEAD^2` once it has committed.
- **Do:** let `git show` fail loudly in a measuring helper, rather than wrapping it in `2>/dev/null`.
- **Do:** run a set difference beside the count, so a dropped entry is named rather than merely implied.
- **Don't:** read a zero from a stage ref as a measurement --- on a cleanly-merged path the stage does not exist, and git said so on stderr.
- **Don't:** leave the path variable unset --- `git show "<rev>:"` lists a tree instead of failing, so every count silently returns zero.

**A GENERATED file in a conflict is regenerated, never merged.**
Resolving it by hand is doing by eye what a generator already computes, and the hand result is only accidentally right.
The tell is a mirror pair whose two halves are edited together in every commit;
the repository usually ships both the generator and a `--check` mode that CI runs, so the correct resolution is to fix the canonical file, run the generator, and let `--check` confirm.
Measured 2026-09-08: `skills/ai-config-hooks/hooks/hooks.json` was `scripts/gen-hooks-plugin.py`'s output (both since removed), and a conflict there was hand-resolved before the file was recognized as generated.
The hand-merge happened to match the generator byte for byte, which is the point --- nothing in the diff, the tests, or the review would have said otherwise had it not.

- **Do:** ask whether a conflicted file is generated before resolving it, and regenerate rather than merge when it is.
- **Do:** run the generator's `--check` mode afterwards, since that is the check CI runs.
- **Don't:** treat a hand-merge that agrees with the generator as evidence the hand-merge was sound --- agreement was luck, and the next one is not owed it.

**A wholesale restore also reinstates every claim the file made at the old
commit**, and those claims are stale by construction, since something about
the file changed in between or you would not be restoring it.
They are worse than an ordinary stale sentence: each was true when written, so
it survives a reader checking whether it *reads* wrong, and only re-deriving
it against the current file shows otherwise.

- **Do:** take the recovery baseline from the current working copy, or from
  the conflict stages (`:1:`/`:2:`/`:3:`) while the path is still conflicted,
  and apply the one hunk you need on top of it.
- **Do:** diff the restored file against the pre-restore working copy, not only
  against the old commit, so what the restore *removed* is visible.
- **Do:** run that diff after every hand-written recovery, since the batch
  pass's per-merge re-check does not reach this one.
- **Do:** re-derive every claim inside a restored region --- a docstring, a
  `hooks/hook-notes.json` entry, a README row --- against the file as it now stands.
- **Don't:** reach for `git show :<path>` without checking which state the path
  is in --- it fails while the path is conflicted, and once you have staged
  anything it returns what *you* staged, which is the bad restore itself if
  that is what you staged.
- **Don't:** write `git show <old>:<path> > <path>`; it is a whole-file revert
  wearing the clothes of a targeted fix.
- **Don't:** read an absent conflict or a green check as evidence a restore
  cost nothing --- both are blind to a silently dropped entry.

[`sync-with-main`](sync-with-main.md)'s "The same silent reversion happens one
line at a time" owns the version of this that *git* performs, and prescribes
the pre-merge-tip-to-merge diff that sees it.
Note also that [`check-purpose-before-reusing`](check-purpose-before-reusing.md)
prescribes `git show <old-ref>:<old-path>` for a genuinely different purpose ---
recovering content whose *home* moved --- so the same command is right there
and wrong here; what separates them is whether the destination has changed
since.

(Morrison-Lab/ai-config#3180, 2026-09-04.
Restoring a hook's registration copied `README.md` and both `hooks.json`
files back from a pre-parking commit.
`hooks/hooks.json` had gained another session's `warn-unlabelled-agent-issue`
registration in the interval --- `65b538bd6` merged 2026-09-04 14:37 PT,
against the parking line at `ca9d31bbe`, 2026-09-03 20:48 PT --- so the
restore would have deregistered a hook this branch had nothing to do with.
Recovered from the merge index.
The same restore left three stale claims that had each been correct at the
old commit: a docstring saying the patterns were COPIED where the file now
imports them, a `hooks.json` `_note_fails_silent` describing a live
catastrophic stall that `#3172` had already fixed, and a README parking row.
Two of the three cost their own fix commit afterwards --- `e89ee1e9d` for the
docstring and `b7e4b8d32` for the `hooks.json` note.
The README row cost none: `git log 9ccf8dbc3..refs/pull/3180/head -- README.md`
is empty, so it was corrected inside the merge itself.
`65b538bd6` is on `main`; `9ccf8dbc3`, `ca9d31bbe`, `e89ee1e9d` and
`b7e4b8d32` are pre-squash and reachable only from `refs/pull/3180/head`, so
fetch that ref before running `git show` or `git log` on them.)

## A scripted resolver rebuilds from the parents, and the batch multiplies its bug

The section above governs a recovery you write by hand, once.
Its scripted cousin arrives from the batch pass itself: when every PR in the
queue appends to one shared file, each pair collides there, the resolution is
always "keep both", and something that mechanical asks to be automated.

Two ways to automate it, and only one is sound.

**Parsing the conflict markers reconstructs the file from the hunks.**
That is authorship rather than resolution, and it loses whatever lies between
the hunks: the separators between records are *context*, not conflicted
content, so a re-emitter that joins records with a single newline deletes every
blank line in the file while reporting that it kept both sides.
A record-matching regex can also stop short on the last entry, truncating it.
Neither shows up as a lost record, which is the only loss such a script is
usually written to guard against.

**Rebuilding from the two parent versions cannot do either**, because both
inputs are complete, well-formed files rather than fragments.
While the path is conflicted the index holds them --- `:2:` ours, `:3:` theirs,
`:1:` the base, as the section above sets out --- so the resolver's whole job
is a union by record key over two parsed files, emitted in the base side's own
order and formatting:

```bash
git show :3:references.bib > theirs.bib   # the base side, formatting to preserve
git show :2:references.bib > ours.bib
# then: parse both, emit theirs entries in their own order, append ours
# whose keys are absent, and fail loudly on a key present in both with
# differing bodies.
```

The union step itself is repo-specific, since only the consuming repo knows
what a record is, so it belongs in that repo's `scripts/` rather than here.

**Then validate with the consumer, not with a diff.**
A resolved file is an artifact some tool parses, and that tool is the only
instrument that sees a malformed record:

```bash
printf 'x [@some_key]
' > /tmp/cite.md
pandoc --citeproc -t plain -o /dev/null --bibliography references.bib /tmp/cite.md
```

The diff check that feels equivalent is not.
`git diff origin/main -- <file> | grep -c '^-[^-]'` counts removed **non-blank**
lines, so a resolver that deleted every separator scores zero on it ---
[`sync-with-main`](sync-with-main.md)'s deleted-line blindness, arriving through
the pattern rather than through the check's scope.
Tightening the pattern does not fix it: `'^-[^-]*$'` misses any removed line
carrying a hyphen after its first character, which in a Markdown corpus is
most bullet lines.
Ask git for the number instead, which counts every removed line and needs no
pattern at all:

```bash
git diff --numstat origin/main -- <file>   # added <TAB> deleted <TAB> path
```

**Validate on one branch, and let its CI finish, before fanning the resolver
out.**
This is what distinguishes the scripted case from the hand-written one.
A hand recovery damages the branch you are on; a resolver applied across the
queue damages every branch at once, and the batch pass is precisely the context
that invites applying it that way.

- **Do:** union the two parent versions by record key, keeping the base side's
  formatting.
- **Do:** run the artifact's own parser over the result before committing.
- **Do:** push one resolved branch, wait for its build, and only then run the
  resolver across the rest.
- **Don't:** reconstruct a file from conflict markers --- the separators
  between records are context, so they vanish with nothing to report them.
- **Don't:** accept `grep '^-[^-]'` as proof nothing was removed; it excludes
  exactly the blank lines this bug deletes, and no tightening of the pattern
  is as reliable as `git diff --numstat`.

(Morrison-Lab/wai, 2026-09-10.
Twenty-three open PRs each appended entries to one `references.bib`.
A pairwise sweep scored all 253 pairs and found 231 of them colliding in that
file; the 22 that did not are exactly the pairs formed by the single PR that
touched the bibliography not at all.
A marker-parsing resolver was then fanned across the 21 branches that needed
a sync: it joined entries with a single newline and truncated one, pandoc
refused the file, and the `build` check went red on all twenty-one branches
in the same push.
The `^-[^-]` check had reported zero removals against 35 deleted blank lines.
The repair was a union over `:2:`/`:3:` validated by a real citation render.
Tracked as Morrison-Lab/wai#236.)

## Give each open branch its own place in a shared file

Two branches that add lines at the same spot conflict, even when neither changes what the other wrote.
The end of a file is the spot that every writer picks,
so a session with several open branches in one repository chooses a different place for each.

On 2026-12-25 one session had five open branches in Morrison-Lab/ifp, each with new entries at the end of `references.bib`.
`git merge-tree` showed that all 10 pairs would conflict.
Putting each branch's entries after a different existing entry brought that to none
([#7436](https://github.com/Morrison-Lab/ai-config/issues/7436)).

- **Do:** insert new entries after an existing entry that no other open branch uses.
- **Do:** test each pair with `git merge-tree --write-tree <branch A> <branch B>` before you hand over the pull requests.
- **Don't:** append to the end of the same file from more than one open branch.

## The batch pass

1. **Measure the two intervals** above, once, and say which is larger.
2. **Fetch every open head** and sweep, with the negative control first ---
   each head against the base, then the pairs.
3. **Classify each flag** as stale or defective, and act only on the defective
   ones individually.
4. **Resolve the stale ones together**, in one pass, ordered so that a PR another
   PR collides with goes first.
5. **Re-check the silent modes** on every merge the sweep produced, since none of
   them raise a conflict.
6. **Report what was examined**, not only what was found.

Stacking is the structural alternative when two PRs genuinely depend on each
other rather than merely colliding --- see
[`stack-dont-pause`](stack-dont-pause.md), which keeps the queue moving without
waiting for a human merge.
For repositories with strict branch protection,
enabling a platform merge queue ([`merge-queue`](merge-queue.md))
eliminates the need for manual batch chasing altogether by speculatively testing queued PRs on the forge side.
