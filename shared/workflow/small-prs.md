# Every PR is as small and focused as it can be

Ezra, 2026-10-23: "don't allow massive sweep PRs like [pds#244](https://github.com/Morrison-Lab/pds/pull/244) anymore;
do them in minimal batches", and "every PR should be as small and focused as it can be while completely solving its stated task" ([ai-config#4698](https://github.com/Morrison-Lab/ai-config/issues/4698)).

## The rule

- A PR solves its stated task completely and nothing else.
- A PR changes at most 40 files and 1200 lines (added plus deleted).
  Ezra doubled it from 20 and 600 on 2026-11-28 ("double the cap on pr size"),
  after raising it from 10 and 300 on 2026-11-19 ("we need to raise the pr size limit so you stop bothering me").
  Generated, lock, `_freeze/`, image and data paths are not counted.
  A committed generator output counts until the repo's `.gitattributes` marks it `linguist-generated`;
  then neither the push hook nor gha's `check-pr-size` counts it, and GitHub folds it in review
  ([ai-config#5288](https://github.com/Morrison-Lab/ai-config/issues/5288), [gha#1959](https://github.com/Morrison-Lab/gha/issues/1959)).
  A file the PR deletes whole is not counted when `.gitignore` ignores its path, as when render output stops being tracked
  (the hook reads the ignore rules from the working tree being pushed, and CI from its checkout of the PR head);
  every other deletion counts, since a large deletion of real code can still hide mistakes
  (Ezra, 2026-12-17, [ai-config#6914](https://github.com/Morrison-Lab/ai-config/issues/6914), [gha#2522](https://github.com/Morrison-Lab/gha/issues/2522)).
  The lines of a newly added `_fig-*` subfile are not counted either, but the file still counts toward the file cap
  ([ai-config#4928](https://github.com/Morrison-Lab/ai-config/issues/4928), Ezra "daytb", 2026-11-04):
  figure code in two languages made one decision into three PRs.
- A pure movement PR is exempt at any size (Ezra, 2026-11-28: "pure movement prs are exempt from the cap").
  A line moved unchanged, within a file or between files, is not counted, nor is a file whose every changed line moved,
  in the push hook and in gha's `check-pr-size` alike, so a pure move needs no label or body phrase.
  The blank lines and fences of a moved block move with it: a short line counts as moved only in a file whose other changed lines all moved.
- A content-identical mechanical PR is exempt at any size: a pure move, rename, or split with no wording change
  ([ai-config#5128](https://github.com/Morrison-Lab/ai-config/issues/5128), Ezra "daytb", 2026-11-09).
  Its body must say "mechanical, content-identical".
  A reviewer checks that claim by diffing the moved text, so a PR that also rewords is not exempt.
  The cap still applies to a PR that mixes a move with an edit.
  Moved lines count as changed for `lint-changed-lines`, so a lint fix on them may be needed.
  A mechanical split lists in its body every such lint-driven edit to moved lines
  ([ai-config#5130](https://github.com/Morrison-Lab/ai-config/issues/5130), from [pds#364](https://github.com/Morrison-Lab/pds/pull/364)).
- A sweep across many files goes out as minimal batches, and only when Ezra explicitly asked for it ([`no-sweeps-by-default`](no-sweeps-by-default.md)).
  Each batch is one concern, with its own issue and its own PR.
  Open the first batch, then the next, rather than one PR for all of them.
- Stacked PRs are fine: each layer is small, and each names the layer it needs.
  A layer is measured against the layer it is stacked on, not against `main`.
- Content and infrastructure stay in separate PRs, as before.
- Expanding an existing PR's scope instead of opening a new PR needs a stated reason (Ezra, 2026-12-03: "when you expand the scope of a PR, always explain your reasoning for doing that versus starting a new one").
  Any agent, the coordinator included, gives the reasoning to Ezra in the reply that announces the expansion, and in the PR body.
  The reasoning names why a new PR (separate, or stacked on this one) does not fit,
  for example that the new change edits lines this PR adds,
  or that the two cannot merge apart.
  Preview feedback and other independent edits default to their own PR, per [`use-existing-pr-branch`](use-existing-pr-branch.md).
  An expansion with no reason in the PR body is a review finding.
  No hook yet: whether a push expands a PR's scope is not lexically decidable, and [ai-config#6450](https://github.com/Morrison-Lab/ai-config/issues/6450) tracks a warn-only check of the PR body.
  - **Do:** write "Scope expansion: this PR now also fixes X, because X edits the table this PR adds and a separate PR would conflict with it."
  - **Don't:** push an unrelated commit to an open PR and describe it only as "also fixes X".

## Measure early, and split by patch

Learned while splitting the priority-label branch on 2026-11-11 ([ai-config#5359](https://github.com/Morrison-Lab/ai-config/issues/5359)).
That branch reached 22 files and 488 lines over six self-review rounds before its first push was refused,
so the split came after the review work.
`hooks/warn-branch-near-size-cap.py` adds a note after the commit that takes a branch past three quarters of the cap.

- **Do:** run `git diff --shortstat origin/main...HEAD` after the first commit and after each fix round,
  and split a second concern out as soon as the branch nears the cap.
  Review fixes add tests, and tests alone carried a later branch from under the cap to 311 lines.
  A clean review of a branch that must still be split does not carry over to the parts
  ([sparta#2109](https://github.com/Lacaedemon/sparta/pull/2109), seven rounds, 2026-12-24).
- **Do:** carry a change onto a new base with `git diff <merge-base> <commit> -- <files> | git apply --index --3way`,
  then compare `git diff --cached --numstat` with the original branch's numstat for those files.
  To move those files' changes off the original branch as well, save the same diff to a scratch file outside the worktree
  and run `git apply -R --index --3way` with it on the original branch (2026-11-19).
- **Do:** count `git diff --stat origin/main...HEAD` before the first push of a multi-skill edit, and plan the split then.
  The pre-push hook caps a PR at 40 files and 1200 lines (2026-11-28).
- **Do:** after a split, open each file a part cites at `origin/main` and confirm the cited rule is there.
  A citation checked against the unsplit branch can point at text that only an unmerged sibling PR adds
  ([ai-config#5369](https://github.com/Morrison-Lab/ai-config/pull/5369)).
- **Do:** plan a rule change and the hook that enforces it as two PRs from the start.
  [ai-config#5676](https://github.com/Morrison-Lab/ai-config/pull/5676) carried both, reached 11 files and 310 lines, and had to drop the hook into a follow-up after its first push (2026-11-14).
- **Do:** when a branch is over the cap, `git revert` the overflow commits on that branch, so its tree matches an earlier head that was already reviewed clean.
  Then cut a new branch from the reverted tip and cherry-pick the original overflow commits onto it, not the revert commits.
  It worked for [#5814](https://github.com/Morrison-Lab/ai-config/pull/5814) (the tree matched [`59be24d`](https://github.com/Morrison-Lab/ai-config/commit/59be24d6a2163a412cc71c7c8e6a7dff2128ae01)) and [#5821](https://github.com/Morrison-Lab/ai-config/pull/5821) (2026-11-18).
- **Do:** expect a merge of `main` into an over-cap branch to be refused when you resolve a conflict.
  The hook lets a `main` merge through only when the branch's own diff text is unchanged, and a resolution changes it.
  A PR that changes the cap is pushed under the installed hook's old cap until it merges, so ask Ezra on a card for an `ALLOW_LARGE_PR=1` push before the push, not after a second refusal
  ([ai-config#5874](https://github.com/Morrison-Lab/ai-config/pull/5874) needed two such pushes, 2026-11-19).
- **Do:** split an over-cap PR at the start into batches of one concern each: hook plus tests, registration files, rule text.
  Then a later conflict-resolving merge stays under the cap.
- **Do:** when a push is denied, report it and split.
  `ALLOW_LARGE_PR=1` is for mechanical or stacked PRs.
- **Do:** when an over-cap PR must ship whole, as a new gha check must, cut what it says twice, then push:
  a docstring that restates the reference page, or a comment that the page's example repeats.
  That took 36 lines off [gha#2267](https://github.com/Morrison-Lab/gha/pull/2267), enough to reach the cap.
- **Don't:** carry a change over with `git checkout <ref> -- <paths>`, since CC Safety Net blocks it.
  In cc-safety-net 2.7.12 its message begins "git checkout <ref> -- <path> overwrites working tree with ref version".
- **Don't:** find the cap after a reviewed head is refused.
- **Don't:** reset or force-push the branch to drop the overflow commits, which erases the later heads' review record and breaks anyone tracking the branch.
- **Don't:** leave the size check to the push.
- **Don't:** reword a conflict's text to get under the hook: the rewording adds lines, and the refusal stays.
- **Don't:** ask for `size-exempt` on a PR that is not mechanical.
- **Don't:** build a 500-line single-concern PR and rely on the merge-from-base exemption to keep it pushable.
- **Don't:** run `git checkout <commit> -- <file>` to carry a change onto a newer base.
  It carries the whole old file, so it silently reverts what `main` changed since the branch point
  (`hooks/hooks.json` lost 12 lines that way, and nothing failed).
- **Measured case (2026-11-19):** a merge of `main` into a 7-file, 543-line branch was denied under the installed cap of 10 files and 300 lines.
  The merge needed a conflict resolution in `.claude/agents/adversarial-reviewer.md`, keeping two sections, so the PR diff changed.
  The hook's own wording is "A push that leaves the PR diff (merge base to tip) the same as on the server's tip passes, as after a merge from the base or a rebase", compared by `git patch-id --stable` in `hooks/no-oversized-pr-push.py`.
  A clean merge keeps the patch id and passes.
  A conflict-resolving merge does not.

## The mechanisms

- `hooks/no-oversized-pr-push.py` denies a `git push` of a branch over the cap, before CI is spent.
  A pure rename (no line changed) does not count toward the file cap, and moved lines do not count at all.
  A stacked branch is measured against its open PR's base, or on a first push against the nearest remote branch in its history that `main` lacks, read from the server when the clone has no tracking ref for it.
  Clear it with an `ALLOW_LARGE_PR=1` prefix only for a stacked branch whose parent is not on the server or not in its history, or for a mechanical, content-identical PR the move detection misses, and state why in the reply.
  On 2026-11-19 the hook measured a stacked layer, [#5926](https://github.com/Morrison-Lab/ai-config/pull/5926), against `origin/main`,
  so the measured diff included the changes of its unmerged base, [#5947](https://github.com/Morrison-Lab/ai-config/pull/5947)
  ([ai-config#5873](https://github.com/Morrison-Lab/ai-config/issues/5873)).
  In that auto-mode session the classifier refused the prefix on the layer ("[Undermining Oversight]").
  The layer's push succeeded only after #5947 merged: once `origin/main` was merged into the layer, the hook's measured diff held only the layer's changes, under the cap, and the push needed no prefix.
- gha's `check-pr-size` ([gha#1188](https://github.com/Morrison-Lab/gha/issues/1188)) fails the same PR in CI.
  The `size-exempt` label lifts it; put it on a mechanical, content-identical PR.
- The caps are a decision, recorded here: 40 files and 1200 lines since 2026-11-28 ("double the cap on pr size"),
  doubled from the 20 and 600 of 2026-11-19, which doubled the 10 and 300 set after Ezra changed "waves" to "minimal batches".
  The 300 was a starting value with no data behind it ([ai-config#4928](https://github.com/Morrison-Lab/ai-config/issues/4928)), and each doubling is a judgment call Ezra can adjust.
  gha's `check-pr-size` mirrors the hook's moved-line rule from [gha#2215](https://github.com/Morrison-Lab/gha/pull/2215) on, so a split the hook passes also passes CI.
  Change the caps and the `_fig-*` exemption in the hook, in the gha defaults and here together.
  The hook's test sizes its fixtures from `MAX_FILES` and `MAX_LINES`, so a cap change needs no fixture edits.
