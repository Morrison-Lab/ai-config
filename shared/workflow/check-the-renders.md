# Check the renders, not just the source

In a repo that publishes a website or a book, the deliverable is the rendered page.
A `.qmd` or `.md` diff can be entirely correct while the published page is broken, and the source is the artifact you will instinctively read.

This is [`verify-the-right-artifact`](verify-the-right-artifact.md) applied to rendered output: the diff in hand cannot show the claim false, because the claim is about a page the diff does not contain.

To read a deployed or PR-preview page without a browser, use the `gh-pages` branch: [`read-published-html-from-gh-pages`](read-published-html-from-gh-pages.md).

A preview host your network blocks is not a reason to hand the check to the user
(Ezra, 2026-12-15: "not a valid excuse; ask for access").
Read the `gh-pages` branch,
open the page in the user's built-in browser if the session has one,
and only then ask for the specific host to be allowed
([`allow-a-host-in-cloud-sessions`](allow-a-host-in-cloud-sessions.md)).

- **Do:** open the preview in a browser or read `gh-pages`, then report what the page shows.
- **Don't:** write "the preview host can't be reached from here" and ask the user to look.

## What only the render shows

- A macro that never expanded, because it was never defined.
- A citation key with no bib entry.
  Pandoc renders it as `key?` inside the link text; nothing goes red.
- A crossref that resolved to nothing (`?@fig-...`).
- A list that lost the blank line above it and rendered as a paragraph beginning with a literal `-`.
- A KaTeX error swallowed into a `katex-error` span.
- **The source being fixed while the deployed page is not**, because a stale freeze cache served the previous render.

A paged render (PDF or DOCX) adds a class of its own, which neither `check-rendered-page.py` nor `check-rendered-references.py` checks:
layout defects such as a table with no caption, a caption stranded on the page after its float, or a caption rendered as a section heading.
A comparison of the render's text and numbers misses the first two,
and misses the third unless it also checks heading structure;
see [`manuscript-float-layout`](../writing/manuscript-float-layout.md).

The last item in the list above is the one to internalize, because every other check in this corpus passes on it.
On `d-morrison/rme` #1134 and #1138 (2026-09-07), and 3rd occurrence on `Morrison-Lab/lds` #276 (2026-09-30):
the source was verifiably correct and the deployed preview still carried the pre-fix content:
`_subfiles/` were edited without that repo's `clear freezer` label,
so the build restored a freeze cache keyed to the commit before the fix.
Reading the diff passes.
Reading the render does not.

**No pattern scanner detects that case, including the one this fragment ships.**
Staleness is a relation between a page and the commit it should reflect, not a property of the page, so a stale render that happens not to trip one of the five patterns reports clean --- which is most stale renders, since a wording change trips nothing.
The pattern checks caught the rme instances only because the pre-fix content there contained an undefined macro and an unresolved citation.

Check staleness directly instead, and it takes one line: **grep the rendered page for the specific thing your diff changed.**
Search for the new text, confirm it is present;
search for the text you removed, confirm it is gone.
That is a positive and a negative control on the one page that matters, and it is what actually settled #1134 and #1138.

When a CI render fails and a local render of the same page passes, see [`reproduce-ci-failures-locally`](reproduce-ci-failures-locally.md) before pushing again.

## View each interactive figure in a browser, from several angles

On [lds#4424](https://github.com/Morrison-Lab/lds/pull/4424) an agent added an interactive 3D figure and looked only at its static PDF version.
It wrote that it had not viewed the interactive one, and reported the PR ready anyway.
From above, the figure showed only one of its three surfaces.
Ezra asked: "why didn't you examine the interactive version" ([ai-config#7869](https://github.com/Morrison-Lab/ai-config/issues/7869)).

The static version is another artifact, drawn from one fixed view, so it cannot show what a reader sees after turning the figure.
Before you call a PR ready, open each new or changed interactive figure in a browser and use it as a reader would.

- **3D figure:** turn it to the front, a side, a low angle and straight above, and check that each surface, line and point the caption names is visible.
- **Slider, menu or button:** move it to both ends and to one value between, and check the figure after each move.
- **Hover text:** hover over one mark of each kind and read the text.

A headless browser in your own environment (Playwright, Chromium) is enough: set the camera or the control, take a screenshot of each view, and look at each image.
If the session has none, ask for the built-in browser on one of Ezra's computers before you report the PR ready, never for his own Chrome ([`browser-last-resort`](browser-last-resort.md)).
Name the views you looked at in the PR description.

- **Do:** write "viewed the interactive figure in Chromium from the front, the side, a low angle and above, and all three surfaces show in each".
- **Don't:** report a PR ready with "I did not view the interactive version" in its description, since saying so does not replace looking.

`scripts/check-pr-fully-clean.py` refuses a PR whose description has a sentence of the form "I have not viewed the interactive figure."
It cannot see other wordings or a description that stays silent, so the [reviewer](../../.claude/agents/adversarial-reviewer.md#interactive-figures-nobody-turned) checks for the list of views.

## Link each changed section in the PR description

A PR in a notes repo (a Quarto course site: every repo in `NOTES_REPOS` in `scripts/lib/notes_repos.py`, such as lds, mds, pds and sds) links, in its description, the start of every section of its own preview that the diff changes (Ezra, 2026-12-01, [ai-config#6291](https://github.com/Morrison-Lab/ai-config/issues/6291)).
A link to the preview's root leaves the reviewer hunting for each change;
a link per section makes the review one click per change.

- The link is `<site-url>pr-preview/pr-<N>/<page>.html#<anchor>`.
  The anchor is the nearest heading above the change, or the id of a div that contains it (`#def-bias`, `#exr-...`, `#fig-...`).
  A change above the page's first heading links the page with no anchor.
- A change in a subfile links the page that includes it, once for each page that does.
- `python3 scripts/check-pr-section-links.py <N> -R <owner>/<repo> --print` writes the list to paste, once the PR has a number.
  Before it does, `--repo-dir <checkout> --base origin/main --print` writes it with `<N>` for the number.
  Run it after each push that changes pages, since a new change can sit in a new section.
- The script reads changed `.qmd` lines, so it lists no section for a page built from a changed data file, such as a CSV.
  Write that preview link by hand.
- A PR whose preview cannot show the change (a filter, a format setting) puts `section-links: exempt - <reason>` in its description instead.
- Put the list under a `## Preview` heading at the top of the description, right after any attribution lines, as one bullet per link with link text naming the change.
  A bare URL on the last line of the body passes the check and is still missed:
  on [mds#959](https://github.com/Morrison-Lab/mds/pull/959) Ezra asked "why no link to the preview div" about a body whose preview link sat at the bottom (2026-12-04).

The check is `scripts/check-pr-section-links.py`, and `check-pr-fully-clean.py` runs it on every notes-repo PR, so a PR missing a link is not merge-ready.
A PR opened before the rule took effect (2026-12-02 00:30 UTC, `RULE_START` in `scripts/lib/section_links.py`) has its missing links reported, not blocked.
The reviewer layer is the "Notes-repo PR descriptions without section links" item of [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md).

- **Do:** paste the script's list under a `## Preview` heading at the top of the description, and open two of its links to see that each lands on the change.
- **Don't:** leave the preview link as a bare URL at the end of the body, where the reviewer does not see it.
- **Don't:** link only `pr-preview/pr-<N>/`, or a page with no anchor for a change made below one of its headings.

## What already existed

Two pieces of this were already in the corpus, and this fragment adds to them rather than replacing them.

[`fact-check-prose`](../writing/fact-check-prose.md)'s "Confirm a rendered page carries your commit before reading anything off it" section already gives the staleness check described above --- pick a string your commit introduced, search the fetched page for it.

`scripts/check-rendered-references.py`, driven by the [`check-rendered-refs`](../../skills/check-rendered-refs/SKILL.md) skill, already finds unresolved crossrefs and missing citation keys in local rendered artifacts, with fence stripping and footnote handling.
For a local `_site/` tree, prefer it.

What is new here is the other three failure classes --- a list that lost its blank line, a KaTeX error, an unexpanded macro in prose --- and fetching a URL, so one command covers a deployed preview.

## The instrument

```bash
python3 scripts/check-rendered-page.py <url-or-file> [<url-or-file> ...]
```

Exit 0 when every target is clean, 1 when any check fires, 2 on a fetch error.
It takes a PR-preview URL, a published URL, or a local `_site/` file, so the same command covers a local render and a deployed preview.

Run it on the pages your diff can reach, which for an edited subfile means the chapter that includes it, not the subfile.

## Five findings worth carrying, each measured by getting it wrong

**The commonest shape of a bug is rarely the one you first write the detector for.**
The broken-list check began anchored at the start of a paragraph, which catches a list with nothing before it.
Pandoc's actual output for the usual mistake is different: a list normally introduces something, so the lead-in sentence and the items fold into one paragraph with the marker in the middle.
The first detector missed every instance of the commoner form.
Get real output from the renderer before deciding what to match.

**A false-positive rate sinks a checker faster than a gap does.**
A text-level scan for `word?` as an unresolved citation matched ordinary English --- `plausible?`, `measurement?` --- eleven times on a page with no citation problem at all, and a regex strip of KaTeX reported twenty unexpanded macros on the same clean page, because KaTeX nests spans several deep and a non-greedy `<span class=katex>.*?</span>` stops at the first inner close.
Both needed structural answers: a parser for the math, and markup matching for the citation.

**A third instance of the same class, found in review rather than by running the checker.**
The unexpanded-macro detector was `\[a-zA-Z]{2,}` --- any backslash followed by two or more letters --- which matches every segment of a Windows path, so a page whose prose says `C:\Users\Documents\myfile` reported three unexpanded macros.
Structure is no help here, because a path and a control sequence are the same characters;
what separates them is the character BEFORE the backslash.
A macro follows whitespace, `$`, `{` or start-of-text, while a path segment follows a drive letter, a colon, or the previous segment's name, so a negative lookbehind over that class is the discriminator.
It costs one gap on purpose: the second macro of `$\hat\beta$` is preceded by a letter and goes unreported, while the first still fires --- so a count is lost and never a verdict.

**A detector wide enough to match a sibling's defect misclassifies rather than misses.**
The `?@` citation scan had no shape restriction, so `?@fig-missing` was reported as an unresolved CITATION and an unresolved CROSSREF at once.
Nothing is scored falsely clean by that, which is why it reads as cosmetic;
the cost is that it names the wrong defect kind and sends the reader to the bibliography over a crossref problem.
The crossref prefixes now live in one constant that the crossref check matches and the citation check subtracts, since two copies of that list drift silently --- a prefix in one and missing from the other restores the double-report for exactly that type.
The subtraction keys on the prefix plus a hyphen rather than the whole key, so a bibtex key that merely begins with one (`?@defoe1990`) is still reported;
swallowing that would be a false CLEAN, the one direction this checker must not fail in.

**Suppressing noise by excluding a class can silence the defect itself.**
The obvious fix for the citation noise is to skip `class="citation"`.
That is where Quarto puts a literal `?@fig-x`, so the exclusion made the checker report a known-broken preview as clean.
Exclude the bibliography (`csl-entry`) instead.
A `tippy` exclusion for the hover popups was tried and removed: that markup is injected client-side, so it never appears in HTML fetched by curl or read from `_site/`, and the entry could not match anything.

- **Do:** check the rendered page for any change to a repo that publishes a site or book.
- **Do:** check the DEPLOYED preview, not only a local render, when the repo caches renders --- they can disagree.
- **Do:** grep the render for the exact text your diff added and removed, since that, and not the pattern scan, is what detects a stale build.
- **Do:** wait for a PR's preview to finish deploying before calling the PR ready for review or merge, and link the preview in that message.
  When the deploy is still running, say so and that the PR is ready once it lands (Ezra, 2026-11-23: "don't tell me a PR is ready for review when its preview isn't finished deploying").
  `hooks/no-ready-before-preview.py` refuses a reply that calls a named PR ready with no `pr-preview/pr-N` URL read, or fetched with `curl` and a 200 answer, since the last user turn and the last push.
- **Do:** before handing the user a merge line (`merge mcs 275`, `mwc lds 25`), run `python3 scripts/check-preview-deployed.py N -R OWNER/REPO` for each PR in it, in the same turn and after the last push.
  Give the line only on `PREVIEW DEPLOYED` or `PREVIEW EXEMPT` (no preview workflow, or its paths filter skips the diff).
  On `PREVIEW NOT DEPLOYED`, say the preview for this head is still deploying and set a wake (Ezra, 2026-12-09: "don't give me merge lines when the up-to-date preview build isn't deployed", [ai-config#6603](https://github.com/Morrison-Lab/ai-config/issues/6603)).
  A preview URL is not enough here: the sticky preview comment keeps its URL across pushes and never says which commit it shows.
  The script ties the head to the preview through the build run on the head's SHA, since a deploy run reports the default branch's SHA.
  `check-pr-fully-clean.py` runs the same check, so its `FULLY CLEAN` line also counts, and `hooks/no-ready-before-preview.py` refuses a merge line with neither stamp.
  A coordinator relaying a thread's merge line runs the script itself first, since the thread's stamp is not in the coordinator's transcript.
- **Do:** run the same script before you view a preview, not only before a merge line, and write the comment that says what you saw after you have looked at the picture.
  A finished build check is not a finished deploy: Pages can serve the previous build for several minutes after the build job passes.
  On [lds#4450](https://github.com/Morrison-Lab/lds/pull/4450#issuecomment-8251559425) (2026-12-31) the build had passed, and an agent posted that a figure was fixed on the preview before opening the screenshot, which still showed the old figure.
- **Do:** run a source-shape sweep as well as the render check when both exist, since each finds defects the other misses.
  A render sweep never sees a page the preview did not build.
- **Don't:** post "I viewed it on the preview" in the same command that takes the screenshot.
- **Don't:** treat a correct source diff as evidence the published page is correct.
- **Don't:** read a clean run of the pattern checker as evidence the page is current;
  it answers a different question.
- **Don't:** decide what a detector should match from the source you expect;
  render the broken case and match what the renderer actually emits.
- **Don't:** let a source pattern for a lead-in line followed by a list item fire when the line above is itself a list item;
  a list-marker sibling is the false positive (ai-config#3349).
