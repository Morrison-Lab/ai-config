# Put media links beside the content they support

In lecture notes and other teaching pages, put a link to a video or other external material in a short note beside the text it supports.
Only a link to material on the topic of the whole page goes in a Further reading section at the end of the page.
psw holds the rule: [Links to videos and other media](https://morrison-lab.github.io/psw/chapters/organizing-a-document.html#links-to-videos-and-other-media).
Read that section for where the note goes, what it says, what to do with an old end-of-page list of links, and which sites it may link.
This file holds only what an agent needs in addition.

Never list a Wikipedia article under Further reading or in a `.reading` div
(psw, [Cite Wikipedia, beside the primary source](https://morrison-lab.github.io/psw/chapters/citations-evidence.html#cite-wikipedia-beside-the-primary-source)).
gha's [`check-wikipedia-further-reading`](https://github.com/Morrison-Lab/gha/tree/main/check-wikipedia-further-reading) flags such list items on added lines.

## Format of the note

- Write the note as in `*Video:* Weinberger derives the descent direction in [Lecture 3, from 3:09](https://example.org/video?t=189s) [@weinberger-lecture].`
  Use `*Media:*` for other external material, such as a podcast, an article or an interactive demo.
- Put the start time inside the title's link, not in a link of its own in parentheses at the end, which gha's `check-avoided-words` flags ([gha#1402](https://github.com/Morrison-Lab/gha/issues/1402)).
- Cite the source with a bracketed citation key after the link, such as `[@weinberger-lecture]`, so the source also appears in the references.
- In `Morrison-Lab/lds` (a private repository), follow the format in [`AUTHORING.md`](https://github.com/Morrison-Lab/lds/blob/main/AUTHORING.md), "Put each video and other external media link beside the content it supports" (Ezra, 2026-10-02):
  each video note goes in a `::: {.videos}` callout titled "Watch", and other material gets a `*Media:*` note.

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

## Related

- [`hyperlink-liberally`](hyperlink-liberally.md): link referenced material.
- [`plain-prose`](plain-prose.md): wording of the note itself.
