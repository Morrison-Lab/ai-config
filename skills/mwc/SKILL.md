---
name: mwc
description: "Session merge grant with confidence gate. Aliases: maw, merge-at-will, merge-when-confident."
user-invocable: true
allowed-tools:
  - Bash
  - Read
  - Edit
  - Write
---

# Merge-When-Confident (MWC) Session Grant

`mwc` ("merge when confident") is an explicit, session-scoped user grant
that authorizes the AI assistant to merge fully-clean pull requests autonomously
for the duration of the current session,
without asking confirmation before every merge.

## Standing Scope & Policy

- **Baseline Prohibition**: AI assistants MUST NOT merge PRs/MRs
  without explicit user instruction for that specific PR.
  Pushing, building, or driving a PR to 100% clean CI
  DOES NOT grant permission to merge.
  Several repositories are exempted standing (ai-config, macros, gha and the lab's template repositories) --- see "The standing per-repository grant" below --- and so are infra-only PRs in any Morrison-Lab repository --- see "The standing infra-PR grant".
  The Scope Limit binds both.
- **MWC Override Scope**: When the user explicitly issues `/mwc`, the bare word `mwc`, "merge when confident", "merge at will", or "maw", that baseline prohibition is suspended for the current session only.
  So are their plain-English equivalents from the user (Ezra, 2026-10-23): "merge when ready", "merge them all", "merge it", "go ahead and merge", a bare "merge", and "mwc them all".
  `hooks/remind-plain-english-merge-word.py` recognizes these mechanically and injects the reminder, so a user never has to retype `mwc`.
  The bare word is listed here, not only in `CLAUDE.md`'s general "Bare keyword directives" convention, so this file is self-contained: a slash command is routed to this skill by the harness itself, while a bare word in prose is a convention the model must recognize on its own, and it recognizes it most reliably when the file governing the mechanics (`enable-mwc`, `check-mwc`, the Scope Limit) names the exact form it will see rather than only implying it maps here.
- **`mwr` and `mwrs` are a different grant** (ai-config#3946).
  Ezra decided it on 2026-11-19: "Skip review, keep green CI".
  They let a merge go through without a clean review: no non-Claude read and no Claude CLEAN verdict.
  Every required check must still pass, and a formal CHANGES_REQUESTED or REJECTED review still blocks.
  A dismissed review blocks too, since dismissing a CHANGES_REQUESTED review removes it from the formal decision.
  `mwr` never merges a PR that changes any file under `.github/`, since such a PR could edit the very CI that `mwr` relies on.
  Nor does it merge a PR that changes the root `AGENTS.md`, which holds the `amwr` marker.
  Merge that PR under `mwc`.
  The `amwr` marker is the repository-wide form, step 3 of ai-config#3946.
  A line that is exactly `<!-- amwr: on -->`, outside code blocks, in the root `AGENTS.md` of the repository's default branch, grants `mwr` for every PR of that repository (Ezra's card, 2026-11-20: "read from main only").
  It is read from the default branch only, so a PR cannot grant itself, and a read that fails grants nothing.
  A revocation in the session suspends it, after which only a later typed grant counts.
  The [`mwr`](../mwr/SKILL.md) skill is the short form.
  The checker fails closed when it cannot read the PR's file list.
  Under `mwr` a human's answered "not clean" review body that is not a formal review no longer blocks, since only a formal CHANGES_REQUESTED does.
  `mwr` covers the PRs its message names ("mwr owner/repo#N", "mwr repo#N", or the PR's URL), and `mwrs` covers the session.
  A bare `mwr` names no PR, so it grants nothing.
  This fails closed on purpose, although ai-config#3946 asked for `mwr` to cover "the single most relevant PR": a hook cannot tell which PR that is.
  Ezra confirmed it on 2026-11-20: a bare `mwr` merges nothing, and the agent asks which PR.
  `#N` (or "PR N") alone names no repository, so it grants nothing too: name the repository.
  The agent chooses its working directory, so a checkout's origin cannot stand in for one.
  A bare `repo#N` means `Morrison-Lab/repo#N`, whatever the working directory.
  An issue reference ("mwr issue 5") is no PR reference, so it grants nothing.
  It grants PR merges only, never a branch merge or an auto-merge.
  Under `mwr` alone, the merge must be the MCP merge tool `mcp__github__merge_pull_request`, with `expectedHeadSha` set to the full 40-character head sha and no key outside the tool's schema, and `gh` or `curl` merges are refused.
  The same holds for any merge the MERGE-READY line credits, under `mwc` or a named grant as well.
  Only a merge that a FULLY CLEAN line for the pinned head credits, or the user's typed override, keeps every route.
  A merge whose only checker evidence is the MERGE-READY line takes the strict MCP route even when its live review is clean.
  The message must be only the grant: "mwr would skip review here" or "wait, mwr" is no grant.
  Only the user's own message starts it, never a relay's cited copy of one.
  Which transcript records can start it is a strict allowlist, and every other record can only end it.
  The first kind is a typed CLI prompt: a `type: user` record that is not `isMeta`, with no `promptSource` key and no `origin` key, whose text does not open with `<` once leading whitespace is stripped.
  The second kind is an SDK principal wake: `promptSource` "sdk", not `isMeta`, an `origin` whose `kind` is "human", and text that opens with `<wake` after leading whitespace.
  Its `<message>` tag must have double-quoted attributes only, with `from="human"`, `trust="principal"` and `trigger="true"`.
  A `promptSource` of "system", any other origin, an SDK record with no origin, and a record that opens with another tag can only end the grant, even when a principal wake sits inside it.
  The `mwc` grant reads records more loosely.
  That exposure is older and tracked in ai-config#5959.
  Any later message that withdraws ("never mind", "cancel that") or mentions review ends it, one typed while the agent is working included.
  A message typed while the agent is working can end the grant but never start it.
  Only the typed tokens start it: "merge when ready" stays an `mwc` word.
  The merge needs the `check-pr-fully-clean.py --mwr` MERGE-READY line for its head, and only under that grant does the line stand in for FULLY CLEAN.
  Under an `mwr`-only grant, with no `mwc`, a FULLY CLEAN line does not count, and the merge rests on the MERGE-READY line and the live re-checks.
  Here `mwc` means the user's typed `mwc`, never the `.mwc` marker, and a standing, infra-PR or named "merge PR N" grant also keeps the ordinary FULLY CLEAN path.
  That line counts only from a run of the plugin root's own checker, `$CLAUDE_PLUGIN_ROOT/scripts/check-pr-fully-clean.py`, alone in its Bash command, never from a relay or the user's text.
  No checkout's copy counts, not even an ai-config checkout's, since the checker loads its libraries from its own directory, and a plugin root that is itself a git checkout does not count either.
  A run with `--from-json` does not count, since it scores a payload instead of live state.
  Only the run's last non-empty line is read: it must be the checker's whole MERGE-READY line and name the command's own `-R` repository and PR number.
  That line carries the full 40-character head sha, which must equal the sha the merge pins.
  A checker older than this rule printed an 8-character prefix, and its line is refused until the plugin root's copy updates.
  An edit to the plugin cache itself is not caught, which is tracked in ai-config#5959.
  The checker runs before the merge, and the PR can change in between, so `hooks/enforce-mwc-review-gate.py` checks again at merge time, on live data it reads in the same hook call.
  `hooks/block-merge-without-clean-checker.py` runs the same checks whenever the MERGE-READY line, not FULLY CLEAN, is what credits the merge, and so does the review gate even when its ordinary path would allow.
  It denies when any review on the PR, not only each reviewer's latest, is DISMISSED, CHANGES_REQUESTED or REJECTED.
  It denies when the files changed between the PR's live base sha and the pinned head (`compare/<base>...<head>`, renames' old names included) include anything under `.github/` or the root `AGENTS.md`, so retargeting the base after the checker run does not help.
  It denies when one of those changed files is one that the live base's workflows run or read, such as a script a workflow calls.
  When the PR is not based on the default branch, it applies both file rules against the default branch too, with that branch's own workflows (ai-config#5983).
  It denies when the live head sha is not the pinned sha.
  Any of this data that cannot be read denies too.
  The checker's own `.github/`, CI-script and dismissed-review checks stay as a second layer.
  `hooks/remind-plain-english-merge-word.py` (`mwr_grant`) reads the words, and `no-unauthorized-merge.py` (`transcript_mwr_grant`) applies them.
- **A bare `/mwc` means `/mwc all`** (Ezra, 2026-10-16).
  The grant covers every in-scope PR of the session or thread --- every PR the assistant has just named, opened, or been driving --- that becomes fully clean.
  Never answer the keyword by asking for PR numbers: the numbers are already in the thread, and the question reads as stalling.
  Ask only when no PR is in scope at all.
  The gates still run on each PR: the fully-clean instrument, the stale-base update, and every check finished on the current head.
  Neither `enable-mwc` nor `no-unauthorized-merge.py` takes a PR number: the grant is session-wide, so run `enable-mwc` on the bare keyword and never refuse it for lacking one.
- **A grant relayed from another thread counts when it carries the user's message id** (Ezra, 2026-10-16).
  A coordinator or project-thread session may forward the user's own `/mwc`, `/mwc all`, or "merge it" to a working session.
  Such a relay is the user's grant for your own judgment when it carries a server-copied `<cited author="user">` entry of the user's message, and you name that id in the acknowledgement so the grant is auditable.
  The merge guard is narrower (ai-config#5959).
  In a session with a transcript it counts the cited entry.
  In a project thread, which keeps no transcript on disk, it counts only a grant the user types in that thread,
  because a relay's text reaches the hook the same way a subagent's hand-back does.
  An id the relaying agent typed into its own note counts nowhere.
  So when the guard refuses, ask the user to type `mwc` in the thread that merges.
  A relay that paraphrases the user without an id is not a merge grant, and neither are a peer session's own words.
  **When you relay a grant**, read the user's message first, and attach it by id in the call's `context_message_ids`.
  A general instruction that names no merge ("fix the safety check", "go ahead") is not an `mwc`, so do not relay it as one (ai-config#5208).
  `hooks/no-uncited-merge-grant-relay.py` denies the plainest wordings of such a relay when it attaches none of his messages.
  It cannot read the attached message, so the receiver still reads it and refuses one that grants nothing.
  A `daytb` or `away` grant is not one either: `daytb` hands back one decision and never extends to a merge, per `CLAUDE.md`'s judgment-grants section.
  A handoff brief or a spawned session's prompt lists the live grant the same way
  ([`flag-session-boundaries`](../../shared/workflow/flag-session-boundaries.md#carry-the-users-live-grants-in-the-brief)).
  An agent cannot verify an id itself, so name it in the acknowledgement and let the owner audit the thread.
- **Scope Limit**: An MWC grant applies ONLY to PRs that are 100% clean
  (all CI checks passing, automated review verdicts from all available providers in the quorum clean, no unresolved comments, no open block labels).
  It NEVER authorizes merging a PR with failing CI, unresolved findings, pending reviews, or a missing/skipped quorum review.
  Nor does it authorize merging a PR that changes a rendered document (Word, PDF, slides, a manuscript) before that document has been viewed page by page at the current head, with the evidence and an independent referee read of that render posted on the PR ([`review-rendered-documents`](../../shared/workflow/review-rendered-documents.md)).
  A clean automated review from every available provider evaluating the current HEAD commit is strictly required for autonomous merge under MWC;
  a reviewer skip notice (e.g. for quota exhaustion or workflow edits) or a fallback self-review does NOT waive this requirement, grant merge authority under MWC, or clear missing external review.
  **A cross-model, cross-harness adversarial review evaluating the shipping head is required before merge, unless no qualifying reviewer can run.**
  When none can (host blocked by the network policy, backend down, CLI or credential absent), enumerate every route and try each once, then treat the gate as waived: the `mwc` grant and a clean Claude review plus green CI still apply, and the PR states that the review was waived, which reviewer was attempted, and the error (Ezra, 2026-10-16;
  [`the waiver`](../../shared/workflow/adversarial-self-review.md#waiver-when-no-cross-model-reviewer-can-run)).
  A reviewer that ran and returned not-clean is not unavailable and still blocks.
  An author-dispatched review from a reviewer differing in BOTH model and harness from the authoring session must return a 100% all-clear verdict on the shipping head before merging,
  per [`adversarial-self-review`](../../shared/workflow/adversarial-self-review.md).
  An `Agent` subagent in Claude Code and the CI `claude-review` workflow are both Claude and do NOT satisfy this requirement.
  In local sessions, dispatch to `opencode`, `agy` CLI, or `codex` (via `dto`, `dtc`, or `adv`);
  in cloud sessions (e.g. claude.ai), run the review via `curl` to OpenCode Go (`https://opencode.ai/zen/go/v1/chat/completions`) streaming into `skills/delegate-to-opencode/scripts/parse-sse.py`, looping over candidate models (`deepseek-v4-pro`, `kimi-k3`, `qwen3.8-max`, `glm-5.3`) on 502s per [`delegate-to-opencode`](../delegate-to-opencode/SKILL.md).
  **A PR/MR does not count as clean for MWC if there are reviews still running.**
  A pending review request counts, and a per-PR `mwc` from the requested reviewer does not withdraw it
  ([`fully-clean`](../../shared/workflow/fully-clean.md#a-pending-review-request-is-a-second-independent-blocker)).
  If one reviewer has reviewed a commit and reported clean,
  but another review is still running
  (for example, Copilot review running after Claude finishes,
  an in-progress review check run,
  or a pending review request),
  you must wait for that review to complete and see what it says.
  Consensus clean verdicts across all active and dispatched reviewers are strictly required to merge;
  a clean verdict from one reviewer never authorizes merge while another review is in flight
  (Morrison-Lab/ai-config#3570, citing #3469 where Claude reported clean while Copilot was still running and subsequently recommended changes).
  **A disagreement among reviews is unresolved findings.**
  If one review is all-clear and another raises blocking issues, nits, or any
  other flagged items, MWC does not authorize a merge.
  ARD every item from every review, then request fresh reviews.
  `check-pr-fully-clean.py` fails that state (ai-config#2274).
  **Run that instrument; do not hand-check the Scope Limit in its place**
  (user directive, 2026-08-29, ai-config#2441).
  Checking the axes by hand is unauditable and unreproducible, and it is
  exactly the multi-signal judgment where the axis you are least expecting is
  the one dropped.
  In a cloud session, run `check-pr-fully-clean.py N -R OWNER/REPO` with a token set, and the checker builds its own payload from REST, rather than treating the instrument as unavailable.
  A run you hand `--from-json` reports status only, and the merge hook never credits it (ai-config#5959) --- see [`fully-clean`](../../shared/workflow/fully-clean.md).
  A later all-clear from a different reviewer does not supersede a standing
  not-clean; only a later clean from the same reviewer does.
  On GitHub, use `check-pr-fully-clean.py`; on GitLab, use
  `scripts/check-mr-fully-clean.py` with the MR IID and project ID/path.
  The GitLab instrument reads every pipeline, paginated note and discussion,
  proves target currency, and re-reads the head before printing the pinned SHA.
  Merge with `sha=<pinned-sha>` and `auto_merge=false`, passing
  `--quorum <number-of-reachable-providers>` to the checker; if currency
  fails, rebase through `PUT /projects/:id/merge_requests/:iid/rebase`, poll
  with `include_rebase_in_progress=true` until `rebase_in_progress` clears,
  and rerun the whole gate on the new head.
  On GitHub,
  record `headRefOid` and `baseRefName` before the instrument runs and
  require both live values to equal them immediately before every direct
  merge, so a retarget at the same tip cannot pass with an old verdict and a
  concurrent push that already contains the base cannot ride a
  currency-only check past a verdict it never received.
  After the instrument passes, run the base-currency check that
  [`fully-clean`](../../shared/workflow/fully-clean.md) states in its stale-base rule
  (the Do bullets beginning "for a direct merge") before the merge command,
  by merge mode: the `git fetch` form in a local session,
  the compare endpoint in a remote session without `git`,
  no merge at all from a session that can run neither until
  [#2982](https://github.com/Morrison-Lab/ai-config/issues/2982) wires it
  into the instrument, and a stop on a base that requires a merge
  queue until [#3030](https://github.com/Morrison-Lab/ai-config/issues/3030)
  lands.
  A head behind only by other PRs' content merges as it stands,
  with no update,
  once the instrument exits 0 with its base-drift check run,
  GitHub reports the PR mergeable,
  and the latest review names that head
  ([#5675](https://github.com/Morrison-Lab/ai-config/issues/5675)).
  On a direct merge, stop and report a base that requires an up-to-date
  branch, since the merge hook has no case for it.
  A conflict or a base-drift failure means an update by hand
  (`git merge origin/<base>` in a checkout that holds the recorded head, then a push,
  since a hook refuses GitHub's `update-branch` call; the update bullet of
  `clean-is-a-snapshot` has the cases),
  recording the SHA you pushed,
  a currency check on it,
  a full re-run of the gate pinned to it,
  then a check immediately before the merge command that the live head
  is still that SHA, `baseRefName` is unchanged, and the base tip
  still equals the `<pinned-tip>` the currency check printed (recorded
  before the gate reran), rerunning the gate when any moved during it
  and updating again only when the rerun calls for it,
  and `--match-head-commit "<pinned-sha>"` (or `expectedHeadSha` on the
  MCP merge tool) on the merge command itself, so the API refuses a
  push that lands after the read.
  No merge API pins the base, so on a repository without a merge queue
  or an up-to-date-branch requirement the base can still move between
  that read and the merge; where that must not happen, the server-side
  gate is the only closure, per
  [`fully-clean`](../../shared/workflow/fully-clean.md).
  A repeat names the moving ref: when the base moved twice it outruns
  the gate, so merge under strict up-to-date protection instead (or
  through a merge queue once [#3030](https://github.com/Morrison-Lab/ai-config/issues/3030)
  lands), and when the head moved another writer is on the branch, so
  settle ownership per [`claim-pr`](../claim-pr/SKILL.md) before
  rerunning, per [`fully-clean`](../../shared/workflow/fully-clean.md).
- **Session Duration**: The grant expires automatically when the session ends
  or when explicitly revoked via `/mwc revoke` or `disable-mwc`.
- **The grant covers the merge decision, not what happens on `main` after.**
  A repo can run a workflow on `push` that never runs on the PR at all --- a
  full or PDF render, a deploy ---
  so a PR merged fully-clean under `mwc` can still turn `main` red.
  `post-merge`'s step 1.1
  ([`verify-merge-commit-ci`](../../shared/workflow/verify-merge-commit-ci.md))
  is what checks that, and it is not optional under `mwc`:
  an autonomous merge is not done until the merge commit's own workflow runs are read and green.

## Another session's PR: clean, and clean for twenty minutes

Every rule above settles *when* a PR may be merged.
None of them settles *whose*.

That gap has a real case behind it.
A session driving its own PRs finds a peer's sitting instrument-clean --- sometimes one that directly unblocks its own work --- and by the letter of the repo grant, merging it is allowed.
It is still the wrong default, because a peer may have further commits planned, and merging out from under a live session destroys work it was about to push.

**A peer's PR may be merged once it has been ready to merge for more than twenty minutes** (maintainer directive, 2026-08-27).

That peer's PR must itself pass `memories/reviewing-prs.md`'s scope test first: opened by or assigned to the invoking user, explicitly requested, or authored by the GitHub Actions app.
A peer session running under your own login satisfies the author arm, which is the case this section was written for.
Another lab member's PR that fails the test does not become yours by going quiet: it gets neither the warning comment nor the merge, and is reported to the user instead.

The interval is what does the work here, and it is doing something specific rather than being a polite pause.
A session actively driving a PR pushes again within a few minutes of a clean verdict, so twenty minutes of quiet distinguishes *waiting on a human* from *mid-round* --- which is the only thing you actually need to know, and the one thing you cannot ask the peer for reliably.

**Start the clock at the clean verdict on the current head**, not at the PR's `updatedAt`, which any comment bumps, and not at the head's commit time, which precedes the review.
A push resets it: a new head means a new verdict, so a PR that was clean for an hour is freshly clean the moment it moves.

Derive the age rather than judging it, per [`algorithmatize-checks`](../../shared/workflow/algorithmatize-checks.md):

```bash
gh api repos/<owner>/<repo>/issues/<N>/comments --paginate \
  | jq -s -r '[.[][] | select(.body | test("[*][*]Claude finished"))] | last | .created_at'
```

against `date -u +%Y-%m-%dT%H:%M:%SZ`.

The `-s` and the double flatten are both load-bearing, and their absence is invisible on any PR small enough to test on.
`--paginate` emits **one array per page** rather than one combined array, so without `-s` the filter runs once per page and prints one timestamp per page.
A PR under 100 comments has a single page and gives the right answer either way;
a longer one prints several timestamps into a step that expects exactly one, which is the shape that silently produces a wrong comparison rather than an error.
The same pattern is already written correctly in `CLAUDE.md`'s review-verdict query, and matching it is the point.
Run `check-pr-fully-clean.py` first regardless: the threshold is a *second* condition, never a substitute for the clean reading, and an old not-clean PR is exactly as unmergeable as a new one.

### Warn the peer before you merge, and give it five minutes to object

The twenty-minute threshold is an *inference* about whether a session is still working.
It is a good one and it is still a guess, so it gets a cheap confirmation step rather than being trusted alone.

**Ask the session directly when you can reach it.**
`ListAgents` shows in-process subagents, teammates, and peer sessions, and `SendMessage` reaches any of them by name.
A direct answer settles the question outright and costs one round trip, so it beats any inference from timestamps.

**When you cannot reach it, post a comment on the PR saying you intend to merge, then wait five more minutes** before doing so.
That is the asynchronous equivalent: it gives the owning session a place to say *hold off* on a surface it is already watching, since a session driving a PR reads its comments.
Say what you are merging and why, so the objection can be specific.

The five minutes run *after* the comment, not concurrently with the twenty --- the point is to leave a window the peer could actually notice, and a warning posted at minute nineteen has given nobody anything.

- **Do:** merge a peer's PR that has been instrument-clean for over twenty minutes, and say in your report whose PR it was and how old the verdict was.
- **Do:** measure the verdict's age, and state the two timestamps you compared.
- **Do:** message the owning session directly when `ListAgents` reaches it, rather than falling straight to the comment-and-wait.
- **Do:** post the warning comment and wait a further five minutes when you cannot reach the session, and honour a hold-off reply.
- **Don't:** merge a peer's PR that just went clean, however much it unblocks you --- that is precisely when the temptation is strongest and the peer most likely still working.
- **Don't:** read the PR's `updatedAt` as the readiness time;
  a comment of your own can bump it, which makes a stale PR look fresh and a fresh one look older than it is.
- **Don't:** count the warning window inside the twenty minutes, or skip it because the PR has been quiet for hours --- the whole cost is five minutes, and it is paid once.

(ai-config#2460.
Measured 2026-08-27: a session driving #2433 and #2447 found #2448 --- a peer's PR fixing the very artifact blocking #2447 --- at exit 0, five minutes after its clean verdict.
It held, and the peer then pushed a further commit fourteen minutes later before merging the PR itself.
So the counterfactual is not hypothetical: merging at the five-minute mark would have discarded a commit that did not yet exist, and nothing about the PR at that moment distinguished it from one that was finished.
That is the whole argument for the interval, and for the warning step on top of it.)

**Broadcast to every listed peer rather than guessing the owner from a branch name,
and read replies for risk flags too, not only hold-offs.**
`ListAgents` names every peer session.
Messaging only the peer whose branch name looks like a match
skips the peers who are not the owner but still know something:
another session tracking the same base,
or one that already merged its own PR and can say so.

- **Do:** send the merge-intent notice to every peer `ListAgents` lists,
  not only the branch's apparent owner.
- **Do:** read each reply for a substantive risk flag
  (a correction on `main` not in the PR's base, a stale-red check from a known CI bug),
  not only for an explicit hold-off.
- **Don't:** message only the single peer a branch name suggests.
- **Don't:** treat a reply that names a risk as clearance because it contains no hold-off.

(Measured 2026-09-02 on `Morrison-Lab/ai-config`.
Three peer-owned PRs,
[#2999](https://github.com/Morrison-Lab/ai-config/pull/2999),
[#3010](https://github.com/Morrison-Lab/ai-config/pull/3010),
and [#3029](https://github.com/Morrison-Lab/ai-config/pull/3029),
had each been clean for over twenty minutes.
The session posted a merge-intent comment on each PR,
sent the same notice to all seven local peer sessions via `ListAgents` and `SendMessage`,
and waited about five minutes.
Six of the seven peers replied.
Four replied inside the window:
the owner of [#2999](https://github.com/Morrison-Lab/ai-config/pull/2999) had merged that PR in the meantime,
one peer owned an unrelated draft,
one had nothing to add,
and one flagged a real merge risk,
a mid-file correction on `main` that [#3029](https://github.com/Morrison-Lab/ai-config/pull/3029)'s base did not carry.
Two replied after the merges had landed:
the owner of [#3010](https://github.com/Morrison-Lab/ai-config/pull/3010) and [#3029](https://github.com/Morrison-Lab/ai-config/pull/3029), with no hold-off,
and a peer warning that red review checks from that afternoon's reusable-workflow bug
stay red after the fix and need a full re-run rather than a `--failed` one.
Neither late reply would have changed the merge decision,
and a five-minute window is expected to miss a slow reply now and then.)

**Derive that a peer is gone; never assert it.**

The twenty-minute threshold and the five-minute window are both inferences
about a session you cannot reach, and both are written above as inferences.
"The session that opened it is no longer running on this machine" is not one.
It is a claim about the world, asserted in the very sentence that invites the
peer to refute it, and no reader of that comment can check it.

A branch's last **push** is the cheapest liveness signal available, and it is
the one a live session moves.
A branch pushed twenty minutes ago is a session that was working twenty minutes
ago, whatever the verdict age says --- and the verdict age can be comfortably
past the threshold while the push is not, because a session that pushes, gets a
clean verdict, and then keeps working leaves the verdict clock running and the
push clock short.
So read both, state both, and phrase the conclusion as what you measured:
"no push in N minutes, verdict clean for M" rather than "the session is gone".

**Read the push time from the forge, which records it, rather than from git,
which does not.**
GitHub's repository-activity endpoint carries a real per-push timestamp:

```bash
gh api "repos/<owner>/<repo>/activity?ref=refs/heads/<branch>&per_page=10" \
  --jq '.[] | "\(.timestamp)  \(.activity_type)  \(.after[0:8])"'
```

```
2026-09-15T06:59:42Z  push             b00d37b2
2026-09-15T06:49:12Z  branch_creation  57643c49
```

Those two rows are this branch's real activity, read from that endpoint on
2026-09-15 in a session without `gh` on `PATH`;
the `gh api` spelling above is the same request, not the call that produced
them.

The obvious local substitute, `git log -1 --format=%cI origin/<branch>`, is
wrong twice over, and **both errors run in the same direction: they make a live
peer look gone.**
That is the direction this whole section exists to guard, so the substitute
fails exactly where it is being relied on.

`%cI` is the tip commit's **committer date**, not its push time.
A commit is always made before it is pushed, so the reading is a lower bound
that is loose by however long the session held the commit --- unbounded above,
zero below.
Measured on this branch, where the commit and the push were seconds apart:
`57643c49`'s committer date is `06:48:41Z` against a `06:49:12Z` branch
creation, a 31-second gap that grows without limit for a branch pushed the
morning after it was written.

`origin/<branch>` is a **remote-tracking ref**, which a bare `git log` does not
refresh.
Where the peer has pushed since your last fetch, the command reports your stale
copy's tip --- older than reality again, and silently, since a remote-tracking
ref that no longer matches the remote looks identical to one that does.
[`check-before-pushing`](../../shared/workflow/check-before-pushing.md) makes
the same point about `--force-with-lease`: a ref you have not just fetched is a
measurement of a moment that has passed.

If no forge route is available, `git fetch origin <branch>` first and then read
`%cI` as what it is --- **a lower bound on the push time**, stated as one.

**A hold-off ends the window; it does not shorten it.**

Above, "honour a hold-off reply" is the whole of what is said, which leaves the
commonest shape unaddressed: the hold-off arrives and the five minutes keep
running.
They do not.
The window exists to collect an objection, so an objection collected ends it,
and no amount of subsequent silence converts a hold-off into consent.

The same applies to anything else that lands inside the window.
The grant is conditioned on a **fully clean** reading (see
[`fully-clean`](../../shared/workflow/fully-clean.md)), and that reading is a
snapshot rather than a standing guarantee, so a NOT_CLEAN result posted after
the announcement invalidates it exactly as a check flipping red would.
The window is precisely when such a thing arrives, since announcing an
intention to merge is what prompts the owner to publish what it has.
Re-read the PR immediately before merging, not the reading that opened the
window.

- **Do:** derive a peer's liveness from the forge's own push timestamp before
  writing anything about it, and put that timestamp in the comment.
- **Do:** `git fetch origin <branch>` first, and call `%cI` a lower bound, when
  the forge route is unavailable.
- **Do:** state the inference as an inference, naming both clocks you read.
- **Do:** treat a hold-off as terminating the window at the moment it arrives.
- **Do:** re-read the PR's clean state immediately before the merge.
- **Don't:** assert that a session has stopped --- nothing available to you
  observes that, and the claim is unfalsifiable to the reader you are asking to
  refute it.
- **Don't:** read `%cI` on an unfetched remote-tracking ref as a push time;
  it is wrong twice, and both errors age the peer rather than freshening it.
- **Don't:** run the remaining minutes out after a hold-off and merge on the
  silence;
  the objection you asked for has already arrived.
- **Don't:** merge on the readiness reading that opened the window.

(Measured 2026-09-15 on
[ai-config#3635](https://github.com/Morrison-Lab/ai-config/pull/3635), from the
PR's own comment timestamps.
A merge-intent comment at `05:51:13Z` asserted the PR "was opened by a session
that is no longer running on this machine".
The owning session replied at `05:51:39Z` --- 26 seconds in --- that it had
pushed to the branch four times that night, and that a pre-merge adversarial
gate was running against that exact head.
(That reply put its own last push "about twenty minutes earlier", which was
itself an unmeasured figure and wrong by a factor of two: the branch's tip,
`994b975c`, is dated `05:11:01Z`, forty minutes and thirty-eight seconds before
the reply.
It is quoted here as the peer's prose rather than as a measurement, and the
error is the rule above failing in the *other* direction --- the owner
under-stating its own liveness while disputing a claim that it had none.)
That gate posted **NOT_CLEAN, 7 findings** at `05:52:12Z`.
The PR merged at `05:58:47Z`: 7 minutes 8 seconds after the hold-off and 6
minutes 35 seconds after the gate result, putting all seven findings on `main`.
They were closed forward by
[#3681](https://github.com/Morrison-Lab/ai-config/issues/3681) ->
[#3682](https://github.com/Morrison-Lab/ai-config/pull/3682) rather than by a
revert, for the reason
[`revert-premature-merge`](../../shared/workflow/revert-premature-merge.md)
now records.)

### `ListAgents` does not reach a project-thread session, and the author field cannot tell you whose PR it is

Both mechanics above assume a peer you can enumerate and a PR you can attribute.
In a Claude Code **project thread** session neither holds, and both fail quietly rather than erroring.

**`ListAgents` names in-process subagents and local peer sessions, and returns nothing for a sibling thread session in the same project.**
So the "ask the session directly" step reads as unavailable when it is merely being asked through the wrong tool, and a session that stops there falls straight to comment-and-wait for no reason.
The route that does reach them is `mcp__hearthbot__list_thread_sessions` to enumerate, then `mcp__claude-code-remote__send_message` to the returned `session_id`.

**Every thread session posts as `claude[bot]`, so the PR's `user.login` is the same for yours and the peer's.**
The author arm of the scope test is satisfied by all of them at once, which makes it useless for telling them apart.
The `head.ref` does distinguish: a thread's own branch is `claude/project-thread-<slug>`, and a named feature branch belongs to whoever cut it.

- **Do:** enumerate peers with `list_thread_sessions` and message them with `send_message` before falling back to comment-and-wait.
- **Do:** compare the PR's `head.ref` against your own branch to decide whether a PR is yours.
- **Don't:** read an empty `ListAgents` in a thread session as "no peer is reachable".
- **Don't:** use the PR's author to decide whose PR it is under a shared bot identity.

(Measured 2026-09-18 on [ai-config#3737](https://github.com/Morrison-Lab/ai-config/pull/3737), as a violation of the rule above rather than an application of it.
A thread session merged that peer-owned PR nine minutes after its clean verdict landed, with no hold-off comment and no message to the session driving it.
Nothing was lost --- the PR was fully clean and the maintainer had told that session to merge when ready --- but its own merge call had failed with a `409 Head branch was modified` seconds earlier, so it was actively working the PR at the moment it was taken.
The scorer is what made this feel authorized: `check-pr-fully-clean.py` answers *is this PR mergeable*, which is a different question from *is this PR mine to merge*, and nothing in it knows the second --- so a clean exit reads as complete authorization when it is half of it.
A clean scorer exit is not the hold-off, and neither is a standing merge grant.)

## The standing per-repository grant

These repositories carry the grant **standing**, with no session step at all: PRs targeting `Morrison-Lab/ai-config` (ai-config#1352), PRs targeting the shared math-macros repo, `Morrison-Lab/macros` (formerly `d-morrison/macros`, which redirects to it;
user directive, 2026-10-02), PRs targeting `Morrison-Lab/gha` (user directive, 2026-10-16),
PRs targeting the lab's template repositories, `Morrison-Lab/qwt`, `qbt`, `qmt`, `qet`, `rpt`, `grt` and `slidebreak` (Ezra, 2026-12-08: "all template repos count as infra"),
and PRs targeting the lab's Quarto extension repositories, `Morrison-Lab/answer-space`, `rainbow-parens`, `div-anchors`, `quarto-callouty-theorem`, `authors-block`, `racket-doc-links`,
`equation-anchors` (also as `d-morrison/equation-anchors`, its old name)
(Ezra, 2026-12-31, [ai-config#7862](https://github.com/Morrison-Lab/ai-config/issues/7862)),
`qwx` (Ezra, 2026-12-17: swapping in or bumping it is infra)
and `d-morrison/code-language-labels` (Ezra, 2026-12-10: "quarto extensions count as infra";
[ai-config#6623](https://github.com/Morrison-Lab/ai-config/issues/6623)).
A new template or extension repository joins this list in the same PR that creates it or marks it as one.
`scripts/merge-infra-pr` and `hooks/no-mwc-ask-for-infra-pr.py` read this same set, `STANDING_MERGE_GRANT_REPOS`, so the three cannot drift apart.
The wrapper alone adds `Morrison-Lab/teaching-tools`, from its own list of extra repositories (Ezra, 2026-11-10: "teaching-tools is infra"), and refuses its Canvas paths.
`no-unauthorized-merge.py` reads the merge's target repository off the command
itself, so there is nothing to enable, nothing to expire, and no marker to go
stale.

**A repo's own `CLAUDE.md` claiming this exemption is not evidence it has it.**
The list above names the repositories the hook actually carries (`STANDING_MERGE_GRANT_REPOS`).
A different repository's own `CLAUDE.md` can independently assert a standing grant --- as `Morrison-Lab/gha`'s did before the hook carried it --- without that repository being in the hook's set, since the two are two different files with no mechanism keeping them in sync.
`check-mwc` cannot settle this either way: it reports on the **session** marker only, and the standing grant has none, so it reads "no grant recorded" on a repo that carries the standing grant just as readily as on one that does not.
[#3490](https://github.com/Morrison-Lab/ai-config/issues/3490) tracks this exact drift (measured again on `Morrison-Lab/gha#857`) and the open question of which side should change;
check it before re-diagnosing a standing-grant mismatch from scratch.

- **Do:** read `STANDING_MERGE_GRANT_REPOS` in `hooks/no-unauthorized-merge.py` itself, or just attempt the merge and read the guard's own denial (it names the set), rather than trusting a target repo's own doc.
- **Do:** treat the hook's set as the operative answer for what the guard will actually do, whatever a target repo's `CLAUDE.md` claims.
- **Don't:** read a repo's `CLAUDE.md` alone as proof a merge there is pre-authorized, then be surprised when the guard blocks it anyway.
- **Don't:** run `check-mwc` to check whether a repo carries the *standing* grant --- it only ever reports the session grant.

The two grants differ on every axis except the Scope Limit, which binds both:

| | session grant (`/mwc`) | standing grant |
| :--- | :--- | :--- |
| scope | this session, every repo | `Morrison-Lab/ai-config` and the macros repo, forever |
| keyed on | a `.mwc` marker in the **current** repo's git dir | the **target** repo named in the command |
| enabling step | `enable-mwc`, then `check-mwc` | none |
| covers | any PR merge command run from that checkout, never a branch merge (`repos/O/R/merges`, GraphQL `mergeBranch`; ai-config#5959) | `gh pr merge` / `gh api .../pulls/N/merge` only |
| requires a fully clean PR | yes | yes |

Read the second row carefully, since it is the one that surprises.
The session grant is keyed on **where you are** and the standing grant on
**what you are merging**, so the standing one is the tighter of the two: an
active `/mwc` in an ai-config checkout authorizes `gh pr merge -R other/repo`,
and the standing grant never does.

Three things the standing grant deliberately does not cover, each of which
keeps the baseline prohibition:

- **A merge with no repo named in the command.**
  The target is read from the command text only, never from the working
  directory --- `offending` splits on `&&`, so `cd ../other && gh pr merge 1`
  would otherwise resolve to ai-config.
  `hooks/require-gh-repo-flag.py` already refuses a `gh pr merge` without `-R`,
  so this costs nothing in practice.
- **A repository branch merge** (`gh api -X POST repos/<owner>/<name>/merges`).
  That writes to the default branch with no PR, no review and no required
  check, and the grant is for PRs.
- **A GraphQL `mergePullRequest` mutation**, which names its target by node id,
  so no repository is derivable from the command at all.

Those last two are excluded by **every** interpretation the segment matches,
not by the first one.
The merge patterns are unanchored scans over the whole segment, so one command
line can satisfy several at once --- and the `pulls/N/merge` forms are tried
before the `repos/<owner>/<name>/merges` ones.
A real branch merge carrying a forged `pulls/1/merge` substring in an unmasked
flag (`-H`, `--jq`) is therefore *labelled* a PR merge, and both the forged and
the real `repos/<owner>/<name>/` path name the same granted repo, so a
first-label reading grants a direct push to the default branch.
Reported and reproduced on ai-config#1353.

So the guard runs the same ambiguity test on two axes --- **what kind** of
merge this is, and **which repository** it lands in --- and either one coming
back undetermined denies.

What the standing grant removes is the need to **ask**, not the judgment about
whether the PR is done.
[`ardi`](../../shared/workflow/ardi.md)'s loop still terminates by reporting the
PR ready, so the grant changes what happens at that moment and not what has to
be true before you get there.

Adding a repository to the grant is a one-line diff to
`STANDING_MERGE_GRANT_REPOS` in the hook.
It is deliberately not settable from the environment: `ALLOW_MERGE=1` already
covers the one-off case from inside the command text, and an env-settable
allowlist would widen a security guard from ambient state a reader of the
command cannot see.

### A bare `gh pr merge <N>` refuses, and the refusal may diagnose the wrong thing

The uncovered case named above as "a merge with no repo named in the command" closes with "so this costs nothing in practice".
That claim is about **design cost** --- requiring an explicit target adds no burden the corpus was not already imposing --- and it is correct.
What it does not say is what the *operator* sees, which is where the real cost lands.

With no session grant in play, both guards deny the bare form, with different messages, and the one surfaced is not necessarily the one that names the fix.
Measured 2026-08-17, feeding each hook the exact payload for fully-clean PR #1598:

| command | `require-gh-repo-flag.py` | `no-unauthorized-merge.py` |
| :--- | :--- | :--- |
| `gh pr merge 1598 --squash --delete-branch` | deny --- names the missing `-R`, gives the fix | deny --- names permission and `STANDING_MERGE_GRANT_REPOS` |
| `gh pr merge 1598 -R Morrison-Lab/ai-config --squash --delete-branch` | allow (has `-R`) | allow (exit 0) |

Nothing about the two commands differs except the explicit `-R`.

The session that hit this saw `no-unauthorized-merge.py`'s message, which talks about permission and the standing grant and says nothing about a missing flag.
So the natural readings are "the grant lapsed", "this PR does not qualify", or "the hook is broken" --- and each sends you somewhere useless: re-reading the grant, re-running `check-pr-fully-clean.py`, or inspecting the hook.
The fix is one flag.

Which of the two messages a session sees is harness behaviour rather than anything these hooks decide, so treat the observation above as one reading and not as a rule about ordering.
Either message is possible; only one of them is self-diagnosing.

It is worst exactly where it is most likely.
A session working *in* the ai-config checkout has the least reason to name the repo, because every other `gh` command in that directory infers it correctly --- so the habit that works everywhere else is the one that fails here.

- **Do:** write `-R Morrison-Lab/ai-config` into the merge command, since the grant attaches to the target named in the command text and to nothing else.
- **Do:** re-issue with `-R` as the first response to any merge refusal in a repo that carries a grant, before investigating anything.
- **Don't:** read the refusal as the grant not applying, the PR not qualifying, or the hook being broken --- the commonest cause is an underspecified command, and none of those three readings is checkable against it.
- **Don't:** infer the target from the working directory the way the rest of `gh` does; that is precisely the inference the guard refuses to make.

## The standing infra-PR grant

A second standing grant covers **infra PRs** in any `Morrison-Lab/*` repository.
An infra PR is one where every changed path is tooling or agent configuration
(user directive, 2026-09-28: "let's create a standing infra-PR mwc grant in ai-config").
`INFRA_PATH_PATTERNS` and `is_infra_path_in` in `hooks/no-unauthorized-merge.py` are the operative list:

- `.github/**`: CI workflows, reusable actions and their scripts, dependabot,
  and Copilot's instructions
- AI instruction files at any depth: `.claude/**`, `CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, `.cursorrules` and `.cursor/rules/**`
- `.gitignore` files at any depth (Ezra, 2026-11-29: "edits to .gitignore files and ai files like claude.md count as infra")
- `.lintr`, `.lintr.R`, `lychee.toml`, `_typos.toml` and `inst/WORDLIST`
- `tools/check_*`, `tools/check-*` and `tools/tests/**`
- `tools/run_local_checks.py`, which starts the checks that CI runs, and `tools/test_check_*.py`, the unit tests of the check scripts (Ezra, 2026-12-30;
  [ai-config#7714](https://github.com/Morrison-Lab/ai-config/issues/7714), [ai-config#6817](https://github.com/Morrison-Lab/ai-config/issues/6817))
- a root `.gitlab-ci.yml` and `.gitlab/ci/**`, in every repository except mlg, whose CI publishes a private site (Ezra, 2026-12-31;
  [ai-config#7006](https://github.com/Morrison-Lab/ai-config/issues/7006)).
  `is_infra_path_in` decides these, since the answer depends on the repository
- preview and CI helpers under `tools/`, by name (`skip-pdf-in-previews`, `rerun_timed_out`): each changes only what a PR preview or a CI run does, never the published site (ai-config#5293)
- a Quarto project's root `filters/*.lua` (ai-config#6309)
- the root `latex-macros` submodule pin (Ezra, 2026-12-01: "count a macros pin bump as infra";
  ai-config#6315);
  `.gitmodules` is not, so adding a submodule still denies
- Quarto extensions: `_extensions/**` at any depth, and `tools/install-extensions.py`, which fetches the ones not vendored (Ezra, 2026-12-10: "quarto extensions count as infra";
  [ai-config#6623](https://github.com/Morrison-Lab/ai-config/issues/6623))

Beyond the path list, `quarto_filters_applies` counts a changed root `_quarto*.yml` as infra when each changed line is a filter-list entry or a comment beside one
([ai-config#6309](https://github.com/Morrison-Lab/ai-config/issues/6309)).

In the same way, `gha_copy_applies` counts a changed file as infra when its new content is byte-identical to its `Morrison-Lab/gha` main counterpart:
the same path there, or a known vendored source such as `build-dependency-graph/dependency-graph.js` for a root or `chapters/` `dependency-graph.js`
(Ezra, 2026-12-15, "daytb" on classifying vendored re-syncs by content;
[ai-config#6749](https://github.com/Morrison-Lab/ai-config/pull/6749)).
It reads gha at check time, so a re-sync of an edited copy, a deletion, an unreadable gha file, or a PR that also changes content denies.

`site_script_applies` does the same for a script named in `SITE_SCRIPTS` (`anchor-index.py`) that a site copies from `Morrison-Lab/qwt` main,
and it also passes the `post-render` entry in `_quarto*.yml` that runs the script
(Ezra, 2026-12-22, "approve ai-config#7068";
[ai-config#7068](https://github.com/Morrison-Lab/ai-config/issues/7068)).
The script has to equal qwt's current copy, apart from `# check-<name>: allow` lines,
so copy it from qwt and not from a sibling site, whose copy can be older.

`docstring_only_applies` counts a PR whose other changes are all Python docstrings as infra
(Ezra, 2026-12-10, of [csci201#120](https://github.com/Morrison-Lab/csci201/pull/120): "docstrings are infra";
[ai-config#6630](https://github.com/Morrison-Lab/ai-config/issues/6630)).
A changed comment, a reformatted line, a blank line outside a docstring, or a file under a page folder such as `chapters/` denies.
A file that names its own docstrings denies too, unless it only passes `__doc__` to `argparse` as `description` or `epilog`:
its imports must all be on the guard's short safe list (most of the standard library, plus `yaml`, `numpy` and `pandas`).
The guard cannot see an indirect read, such as `np.info(f)`, so check for one when you review a docstring PR.

`figure_theme_applies` counts a PR whose other changes only drop a local `+ theme_bw()` layer, written on a line of its own after a line ending in `+` inside an R chunk of the head file, from figure code in `.qmd` files as infra
(Ezra, 2026-12-29, of [rme#2079](https://github.com/Morrison-Lab/rme/pull/2079): "let's make figure formatting changes count as infra").
Each hunk's new text must equal its old text exactly once that layer is dropped from the old text, so a reindented line, a reworded label, a dropped geom, an added or swapped theme, a `theme_bw()` with arguments, or any prose change denies.
It reads the diff and not the path, since `_subfiles/*.qmd` also holds the book's text, data and analysis.

`submodule_removal_applies` counts removing a submodule as infra
(Ezra, 2026-12-22, of [ifp#75](https://github.com/Morrison-Lab/ifp/pull/75): "make it infra";
[ai-config#7071](https://github.com/Morrison-Lab/ai-config/issues/7071)):
the deleted gitlink, its whole `.gitmodules` section,
and hunks in a root Quarto config, `LICENSE.md` or `README.md` that only drop or reword lines naming the removed submodule.
Comment lines in a Quarto config change freely.
Any other change, or an added line that still names the submodule, denies.

A top-level `scripts/` is deliberately absent, because in a content repository it can hold analysis code.
So are the other `tools/` files: figure, data and content generators, and build steps that shape the published site (the extension installer excepted, above).
`scripts/merge-infra-pr` reads this same list from a fresh clone of ai-config's `main`, adding only `changelog.d/`.
A change to the list therefore takes effect for the wrapper once it merges, not on its own PR.
The wrapper calls GitHub only through REST, so it also runs in a cloud session, where GraphQL is refused
([ai-config#7257](https://github.com/Morrison-Lab/ai-config/issues/7257)).

The path list cannot see a hyperlink-only, id-only, reference-only or render-identical LaTeX PR, which counts as infrastructure under
[`strict-merge-policy`](../../shared/workflow/strict-merge-policy.md#infrastructure-prs-standing-mwc-grant) (Ezra, 2026-11-21, 2026-11-22 and 2026-12-08)
although its files are content.
Read the diff, confirm that every changed line only adds, fixes, repoints or removes a link, adds, renames or deduplicates an id,
adds, changes, repoints or removes a reference or citation (a further-reading entry, a bibliography entry, a `[@key]` citation,
  an `@id` cross-reference or a source credit),
or changes LaTeX without changing the rendered math (such as a macro swapped in for the raw LaTeX it expands to),
or bumps a version: the project's own version field, or the version constraint of a dependency already named (Ezra, 2026-12-13: "version bumps are infra too",
  [ai-config#6698](https://github.com/Morrison-Lab/ai-config/issues/6698)),
and clear the guard with `ALLOW_MERGE=1` on that one pinned merge command, as that section says.
This never covers a page of the psw book: every pull request that changes one needs Ezra's merge word, as the same section says.
A PR whose lines mix these kinds, such as render-identical macro swaps plus added term links, counts too
(Ezra, 2026-12-20, of [dds#109](https://github.com/Morrison-Lab/dds/pull/109): "yes, and links are infra").
On 2026-12-20 auto mode denied that `ALLOW_MERGE=1` merge of dds#109 as undermining oversight;
when it does, ask the user for the merge in words rather than retrying ([ai-config#6954](https://github.com/Morrison-Lab/ai-config/issues/6954)).
Ezra widened the citation case on 2026-12-17:
"citations and references are infra;
only prose, code, and math are content".
The guard itself passes a citation or cross-reference added, changed or dropped in place,
a line holding only a bracketed citation, any `.bib` file or `references.qmd`,
and a block moved into a new subfile with an include of it where it stood
([ai-config#6916](https://github.com/Morrison-Lab/ai-config/issues/6916)),
and a rewrap that keeps the exact text (Ezra, 2026-12-17: "Yes, identical text is infra";
[ai-config#6919](https://github.com/Morrison-Lab/ai-config/issues/6919)),
a citation that takes the closing punctuation onto its own line, an added lint-pragma comment line,
and a block moved into a new subfile while its old file takes those edits
([ai-config#6921](https://github.com/Morrison-Lab/ai-config/issues/6921)),
so try the pinned merge without the override first.
A crossref-only batch counts too (Ezra, 2026-12-23: "crossref only batches should count as infra"):
each changed line only turns a back-reference written in words ("the exercise just before this one") into a crossref to the same item.
The guard does not pass it, so read the diff and clear it with `ALLOW_MERGE=1`;
a reworded task or a new sentence in the same PR makes it content.
Before you clear a formatting-only PR with `ALLOW_MERGE=1`, check that no markup change alters what a reader sees,
such as a hiding div, a reworded callout `title` or a changed list level:
[`strict-merge-policy`](../../shared/workflow/strict-merge-policy.md#infrastructure-prs-standing-mwc-grant) lists them ([ai-config#6566](https://github.com/Morrison-Lab/ai-config/issues/6566)).

The grant is decided by what the PR changes,
so the guard reads the PR's file list from GitHub (`gh api .../pulls/N/files`,
or direct REST via `urllib` when `gh` is not on `PATH`).
It checks every changed path, and a renamed file's previous path as well, so moving a content file under `.github/` does not qualify.
Every doubt denies:

- no single bare PR number in the command;
- a failed or timed-out fetch;
- an empty file list, or one that disagrees with the PR's `changed_files`;
- a list at the API's 3000-file cap;
- any one path outside the list;
- no pinned head commit SHA matching the PR's head commit, or an ambiguous SHA.

The target and merge-type ambiguity tests are the per-repository grant's, unchanged.

The PR number and pinned head commit SHA are read only from quote-masked text, so a value inside a `--body` or `-t` cannot stand in for the real one.
Without that, `gh pr merge -R o/r --body "see 12"` would check PR 12's files while merging the current branch's PR.
The merge must pin the exact head commit SHA (`--match-head-commit <sha>`, `sha=<sha>` in REST, or `expectedHeadSha` on the MCP merge tool) matching the PR's head commit SHA fetched alongside the file list.
This guarantees that if a push lands on the PR between the guard's inspection and the merge, GitHub refuses the merge.
`gh pr merge --auto` and the MCP auto-merge tools are not covered, because auto-merge merges whatever the PR holds once its checks pass, not what the guard just read.

The Scope Limit binds this grant exactly as it binds the other one: the guard checks what the PR changes, not whether it is fully clean.
Run `check-pr-fully-clean.py` first.

- **Do:** merge a fully clean infra PR with exactly `gh api -X PUT repos/<owner>/<repo>/pulls/<N>/merge -f merge_method=squash -f sha=<40-hex>` as the whole command, or through the MCP merge tool with `owner`, `repo`, `pullNumber`, and `expectedHeadSha`.
  The infra grant covers no other Bash shape: not `gh pr merge`, which turns on auto-merge by itself on a merge-queue branch (ai-config#6814).
- **Do:** pin the exact head commit SHA to guarantee no push landed between the clean check, the guard's inspection, and the merge.
- **Don't:** run an unpinned merge under the infra grant;
  unpinned merges deny because the guard cannot verify that the merged commit matches what it inspected.
- **Don't:** read a refusal as the PR not being infra until the command names one PR number, one target, and pins the matching head commit SHA.
- **Don't:** expect this grant to clear Claude Code's own auto-mode permission checker, which is separate from this hook and may still need a permission rule.
- **Don't:** offer to merge an infra PR or a dependency bump "if you say merge" (Ezra, 2026-12-21: "dependency bumps are infra").
  `hooks/no-mwc-ask-for-infra-pr.py` refuses the offer.

`NO_UNAUTHORIZED_MERGE_DISABLE_INFRA_GRANT=1` turns the grant off; nothing turns it on.
The hook's test suite sets it so that no subprocess case depends on a live PR's files.

## Session Lock & Hook Integration

`no-unauthorized-merge.py` enforces the baseline merge prohibition at the `PreToolUse` hook level,
blocking `gh pr merge`, `glab mr merge`, `gh api .../merge`, and `glab api .../merge`.

When MWC is enabled for a session:
1. `ai-session.sh enable-mwc` creates a `<sanitized-session-id>.mwc` marker file
   in the repository's git common directory (`$(git rev-parse --git-common-dir)/ai-sessions/`).
2. `no-unauthorized-merge.py` checks for the active session's `.mwc` marker file
   and validates that the session is alive (`is_session_alive()`).
   Since ai-config#5959 the marker counts only beside the user's typed grant on record (`typed_mwc_on_record()`).
3. If an active `.mwc` marker exists for the current session, `no-unauthorized-merge.py` allows merge tool executions.
4. `ai-session.sh disable-mwc` removes the `.mwc` marker file, restoring the strict prohibition immediately.

**A grant the user types in plain English needs no command (ai-config#5612).**
`no-unauthorized-merge.py` reads the transcript: the user's latest merge word (as `remind-plain-english-merge-word.py` defines it, never a coordinator's note) grants, and a later revocation withdraws it.
So merge with the GitHub MCP tool right after the word and run no `ai-session.sh` step (Ezra, 2026-11-13: "stop asking for manual approvals");
the marker below remains for a relayed grant in a session with a transcript.

**Writing the marker needs the user's typed grant (ai-config#5959).**
A marker counts only when the user's own typed `mwc` (or a plain-English merge word) is on record: in the transcript, or, in a project thread with no transcript on disk, in the ledger `remind-plain-english-merge-word.py` appends from each prompt.
So a marker written without one grants nothing, and `no-unauthorized-merge.py` also refuses `enable-mwc`, or a Bash write of a `.mwc` file, in that case.
The ledger records a grant only from a prompt that opens with the principal's own wake, since a subagent's hand-back, a task notification and a relay's note reach the same hook and can carry forged tags.
So in a project thread a relayed grant is not on record.
Nor is a grant the user typed in the same thread before the ledger hook version loaded, since the ledger starts with that version.
On lds#4247 (2026-12-24), Ezra's "mwc 4247" from the day before was refused for this reason, and the merge waited a day.
Ask the user to type `mwc` in the thread.
An infra PR needs no marker: it merges under the standing infra grant.

- **Do:** when a grant predates the session's current hook version, ask for a fresh bare `mwc`, in a fenced block, as soon as the PR is near clean, not after the merge is refused.
- **Don't:** count on a grant the thread shows but the ledger missed.

**The session id has to match on both sides, and that is the part that breaks.**
The guard resolves which session it is running under from the hook payload's own
`session_id` field, then the transcript filename stem, then `AI_SESSION_ID` /
`CLAUDE_SESSION_ID`.
It used to read only the two environment variables, and the hook process inherits
neither, so a grant made the sanctioned way was invisible to it and every merge was
blocked no matter what the user had granted (ai-config#1279).
Pass the harness session id explicitly when granting, since the shell script has no
payload to read.

`check-mwc` distinguishes three outcomes rather than reporting one sentence for all
of them, because "never granted" and "granted but the session reads dead" want
opposite responses:

| Exit | Meaning | What to do |
| :--- | :--- | :--- |
| 0 | active | nothing; the guard will honour it |
| 1 | no grant recorded | `enable-mwc --id <id>` |
| 2 | granted, but not currently honourable | the message names which case and the fix; one case is an `--id` that is neither the harness session id nor a transcript stem, which the guard never reads (ai-config#4903) |

It is a **query**: it never prunes and never deletes the marker, so a stale read
cannot silently revoke a grant, and a `heartbeat` restores one.
Use `disable-mwc`, `release`, or `prune` to actually remove a grant.

## Procedure for Agents Handling `/mwc`

When the user gives an MWC grant (e.g. `/mwc` or "merge when confident"):

1. **Run the enabling step first, and confirm it took.**
   `skills/session-lock/scripts/ai-session.sh enable-mwc --id "<session id>"`
   (or `"${CLAUDE_PLUGIN_ROOT:+$CLAUDE_PLUGIN_ROOT/skills/session-lock/scripts/ai-session.sh}"` / `~/.claude/skills/session-lock/scripts/ai-session.sh`)
   sets the session merge-permission flag `no-unauthorized-merge.py` reads.
   This step is what makes the grant real: without the `.mwc` marker it creates,
   `no-unauthorized-merge.py` cannot see the grant and correctly keeps blocking.
   **A grant acknowledged only in prose is not a grant the machinery can see**,
   so skipping this step leaves you believing you hold a permission that does not
   exist --- and then reading the resulting block as an obstacle rather than as
   the accurate answer it is.
   Only then acknowledge the grant in one sentence,
   so the user knows it's active for the session,
   and what it does and doesn't cover.
   Pass `--id` explicitly unless `AI_SESSION_ID` or `CLAUDE_SESSION_ID` is set in
   the shell: without one the script cannot resolve an id and dies with
   "no session id".
   Its value is the harness session id, which is the transcript filename stem.
   Then confirm with `check-mwc --id "<session id>"`,
   which exits 0 only when the guard will actually honour the grant.
   Do not skip that confirmation:
   an `enable-mwc` that reports success still leaves the guard blocking if the
   two sides resolved different ids, which is exactly what ai-config#1279 was.
2. Proceed with the task (e.g. driving PRs to clean via `ardi`).
3. When a PR reaches 100% clean state:
   - **Verify or run cross-model, cross-harness adversarial review**:
     Confirm the shipping HEAD commit has received a 100% all-clear verdict from an author-dispatched cross-model, cross-harness reviewer,
     per [Standing Scope & Policy](#standing-scope--policy) above and [`adversarial-self-review`](../../shared/workflow/adversarial-self-review.md)
     (local: `dto`/`dtc`/`adv`; cloud: `curl` to OpenCode Go with candidate model fallback per [`delegate-to-opencode`](../delegate-to-opencode/SKILL.md)).
     Never proceed to the merge command before this verdict is clean, except under [the waiver](../../shared/workflow/adversarial-self-review.md#waiver-when-no-cross-model-reviewer-can-run) when no qualifying reviewer can run (every route tried once, error recorded in the PR).
   - **Verify base currency and pre-merge pins**:
     Run the base-currency check that [`fully-clean`](../../shared/workflow/fully-clean.md) states in its stale-base rule before the merge command.
     When `main` has commits the PR's head lacks (`git log --oneline <head>..origin/main` is non-empty), also run the superseded check from [`ardia`](../ardia/SKILL.md)'s "Superseded" state: grep `origin/main` for the PR's distinctive added lines, and read what merged since for a line the diff now makes false.
     **Do:** close a superseded PR and name the superseding PRs.
     **Don't:** merge a PR that is behind `main` without grepping `origin/main` for its added lines.
   - **Merge**:
     `gh pr merge "<number>" -R "<owner>/<repo>" --squash --delete-branch --match-head-commit "<pinned-sha>"`,
     the pin being the `headRefOid` recorded before the instrument ran;
     use `--merge` in place of `--squash`, and drop `--delete-branch` so the base of those open PRs survives, when open PRs target the PR's branch, per [`merge-it`](../merge-it/SKILL.md)'s dependents exception;
     on a base that requires a merge queue, stop and report instead, per
     [#3030](https://github.com/Morrison-Lab/ai-config/issues/3030).
     In a cloud session, merge with the MCP `merge_pull_request` tool, passing `owner`, `repo`, `pullNumber`, `merge_method: squash` (`merge` when open PRs target this PR's branch) and `expectedHeadSha: <pinned-sha>` ([`AGENTS.md`](../../AGENTS.md)'s "Cloud sessions use MCP tools").
     `gh pr merge` goes through GraphQL, which the cloud proxy refuses with HTTP 403 before anything merges (measured on Morrison-Lab/lbt#18, 2026-10-05, [#4304](https://github.com/Morrison-Lab/ai-config/issues/4304)).
     If the tool is deferred, load it with `ToolSearch` (`select:mcp__github__merge_pull_request`).
     If the session has no MCP merge tool (the built-in GitHub MCP server was retired on 2026-11-30), merge through the REST endpoint, which worked on lbt#18:
     `gh api -X PUT repos/<owner>/<repo>/pulls/<n>/merge -f merge_method=squash -f sha=<pinned-sha>` (`merge_method=merge` when open PRs target this PR's branch).
     Until 2026-11-30 `hooks/prefer-mcp-over-bash-in-cloud.py` denied `gh api` in a cloud session on every path but `search/` and `graphql`,
     so this step said to stop and report instead.
     The hook passes `gh api` now.
     A cloud session cannot delete the merged head branch at all: on lbt#18 the REST ref delete returned HTTP 403 ("Write access to this GitHub API path is not permitted through this proxy"), and `git push origin --delete` failed with an HTTP 403 RPC error ([#4304](https://github.com/Morrison-Lab/ai-config/issues/4304)).
     Leave the branch, say so in the wrap-up, and do not retry;
     repository auto-delete of head branches, where it is on, removes it.

     - **Do:** in a cloud session, merge through `merge_pull_request` with `expectedHeadSha`, and report the leftover branch.
     - **Don't:** run `gh pr merge` or `gh api .../merge`, or retry a branch delete, in a cloud session.
   - **Wrap up**:
     Verify the merge landed on GitHub/GitLab,
     verify CI passed on the merge commit itself (`scripts/check-merge-commit-ci.py`),
     and run the post-merge skill (`post-merge` / `ums`).
4. If the user revokes the grant, run `skills/session-lock/scripts/ai-session.sh disable-mwc` immediately.

## An mwc carries to a new head only for a named PR

An mwc line covers the PRs it names.
Both forms are lines: `mwc lds 2910`, with no SHA, and `mwc lds 2910 <sha>` (Ezra, 2026-11-19, on a project decision card, ai-config#5967).
A typed `merge lds 2910`, alone on its line, names that PR too, and so does a list such as `merge ifp 98, ifp 99 and 102` ([#7378](https://github.com/Morrison-Lab/ai-config/issues/7378)).
A list after `mwc`, such as `mwc cie 170, 171`, also grants only the PRs it names ([#7816](https://github.com/Morrison-Lab/ai-config/issues/7816)).
`mwc pr 14` names PR 14 in whatever repository the merge targets, since "pr" is a noun and not a repository (ai-config#6882).
The approved head is the SHA the line names, or for a line without one, the head named in the post the line answers (`scripts/mwc-batch.py` prints it beside each line).
An `mwc <repo> <pr>` line without a SHA that answers no post naming a head approves no head of that PR (a bare `mwc` is the separate session grant): ask for the line again in a post that names one.
The line carries to a new head of a named PR when the content is unchanged beyond a main merge, and `python3 scripts/check-mwc-carry.py --pr <N> --approved-sha <approved head>`, run in a full clone of the PR's repository, decides that.
It exits 0 (CARRIES) only when every commit added since the approved head is a clean merge of main whose tree is git's own automatic merge of its parents.
Any other push voids the line: a new commit, a conflict-resolved or edited merge, a rebase or a force-push.
The CARRIES line names the full head SHA it checked, and the merge pins exactly that SHA (`--match-head-commit` or `expectedHeadSha`), so a push after the check fails the merge instead of riding on the line.
A carried line does not make the new head mergeable: the head must still pass every gate on this page, a fresh agy run included where the policy needs one.
So a CI-caller merge that makes waiting PRs merge main costs them a CI cycle, not a new line from Ezra.
Quote the CARRIES output when you report the merge.
A line pasted with its code fence counts only when the whole message is such merge lines (Ezra, 2027-01-01, on a project decision card, [ai-config#7958](https://github.com/Morrison-Lab/ai-config/issues/7958)).
A fence inside a longer message, or around a bare `mwc`, grants nothing.

- **Do:** run `check-mwc-carry.py` on a moved head, and merge under the line, pinned to the head it printed, when it carries and the head is fully clean.
- **Don't:** ask Ezra for a new line only because a main merge changed the SHA, carry a line across a push the script calls VOID, or pin a head other than the one it checked.

It never extends to a PR that no mwc line names, however unchanged that PR's content is
(the coordinator told the runner an earlier mwc covered an unnamed PR on 2026-11-10, ai-config#5275).
No hook can enforce this: whether a line names a PR is a reading of Ezra's wording.
So cite the naming line when you report the merge.

- **Do:** find the mwc line that names the PR before treating it as granted.
- **Don't:** infer a grant from unchanged content, a shared branch or a stack position.

## What a re-grant does NOT mean

The grant is **conditional**, and the condition is the Scope Limit above.
Re-issuing a conditional permission does not make its condition true.
That distinction collapses in one specific situation, so it is worth naming
mechanically rather than trusting judgment in the moment:
a merge command is blocked, you ask whether to retry, and the user answers with
the keyword.

Read as an answer to "should I retry?", the keyword looks like "yes, merge that
PR."
It is not.
It re-states a standing, conditional policy, and the PR in front of you is
precisely the one that failed the condition --- otherwise nothing would have
blocked.
The framing of your own question is what makes the keyword look like an
instruction about one specific PR.

Three rules follow, and they hold whatever the block turned out to be:

- **A conditional grant re-issued in response to a blocked action is not
  authorization for that action.**
  Re-check the condition before acting, and say which specific PR you are
  claiming the grant for and why it qualifies --- naming it forces the check
  that the keyword bypassed.
- **A permission whose enforcement is mechanized has an enabling step.**
  Run it when the grant is given.
  If you did not, a block is evidence the grant is **not active** --- not an
  obstacle to retry.
- **Never retry a denied merge on the strength of a keyword.**
  The denial and the grant are about different things: one is a guard's state,
  the other is the user's intent, and only the guard's state gates the action.

## Five properties of the guard worth knowing before you trust it

**The denial you hit may not be this guard.**
`no-unauthorized-merge.py` is a `PreToolUse` hook, and a hook only runs if it is
**registered** --- which is a separate question from whether its file exists.
Claude Code's own auto-mode permission classifier blocks merge commands too, and
the two are independent mechanisms.
They differ in exactly the way that matters here: the hook reads a **marker
file**, so re-asking cannot move it, while the classifier reads the
**conversation**, so re-stating intent can.
So a denial that clears on a retry was, by that fact, probably not this guard.
Check registration rather than assuming, per
[`keep-checkouts-fresh`](../../shared/workflow/keep-checkouts-fresh.md):

```bash
python3 <ai-config-checkout>/scripts/install-hooks.py   # report only; --fix binds
```

Measured on one machine, 2026-08-07: `registered=0 missing=15`, with
`enabledPlugins` unset in `~/.claude/settings.json` --- so every guard in
`hooks/hooks.json`, this one included, was placed but unbound.
The guard's own logic was fine: fed a `gh pr merge` payload directly it returned
`permissionDecision: deny`, and with a valid marker it allowed.
It simply never ran.

**The denial you hit may not be a guard at all, and a merge command can stack three of these mechanisms in one shot.**
The paragraph above names two.
There is a third, independent of both: `hooks/require-gh-repo-flag.py` refuses a mutating `gh` command --- `gh pr merge` included --- that omits an explicit `-R`/`--repo`, and it is a separate `PreToolUse` registration from `no-unauthorized-merge.py`'s.
All three can refuse the same command, in whatever order the harness happens to evaluate them, each with its own remedy, and each one's refusal text names only itself:

1. `no-unauthorized-merge.py` and `require-gh-repo-flag.py`, the two corpus `PreToolUse` hooks --- see "A bare `gh pr merge <N>` refuses, and the refusal may diagnose the wrong thing" above for their measured interaction and remedies (`ALLOW_MERGE=1`, an active `/mwc` grant, the standing per-repository grant, or the `-R` flag each of those needs to resolve a single target).
2. Claude Code's own auto-mode permission classifier (not a corpus hook at all) --- remedy is neither of the above.
   No environment variable, no `/mwc` grant, and no in-conversation user instruction clears it, because it is a harness permission-mode decision about the session rather than a question of who authorized what.
   [`remind-retry-before-declaring-blocked.py`](../../hooks/remind-retry-before-declaring-blocked.py) covers what a classifier denial does and does not license (an identical retry is still worth one try;
   varying the command or switching to a different tool for the same goal is the move Pattern 43 in `memories/mistake-patterns.md` warns feeds the classifier's own suspicion);
   after the second denial of the same call, stop and hand the decision to the user rather than continuing to probe (one identical retry, per [#3008](https://github.com/Morrison-Lab/ai-config/issues/3008)).

Refusals from these three arrive one at a time, and each looks like "the merge guard" to a reader who is going by symptom (a blocked merge) rather than by the message text.
Reading which one actually spoke, and applying that mechanism's own remedy, is the fix --- not re-issuing the last thing that worked for a different refusal.
[`verify-the-right-artifact.md`](../../shared/workflow/verify-the-right-artifact.md) states the same rule at the general level (added in Morrison-Lab/ai-config#3301): answer a guard's refusal from the guard, reading the property its message names and its discharge condition in source before checking any state outside it.
Here that mechanism is itself one of at least three candidates, so the first read has to identify *which*.

- **Do:** read which of the three mechanisms produced the refusal text, and apply that mechanism's own remedy --- `ALLOW_MERGE=1`/`-R` for the two corpus hooks, escalation to the user for the classifier.
- **Don't:** read a merge refusal as a statement about authorization in general.
  A corpus hook's denial is a statement about authorization;
  the classifier's is a claim about the session's permission mode that no amount of granted authority inside the conversation changes.

The classifier also denies a pinned-head merge whose only authority is a standing grant described in the session's seed or system text, with no merge word typed by the user.
The classifier reason was `[Destructive or Unwanted Actions]` (observed 2026-11-18 in a claude.ai cloud session, merging [ai-config#5800](https://github.com/Morrison-Lab/ai-config/pull/5800)).
The identical retry above gets its one try.
After that denial the cause is missing typed authority, which another identical retry cannot change.

- **Do:** after a classifier denial on a merge whose only authority is untyped, ask the user plainly for the merge word, and keep working on everything else.
  Before asking, run `python3 scripts/check-preview-deployed.py N -R OWNER/REPO` in the same turn: hand over the merge word only on `PREVIEW DEPLOYED` or `PREVIEW EXEMPT`, and otherwise say the head's preview is still deploying and set a wake ([check-the-renders](../../shared/workflow/check-the-renders.md), ai-config#6603).
  If the script cannot reach the preview host, open the preview in the user's built-in browser or read `gh-pages` rather than asking the user to look, and ask for the host to be allowed only if both fail.
- **Don't:** retry that merge a second time, or route around the denial with a different command.

**The marker is per-repository, so a grant in one repo authorizes nothing in another.**
`check_mwc_active()` looks for `<git-common-dir>/ai-sessions/<session>.mwc`,
resolved from the session's working directory (`cwd`) and `CLAUDE_PROJECT_DIR`
(where the merge command executes), which may differ from the repository named in a `-R` target.
Enabling MWC while working in repo A therefore leaves a merge issued from repo B blocked,
which is correct and easy to misread as the guard malfunctioning.
It also requires `AI_SESSION_ID` or `CLAUDE_SESSION_ID` to be set; with neither
set the function returns `False` and the guard denies even with a valid marker.
Run `enable-mwc` and `check-mwc` from the repository of the session's working directory (where the merge command runs), not merely once per session or from the `-R` target repository.
A scratchpad clone of the target repository is the same mistake: on psw#701 (2026-11-22) a marker written in a scratchpad psw clone left the guard reporting "found no ai-sessions directory", and the same command run in the project thread's primary checkout (`/home/user/lds`) let the merge through.

**The grant does not expire, but its LIVENESS PROOF does, and a long session loses merge authority mid-session because of it.**
This is the property most likely to bite, because the two facts that produce it are individually reassuring.

The marker file is durable: `check-mwc` never prunes it, and the section above says a stale read "cannot silently revoke a grant".
Both true.
What neither says is that the guard consults **session liveness** as well as the marker, and liveness goes stale after **1800 seconds** without a `heartbeat`.
So a session that grants MWC, merges happily for twenty minutes, then works on something else for an hour, finds its next merge refused --- with the marker still sitting on disk exactly where it was written.

Measured 2026-08-22 on `Lacaedemon/sparta`.
The grant was made at 19:16 and four PRs merged between 19:17 and 19:20 without incident.
At 20:25 the fifth merge was refused, and `check-mwc` reported it precisely:

```
mwc is NOT active for session <id>: grant recorded, but the session reads unknown.
  Marker: <git-common-dir>/ai-sessions/<id>.mwc
  Last heartbeat 2026-08-22 19:16; a session goes stale after 1800s.
  If the session IS live:  ai-session.sh heartbeat --id '<id>'
```

One `heartbeat --id <id>` restored it and the merge went through unchanged.

The refusal is easy to misread, and every natural reading sends you somewhere useless.
It looks like the grant lapsing (it did not), like the PR failing the Scope Limit (it did not), or like the guard being broken (it is working exactly as designed).
The section on re-grants above is the relevant discipline here: a block is evidence the grant is not **active**, and the fix is to find out why rather than to retry.
`check-mwc` answers that question in one read and names the remedy in its own output, which is why it is worth running before diagnosing anything else.

- **Do:** run `check-mwc` first on any merge refusal in a session that has been running a while --- its message distinguishes "never granted" from "granted but stale".
- **Do:** `heartbeat` on a long session that will merge later, rather than waiting for the refusal.
- **Don't:** read a refusal after a successful earlier merge as the grant having been revoked --- nothing revoked it, and the marker is still there.
- **Don't:** re-run `enable-mwc` to fix this.
  It is not what is missing, and it obscures which of the two states you were in.

**Read `check-mwc`'s exit status from the script, not from the end of a pipe.**
Its three-way status (0 active, 1 no grant, 2 granted-but-not-honourable) is the whole point of the command.
Piping it through `tail` and echoing `$?` reports **`tail`'s** status instead, which is `0` whatever the script said.
That is how the stale grant above first read as "active" when the script had actually exited 2, and the misreading survived until the merge was refused a second time.

- **Do:** run the bare invocation and branch on `$?`, or redirect its output to a file and echo `$?` from the unpiped command.
- **Don't:** read `$?` after a pipe --- it belongs to the last stage, so every three-way status collapses to whatever `tail`, `head` or `grep` returned.

## Quick Reference

| Command | Effect |
| :--- | :--- |
| `skills/session-lock/scripts/ai-session.sh enable-mwc --id "<id>"` | Enables session-wide merge grant |
| `skills/session-lock/scripts/ai-session.sh disable-mwc --id "<id>"` | Revokes session-wide merge grant |
| `skills/session-lock/scripts/ai-session.sh check-mwc --id "<id>"` | Checks the grant, exiting 0 / 1 / 2 (see above) |

`--id` is optional only when `AI_SESSION_ID` or `CLAUDE_SESSION_ID` is set in the
shell, which in a Claude Code session it generally is not.
