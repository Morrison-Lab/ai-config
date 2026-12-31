# A new rule is not swept across existing content

Ezra, 2026-10-29 ([ai-config#4829](https://github.com/Morrison-Lab/ai-config/issues/4829)): "don't sweep new rules unless I explicitly tell you to sweep;
by default, just fix incrementally when you are editing a passage anyway."

## The rule

- When a rule lands (a writing rule, a notation rule, a convention), apply it to the content you write or edit from then on.
- Do not open a PR or a batch series whose purpose is to bring existing content into line with the new rule, unless Ezra explicitly says to sweep.
  Do file the issue: [every sweep you identify](#file-every-sweep-you-identify-and-its-instances-as-sub-issues) gets one, in the same turn.
- When you edit a passage for any reason, fix its violations of current rules in the same edit, as part of the passage's own diff.
  That is the incremental fix, and it needs no ask.
- Checks look at changed lines only.
  A new content check defaults to diff-scoped;
  a whole-repo mode is for a requested sweep.
- A sweep Ezra asks for goes out as small batches ([`small-prs`](small-prs.md)), and its PR body carries a `Sweep authorized:` line quoting or linking his message.

## Only Ezra's unnegated word "sweep" starts any pass beyond the lines you edit

Ezra, 2026-12-03 11:26 PM PST ([ai-config#6470](https://github.com/Morrison-Lab/ai-config/issues/6470)): "only sweep when I say the word \"sweep\" (without negation)", and "if you're unsure whether I want a sweep, ask, don't guess".
He then tightened it: "no cross-page passes ... even single-page sweeps are banned unless I say to do it;
by default, just apply rules incrementally as you edit specific lines".
[lds#3659](https://github.com/Morrison-Lab/lds/pull/3659) and [lds#3660](https://github.com/Morrison-Lab/lds/pull/3660) linked people's names across every lds page after he asked "and name-drops generally?";
Ezra had not asked for that.

- Apply a rule only to the specific lines you are editing, and fix only the instance or instances Ezra points to.
- A pass over the rest of a page, other pages, or other repositories needs the word "sweep" in Ezra's own message, not negated ("don't sweep" does not count).
- "And X generally?", "and similarly whenever ...", "going forward", and a question about a pattern are not that word.
  Answer the question, fix the instance, record a standing rule if one is due, and offer the wider pass.
- When unsure whether he wants a sweep, ask on a decision card, with the narrow reading as the recommendation, and keep working on the narrow reading while you wait.
- Filing an issue for the other instances stays allowed, and is required ([file every sweep you identify](#file-every-sweep-you-identify-and-its-instances-as-sub-issues)).

- **Do:** fix the instance he named, file an issue for the rest, and ask "sweep the rest?" when a pattern question could mean it.
- **Don't:** read "generally?" or "whenever" as an instruction to edit every page.

## What is not a sweep

- Fixing the same defect in the PR you are already working on, including sibling files that PR touches and the divs it includes or follows (`notes-pre-review-pass`, `address-every-comment`) ([`learn-from-review-findings`](learn-from-review-findings.md)).
- Classification work on ai-config's own hooks and scripts, such as [#1967](https://github.com/Morrison-Lab/ai-config/issues/1967) and [#1449](https://github.com/Morrison-Lab/ai-config/issues/1449).
- A one-off audit whose output is a list in an issue, with no content changed.
  Filing the sweep's issue is always allowed and required (next section);
  only executing it needs the word "sweep".

## File every sweep you identify, and its instances as sub-issues

Ezra, 2026-12-17 (cai): "when you identify motivation for a sweep, always file it, even if I don't tell you to start executing it."
Then: "when you are aware of specific instances to sweep, should you file them as subissues of the overall issue?"
He had just been told that removing about 22 "moved here from" notes in lds, and rewriting about 110 "adapted from" credits across the notes repos, "would be a sweep" and were left unfiled.
A sweep named only in chat is an empty promise: no later session can find it.

- When a rule, a correction or an edit shows that existing content elsewhere has the same defect, file a sweep issue in the same turn, in the repository that owns the content (or its parent rule issue), and link it in the reply.
- File each known instance (a page, a repository) as a GitHub sub-issue of the sweep issue (`POST /repos/{owner}/{repo}/issues/{n}/sub_issues` with the child's `id`, not its number), so the parent shows progress.
- Say in the issue that nothing has changed and that it starts only when Ezra writes "sweep", and give it and each sub-issue the label `file-only`, which [keeps them out of the queue](start-or-file.md#file-it-means-file-only).
- Filing is not executing: do not edit the existing content, open a PR for it, or brief a sweep until he does.
- Search all issue states first and extend an existing sweep issue rather than filing a second.

- **Do:** write "I filed lds#4097 with eight sub-issues;
  I'll start it when you say sweep."
- **Don't:** write "that would be a sweep, so I left it out" with no issue link, or file the issue and then start the edits.

[`hooks/flag-idea-without-issue.py`](../../hooks/flag-idea-without-issue.py) stops a reply whose paragraph says something "would be a sweep" and links no issue there.
It cannot see a sweep described in other words, so the reviewer reads for those.

## Approving a check is not approving a sweep

On 2026-11-17 Ezra approved a British-spelling check, and the thread that built it opened about 25 PRs fixing existing pages ([ai-config#5773](https://github.com/Morrison-Lab/ai-config/issues/5773)).
A new check reads changed lines, so existing violations do not trip it, and a relayed "yes" covers the check, not a pass over existing content.

- **Do:** ship the check alone.
- **Do:** ask the user before an 11th PR on one ask.
- **Don't:** clear a new check's existing violations because you expect it to flag them.
- **Don't:** read a coordinator's note, or your own reading of the ask, as the user saying "sweep".

## A new merge gate grandfathers the PRs already open

A gate on something every PR carries, such as its description, has no changed lines to scope to, so it trips every PR already waiting to merge.
Rewriting those PRs to satisfy it is a sweep of other threads' work, and auto mode refused it as a bulk edit ([ai-config#6296](https://github.com/Morrison-Lab/ai-config/pull/6296), 2026-12-02: a gate on preview section links would have blocked about 30 open notes PRs).
Scope the gate in its own code instead: compare the PR's `created_at` with a start time the gate records, and report rather than block a PR opened before it.

- **Do:** give a new PR-level gate a start time, and test both sides of it.
- **Don't:** edit open PRs you do not own so that a gate you just wrote passes on them.

## A brief does not widen the ask

On 2026-11-20 Ezra said "do that" to moving the ids equation-label check into gha.
The coordinator's brief to the new thread also told it to label every unlabeled equation in all the notes repos and roll the check out everywhere.
His reply: "did I say to sweep?"
Whoever writes the brief, a coordinator or an agent launching a subagent, is bound by the ask as the user wrote it.

- **Do:** brief the step the user asked for, and name the wider work in the brief as a follow-up to offer the user.
- **Don't:** add a sweep, a rollout to every repo, or edits to existing content to a brief because they seem to follow from the ask.

It happened again on 2026-12-02.
A pds#555 review asked whether to avoid `\mid` in favour of a semantic macro, and a thread recorded the rule and opened about ten PRs replacing every bare `\mid` in pds, lds, sds and mds.
Ezra: "did i say to sweep mid".
Three things were read as a sweep ask, and none of them is one:

- a review comment, a question included, which gets an answer, a fix to that instance, a standing rule and its enforcement, never a sweep ([`standing-habits-from-ezra`](standing-habits-from-ezra.md#read-a-question-as-the-asker-framed-it));
- "go hard", which sets effort on the asked step, not its breadth;
- a project instruction such as "fix the instance and record it as a standing rule, then sweep existing content", which predates the ask and is not Ezra's words about it.

A fourth came on 2026-12-29: "yes, file it", which authorizes [the issue and nothing after it](start-or-file.md#file-it-means-file-only).

So a brief or PR that sweeps needs Ezra's own words for that sweep:

- **Do:** quote Ezra's own words for this ask in a brief or PR that sweeps, on a `Sweep authorized:` line.
- **Don't:** brief or open a sweep on "go hard", a project instruction, or a coordinator's reading of a question.

The project instructions for the course project said "then sweep existing content" after a review-comment preference.
Ezra settled that on 2026-12-02: "it DOES get a standing rule, just not a sweep", and "also implementing enforcement with defense in depth".
So a review comment gets the fix, a standing rule, and that rule's enforcement in three layers, policy, gate or check, and audit ([`layer-every-correction`](layer-every-correction.md)).
The no-sweep default above still holds for it: the gate or check reads changed lines, and existing content is fixed when someone next edits it.

## The mechanisms

- `hooks/no-unrequested-sweep-in-brief.py` denies a brief (a subagent launch, `SendMessage`, a thread start, a thread or coordinator message, remote-control instructions) that says "sweep", pairs "all/every ... repos", "everywhere", "existing content", "across the notes/repos/sites", "throughout the notes/repos/sites" or "repo-wide" with a content-edit verb, or names three or more notes repos beside an edit verb, unless the user's own words since their latest message ask for that breadth.
  The phrase is read clause by clause (split at commas, semicolons and colons): a clause that is a question, offers the work ("offer it as a follow-up"), recounts past work (a word such as "summarize" with every edit verb in the past tense, never for "sweep") or negates the phrase passes, as does a phrase inside a path or file name, and an all-repos or named-repos phrase in a clause about PRs, CI, merges, hooks or branches passes too (the word "sweep" does not).
  After a user message with a pattern word ("generally", "whenever", "going forward"), it warns, and never denies, on an edit verb beside "every instance", "all mentions" or "the rest of the page", on one page as well as many ([ai-config#6477](https://github.com/Morrison-Lab/ai-config/issues/6477)).
  It does not judge whether the user asked for that edit, so read their message again and decide.
  A typed `gia`, `gii`, `gip`, `gmd` or `ardia` grants it, as for the PR guard.
  It catches the widening when the work is handed over, before `no-unrequested-sweep-pr.py` can see any PR.
  In a claude.ai project thread, which keeps no transcript, it warns instead of denying, because the thread's record of its calls can miss a message that arrived while it was working ([ai-config#7768](https://github.com/Morrison-Lab/ai-config/issues/7768)).

- `hooks/no-unrequested-sweep-pr.py` warns, and never denies, on a PR creation (`gh pr create` or `mcp__github__create_pull_request`) once ten PRs were opened since the user's latest message, unless a sentence the user wrote asks for a sweep.
  Ezra, 2026-11-29 12:53 PST: "make the 10-PR cap in no-unrequested-sweep-pr a warning instead of a deny", since opening a PR never needs his approval ([ai-config#6148](https://github.com/Morrison-Lab/ai-config/issues/6148)).
  Only the user's words count, never a coordinator's `<note>`, a question ("did I say to sweep?") or a negation ("don't sweep").
  A typed `gia`, `gii`, `gip` or `gmd` also silences it.
  The user's next message resets the count.
  On the warning, drop a PR that fixes existing content nobody asked about, and open any other PR the ask needs.
  A merge of one of your PRs does not reset the count.
  The reviewer layer is "Unrequested sweeps" in [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md).
- `hooks/no-unnamed-repo-pr.py` denies a PR in a repository the user never named this session, other than the session's own checkout, though a repository named only as precedent still passes ([ai-config#5780](https://github.com/Morrison-Lab/ai-config/issues/5780)).
  A GitHub repository owned by Morrison-Lab passes unnamed: Ezra, 2026-11-20 09:16 PST, "i shouldn't need to approve opening PRs" ([ai-config#6072](https://github.com/Morrison-Lab/ai-config/issues/6072)).
  Merging stays gated as before.
- `hooks/warn-sweep-pr-without-ask.py` warns when `gh pr create`, `gh api .../pulls` or `mcp__github__create_pull_request` has "sweep" in the title (or, for `gh pr create` only, a `sweep` label), or for the last two in the body, and no `Sweep authorized:` marker (followed by a message id or link).
  In a notes repository it also warns on a title about every instance or page, such as "Link names on every page".
  The `gh api` path is how a cloud session opens a PR, and the 2026-12-02 `\mid` PRs went through it with "Mechanical sweep" in the body, unseen.
  It warns rather than blocks because a title containing the word is not always a sweep, and a hook cannot read Ezra's intent.
- The reviewer layer for a sweep built on a review comment is "A review comment turned into a sweep" in [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#a-review-comment-turned-into-a-sweep).
- gha's content checks (`check-new-line-breaks`, `check-def-commentary`, `check-exm-figures`, `check-one-div-per-subfile`, `check-tree-lists`, `check-visualization-figures`, `check-typos` and others) are diff-scoped by default (checked 2026-10-29), reflagging nothing already merged.
  Where a whole-tree mode exists (a `whole-tree` input, which most of the checks above carry except `check-new-line-breaks` and `check-typos`), it is opt-in, so keep it off by default.
- `hooks/no-oversized-pr-push.py` already caps any PR at 40 files and 1200 lines ([`small-prs`](small-prs.md)), so an unrequested sweep that slips past the title check still cannot ship as one large PR.
- The part with no mechanism: deciding that a fix is incremental, not a sweep, depends on whether the passage was already being edited.
  A hook cannot know that, so this prose carries it.

## Decisions

- Explicit asks still win: Ezra's 2026-10-14 request to backfill visuals ([`visuals-everywhere`](../writing/visuals-everywhere.md)) stands, because he asked for it in those words.
- Earlier follow-ups of the form "sweep lds#..." on rule threads are superseded by this rule, unless Ezra explicitly asked for that sweep.
- "Going forward" alone in a rule message is not a sweep ask;
  the visuals message also said "backfilling the existing content".

- **Do:** fix a violation in the passage you are already editing.
- **Do:** file an issue for the old violations you find, as the next sections say.
- **Don't:** edit existing content or open a sweep PR because a rule just landed, or add a whole-repo mode to a new check by default.
