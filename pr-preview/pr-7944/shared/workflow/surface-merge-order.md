# Surface merge-order constraints

Moved whole from [`CLAUDE.md`](../../CLAUDE.md#surface-merge-order-constraints) to keep it out of the
always-loaded context; that section keeps the rule's one-sentence core and a
link here.

When two or more PRs are open and merging them in the wrong order would produce a wrong result,
say so where I'll act on it, not in ordinary prose I'll skim past.
Three surfaces, escalating in strength; use as many as the situation earns.

1. **In chat** --- the boxed `### 🔀 MERGE ORDER` marker defined in [`tag-chat-output`](../writing/tag-chat-output.md).
2. **On the PRs** --- lead each affected PR's body with a `> [!IMPORTANT]` alert
   naming that PR's position and its prerequisite,
   e.g. "Merge [#N](url) first --- this PR is stacked on its branch."
   Update or drop the alert once the prerequisite merges.
   Record the same dependency as a "blocked by" relationship too ([`github-relationships.md`](github-relationships.md)).
   `check-pr-fully-clean.py` reads both, and fails while a prerequisite they name is open or was closed without merging ([ai-config#6398](https://github.com/Morrison-Lab/ai-config/issues/6398)).
   Word the alert so it states an order ("merge #N first", "lands after #N", "requires #N merged"), since an alert that names a PR without one is not read as a prerequisite.
   Only the clause stating the order counts: a PR named after "before", or one the alert supersedes, closes or cites ("see #N"), is not a prerequisite.
   On the bottom PR of a stack, name the follow-up with that wording:
   - **Do:** write "Merge this before #N."
   - **Don't:** write "Merge #N right after this one."
     The check reads "merge" and "after" as an order, takes #N for a prerequisite, and blocks the bottom PR
     ([lds#4411](https://github.com/Morrison-Lab/lds/pull/4411), 2026-12-30).
   An issue linked only in the sidebar's Development field is not read, so name a closed issue with a closing keyword in the body.
3. **Draft-gating** --- hold the dependent PR as a draft until its prerequisite merges,
   then mark it ready.
   GitHub won't merge a draft,
   so this makes the wrong action unavailable rather than merely discouraged.

A PR stacked on another PR's branch is a draft from the start, unless you, and no person, will merge the whole stack.
Its open base is a live merge target, so a person can merge it into a branch that has already merged,
and its commits then never reach `main`
([mds#928](https://github.com/Morrison-Lab/mds/pull/928), 2026-11-30).
[`stack-prs`](../../skills/stack-prs/SKILL.md) gives the command in step 2, and the case and the Do / Don't pair at the end of step 4.
Request its reviews explicitly, since a draft does not start the review bot.
`hooks/warn-ready-stacked-pr.py` warns when one is opened ready ([ai-config#7111](https://github.com/Morrison-Lab/ai-config/issues/7111)).

**Merge a stack from the bottom, and merge every PR that has another stacked on it with a merge commit.**
A stacked PR merged first lands on its base's branch instead of `main`
([lds#2777](https://github.com/Morrison-Lab/lds/pull/2777), 2026-11-17),
and a squash gives the bottom PR's commits new ids, so each PR above it conflicts
([lds#2856](https://github.com/Morrison-Lab/lds/pull/2856), 2026-11-19).
Read the PR's base, and list the open PRs based on its head branch, before you write the merge command.
`hooks/no-out-of-order-stack-merge.py` denies both mistakes ([ai-config#5793](https://github.com/Morrison-Lab/ai-config/issues/5793)).

- **Do:** merge the bottom PR with `--merge`, check that the next one now targets `main`, then merge that one.
- **Don't:** squash-merge a PR because its own checks are clean, without reading its base branch.

For every other pair, draft-gating is the last resort, not the default, because it costs something real:
converting a ready PR to draft **drops auto-merge and merge-queue membership**,
and a draft doesn't trigger the `@claude` review bot (see `shared/workflow/pr-on-claim.md`),
so drafting an unreviewed PR stalls its own ARDI loop.
Drive the PR to fully clean first, and draft-gate only if the prerequisite still hasn't merged.
Say in chat and on the PR that it's being held and why,
and un-draft promptly once the prerequisite lands.
A silent draft is never a substitute for stating the order.

This fires only when order changes the outcome:
a stacked PR whose base is another open PR,
a PR that would conflict or show a misleading diff if the other landed first,
a migration that must precede its consumer.
Two PRs touching disjoint files usually have no constraint,
and saying so plainly is the right answer, not an occasion for the marker.
But "disjoint" is a claim about their file *sets*, so derive both sets and check the intersection before asserting it, rather than recalling what each PR is "about" --- which is `metacognitive-monitoring.md`'s scope-claim failure (check the population, don't recall it).
`python3 scripts/pr-overlap.py -R <owner>/<repo>` is that derivation, sweeping every pair of open PRs at once and reporting how many pairs it examined alongside how many collided.
Fall back to `gh pr diff <N> --name-only` per PR only where the script cannot run, noting that the hand method misses a rename, whose new path is all the diff reports.
A follow-up PR that extends into a `shared/` (or any) file a prior PR also edited is a common collision, and the two conflict at merge time.
**An empty intersection settles the *collision* cases above and cannot see the *dependency* ones.**
A migration and its consumer, or a PR whose prose cites content another PR adds, are ordering constraints whose file sets never overlap ---
so a derived intersection of zero is evidence about conflicts, not a proof that either order is safe.
Ask separately whether one PR asserts something the other makes true.
For a citation the better fix is to dissolve the dependency rather than sequence it,
by phrasing it as a conditional that is accurate either way ---
see [`challenge-ambiguous-terminology`](challenge-ambiguous-terminology.md)'s cross-repo citation trap, which applies to a same-repo sibling PR unchanged.
**A repo with a serial queue (one PR at a time, such as `Morrison-Lab/gha`) gets the next PR opened only after the PR ahead of it merges.**
Prepare it locally in the meantime, and never stack it on your own open PR ([ai-config#5227](https://github.com/Morrison-Lab/ai-config/issues/5227)).
**Before listing a PR as ready for merge, check it against the PRs that merge ahead of it** (Ezra, 2026-12-02).
Read its GitHub `mergeable` and `mergeable_state`, and run `python3 scripts/pr-overlap.py -R <owner>/<repo>` for overlap with each PR earlier in the merge list.
A PR that conflicts, or shares files with an earlier one, is listed with the conflict or the shared files named, never as ready.
`hooks/no-merge-list-without-conflict-check.py` denies a post, relay, GitHub comment or PR body that lists two or more PRs for merge in the shapes it recognizes when no `pr-overlap.py` run or pairwise `git merge-tree` that turn could have compared them, and the [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#merge-lists-without-a-cross-pr-conflict-check) checks a posted order against a pairwise merge of the heads ([ai-config#6330](https://github.com/Morrison-Lab/ai-config/issues/6330)).
**A clean or trivially resolved textual merge is not a compatible pair.**
When two PRs edit the same module and its tests, run the combined test suite on the trial merge before listing them.
One PR can rewrite a fixture that the other PR's tests anchor on by exact text or step number, so the combination fails with no conflict marker anywhere near the cause.
Measured on [Morrison-Lab/gha#2282](https://github.com/Morrison-Lab/gha/pull/2282) against [#2280](https://github.com/Morrison-Lab/gha/pull/2280) (2026-12-02): the only marker was in the imports, and one #2280 test still failed until its anchor line and expected step number were updated.
Name the needed edits beside the PR that merges second.
No hook can decide which tests a pair shares or whether a run covered them, so this step has no gate of its own.
`no-merge-list-without-conflict-check.py` gates only the comparison this step builds on, a `pr-overlap.py` run or a pairwise `git merge-tree`, and the adversarial reviewer's merge-list check is the audit.

- **Do:** after `git merge-tree` or a trial merge, run the tests both PRs touch on the merged tree.
- **Don't:** report a pair as "conflict in the imports, keep both sides" from the markers alone.

The issue dependencies API accepts issues and rejects a PR with HTTP 422, so record a PR's order in its body.
The rationale behind each surface lives in `memories/output-highlighting.md`,
alongside the rest of the taxonomy.
