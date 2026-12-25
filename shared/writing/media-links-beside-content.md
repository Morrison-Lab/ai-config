# Put media links beside the content they support

In lecture notes and other teaching pages, put each video or other external media link in a short note right after the exercise, figure or definition it supports.
Do not collect the links only in a "Videos" list at the end of the page.
A consolidated list may also appear, in addition to the notes, never instead of them.

A reader who has just worked a problem is ready to watch a video about it.
The same reader at the end of the page has to guess which link goes with which section, and often never reaches the list.

## How to apply

- Write one line per link, such as `*Video:* Weinberger derives the descent direction in [Lecture 3, from 3:09](https://example.org/video?t=189s) [@weinberger-lecture].` Use `*Media:*` for other external material, such as a podcast, an article or an interactive demo.
- Name the speaker and say what the video shows, in simple, literal wording.
- Link the exact start time when the video covers more than the topic.
  Put the time inside the title's link, not in a link of its own in parentheses at the end, which gha's `check-avoided-words` flags ([gha#1402](https://github.com/Morrison-Lab/gha/issues/1402)).
- Cite the source with a bracketed citation key after the link, such as `[@weinberger-lecture]`, so the source also appears in the references.
- A video that covers several sections goes after the first section it supports.
- Never put a link between an exercise and its solution.
- Link public sites freely, including course sites that host their own solutions.
  Students and their AI tools already know everything public, so leaving a public link out gains nothing (Ezra, 2026-10-02).
  Never link private repositories, such as ones that hold graded homework or exams.
- When a page has only an end-of-page list, move each link to the section it supports.
  The list may stay as a supplement.
  A link with no sensible home goes to an outtakes file, not the bin.

## Look up a video's title before writing about it

YouTube's oEmbed endpoint returns a video's title and channel without a login (checked 2026-12-24):

```bash
curl -sG https://www.youtube.com/oembed -d format=json --data-urlencode 'url=<video URL>'
```

`--data-urlencode` matters when the video's URL holds an `&`:
unencoded, a `watch?list=...&v=...` link returned the playlist's title instead of the video's.
The need came from an issue that held only a video link ([wai#244](https://github.com/Morrison-Lab/wai/issues/244)).

- **Do:** read the title there before naming a chapter, branch or commit after the video.
- **Don't:** infer a video's topic from a web search for its URL.

## Where each repository states it

- `Morrison-Lab/psw`: the prose rule, proposed for `chapters/paper-organization.qmd` as "Links to videos and other media" in [psw#83](https://github.com/Morrison-Lab/psw/pull/83) (still open as of 2026-10-03).
  Once it merges, the prose copy is canonical for wording.
  This fragment is the agent-facing copy.
- `Morrison-Lab/lds` (a private repository): [`AUTHORING.md`](https://github.com/Morrison-Lab/lds/blob/main/AUTHORING.md), "Put each video and other external media link beside the content it supports" (Ezra, 2026-10-02).
  It restates the rule in its own format: each video note goes in a `::: {.videos}` callout titled "Watch", and other material gets a `*Media:*` note.
  Follow that format in `lds`.

## Related

- [`hyperlink-liberally`](hyperlink-liberally.md): link referenced material.
- [`plain-prose`](plain-prose.md): wording of the note itself.
