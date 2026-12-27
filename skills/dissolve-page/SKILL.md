---
name: dissolve-page
description: "Dissolve a notes page into its neighbors."
user-invocable: true
allowed-tools:
- Bash
- Read
- Edit
- Write
- Grep
- Glob
---

# dissolve-page --- move every piece of a notes page to its natural home, and keep its links working

A notes page can outlive its job.
After earlier splits it may hold only a hub's leftovers: a recap exercise, a list of the pages it was split into, a reading list.
Dissolving it moves each remaining piece to the page where it belongs, leaves a hidden stub that forwards old links, and then rewrites the inbound links to point at the new homes.
This skill is the procedure;
the rules it applies live in their own files and are linked, not restated.

Grounded in the dissolve of lds's Big Ideas page (2026-11-19, Morrison-Lab/lds#2935, with the follow-ups Morrison-Lab/lds#2694 and Morrison-Lab/lds#2695).

## When this fires

- "Should we dissolve this page into other pages?", "fold this page into its neighbors", "this page is just a hub now".
- A [`polish-page`](../polish-page/SKILL.md) overlap survey ends with "move everything", not "link from one page to the other".
- Splitting a page in two is not this skill: that keeps the page.
  Use [`polish-page`](../polish-page/SKILL.md)'s step 5 for a split, with any page-splitting notes in the repository's own instructions.

## Procedure

### 1. Inventory the page, piece by piece

Read the page's source and every subfile it includes, and list each unit: definitions, results, examples, exercise and solution pairs, remarks, figures, data divs, reading and video lists, the source or credits callout, any redirect script, and the dependency-graph or reference blocks.
For each, note its `#id` and which other pages already include the same subfile.

Count the inbound links too, because they decide the order of the later steps:

```bash
git grep -h -o "<page>.qmd#[a-z0-9-]*" origin/main -- chapters | sort | uniq -c | sort -rn | head -40
git grep -n "<page>.qmd)" origin/main      # links to the page itself, with no anchor
grep -n "<page>" _quarto-website.yml        # render list, navbar, sidebar
```

Read any existing moved-anchors script on the page: its map already says where each old id lives.

Count the links from other repositories too: every lab site that links to `<site>/<page>.html#id`.
For each linked id the page does not hold, search the repository that holds the link as well as this one, in the current tree and with `git log --all -S '<id>'`, before calling it missing.
The definition is often in the linking repository itself, and the fix is to repoint the link there ([`verify-the-right-artifact`](../../shared/workflow/verify-the-right-artifact.md#a-negative-lookup-cannot-tell-never-existed-from-no-longer-reachable);
Morrison-Lab/mds#987).

### 2. Check what else is in flight

List the open PRs that touch the page, its subfile folder, or the destination pages, and read the restructure plan or issue that covers the module, if there is one.
A move that edits a file an open PR edits will conflict with that PR, so the plan must route around them (step 5).
Search the tracker (`--state all`) for an existing issue on the subfile folder or the link rewrite before filing one.

### 3. Write the destination map and ask

Write one row per piece: the piece, and the page and position it moves to.
Typical destinations:

- a definition or result goes to the page whose topic it defines, next to the definitions it uses;
- a recap exercise goes at the start of the page whose lecture it opens;
- each reading or video item goes to the page whose content it covers:
  an item that supports part of that page goes in a note beside that part
  ([`media-links-beside-content`](../../shared/writing/media-links-beside-content.md)),
  and an item on the topic of the whole page goes under a `# Reading {.unnumbered}` section before the dependency graph;
- each line of a source callout goes to the callout of the page whose content it credits;
- a navigation list ("the rest of this chapter") is dropped when the sidebar already lists those pages;
- prose that only frames the page (an opening "this page collects..." remark) and fits no destination goes to the site's outtakes, never only deleted, and any sentence of it that motivates the topic can stay on the stub.

Pick each row's destination by where the reader first needs the piece in reading order, not by topic fit alone.
For each row, count the forward references the move adds and removes, plain mentions of its terms included, as [Check the reading path before moving content between pages](../../shared/writing/reorganize-prose.md#check-the-reading-path-before-moving-content-between-pages) describes, and put the counts in the map and the PR body.

Recommend dissolve, partially dissolve or keep, with the map and its counts as the cost, then choose start now or file an issue yourself, say which, and do it;
never ask ([`start-or-file`](../../shared/workflow/start-or-file.md)).

### 4. Move the pieces and make the stub (one PR)

- Move includes, not text: the subfile stays where it is and the destination page includes it, so every `#id` survives.
  Renaming the subfile folder is a later, separate PR.
- Group a moved section's includes in one section subfile (`_sec-<topic>.qmd`), and include that single file from the destination page (Ezra, 2026-12-17, lds#4112: "why not group those inclusion lines in a subfile").
  Moving the section, or moving it back, is then one line, so the move is easy to reverse.
  A nested include inside the section subfile resolves from the main document's directory, so its paths need no change.
- Keep a heading's explicit id when its section moves (`# The anatomy of a learning system {#sec-anatomy}`).
- List the section headings of every page that gave or received content.
  A moved unit often arrives without the heading it sat under ([`grouping-levels`](../../shared/writing/grouping-levels.md#check-the-headings-of-every-page-you-change)).
- First check `_quarto*.yml` for an `anchor-index.py` post-render step.
  A site with it sends `page.html#id` to the page that holds the id now, so skip the redirect map in this step and in step 5 for an unrenamed id that one page holds
  ([ai-config#6115](https://github.com/Morrison-Lab/ai-config/issues/6115)).
  There, add a map entry only for an id that was renamed on the way, that is still on the old page, or that several pages hold.
- On a site without that step, add the ids this PR moves to the redirect script's map and its hidden `<span id>` list.
  Retarget the links that name those ids (`<page>.qmd#fig-x` to `<new-page>.qmd#fig-x`), which are few because the ids are new to the map.
  Links to ids that earlier splits already moved off the page keep working through the redirect and wait for step 5.
- Turn the page into a stub: `format: html: default` only (a deck with one slide fails the site check, and the handout has no content), `search: false`, the redirect include, and a short list of the pages that now hold the content.
  Keep it in the render list, because old links from other repositories and course sites still reach it.
  Remove it from the navbar and the sidebar.
  If that leaves a sidebar section or navbar menu with one page, link that page directly in its place ([`grouping-levels`](../../shared/writing/grouping-levels.md)).
- Retarget the links to the page itself (no anchor) in this PR: the index, syllabus, calendar and study guide are few, and a reader should not land on the stub from inside the site.
  Check the calendar's map file, because a lecture link to a page with an anchor may not resolve there.
- Read each destination page across the seam where a piece lands, and the stub, as a reader who never saw the old page: the sentence before a moved piece leads into it, the sentence after follows from it, and an example whose definition or result went elsewhere opens with a linked statement of what it applies ([`reorganize-prose`](../../shared/writing/reorganize-prose.md#keep-the-narrative-intact-around-every-insertion-and-removal)).
  List each such repair in the PR body.
- Moved text counts as changed lines, so the diff-scoped checks re-read it in full.
  Expect `check-term-links`, `check-title-references`, `check-definite-antecedents` and the calendar-order check to flag moved prose, and fix it in the same PR.
- Render each destination page in every format it ships (HTML and the PDF handout) and the stub, then run the repository's local checks.
  A destination page that never included the shared macros renders the moved math in HTML and fails only in the PDF.

### 5. Rewrite the inbound links later, in batches

Links to `<page>.qmd#id` keep working through the redirect script, one hop each.
Rewrite them to their new homes with a mechanical replace driven by the redirect map, but only after the open PRs that edit the same files have merged: the rewrite touches hundreds of subfiles and would conflict with all of them.
Split it into small PRs by directory, each marked "mechanical, content-identical".
Keep the stub and its redirect script afterwards, for links from outside the repository.

Then list the links in each other repository that still name the old page.
Run this from an ai-config checkout, once the site has deployed the move:

```bash
python3 scripts/check-site-links.py --site <site> --page chapters/<page>.html --root <repository>
```

It names the page that holds each moved id now, and lists the links to the old page that name no id, which a person must read.
A quoted link in a record of a past case can stay as it was.
Also search each repository for the old page's title in words, since no link check sees those mentions
([#7474](https://github.com/Morrison-Lab/ai-config/pull/7474) missed three on its first pass).

### 6. Audit for lost content before calling the dissolve done

From the commit before the first move (`<base>`) to `origin/main` after the last one:

```bash
# every id the base defined is still defined somewhere
ids() { git grep -hoE '\{#[A-Za-z][A-Za-z0-9_:-]*' "$1" -- '*.qmd' | sed 's/{#//' | sort -u; }
comm -23 <(ids <base>) <(ids origin/main)
# every deleted line, ignoring link targets, is still on main or in outtakes
norm() { sed -E 's/\]\([^)]*\)/]/g; s/^[[:space:]]+//; s/[[:space:]]+$//' | sort -u; }
comm -23 <(git diff <base> origin/main -U0 -- '*.qmd' | grep -E '^-[^-]' | cut -c2- | norm) \
         <(git grep -h '' origin/main -- '*.qmd' | norm)
```

Explain each id the first command lists, and each line the second lists other than stub front matter and obsolete "the definitions are on the X page" pointers.
Move any good prose among them to outtakes (Morrison-Lab/mcs#258 restored seven page-opening remarks the mcs#246 dissolve had dropped).

### 7. Rename the subfile folder last

Moving `_subfiles/<page>/` into one folder per destination page is a pure rename that conflicts with every open PR touching those files.
File it as an issue in step 2 and do it after the link rewrite, one PR per destination folder.

## Ship

- Small stacked PRs ([`stack-prs`](../stack-prs/SKILL.md)); content and infrastructure never share one.
- Each PR body lists every moved piece and its destination, and says which later PR rewrites the links.
- Then [`ardi`](../ardi/SKILL.md) to clean.

## Relationship to other skills

- [`polish-page`](../polish-page/SKILL.md): reworks one page and decides overlap;
  it hands off here when the answer is "move everything".
- [`send-notes`](../send-notes/SKILL.md): brings content in from outside; this skill moves content within a site.
- [`split-concerns`](../split-concerns/SKILL.md): splits a PR, not a page.

## Anti-patterns

- Copying a subfile's text onto the destination page instead of including it, which forks the content and breaks its id.
- Rewriting hundreds of inbound links in the same PR as the moves, while other PRs edit those files.
- Deleting the page, or dropping it from the render list, so old links from other repositories 404.
- Leaving the stub in the navbar or sidebar, where readers keep landing on it.
- Renaming the subfile folder before the open PRs on it have merged.
