# Survey open course materials before writing course content

Before writing course content, survey what openly licensed material already exists for it,
read each work's license from the work itself,
and record what you found in the course's sources file (Ezra, 2026-12-17:
"should we make such surveys a standard part of our workflows for developing our course materials?").
This is the course-materials case of
[`dont-reinvent-wheel`](../principles/dont-reinvent-wheel.md):
a textbook chapter, a problem bank or a slide deck someone already released under an open license is a wheel.
It applies to every course and every notes repo, not only CSCI 201.

## When

- **Course setup**: before the first module of a new course or notes repo is written.
- **New module or chapter**: before writing a module, chapter or page whose topic no earlier survey covered.
- **Yearly refresh**: once a year per course, before the term starts, to catch new editions, new open texts and license changes.

## What to look for

- textbooks;
- other courses' sites and lecture notes;
- slide decks;
- problem banks and exercise sets;
- tools, such as proof assistants, autograders and visualizers;
- videos.

Search the lab's own repos first, then open textbook libraries (the Open Textbook Library, the American Institute of Mathematics' approved textbooks, OpenStax), course sites at other universities, and curated lists.
For a broad survey, use the `deep-research` skill.
Then read each useful work's own reading list: its bibliography, its "further reading" sections and its syllabus.
Consider each book or resource it recommends for our list too, and take it through the same license check ([ai-config#4273](https://github.com/Morrison-Lab/ai-config/issues/4273), Ezra).
One step out is enough; do not follow the reading lists of what you find there.
Read [`track-useful-resources`](track-useful-resources.md) for where each found resource is linked.

## Read the license from the work itself

Read the license on the work's own pages: its PDF front matter, its site footer or its repository's license file.
A catalog's summary is not a source: the Open Textbook Library listed Hammack's *Book of Proof* as CC BY-ND when the book says CC BY-NC-ND (checked 2026-12-04).
Follow a "free full text" link to the file itself before calling a work free:
CWI's link for *The Haskell Road* led to a sales page (2026-12-10).
Record the URL where you read the license.

Each work gets one outcome:

| License | Outcome |
| --- | --- |
| no license, all rights reserved, or any ND license | `link-only` |
| CC BY, CC BY-SA, CC BY-NC, CC BY-NC-SA, CC0, or a permissive code license | `adapt-public`, with visible attribution; an NC or SA item also carries its own license line |
| a license the rows above let you adapt, when the adapted item would reveal an answer to graded work | `adapt-private` (only in the private grading repo) |
| a copyleft code license, such as GPL or AGPL | as [`scout-peers`](../../skills/scout-peers/SKILL.md)' license gate decides; `link-only` when it says not to vendor |
| a license you cannot find or read | `link-only`, with `license` set to `none` and a note saying what was searched |
| not useful for this course | `skip` |

A NonCommercial license does not bar free public course notes ([CC BY-NC-SA 4.0, section 1(k)](https://creativecommons.org/licenses/by-nc-sa/4.0/legalcode.en)).
The constraint is that our notes' own prose is CC BY 4.0, and an adapted NC or SA item keeps its source's terms.
So each adapted NC or SA item gets its own credit and license line, such as "Adapted from *Title* by Author, CC BY-NC-SA 4.0", and CC BY stays the license of our own writing (Ezra, 2026-12-17).
Check the target repo's own license before choosing `adapt-public`, and name the item's license whenever it differs from the repo's.

A repository can hold more than one license file, and GitHub's license endpoint (`gh api repos/<owner>/<repo>/license`) reports only the one it detects.
csci201 keeps its MIT terms for code in `LICENSE` and its CC BY 4.0 terms for prose in `LICENSE.md`.
Two sessions read only the endpoint on 2026-12-17, saw MIT, and filed a mistaken issue each ([ai-config#6895](https://github.com/Morrison-Lab/ai-config/issues/6895)).

- **Do:** list the repository root and read every `LICENSE*` and `COPYING*` file before stating a repository's license, the target's included.
- **Don't:** treat `gh api repos/<owner>/<repo>/license` as the whole license.
Credit every adapted source visibly, per [`visible-attributions`](../writing/visible-attributions.md).

## Where results land

1. **`data/sources.csv`** in the notes repo (or the course-logistics repo, for course-wide works), one row per work.
   Columns:

   | column | meaning |
   | --- | --- |
   | `title` | the work's title |
   | `authors` | semicolon-separated authors |
   | `url` | the work's own landing page |
   | `kind` | `textbook`, `course-site`, `slides`, `problem-bank`, `tool`, `video` or `other` |
   | `license` | an SPDX id (`CC-BY-SA-4.0`), `none` or `all-rights-reserved` |
   | `license_source` | the URL where the license was read |
   | `checked` | the date the license was read, `YYYY-MM-DD` |
   | `outcome` | `link-only`, `adapt-private`, `adapt-public` or `skip` |
   | `covers` | semicolon-separated page paths, such as `chapters/sets.qmd`, that the work covers |
   | `notes` | anything else, such as a better edition |

   A survey that finds nothing for a page still adds a row, with `title` set to `none found` and `covers` naming the page, so a later session can tell "searched" from "never searched".
   The file is structured data, per AGENTS.md "Store structured data in structured formats".

2. **Links** on each covered page, placed per [`track-useful-resources`](track-useful-resources.md).
3. **PDFs** of openly licensed works go to the lab's private reading shelf (`Morrison-Lab/mlr`).
4. **A survey summary**, such as a published Artifact or doc, when the survey informs a decision Ezra makes (which textbook to assign, what to adapt).

The next step for an `adapt-*` work is Ezra's account skill `port-source-exercises` (listed as `anthropic-skills:port-source-exercises`, not a skill in this repo), which copies the source item by item before changing it.

## Enforcement

A deny hook cannot see whether a survey happened, since searching leaves no trace in a command.
The deny form is a CI check instead: it fails a PR that adds a new chapter page when `data/sources.csv` has no row whose `covers` names that page: gha's `check-sources-record` ([gha#2509](https://github.com/Morrison-Lab/gha/issues/2509), built in [gha#2511](https://github.com/Morrison-Lab/gha/pull/2511)).
gha's content-checks bundle runs it by default in every repo that calls the bundle, and no seeded file is needed:
a PR that adds a page fails unless a row covers that page, and the first such PR creates `data/sources.csv`.
A page split off from existing pages needs no row ([gha#2531](https://github.com/Morrison-Lab/gha/issues/2531)).
The check cannot tell whether the search was thorough, which stays the writer's job and the reviewer's.

## Worked example

CSCI 201 (WWU, Winter 2027):

- On 2026-12-04 a literature review read the licenses of eleven discrete math and functional programming texts from the works themselves, and found that a catalog had Hammack's license wrong.
  Its decisions put Levin, Lehman et al., Hammack and SICP on the syllabus, linked ND works only, and moved openly licensed PDFs to the reading shelf.
- On 2026-12-17 a second survey covered other universities' open discrete math course materials, which prompted this rule.

## Do and don't

- **Do:** survey before writing a new chapter, and add a `data/sources.csv` row for each work found, or one `none found` row.
- **Do:** read the license on the work's own page and record that URL.
- **Do:** check a textbook's bibliography and a course site's syllabus for works to add.
- **Do:** link an ND or unlicensed work as further reading.
- **Don't:** start writing a page from memory and look for sources afterward.
- **Don't:** take a license from a catalog, a search snippet or a "free full text" label.
- **Don't:** adapt an ND or unlicensed work, even in a private repo.
