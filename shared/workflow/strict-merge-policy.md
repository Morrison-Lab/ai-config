# Strict Merge Control Policy

Merging a Pull Request or Merge Request is strictly controlled across all agents and harnesses.

## Rules

- **NEVER merge any Pull Request or Merge Request without explicit user permission.**
  Creating, opening, updating, or driving a PR to clean CI/review does NOT grant permission to merge it.
  Merging a PR is strictly forbidden unless the user explicitly grants session permission (e.g. via `/mwc` or `/maw`) or explicitly issues a merge instruction for that specific PR (e.g. `/merge-it` or "merge this PR").
- **Never merge over open review findings or treat a reviewer skip notice as approval.**
  Under `mwc`, a PR must be fully clean across CI and review (see [`fully-clean.md`](fully-clean.md)).
  A clean automated review from every available provider evaluating the current HEAD commit is strictly required for merging with `mwc`.
  A reviewer skip notice (e.g. for quota exhaustion or workflow edits) or a fallback self-review does NOT satisfy `mwc` or grant autonomous merge authority.
  All findings across the PR history must be Addressed, Rebutted, or Deferred before merge.
  A disagreement among reviews is not fully clean: any reviewer's standing not-clean --- nits included --- vetoes merge even with `mwc` active.
  ARD every item from every review, then request fresh reviews.
- **Never describe a PR as merge-ready without a clean review verdict on the latest commit.**
  GitHub's `mergeable` field is conflict existence (`MERGEABLE` / `CONFLICTING` / `UNKNOWN`).
  `mergeStateStatus: CLEAN` is conflict-free (GitHub `mergeable`) plus passing commit status, not a review verdict.
  Only `DIRTY` / `CONFLICTING` means conflicts.
  A PR whose latest commit has no authentic clean review is not merge-ready.
  Report it as blocked on review, not as merge-ready.
- **A user's comment on a PR takes it off the merge list.**
  Ezra, 2026-12-01: "when I comment on a PR, remove it from your merge list for me".
  A PR the user has commented on, in a comment, review or inline comment with no later agent reply that quotes it, is not ready, whatever its earlier clean head said.
  The project chat drops it from the merge list it shows the user, and the owner thread answers the comment (a fix, a rebuttal or a deferral, each in a reply), then sends the new clean head, which puts the PR back.
  `check-pr-fully-clean.py` fails such a PR through `scripts/lib/maintainer_feedback.py`, the merge gate denies it, and `hooks/no-unfetched-pr-state-claim.py` refuses a "ready" claim whose checker run showed the unanswered comment.
  In a cloud container the maintainer logins include the login the container's token acts as, since the user comments from that account there ([ai-config#6321](https://github.com/Morrison-Lab/ai-config/issues/6321)).
  A list sent before the comment is stale, so re-run the checker on each PR right before listing it.
- **Compare the base with the one the checks ran on, right before merging an older clean head.**
  Two green pull requests can break the base together with no conflict:
  one merged nine hours after its clean check and broke a test another had added meanwhile ([ai-config#7307](https://github.com/Morrison-Lab/ai-config/issues/7307)).
  - **Do:** re-run `check-pr-fully-clean.py`, and when its note names a file the base also changed, run the repository's quick tests on the merged tree.
  - **Don't:** merge on a clean result from hours ago, or merge the base into every branch to avoid the comparison.
  - **Cross-reference ids:** the checker fails when one side renamed or removed an id that the other now cites, or when both define the same id, by adding it or by moving its div.
    [rme#2173](https://github.com/Morrison-Lab/rme/pull/2173) and [rme#2169](https://github.com/Morrison-Lab/rme/pull/2169) broke the rme build that way ([gha#3230](https://github.com/Morrison-Lab/gha/issues/3230)).
    Merge the base in, then cite the new id, or keep the old one in the div's `aliases`.
- **Revert premature or defective merges immediately.**
  If a PR is merged incorrectly, prematurely, or without clean external review approval,
  open a revert PR on `main` immediately and continue on the original PR branch per [`revert-premature-merge.md`](revert-premature-merge.md).
- **Another session's PR needs a second condition: clean on its current head for more than twenty minutes, then warned.**
  A peer may have further commits planned, so merging one that just went clean can destroy work it was about to push.
  Start the clock at the clean verdict on the current head, which a push resets, not at the PR's `updatedAt`, which any comment bumps.
  Message the owning session when `ListAgents` reaches it;
  otherwise comment that you intend to merge and wait five more minutes for a hold-off.
  It applies only to a peer PR that passes `memories/reviewing-prs.md`'s scope test (a peer session under your own login satisfies the author arm);
  another lab member's PR that fails the test gets neither the comment nor the merge.
  Derivation and cases: [`mwc`](../../skills/mwc/SKILL.md)'s "Another session's PR" section ([ai-config#2460](https://github.com/Morrison-Lab/ai-config/issues/2460)).
- **When you revert a merge, reopen its issue.**
  GitHub does not automatically reopen the issue a reverted PR closed;
  explicitly and immediately reopen the corresponding issue(s) (`gh issue reopen <issue-number>`) per [`revert-merge.md`](revert-merge.md).

## Waiver of the cross-model review

When no non-Claude model and harness can run (the network policy blocks the host, the backend is down, the CLI or credential is absent after enumerating every route), try each route once, then waive the cross-model review.
The waiver grants no merge authority: the merge still needs `mwc` or an explicit instruction, a clean Claude review plus green CI, and a PR note that the review was waived, which reviewer was attempted, and the error.
A reviewer that ran and returned not-clean is not unavailable and still vetoes the merge.
The waiver removes only the cross-model requirement;
authorization, [`fully-clean`](fully-clean.md), and the clean-on-head rules still bind.
Full procedure: [`adversarial-self-review`](adversarial-self-review.md#waiver-when-no-cross-model-reviewer-can-run) (Ezra, 2026-10-16).

## The user's waiver of the fully-clean check

Only the user can waive the fully-clean check.
`hooks/block-merge-without-clean-checker.py` reads the waiver from the transcript in two forms:

- **Typed:** "merge it anyway" or "override the merge check" in the user's own message (Ezra, 2026-11-02).
- **Tapped:** a decision card in your own thread (Ezra, 2026-11-19, [ai-config#5892](https://github.com/Morrison-Lab/ai-config/issues/5892)).

The agent writes a card's text, so the hook counts a tap only when all of these hold:

- The tapped option's label is "Waive the check", with at most ", merge it" (or "both", "them", "all") after it.
- Another option on the card is exactly "Hold it" (or "Hold", "Hold both", "No", "Not now"),
  and its consequence names no merge, waiver or other way of going ahead.
- The tapped option's consequence is "I merge" followed by each pull request, as `owner/repo#N` or its `github.com` pull URL, and nothing else.
  Join several with commas or "and": "I merge owner/repo#1 and owner/other#2."
  The waiver covers the pull requests named there and no other.
  This hook does not read the card's question.
  On an infrastructure PR, `hooks/no-mwc-ask-for-infra-pr.py` does:
  ask whether to waive the check, as in "Waive the check for owner/repo#1?", and leave the word "merge" out of the question.
- The platform verified the tap, and the session that merges is the session that posted the card.

A waiver in another session's note, or a tap relayed from another thread, does not count.
The merge still needs the full head sha pinned, and a PR comment recording the waiver and why the check could not pass.

Until the check passes, a plain `merge REPO N` or `mwc REPO N` line unlocks nothing, so the user would have to type a second one ([ai-config#6662](https://github.com/Morrison-Lab/ai-config/issues/6662)).

- **Do:** when only the user can settle what is left, put `override the merge check` in the same fence as the merge line, or post the card.
  The gate reads neither in a project thread, which has no transcript, so there the check has to pass.
- **Don't:** hand over the plain line while the last `check-pr-fully-clean.py` run says `NOT fully clean`; `hooks/no-ready-before-preview.py` refuses it.
  A head that the check calls `CLEAN EXCEPT BASE DRIFT` is the exception, since one merge line covers that merge of `main` too ([`sync-with-main`](sync-with-main.md)).

When the user waives one reviewer or one failed check rather than the whole check, record exactly that (Ezra, 2026-12-23, [ai-config#5046](https://github.com/Morrison-Lab/ai-config/issues/5046)):

```bash
python3 scripts/check-pr-fully-clean.py N -R owner/repo \
  --waive-check-run ID --waiver-words "the user's own words, naming the check"
```

`--waive-reviewer NAME` does the same for a bot reviewer.
The checker prints `CLEAN EXCEPT WAIVED` for that head and exits 3 only when everything else is clean.
A new push or a re-run needs the user's waiver again.

The merge hook reads only the two forms listed here, and words such as "merge it without Copilot" are neither.
So ask once, in a form that serves both: run the checker first, and when one item is all that is left, post the tapped card with that item in its question, as in "Waive the check for owner/repo#1, where only Copilot's review is missing?"
Then pass the question and the tapped option as `--waiver-words`.

- **Do:** merge on a waiver of one item only after `CLEAN EXCEPT WAIVED`, and paste that line in the PR comment.
- **Don't:** treat a waiver of one item as covering another failure.

When to ask for a waiver at all:

- **Do:** ask for a waiver only when no fix can make the check pass, such as a repository with no workflows and no review bot.
- **Don't:** ask for one when the checker or its input can be fixed.

## Infrastructure PRs standing `mwc` grant

Infrastructure PRs carry a standing `mwc` grant in every repo the user can push to.
A PR whose diff is only infrastructure --- CI workflows, tooling and scripts, configuration, and recorded instructions and notes for AI and human developers (`CLAUDE.md`, `AGENTS.md`, `.github/`, `.claude/`, memories, skills, contributor docs, checker scripts and their tests under `tools/`) --- may be merged without asking once it is fully clean.
The exact path list the merge guard accepts is `INFRA_PATH_PATTERNS` in `hooks/no-unauthorized-merge.py`, plus the paths that `is_infra_path_in` there accepts for some repositories only.
`scripts/merge-infra-pr` reads that same list from a fresh ai-config clone, so the wrapper and the hook cannot drift apart (ai-config#5293).
Agent configuration is infra in every repo, content repos included (Ezra, 2026-11-11: "the infra grant should cover agent-config files").
So are agent memory files, such as a repo's `.claude/memories/` notes, whether the PR adds or edits them (Ezra, 2026-12-16: "memory files are infra"), and a repo's own CLAUDE.md that lists infrastructure for its own merge grant should list them too.
So are `tools/run_local_checks.py`, which starts the checks that CI runs, and `tools/test_check_*.py`, the unit tests of the check scripts
(Ezra, 2026-12-30, tapping "Merge from now on, unasked";
[ai-config#7714](https://github.com/Morrison-Lab/ai-config/issues/7714), [ai-config#6817](https://github.com/Morrison-Lab/ai-config/issues/6817)).
Another script under `tools/`, such as a figure generator, still needs his word.
So are GitLab CI files, a root `.gitlab-ci.yml` and files under `.gitlab/ci/`, in every repository except mlg, whose CI publishes a private site
(Ezra, 2026-12-31, tapping "Both, from now on";
[ai-config#7006](https://github.com/Morrison-Lab/ai-config/issues/7006)).
So is a changelog fragment in a repo's root `news.d/` folder (Ezra, 2026-12-16: "yes, news fragments are infra").
So are `.gitignore` files and AI instruction files such as `CLAUDE.md`, at any depth (Ezra, 2026-11-29: "edits to .gitignore files and ai files like claude.md count as infra";
ai-config#6227).
So is a bump of the root `latex-macros` submodule pin, the lab's shared macros (Ezra, 2026-12-01: "count a macros pin bump as infra";
ai-config#6315), since every PR in the macros repo is infra already.
Adding, moving or removing that submodule changes `.gitmodules` and is not.
So is any other dependency bump (Ezra, 2026-12-10: "bumping submodules and other dependencies (like [mcs#287](https://github.com/Morrison-Lab/mcs/pull/287) and [mcs#286](https://github.com/Morrison-Lab/mcs/pull/286)) counts as infra";
[ai-config#6642](https://github.com/Morrison-Lab/ai-config/issues/6642)):

- a submodule pointer bump at any path, such as the `mds` submodule in mcs, which the guard reads from the diff (`submodule_bump_applies`: git's gitlink mode `160000`, and one `Subproject commit` line swapped for another);
- a dependency lockfile or toolchain pin (`renv.lock`, `package-lock.json`, `lake-manifest.json`, `lean-toolchain` and the others in `INFRA_PATH_PATTERNS`);
- a GitHub Actions version bump, through `.github/`, and a vendored Quarto extension update, through `_extensions/`.

A manifest that declares dependencies (`DESCRIPTION`, `package.json`, `requirements.txt`) is not on the list, since an edit there can add a dependency rather than bump one.
So is a version bump (Ezra, 2026-12-13: "version bumps are infra too"):
a change to a project's own version field (`Version:` in `DESCRIPTION`, `version` in `package.json` or `pyproject.toml`, a `NEWS.md` version heading),
or to the version constraint of a dependency the manifest already names.
Adding or removing a dependency in a manifest is still not infra.
The guard cannot see a manifest version bump yet, so read the diff to classify one.
Dependabot's submodule, Actions and lockfile PRs therefore merge under the grant once fully clean.
So does a Quarto project's own Lua filter at the root, such as mcs's `cross-page-refs.lua`, beside the `filters/*.lua` ones (Ezra, 2026-12-10, of [mcs#298](https://github.com/Morrison-Lab/mcs/pull/298), the filter fix the mds bump needed: "mcs 298 counts as infra, right?").
So are Quarto extensions: a vendored `_extensions/` directory at any depth, the `tools/install-extensions.py` step that fetches unvendored ones, and every PR in the lab's extension repositories, such as `answer-space`, `rainbow-parens` and `quarto-callouty-theorem` (Ezra, 2026-12-10: "quarto extensions count as infra";
[ai-config#6623](https://github.com/Morrison-Lab/ai-config/issues/6623)).
So is a change to a filter list in a root `_quarto.yml` or `_quarto-<profile>.yml`
(Ezra, 2026-12-01, of [lds#3517](https://github.com/Morrison-Lab/lds/pull/3517): "yes";
[ai-config#6309](https://github.com/Morrison-Lab/ai-config/issues/6309)).
The guard reads this case from the diff (`quarto_filters_applies`).
It also passes a comment beside a filter entry, and it leaves every other line of the file to the other grants in this section.

- **Do:** when a root `_quarto*.yml` file is on the list of changed paths, read its changed lines before you classify the PR.
  Merge the PR under this grant when each of those lines is a filter entry or a comment beside one, and every other changed path is infra.
- **Don't:** ask for a merge word because `_quarto.yml` is not in `INFRA_PATH_PATTERNS`.
  An agent did that for [psw#1107](https://github.com/Morrison-Lab/psw/pull/1107), and Ezra had to ask "is psw 1107 infra" (2026-12-29).

Of the rest of `tools/`, only preview and CI helpers named in the list count: each one changes only what a PR preview or a CI run does, never what the published site shows, such as `tools/skip-pdf-in-previews.py` (Ezra, 2026-11-11, of lds#2319: "the infra grant should cover this").
Figure, data and content generators stay out, and so do build steps that shape the published site, such as `build_math_macros.py`.
A shared site script that changes no page is infrastructure, together with the `post-render` entry that runs it
(Ezra, 2026-12-22, of [itds#260](https://github.com/Morrison-Lab/itds/pull/260): "should 260 be infra", then "approve ai-config#7068";
[ai-config#7068](https://github.com/Morrison-Lab/ai-config/issues/7068)).
The scripts are listed by name in the guard's `SITE_SCRIPTS`, which holds `anchor-index.py`.
Copy the script from the current `main` of [`Morrison-Lab/qwt`](https://github.com/Morrison-Lab/qwt), not from another site,
because the guard compares the copy with that one and ignores only `# check-<name>: allow` lines.
A docstring fix counts as infrastructure too (Ezra, 2026-12-10, of [csci201#120](https://github.com/Morrison-Lab/csci201/pull/120): "docstrings are infra";
[ai-config#6630](https://github.com/Morrison-Lab/ai-config/issues/6630)).
The guard passes a PR whose other changed lines are all docstrings in Python files,
outside the folders whose code a page shows (`chapters/`, `_subfiles/`, `exercises/`, `slides/`).
Merge such a PR once it is fully clean, and do not hand Ezra a merge line for it.
A changed code comment or a blank line outside a docstring is still content, so keep both out of a docstring PR.
So is a docstring its program can read, except one that is an `argparse` help text.
The guard therefore denies a file that imports anything but the modules in its `DOC_SAFE_IMPORTS`.
Every other rule in this section still binds, including the clean automated review on the current head,
so a quota-skipped review still holds the merge.
The test is effect rather than file type: infrastructure is whatever does not directly change the repo's consumer's experience.
Every PR in `Morrison-Lab/gha`, `Morrison-Lab/ai-config` or the macros repo (`d-morrison/macros` or `Morrison-Lab/macros`) counts as infrastructure, as all three are infrastructure repos.
Their grant needs no per-session re-issue, no `enable-mwc` step and no `ALLOW_MERGE=1`: `hooks/no-unauthorized-merge.py` reads the merge's **target** repo off the command and allows these three by target.
Because it is scoped to the target, a merge run from an ai-config checkout into another repo is unaffected.
In any other repo, where `hooks/no-unauthorized-merge.py` is active, clear it with `ALLOW_MERGE=1` on that one merge command, and state in the reply why the PR qualified.
Do not enable session-wide `/mwc` for it.

Hyperlink changes and id changes count as infrastructure too, in any repo and in content files (Ezra, 2026-11-21).
A hyperlink change adds, fixes, repoints or removes a link while the words a reader sees stay the same.
The psw book is the exception to this and to every kind of content-file change that this section calls infrastructure, such as moves, citations and formatting:
a pull request that changes a page of it needs Ezra's merge word, whatever the change.
Ezra chose that for links on 2027-01-01, tapping "Yes, psw needs my word" on a card about psw chapter pull requests that only add links,
and his psw project's instructions say that "PRs that change psw book content always need Ezra's go-ahead".
`hooks/no-unauthorized-merge.py` (`book_needs_word`) refuses such a pull request by its paths: any file under `chapters/` and any `.qmd` file in psw, except a file that is infrastructure by its path, such as `references.qmd`.
Do not clear that refusal with `ALLOW_MERGE=1` or `allow_merge`; ask Ezra for the merge.
A psw pull request that changes only other files follows the same rules as in any repo.
Fixing a cross-reference is infrastructure too (Ezra, 2026-11-28: "fixing hyperlinks and/or crossrefs counts as infra").
An id change adds, renames or deduplicates an anchor or cross-reference id (`{#def-...}`, `{#sec-...}`, `{#eq-...}`),
together with the references that follow it.
That includes renaming an id that other sites link to, though their links break:
Ezra declined that carve-out (2026-11-21).
A LaTeX change that leaves the rendered math the same counts as infrastructure too (Ezra, 2026-11-22),
such as swapping a semantic macro in for the raw LaTeX it expands to.
A PR that combines such macro swaps with added term links counts as infrastructure too,
such as [dds#109](https://github.com/Morrison-Lab/dds/pull/109)'s `\softmaxf{...}` swaps and its new glossary links
(Ezra, 2026-12-20, agreeing that future render-identical macro swaps merge as infra: "yes, and links are infra").
`hooks/no-unauthorized-merge.py` does not yet recognize a macro swap in a content file,
so it refuses such a PR's merge ([ai-config#6954](https://github.com/Morrison-Lab/ai-config/issues/6954)).
A list-only formatting change counts as infrastructure too (Ezra, 2026-11-29: "list-only formatting should count as infra").
It turns prose into a bullet or numbered list, or a list into prose, and keeps every word, link text, code span and math span,
such as pds#538's change from a "where ..." clause into one bullet per symbol.
A colon that introduces the list may be added or dropped, and so may the line breaks and indentation.
`hooks/no-unauthorized-merge.py` decides this itself, one run of changed lines at a time (`list_reformat`):
the run must gain or lose a list item, and with the list markers, the indentation and the introducing colon dropped, its deleted and added lines must join to the same text.
A reworded item, edited math, a nested list or a list made inside code is content.
Formatting in general counts as infrastructure too, beyond lists (Ezra, 2026-12-07: "formatting counts as infra", of [mcs#245](https://github.com/Morrison-Lab/mcs/pull/245), which wrapped three existing video lines in a callout div).
A formatting change keeps every word, link text, code span and math span, and changes only markup: a wrapping div or callout, line breaks, emphasis, indentation, with the one exception for headings turned into divs that follows.
The test is what a reader sees, so these markup changes are content even though every word stays in the source:

- a div or attribute that hides or shows text for some readers or formats: `.content-hidden`, `.content-visible`, `.hidden`, `when-format`, `unless-format`, `when-meta`, `display: none`;
- an attribute whose value is itself shown, such as a callout's `title`, when the change adds or rewords it;
- indentation that makes text a code block, or takes it out of one;
- indentation that nests a list item under another, or takes it out.

([ai-config#6566](https://github.com/Morrison-Lab/ai-config/issues/6566).)

Figure formatting is formatting too (Ezra, 2026-12-29: "let's make figure formatting changes count as infra", of [rme#2079](https://github.com/Morrison-Lab/rme/pull/2079), which removed a local `theme_bw()` from 35 figures so each follows the page's global `theme_set()`).
A figure-formatting change alters how a plot looks and no data, model, label or word on the page: a theme, a legend position, a palette, a font size.
`hooks/no-unauthorized-merge.py` decides only the dropped `+ theme_bw()` layer itself (`figure_theme_applies`), one hunk at a time:
the hunk's old text, less that layer, must read the same as its new text, in a `.qmd` file changed in place.
For any other figure-formatting change, read the diff to classify it, and the fully-clean review judges that no data, label, word or analysis changed.

- **Do:** merge a fully clean PR that only drops local theme calls, and say in the same reply that it qualified.
- **Don't:** treat a path such as `_subfiles/*.qmd` as the test, since that folder also holds text, data and analysis.
  A PR that mixes a figure-formatting change with one of those is content.

Turning headings into typed divs is formatting too (Ezra, 2026-12-20: "formatting is infra", of the mcsg lab conversions [mcsg#339](https://github.com/Morrison-Lab/mcsg/pull/339) and [mcsg#341](https://github.com/Morrison-Lab/mcsg/pull/341), which turned each `#### Task N` heading into an exercise div).
This is the one exception to keeping every word:
such a change may also rename the label word that the div type replaces ("Task" to "Exercise") and repoint cross-references to the new ids.
`hooks/no-unauthorized-merge.py` does not yet decide this itself ([ai-config#6549](https://github.com/Morrison-Lab/ai-config/issues/6549)), so read the diff to classify it, and the fully-clean review judges that no words changed apart from the label word and the cross-reference ids.
A reworded sentence, an added or removed sentence, or edited math is content.
Adding references and citations counts as infrastructure too (Ezra, 2026-12-08: "adding references and citations counts as infra").
A reference or citation change adds a further-reading entry, a bibliography entry (a `references.bib` item), a citation (`[@key]`) to an existing sentence, a source credit (the collapsed "Source" callout of [`visible-attributions`](../writing/visible-attributions.md)), or a cross-reference link, and changes no other word a reader sees.
A further-reading entry or source credit may carry its own short description of the source, since that text describes the source rather than teaching the topic.
Ezra widened the rule on 2026-12-17: "citations and references are infra;
only prose, code, and math are content" ([ai-config#6916](https://github.com/Morrison-Lab/ai-config/issues/6916)).
So adding, changing, repointing or removing a citation or a cross-reference is infra on any path, as is any edit to a `.bib` file or to `references.qmd`.
A new sentence that states what the source says is still content, since its words are prose.
`hooks/no-unauthorized-merge.py` decides the line-level cases itself (ai-config#6916): `.bib` files and `references.qmd` are in `INFRA_PATH_PATTERNS`, and a changed line passes in place when it reads the same as its partner once citations (`[@key, p. 3; @key2]`, `@key`, `-@key`) and cross-references (`@def-x`) are dropped from both, along with the space before each and any parentheses left empty.
A line holding only a bracketed citation, added or deleted, passes too.
Code spans and `$` math are compared as written, and a changed line inside fenced code or `$$` math denies, where `@` starts a decorator or a macro.
A citation that moves a sentence's period, or a new further-reading bullet, still reads as new words to the guard, so read the diff to classify it ([ai-config#6572](https://github.com/Morrison-Lab/ai-config/issues/6572)), and the fully-clean review judges that no prose, code or math changed.
A crossref-only batch counts as infrastructure too (Ezra, 2026-12-23: "crossref only batches should count as infra", of the mcsg [#399](https://github.com/Morrison-Lab/mcsg/issues/399) batches such as [mcsg#408](https://github.com/Morrison-Lab/mcsg/pull/408)).
Such a batch replaces a back-reference written in words, such as "the exercise just before this one", with a crossref to the same item, such as `@exr-merge-sort-running-time`.
It may adjust the words around that phrase so the sentence still reads, such as "in" or "from" before the crossref, and changes nothing else a reader sees.
A reworded task, a new sentence, or edited math in the same PR is content.
A student-test report that the batch adds under `reports/` is not read by students, so it does not make the batch content.
`hooks/no-unauthorized-merge.py` does not decide this itself, since the deleted words have no partner on the added line, so read the diff to classify it, and the fully-clean review judges that only back-references changed.
A pure move counts as infrastructure too, within one repo or between repos (Ezra, 2026-11-28: "pure moves count as infra, even between repos").
Ezra restated it on 2026-12-13 for the content-repo split: "pure content moves are infra".
A pure move deletes lines in one place and adds them unchanged in another: a split, a reorder, or a move from lds to dds.
A link the move had to add, repoint or remove is allowed, since a hyperlink change is infrastructure on its own;
any other edit to a moved line, a new line, a binary file, or a changed word of a link's text makes it content.
`hooks/no-unauthorized-merge.py` decides this itself, with the move detector of the PR-size cap (`hooks/no-oversized-pr-push.py`, kept in step with gha's `check-pr-size`), so a pure-move PR merges through the merge tool with its head SHA pinned and no `ALLOW_MERGE=1` (ai-config#6189).
A move between repos is two PRs, and each body names the other ("Moved from Morrison-Lab/lds#3355", "Moved to Morrison-Lab/dds#80").
The guard pools the two diffs, and passes either PR only when every changed line of both is a move.
A one-way mention does not pool.
A pure reorg counts as infrastructure, merging with no typed line (Ezra, 2026-11-29, of [lds#3374](https://github.com/Morrison-Lab/lds/pull/3374): "pure reorg PRs like 3374 count as infra and have automatic mwc";
[ai-config#6198](https://github.com/Morrison-Lab/ai-config/issues/6198)).
A PR that only reorders pages in the `render:` list, navbar or sidebar is a pure move, so the guard passes it as one.
Renaming an entry or adding or removing a page in the same PR makes it content.
So does moving a config line to a list under another key, such as a page from `render:` to `resources:`, which publishes the page's raw source: a moved line in a YAML config must keep the keys it sits under.
A page split's scaffolding counts as part of the move (Ezra, 2026-11-28, of the SVM page split [lds#3355](https://github.com/Morrison-Lab/lds/pull/3355): "this kind of reorg counts as infra";
[ai-config#6195](https://github.com/Morrison-Lab/ai-config/issues/6195)).
When a PR adds a new page and moves lines out of an existing one onto it, the guard drops these before the move check.
Each passes only in a shape that gives a reader no new words:

- the new page's front matter lines for a plain `title` of at most eight words, each from a moved heading or the old page's title, `format` and its output keys, `engine` and `resources`, plus any line the old page's front matter already holds;
  any other key, such as an `abstract`, a `subtitle`, an `include-*` key or a flow mapping, is content;
- in the new page's preamble (before its first heading, 80 lines at most): R, Python or Julia chunks with `#| include: false` whose other lines are only `library(...)`, `import ...`, a `py_require(...)` of literal package names, or a `file` or `label` option, or chunks whose every line already stands on the old page;
  a comment, an assignment or any other call in a new setup chunk is content.
  Also a `Source` callout whose opener is the old page's and whose words already stand, in order, in the old page's `Source` callout;
- a closing `# References` section;
- a short line (blank, a fence, a div marker) that stands on the old page at head, past the copies that pay for deleted lines;
  a copied line with words is content;
- render-list, navbar and sidebar entries in `_quarto*.yml` that name the new page, and `text:` lines equal to its title;
- a new `moved-anchors-*.html` redirect stub whose every line follows the redirect template (id lists and a `location.replace` to a new page), loaded by an `include-in-header: <path>` line in the old page's front matter that names that file, which passes too, with the `html: default` it opens up to `html:`;
- one pointer block on the old page: at most one heading of at most twelve words, two more prose lines than there are new pages, 25 words per new page and no shortcode, whose prose (outside comments and code) links every new page.
  Each of its words, link text included, is a word of a moved heading or one of a few that say where the content went ("see", "covers", "moved", "page" and the like);
  a number or any other word is content.

A subfile split is a page split at subfile level, and its include lines are its scaffolding (Ezra, 2026-11-28: "pure moves count as infra, even between repos";
[ai-config#6202](https://github.com/Morrison-Lab/ai-config/issues/6202), shaped on [mds#895](https://github.com/Morrison-Lab/mds/pull/895)).
The PR cuts later blocks off the end of an existing subfile `S` into new subfiles `P` beside it (`_name.qmd`) and changes nothing else in `S`.
An added `{{< include P >}}` line passes when a page loads the pieces right after its unchanged include of `S`, in the order they stood in `S`, each whole.
The lines after that include must then read, line for line, as the tail of `S` with each piece in place of its lines, followed by what stood after the include before: every blank line and slide break where it stood, so every slide holds what it held.
The resulting lines are compared rather than the added ones, since git may report the added block shifted past an identical line.
Each piece is written as that include's sibling (the same path with only the file name changed), so it loads the file beside the one the include loads, whichever page renders it.
Every file that includes `S` must load the pieces so, or the pages it serves lose them.
The guard finds those files with GitHub code search, in the repo (any file naming `S`'s directory and the word "include" or "child", and any file in that directory holding either word, since a knitr child chunk need not say "include") and across the owner's other repos (any file naming `S`'s directory path, as mcs's includes of mds subfiles through its submodule do).
It reads each Markdown, Quarto, R Markdown or notebook file found.
It denies when the search fails or is incomplete, when it finds a file it cannot read, when a file of another repo includes a file named as `S` is, whatever its path, and when any line naming `S`'s file name is not an include shortcode standing alone on its line (a knitr `child` option, an inline include, a notebook cell, or prose), quoted path or not.
Each piece is a subfile, its name starting with `_`, so the split adds no page Quarto would render.
A self-link directory, such as mds's `mds/` (a symlink to the repo root), counts only when the repo really holds that symlink.
Pieces loaded out of order, after another file, twice, or beside any other added line are content, and so is an include that stands where deleted lines were, since no check here proves which page renders it.

Its limit is the index: code search reads the default branch, and its index can lag a recent push, so a file that began including `S` after the last index goes unseen.
A child path computed when the page renders (`child: !expr paste0(...)`) names no file a text check can read, so it goes unseen too.
The search gets three seconds beyond the guard's eight-second fetch budget, which keeps every budget 2 s inside the hook's 20 s timeout.

A multi-line comment counts as moved only when the whole block, opener to closer, moves line for line.
Text that was hidden or code at base and reads as prose at head is content, whether the text moved out of its delimiters or a delimiter moved past it: YAML front matter, an HTML comment, a code fence, a raw `<div>`, or a div that can hide its content (`.content-hidden`, `.content-visible`, `.hidden`, `when-format`, `when-profile`, `display:none`).
The guard rebuilds each file's base from its head and the diff to compare the two.
A link retargeted in place, inside a hiding div or not, moves nothing out of hiding and passes ([#6208](https://github.com/Morrison-Lab/ai-config/issues/6208)).
A changed labelled line (`{#id}`) must keep what it labels (a div to its closer, a heading to the next heading of its level, or else the blank-line block holding it, with a caption's table on either side), so moving, swapping or renaming a label onto other content is content.
Two kept labels, or two included subfiles (`_name.qmd`), that exchange moved lines, or three or more that rotate them in a cycle, are content too (a changed line counts only for the innermost label or subfile enclosing its position, so a labelled subsection moved whole between chapters is a reorg), since swapping two results' statements under fixed labels changes every reference to them.
A one-way move between them is a reorg and passes.
A container trades a line only by its net change, so a div moved whole, which loses and regains its own opener, trades nothing, and a slide break, which cites nothing, never counts as a trade.
Lines are compared with their ids, so two lines that differ only in the ids they cite are different lines, and two labels that trade them swap what each cites.
A diff holding a line break other than a newline (a carriage return, a form feed, a Unicode line separator) is content, since the guard would read it as lines git never saw, and any error inside the check denies.
A heading whose level alone changes is a reorg too, as when a section becomes a page and its heading becomes the page's top level (Ezra, 2026-11-29: "that kind of heading adjustment counts as infra too", "especially when a heading becomes a page title";
[ai-config#6201](https://github.com/Morrison-Lab/ai-config/issues/6201)).
The guard rebuilds each changed page's base and reads the ATX and setext headings on both sides.
It counts a heading as a section only outside front matter, comments, code, math and fenced divs, and only where a block may start.
A block may start at the top of the content, or after a blank line, a counted heading or a div fence.
It may also start after a comment or code fence that itself started a block, since one that starts mid-paragraph is inline text, and so is the line after it.
A heading that is the first block of a callout (a class that is exactly a callout type, such as `.callout-note`) or of a cross-reference div (whose own id starts `def-`, `thm-` and so on) is that div's title and no section, unless the div names its own `title` or `name`.
Any other heading-shaped line may or may not be a section: one in any other div, one after a nested div inside a callout, one with no break before it, an empty heading (`##`), or a setext heading indented by a space or more.
So may whatever a knitr `child` chunk loads, or an include shortcode (`{{< include >}}`) that shares its line or its paragraph with other text, even inside a comment.
Such a line denies the change when it sits inside a shifted section, since it could hold a sibling the shift adopts.
An include with a blank line on each side is read instead, with the includes inside it:
it passes when no file it loads holds a line shaped like a heading, apart from the title of a titled div and a comment in a code chunk.
It denies when one does, when a loaded file leaves a comment, a div or a fence open, when the pull request changes that file, when the file cannot be read, or when the changed file is itself a subfile (its path has a name starting with `_`, or it opens without front matter) ([#6211](https://github.com/Morrison-Lab/ai-config/issues/6211)).
So a section whose subsections sit in subfiles still needs a typed merge line.
In a `.panel-tabset` div outside any other div, a heading at the level of the tabset's first heading is a tab label in HTML but a real heading in the PDF and Word handouts, so the guard counts it: a shift passes only when it moves the tab labels by the same number of levels.
A page whose div fences are unbalanced, or with a div opener where no block may start or with text after its attributes, is denied too.
It then pairs each changed heading with one of the same words, in the order of the changed lines, on the same page first and then on a moved section's new page.
A pair passes when every heading inside its section, on the base page and on the head page alike, shifts by the same number of levels: a section carries its subheadings, adopts no sibling, and two headings cannot trade levels.
A section may change its parent, as when a lone subsection is promoted or a section is demoted into the one before it.
A heading whose words change (including a trailing `#` written with no space before it, which Pandoc shows as a word), a `#` line in a file that is not a page (an R script's comment), and a line that reads as a heading on one side only (a code comment moved out of its fence) are content.
Everything else must still be a move: a rewrite of moved code (a lint fix, a changed chunk option) is an edit, so put it in a stacked PR of its own.

Page splits count as infrastructure even when they do not move lines verbatim (Ezra, 2026-12-01: "cai: page splits should count as infra").
He said so right after merging [mds#933](https://github.com/Morrison-Lab/mds/pull/933), [mds#934](https://github.com/Morrison-Lab/mds/pull/934) and [mds#936](https://github.com/Morrison-Lab/mds/pull/936) by hand, which the move check above denied.
mds pages are include lines, so such a split moves `{{< include >}}` lines between pages and wrapper subfiles,
loads from the new page a subfile that an unchanged wrapper used to load,
and names the new pages in new headings, a new title for the old page, a reworded overview on the index page and `page-xrefs` entries in `_quarto.yml`.
When the move check denies a PR that adds a page, `hooks/no-unauthorized-merge.py` compares what the pages show instead (`reworded_split_applies`).
It replaces every include line on either side of the diff with the text of the file it loads, recursively, at head for an added line and at the base for a deleted one.
A file loaded on both sides moved whole.
A line that reads the same on both sides, and sits in fenced code or `$$` math on both or neither, moved.
A line counts as in fenced code when its own file puts it there or when an include line that loads it sits in a fence,
and a moved file whose include line moves into a fence, or out of one, denies.
What is left passes only in this shape:

- a new line sits outside fenced code and `$$` math, holds no shortcode, raw HTML, image or div opener, and repeats each `$` math span it holds from the base side;
- no line's text sits in code or `$$` math on one side and outside it on the other, either way;
- no changed line, and no line of a file an include loads, holds a NUL byte;
- no line the base side lacks holds a link with no text, inline code (`` `r ``), math in any delimiter but a single `$` (`$$`, `\(`, `\[`, `\begin{`), an attribute with a value (`{title="..."}`), or a link title, inline (`[text](page.qmd "title")`) or on a link definition (`[ref]: page.qmd "title"`), even one that renders as no words;
- its words are words the base side shows (the moved content, so a heading or a summary names what moved in that content's own words), or words that say where content went, with at most 5 other words per new page and none of those a number;
- the words that new lines add beyond the words that left are at most 60 per new page, and the words that left beyond those added are at most 40;
- no line of a file the PR leaves unchanged, other than a heading, is gained or lost by a page, so a split cannot stop loading a definition however short it is;
- a subfile the PR changes gains only include lines, headings, slide breaks and lines that read as a line it lost in the same place, so its prose keeps its words and only its links may change;
- each new page shows a moved line or loads a moved file;
- in `_quarto*.yml`, an added line is a comment, a `pages:` key, a `- index: <page>.qmd` entry, an entry naming a new page or a `text:` equal to its title, and a deleted line is a comment, so every new page is named there and no new key such as `resources:` appears;
- a new page's front matter holds only output keys, a title and resources inside the repo (no `..`), and an old page's front matter gains or loses only its title;
- only `.qmd` and `_quarto*.yml` files change: a split with a redirect stub or a setup chunk passes only through the move check above.

An include the guard cannot read, such as `latex-macros/macros.qmd` in a submodule, passes only as a line that already stood in the base of an old file the PR changes;
an include that could load either of two files denies.
The caps are word counts because whether reworded words say the same thing cannot be decided by a script:
a few known words on a page or in a new subfile can still turn a claim around (adding "not", say).
The fully-clean review on the head still binds, and it is what judges that (Ezra, 2026-12-01, asked whether a page split with a few reworded words counts as infra: "Yes, review judges meaning").
The caps came from the three PRs that prompted the rule: their new words beyond the words that left were 18, 40 and 42, and the words that left beyond those added were at most 9.

A file reorganization counts as infrastructure too (Ezra, 2026-11-28, on lds#3355: "this kind of reorg counts as infra";
and "pure moves count as infra, even between repos";
[ai-config#6274](https://github.com/Morrison-Lab/ai-config/issues/6274)).
[mds#932](https://github.com/Morrison-Lab/mds/pull/932) is the model: it moved 110 subfiles into topic folders, and the include lines and file tables naming them followed.
`hooks/no-unauthorized-merge.py` reads the files a PR moves as git's renames,
plus each deleted file paired with a new file of the same name whose lines equal the deleted file's once the paths they name are repointed through the moves (`_reorg_renames`).
A path is repointed only when it leads from the repository root: written in a file at the root, after a leading `/`, through the repository's link to its own root (`mds/` in mds), or after `../` steps back up to the root.
A glob in a file table (`_sec-*.qmd`) is repointed when the moved files it matches all sat in its folder and all moved to one folder.
The base side of every deleted line is then read with its paths repointed, and the PR passes when every changed line is a moved line (`pure_move_applies`), with the labels and subfiles each section holds unchanged (`revealed_text`).
A moved file whose words changed, an include repointed at a file the PR did not move there, or any added prose still denies.

Loading the shared math macros on a page counts as infrastructure too (Ezra, 2026-12-01, on [mds#948](https://github.com/Morrison-Lab/mds/pull/948): "this should count as infra";
[ai-config#6287](https://github.com/Morrison-Lab/ai-config/issues/6287)).
The macros file defines math macros and shows no text, so a page that loads it renders the macros its math already uses.
`hooks/no-unauthorized-merge.py` passes a PR (`macros_include_applies`) whose every changed file outside infrastructure is a Quarto `.qmd` page that only gains lines in this shape (an `.md` or `.Rmd` file is left out, since outside Quarto it would show the shortcode as text):

- an added line is `{{< include latex-macros/macros.qmd >}}`, written exactly so, with the path leading to that file from the page's own folder, or a blank line beside such an include;
- each include comes before any of the page's text, with only front matter, blank lines and other added lines above it, so it cannot split a paragraph, a list or a table;
- each include has a blank line, or the start or end of the file, on both sides, so it cannot join the paragraph below it;
- no include sits in fenced code or `$$` math;
- no line is deleted, and no file is renamed, created, deleted, made binary or given a new mode.

A PR qualifies only when every changed line is one of these or other infrastructure;
apart from a page split's renamed headings and reworded overview, a changed word of prose, code or a caption, or any change to the math a reader sees, makes it content.

- **Classify before asking.**
  Before telling the user a PR waits on `mwc`, list its changed paths.
  If every path matches `INFRA_PATH_PATTERNS` or `is_infra_path_in` in `hooks/no-unauthorized-merge.py` (`.github/`, GitLab CI files outside mlg, AI instruction files such as `.claude/` and `CLAUDE.md`/`AGENTS.md`, `.gitignore` files, lint, spell and link-check configuration, the `latex-macros` submodule pin, Quarto `_extensions/`) or the repo is in `STANDING_MERGE_GRANT_REPOS` (gha, macros, ai-config, the templates, the Quarto extension repos), report it as merging under the infra grant, not as waiting on the user (Ezra, 2026-11-07, about lds#2009: "it's infra and shouldn't need my word").
  A PR in a content file whose every changed line is a hyperlink, id, render-identical LaTeX, formatting-only, or reference or citation change, as defined above, is infra too;
  `hooks/no-unauthorized-merge.py` decides the hyperlink case itself ([ai-config#6063](https://github.com/Morrison-Lab/ai-config/issues/6063)): a line swapped in place for one that reads the same, once each inline link `[text](target)` with a link-shaped target (`#id`, a URL, a page path) is unwrapped to its text and one-line HTML comments are dropped, is a hyperlink change.
  The comparison is line for line, and it keeps indentation: a joined paragraph or an indentation change is content to the guard.
  A rewrap that keeps the exact text is infra (Ezra, 2026-12-17, answering "Count a rewrap that keeps the exact text as infra?": "Yes, identical text is infra";
  [ai-config#6919](https://github.com/Morrison-Lab/ai-config/issues/6919)).
  The guard passes a run whose deleted and added lines read the same once every run of whitespace, line breaks included, is one space.
  It still denies a run that adds or removes a blank line, a hard line break or a four-space indent, and a run whose continuation line opens like a block (a heading, list item, quote, fence or the like).
  A citation may also take a sentence's closing punctuation onto a line of its own, and a lint-pragma comment may sit on a line of its own,
  with blank lines beside it where they split no paragraph ([ai-config#6921](https://github.com/Morrison-Lab/ai-config/issues/6921), shaped on rme#1550).
  A block moved into a new subfile also passes when its old file takes such edits too, as long as each page, expanded through its includes, reads the same at base and head.
  The link's text may hold code spans and `$` math ([ai-config#7979](https://github.com/Morrison-Lab/ai-config/issues/7979)).
  The guard still denies a link around a code span where unlinking it would put that span against another one or an attribute block (`{=html}`).
  It also denies such a link where a code span separates a `$` from its partner, or the `$` has none.
  A link whose address or title holds a code span or `$` math is compared as written.
  Code spans and `$` math are themselves compared as written, and a changed line inside a fenced code block or a `$$` display block denies.
  A changed line indented four spaces or more denies too, unless it is a link edit in a list:
  the line keeps its indentation, starts at the column where its list item's text starts, and only other in-place edits share the file
  ([ai-config#7055](https://github.com/Morrison-Lab/ai-config/issues/7055)).
  Fixing a cross-reference counts too (Ezra, 2026-11-28: "fixing hyperlinks and/or crossrefs counts as infra";
  [ai-config#6197](https://github.com/Morrison-Lab/ai-config/issues/6197)).
  The guard passes a changed label (`{#def-x}`) when it follows a label rename the same PR makes, one to one.
  Swapping two labels or changing a label's type is content to the guard.
  Since Ezra's 2026-12-17 rule ("citations and references are infra"), a cross-reference (`@def-x`) or citation key added, dropped or repointed is infra wherever it points, as the reference-and-citation paragraph above describes.
  A link to a label on another course site, `[text](@itds:thm-x)`, counts as a hyperlink ([ai-config#7805](https://github.com/Morrison-Lab/ai-config/issues/7805)).
  An image or a comment holding a shortcode is not unwrapped, so changing one is content too.
  So a hyperlink-only, crossref-fix or rewrap-only PR merges through the merge tool with its head SHA pinned and no override.
  The guard cannot yet see a new id or a render-identical LaTeX change, so read the diff to classify those.
  A PR whose only changes outside infra paths are filter-list lines of a root `_quarto*.yml` is infra too.
  `hooks/no-mwc-ask-for-infra-pr.py` denies a reply that asks otherwise (ai-config#5097), including a reply that asks the user to type a merge line such as `merge gha 2152 <sha>` for one (ai-config#6021).
  A report of an infra PR that has already merged passes, and so does the "Waive the check" card (ai-config#6110, ai-config#7033).
  It also denies a decision card or a coordinator relay that asks to merge infra PRs, such as "Merge the six caller PRs?",
  because Ezra answered that card with "infra has permanent mwc in all repos" (2026-11-21, ai-config#6054).
  The one exception is an ask about a single PR whose merge auto mode refused ([`ask-for-manual-approval`](ask-for-manual-approval.md#a-refused-merge-under-a-standing-grant), ai-config#7077).
- **List the changed paths again after each review round.**
  A review fix can push a content edit into an infra PR.
  The PR is then mixed, and the infra grant no longer covers it, so name in the report the content file that made it mixed.
  `hooks/no-unauthorized-merge.py` reads the paths at merge time and refuses such a PR, but no hook can tell that an earlier report has become wrong ([ai-config#5189](https://github.com/Morrison-Lab/ai-config/issues/5189)).
- **Do:** merge a caller, workflow or other infra PR with its number and head SHA written literally, as exactly `gh api -X PUT repos/<owner>/<repo>/pulls/2174/merge -f merge_method=squash -f sha=<40-hex>` and nothing else in the command.
  The infra grant covers no other Bash shape (ai-config#6814).
  The merge guard reads both to fetch the changed paths and pin the head, so a loop over `pulls/$n/merge`, or `sha=$(...)`, fails closed and reads as a missing grant
  (rme#1510, 2026-11-21: refused with `sha=$(gh api ...)`, merged with the SHA spelled out).
- **Do:** merge a fully clean infrastructure PR without asking, and say in the same reply that you did and why it qualified.
  In a project with a runner thread, an owner thread never merges: it sends the PR's final head to the coordinator, and the runner thread merges once the fully-clean checker exits 0 (ai-config#5111).
  In a project with no runner thread, the thread that owns the infra PR merges it itself once it is fully clean, and never asks (Ezra, 2026-11-20: "always handle infra PRs yourself;
  never ask me").
- **Do:** hold a fully clean infra PR while a decision card or an open question to the user asks about its approach, and merge it once they choose that approach.
  The grant removes the ask for the merge, not a choice the user has been asked to make.
  Say which card the PR waits on, without asking for a merge word
  ([ai-config#5351](https://github.com/Morrison-Lab/ai-config/issues/5351): on 2026-11-11 [rme#1480](https://github.com/Morrison-Lab/rme/pull/1480) was fully clean while a card still offered another design).
  No hook can tell which open card is about which PR, so the reviewer checks this one.
- **Do:** merge a fully clean infra PR even when a brief from the coordinator or another thread says to open it "for the user to review".
  Only the user's own words hold it: look for them in the messages attached to the brief.
  On 2026-12-31 a thread left [ai-config#7873](https://github.com/Morrison-Lab/ai-config/pull/7873) waiting on such a brief, and the user asked "who told you to wait for my review" ([ai-config#7898](https://github.com/Morrison-Lab/ai-config/issues/7898)).
- **Do:** after an infra PR merges, slide the repo's floating tag (gha's `v3`) yourself once [`slide-tag`](../../skills/slide-tag/SKILL.md)'s gates pass, whichever thread you are.
  Never ask the user first, and never leave the slide to a runner thread or the coordinator (Ezra, 2026-11-20: "never ask me before sliding an infra tag;
  always just do it").
  `hooks/no-ask-to-slide-tag.py` denies a message that asks or hands the slide off (ai-config#6052).
- **Don't:** write a review hold into a brief unless the user asked for one.
  A coordinator session that lists no plugins runs no hook on its briefs, so the receiving thread is where the check happens.
- **Don't:** post a decision card asking whether to merge an infra PR, or enable session `mwc` to get past a guard refusal you caused by hiding the PR number.
- **Don't:** extend the grant to a PR that mixes infrastructure with content, or merge one whose review was skipped.
- **Don't:** merge a PR that builds one option of a card the user has not answered.
- **Don't:** treat a link-only, id-only or render-identical LaTeX PR as content because its files are chapters,
  or treat a PR as link-only when it also rewords the link text,
  or as render-identical when a macro swap changes what the math looks like.
  Render the page, or read the macro's definition, to confirm the math is unchanged.
- **Don't:** report an infra merge done while its tag slide is owed and no gate holds it.

See [`AGENTS.cases.md`](../../AGENTS.cases.md), "Strict Merge Control Policy" for the authentic user directives.
