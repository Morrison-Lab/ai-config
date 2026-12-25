# Course repositories: notes, evaluation material, and what moves between them

Morrison-Lab courses split into a student-facing **notes** repository
(`Morrison-Lab/mln`, `Morrison-Lab/rme`)
and a private **evaluation-material** repository holding assignments, quizzes, exams and their answers
(`Morrison-Lab/mlg`, `Morrison-Lab/epi204`).
Each repo's own `CLAUDE.md` has the details; these rules hold across all of them.
The names above were checked against the account's repository listing on 2026-09-28;
older entries in this corpus that say `ucdavis/epi204` or `d-morrison/rme` predate the moves.

## None of these repos is a record of past classes

Materials from earlier offerings are kept for reference while they are useful, not as an archive.
Revise them freely, port what is worth keeping into source files (`.qmd` question-bank fragments and assessment documents),
and delete a PDF or other container once everything in it lives in source.
A README saying a file is "as administered" describes where it came from;
it is not a reason to leave it untouched.

- **Do:** fix a question by editing or replacing it, and delete the old PDF once its content is ported.
- **Don't:** treat an old offering's files as a record to preserve, or build around them rather than port them.

(Ezra, 2026-09-28: "mlg is not a record of the past";
"none of these repos is purposely a record of past classes;
we only store past materials for reference, while useful";
"the pdfs can be deleted if all their content has been ported to qmd or other source files".)

## Exercises may migrate into the notes, but only on purpose

The notes must not answer a graded item: a worked solution in the notes that answers a question in the evaluation repo,
even with different numbers, is a leak.
That rule is about **accidental** exposure.
It does not freeze the evaluation repo's contents.

An exercise may move from any evaluation-material repo into the notes, with its solution,
when it serves students better as a lecture exercise than held back for assessment.
What makes a move legitimate is that it is **intentional**:

- someone decided it, and the PR that moves it says so;
- the item is removed from the evaluation repo's question bank and from every assessment that includes it,
  so it stops being graded and no graded question has its answer in the notes.

A notes change that happens to answer a graded question is still a leak, however useful the content,
until someone makes that decision and retires the graded item.

- **Do:** when an exercise is better in the notes, move it deliberately: say so in the PR, and remove it from the evaluation repo and its assessments in the same change or a linked one.
- **Do:** keep checking new notes content against the evaluation repo for accidental answers.
- **Don't:** leave a graded item in use once the notes carry its solution.
- **Don't:** read "exercises may migrate" as licence for notes content that answers graded work by accident.

(Ezra, 2026-09-28: "it's ok for exercises to migrate from mlg to the lecture-notes repos, if we think they would be better to include in the notes than reserve them for evaluation materials";
"and not just from mlg; from any evaluation-material repo (e.g. epi204)";
"we just need to be intentional about what we migrate, and not do it accidentally".)

## Redundant examples and exercises: example, exercise, lab exercise, then the bank

When a notes repo holds several examples or exercises that teach the same idea with different numbers or data, sort the versions in order.
The first is a worked example (`#exm-`) and the second an in-notes exercise (`#exr-`).
The third may be a lab exercise, and only as a different version: a lab never reuses a lecture example or exercise, because labs have their own set, parallel to the lecture's.
Move every version beyond those slots to the evaluation repo's exercise bank (`exercises/` in `mlg`) for homeworks and exams:
the fourth and later where a lab takes the third, and the third and later where the course or topic has no lab exercise.

- The move is intentional in the sense of the section above: the PR says so, the item and its solution leave the notes, and the item joins the question bank.
- Never bank a version that stays in the notes (the example, the exercise or a lab exercise), and never leave a banked item's solution in the notes.
- Removing a solution from the notes does not withdraw it from the published site or git history.
  A banked version whose solution the notes already showed needs new numbers or data before any assessment grades it.
  Only a version that never had a solution in the notes may be graded as it stands
  (Claude review of Morrison-Lab/lds#2878, 2026-11-19).
- Apply it to a passage you are editing anyway, not as a sweep ([`no-sweeps-by-default`](../shared/workflow/no-sweeps-by-default.md)).
  List other candidates in one issue for Ezra to release.
- A parallel pair that teaches two different things (LDA and QDA discriminant functions) is not redundant.
- Only definitions and results need worked examples, so the first version is an `#exm-` only when it illustrates a definition or result.
  A hand-workable toy question stays an `#exr-` with its `#sol-`, never converted to an `#exm-`.
  A real-data version of the same question follows the toy as a second exercise, in the notes:
  the toy practices the method by hand and the real-data version practices applying it to data with code,
  so the pair is not redundant and neither member goes to the bank or to a lab.
  (Ezra, 2026-11-20:
  "maybe we should keep the toy examples in https://github.com/Morrison-Lab/lds/pull/2913 as exercises?
  only definitions and results really need examples?",
  then "Both stay as exercises" on the follow-up card.
  Human-facing copy: [psw#682](https://github.com/Morrison-Lab/psw/pull/682), the section "Keep each question an exercise, and give examples to definitions and results" in psw's [Writing exercises](https://morrison-lab.github.io/psw/chapters/exercises.html#keep-each-question-an-exercise-and-give-examples-to-definitions-and-results) chapter.)
- No exact detector exists, since a repeat need not share a slug, a source item or a heading.
  lds has `tools/check_redundant_examples.py`, a warn-only list that compares wording after masking numbers, math and code,
  and marks `LAB` a lab exercise (`#exr-lab-`) that reuses a lecture item (same dataset, or word for word).
  A lab on the same idea with other numbers or data is the allowed third version.
  The rule also covers ISL-lab ports, where one lab step repeats across data sets: `port-source-exercises` keeps one data set in the notes and banks the rest.

(Ezra, 2026-11-19: "if we have redundant examples or exercises in notes with different example numbers or data, pick one version as an example, one version as an in-notes exercise, and put the rest into the exercise bank for homeworks and exams".
Tracked in ai-config#5862 and lds#2876.
Amended 2026-11-20:
"let's not reuse lecture exercises as lab exercises;
labs should have a separate set of exercises, parallel to the lecture examples and exercises.
so only the fourth redundant example/exercise goes to the exercise bank".)

## An overlap is fixed in the notes, and standard results stay

When a graded item in an evaluation repo overlaps a notes repo, the notes repo changes and the graded item does not.
Overlaps are fixed on the notes side: change the numbers, data or setup of the worked example or solution that matches the graded item.
Never reword, replace or retire a graded item to get around an overlap, and never propose that in an overlap sweep.

A **standard result** is the exception on the notes side: a theorem or derivation that the notes have to teach, such as the normal equations, the stationarity condition of logistic regression, or the construction of a Boolean function by a one-hidden-layer network.
A standard result stays in the notes as it is, even when the evaluation repo uses it as an exercise.
Only the choice of numbers, data or setup is changed, never the result.

- **Do:** in a sweep, classify each overlap as a choice of numbers, data or setup (change the notes) or a standard result (leave both alone).
- **Don't:** rewrite a graded item because the notes teach the result it asks for.
- **Don't:** remove or hide a worked proof from the notes to avoid an overlap with a graded item.

(Ezra, 2026-10-19, in the thread preparing `Morrison-Lab/lds` for release:
"when mlg overlaps with any notes repo (including lds), we want the notes repo to change, not mlg";
"standard results can stay in the notes repos as-is, even if they are also used as exercises in mlg".
It reversed three graded-item rewrites made in `Morrison-Lab/mlg` on the first reading of the sweep, which were closed unmerged.)

## The leak check covers what we grade, not what another class assigned

What goes in the notes and what is held back for assessment is our decision.
The leak check protects the items we grade --- this course's current and planned homework, quizzes and exams --- from being answered by accident.
A third party's assessment material kept in an evaluation repo for reference,
such as the Stanford CS229 problem sets and keys in `mlg`,
is not a constraint on the notes: that another class assigned a problem does not stop us teaching it.
CS229's keys in particular have been public online for years,
so there is nothing about them left to protect.

On 2026-09-28 a session recommending a lecture exercise reported that it had checked the exercise against mlg's text and PDFs, CS229's problem sets included,
as if a match there would have ruled it out.
The user: "it's up to us to decide what content to put in the lecture notes versus saving for exams/hw/etc;
what another class did doesn't matter.
just don't leak solutions ACCIDENTALLY.";
"the stanford cs229 materials are particularly useless to protect, since they're available online".

- **Do:** check new notes content against the items this course grades, and decide what to hold back on the merits.
- **Don't:** treat another class's problem sets or keys as ruling content out of the notes, or present such a check as a gate.

## Where the book PDFs for a course's reading shelf come from

The user keeps a collection of textbook PDFs in `G:\My Drive\Texts 2` on their Windows machine (the XPS).
A cloud session cannot read that folder, but the user can open a Remote Control session there on request.
Copying a book from it into a course's reading-shelf repository (`Morrison-Lab/mlr` for the machine learning course) is pre-authorized, as needed.
The user, 2026-09-28: "G:\My Drive\Texts 2 has a collection of book pdfs;
you can copy them to mlr as needed".
Only the reading-shelf repo, never the notes or graded-material repos, since the books are copyrighted.

- **Do:** ask the user for the Remote Control session when a task needs a book's text, and copy just the books the task needs into the reading-shelf repo.
- **Don't:** copy a book into the notes repo or the graded-material repo.

## List a cloud-sync mount's top level before searching it

`G:\My Drive\Texts 2` is a Google Drive for desktop streaming mount holding 1700+ book folders, not a local disk.
A recursive `find` or `grep -r` over it has to fault in and stream every folder it touches, and running one twice with 300-400 second timeouts made the user's machine lag badly enough that their Remote Control client showed "Can't reach your computer."

The fix is not a shorter search.
It is a narrower one: list the top-level index directory first (this library keeps a `Texts_by_Title` folder for exactly this purpose) and descend only into the specific folders a task actually needs.

- **Do:** on a network, cloud-sync, or streaming mount (Google Drive, OneDrive, SMB), or any large tree, list the top level first --- a single index directory such as a by-title folder --- and descend only into the folders you have chosen.
- **Don't:** run a recursive `find`/`grep -r`/glob `**` over such a mount.
  A long timeout does not make that acceptable;
  it only makes the damage last longer.

(The Do side is the user's, 2026-09-28, after two timed-out recursive searches;
the Don't side is inferred.
The user's words: "let's not crawl all of my drive;
just get the folder names from texts_by_title and look through them."
A follow-up issue for a possible guard --- warning on a recursive `find`/`grep -r` whose path is under `G:\`, `/g/My Drive`, or `OneDrive` --- is tracked in [ai-config#4072](https://github.com/Morrison-Lab/ai-config/issues/4072);
see [`grep-is-not-coverage.md`](../shared/workflow/grep-is-not-coverage.md)'s "A `timeout`-killed search's output is partial, not complete" section for the companion mistake this same incident produced, where the truncated output of the first (pre-fix) recursive search was read as a complete absence.)

## File an access-request issue for a text genuinely not in the library

When a task needs a book, paper, or other reference that is not in `G:\My Drive\Texts 2` (confirmed by a real, non-truncated search --- see the section above and [`grep-is-not-coverage.md`](../shared/workflow/grep-is-not-coverage.md)'s timeout section before concluding absence), file an access-request issue in the reading-shelf repo (`Morrison-Lab/mlr`) rather than only mentioning the gap in chat.

- **Do:** file one issue per reference, carrying the full citation, its DOI when it has one, where it was searched and when, and the likely access route (a library subscription, a publisher purchase, an author copy) --- labelled `ai-authored` and `model:<id>` per [`label-agent-filed-issues`](../shared/workflow/label-agent-filed-issues.md), and one of `P1`, `P2` or `P3` per [`issue-first`](../shared/workflow/issue-first.md)'s "Set the priority when you file".
- **Don't:** mention the missing reference only in chat, or silently drop it from the task instead of filing it.

(The Do side is the user's, 2026-09-28, verbatim: "whenever there are texts we should get access to, file issues (or other refs)";
the Don't side is inferred.
Filed as [Morrison-Lab/mlr#10](https://github.com/Morrison-Lab/mlr/issues/10), [#11](https://github.com/Morrison-Lab/mlr/issues/11), and [#12](https://github.com/Morrison-Lab/mlr/issues/12), 2026-09-28, for Robert & Casella's *Monte Carlo Statistical Methods*, Gelman & Rubin (1992), and Brooks & Gelman (1998) respectively.
Issue #10 was later found to rest on a truncated search --- the book is present under a search that was not cut short --- and was corrected rather than left standing;
see the timeout section linked above.)

## Format outtakes with per-file escaped includes directly at removal sites

When course content is retired or migrated to another repository (such as `mds` or `pds`), preserve the removed material under `chapters/outtakes/` rather than deleting it.
Follow the repository's documented escaped-include convention:
place commented-out, escaped includes (`<!-- {{</* include outtakes/_name.qmd */>}} -->`) directly at the original removal locations in the parent chapter.
This ensures restoring original slidebreaks, exercises, or derivations requires only unescaping and uncommenting, rather than reconstructing layout and file order from git diffs.

- **Do:** place commented-out, escaped includes (`<!-- {{</* include outtakes/_name.qmd */>}} -->`) at the exact positions where the content was removed.
- **Don't:** use a generic folder or prose comment (such as `see chapters/outtakes/...`) in place of per-file escaped includes when moving subfiles to outtakes.

(The Do side is the user's, 2026-09-23, documented in `CLAUDE.md`: "When good content is removed, move it to an outtakes file rather than deleting it... with its include left disabled where the content used to be, escaped as well as commented out: `<!-- {{</* include outtakes/_name.qmd */>}} -->`";
the Don't side is inferred from the automated review on lds#273, 2026-09-29.)

The trip back has its own rule: enabling the include needs no trim, but content copied out of an outtakes file into a live page is deleted from that file in the same PR, with the file and its disabled include deleted once nothing is left ([`reorganize-prose`](../shared/writing/reorganize-prose.md#restored-content-is-deleted-from-the-outtakes), Ezra, 2026-12-14).

## Sequence cross-repository content migrations recipient-first

When migrating content across repositories (e.g. migrating math refreshers from `lds` to `mds`/`pds`):
the downstream referencing PR in the originating repository (`lds`) adds links to anchors hosted on the recipient repositories' published websites (`morrison-lab.github.io/<repo>/...`).
Automated code review checks resolve external links against the live published site, not against open PR branch previews.

- **Do:** drive recipient PRs (`mds`, `pds`) to full clean status first, merge them to `main`, and verify GitHub Pages deployment before expecting external link checks on the referencing PR (`lds`) to pass clean.
- **Don't:** attempt to merge the referencing PR before the recipient PRs have merged and deployed, or treat the resulting external link failures as anchor mismatches in the downstream PR.

(The Do and Don't sides are inferred from the cross-repo review failures on lds#273, 2026-09-29, where external anchors were rejected because recipient PRs mds#48 and pds#43 had not yet merged and deployed to Pages.)




## A repository scaffolded from a sibling describes itself

When a new course repository is built by copying a sibling's files (dds from lds, dlg from mlg),
the copy's documentation, agent instructions and comments must state the new repository's own rules and reasons.
Links that are content stay, such as a link to the prerequisite course's notes site.

- **Do:** rewrite `CLAUDE.md`, `AUTHORING.md`, the README and the CI notes to stand alone in the scaffolding PR,
  and drop the sibling's issue numbers, "ported from" notes and examples that apply only to the sibling's course.
- **Do:** when a deleted provenance sentence also carried an instruction, such as "add a Dependabot `gitsubmodule` entry if the submodule lands",
  keep the instruction or state the decision that replaces it.
- **Do:** trim copied allowlists, such as `_typos.toml` words and a DOI check's `exclude-keys`, to the entries the new repository uses.
- **Do:** finish with `git grep -n -i -w -E "<every sibling repo name>"` over the tree, minus vendored directories,
  and account for each hit as content or as a functional name (a shared storage key) before calling the rewrite done.
  A file-by-file rewrite of dds missed six `AUTHORING.md` lines that only the grep found.
- **Don't:** leave "follows lds's `CLAUDE.md` as its baseline", "copied from mlg", "(lds#370)" or a pointer to the sibling's docs for the details.

(Ezra, 2026-10-23, on dds#1 and dlg#2: "clear out all the template content and references".)

## Compare a public notes site's settings with the public siblings

The lab's notes sites differ by visibility, so the right sibling to copy depends on what is being copied.
As of 2026-11-02, lds is private, and its single "Report an issue" link (`repo-actions: [issue]`) reflects that,
while every public notes site (mds, pds, sds, rme, psw, win, ids, cds) shows `[edit, issue, source]`.
A setting that follows from visibility (page action links, license, footer) comes from a public sibling, with rme as the closest course site;
institution-specific content, such as a WWU syllabus section, can still come from lds.

- **Do:** before reporting a difference from one sibling as a gap, check the same setting across the public notes sites and name the majority.
- **Don't:** treat one sibling, however close in subject or school, as the pattern for a setting that depends on its being private.

(Ezra, 2026-11-02, on mcs:
"lds is the outlier because it is currently private;
look at the other public notes repos too".)

## Pure-move PRs between notes repos: whole-file checks, the size cap, and what to file

The notes repos' doc checks (`check-term-links`, `check-avoided-words`, `check-proof-statements`, `check-exm-figures`) read whole files once any line of the file changes.
A scripted link repoint therefore trips findings that were already there, on files it only touched (Morrison-Lab/mcs#60, mds#657 and mds#661, 2026-11-05).
A pure move is not counted against the file cap (Ezra, 2026-11-28: "pure movement prs are exempt from the cap"), and the pre-push hook lists every `check-term-links` finding at once.

- **Do:** fix each finding on a line the PR touched in the same PR (a trailing "(@def-x)" becomes a link on the term;
  a "moreover" in a theorem statement becomes "and"), and file warnings on untouched lines, such as examples without figures, as one issue.
- **Do:** fix every listed term-link finding before the second push, since each failed push is a round.
- **Do:** when you leave a file unchanged (reverted) to avoid a whole-file check, file the follow-up issue in the same turn, attached under the tracking issue (pds#328 and rme#1443 under mcs#60, 2026-11-05).
- **Don't:** widen a pure-move PR to clear findings on lines it did not touch.
- **Don't:** leave a reverted file unfiled until the coordinator asks.

## `lds-site` is a built mirror: fix links at the source

`Morrison-Lab/lds-site` holds the rendered output of `lds`, and each `lds` publish overwrites it.
A hand edit there is lost on the next publish (Morrison-Lab/mcs#60 phase 6, 2026-11-05: lds-site#5 was opened and closed after Ezra asked why it was being edited).

- **Do:** before repointing links in a repo, check whether it holds generated output (a `_site` mirror, a publish target), and fix the source repo instead.
- **Don't:** list `lds-site` as a repoint target in a link sweep.
