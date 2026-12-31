# Quarto site authoring and rendering

Quarto **site** gotchas --- project configuration, build, layout, crossrefs,
and the render toolchain.

Split out of [`r-quarto.md`](r-quarto.md) at the 1200-line memory-file gate,
following the same pattern as [`r-cloud-sessions.md`](r-cloud-sessions.md).
R-toolchain material (renv, the linters, R-package CI gates, testthat) stays
there; anything about how a Quarto site is configured or rendered belongs
here.

## Quarto HTML sites (build & layout gotchas)
Hit while adding a mobile within-chapter TOC to `d-morrison/rme` (#929); apply to
any Quarto website (rme, psw, qwt, …).
- **Quarto's freeze cache does not detect changes in included subfiles (`_subfiles/`).**
  Quarto's freeze mechanism (`freeze: auto` or `freeze: true`) checks whether the including document's source file changed,
  but does not track files transcluded via `{{< include ... >}}`
  (quarto-dev/quarto-cli#6793).
  When only subfiles under `_subfiles/` change,
  Quarto treats the parent document as unchanged and restores the cached computation output from `_freeze`,
  leaving deployed previews stale despite a verifiably correct source diff.
  In repositories with frozen builds (such as `rme` and `lds`),
  editing subfiles requires clearing the local freeze cache (`rm -rf _freeze`) before rendering,
  or applying the repository's `clear freezer` PR label so CI invalidates the cache
  (3rd occurrence, 2026-09-30 on `Morrison-Lab/lds` #276;
  prior: `d-morrison/rme` #1134 and #1138, 2026-09-07).
  Where CI builds with gha's preview and publish workflows, a subfile edit no longer needs the label:
  [`prune-stale-freeze.py`](https://github.com/Morrison-Lab/gha/blob/main/preview/prune-stale-freeze.py) drops the stored results of each page that includes a changed file,
  or that names a changed file anywhere in its source.
- **A file that a page depends on but never names, such as `.Rprofile`, does not make gha's builds run the page again.**
  An alt-text hook added to `lds`'s `.Rprofile` left four pages with their old alt text in the preview
  ([lds#4411](https://github.com/Morrison-Lab/lds/pull/4411), 2026-12-30).
  - **Do:** name the file in an HTML comment on each page it changes, since the script counts a mention in a comment
    (tested on a throwaway clone for [lds#4416](https://github.com/Morrison-Lab/lds/pull/4416)).
  - **Don't:** list it under `resources:`, which would also copy it into the published site.
- **Single-file `quarto render <file>.qmd` serves cached compiled theme CSS.**
  Edits to `custom.scss` / theme SCSS may NOT appear in the output — Quarto reuses
  the cached sass bundle.
The tell: the
  `_site/site_libs/bootstrap/bootstrap-*.min.css` content hash stays identical
  across renders.
Force a recompile by clearing the sass cache and the stale libs
  first: `rm -rf ~/.cache/quarto/sass _site/site_libs`, then re-render. (A
  "verified" CSS rule was actually stale until I cleared this.)
- **The within-chapter "On this page" TOC is hidden on mobile with no built-in
  replacement.**
Quarto's bootstrap hides `#quarto-margin-sidebar` below the `md`
  breakpoint (`@media (max-width: 767.98px)` in `_bootstrap-rules.scss`).
There is
  no `toc:` option to re-enable it; the `quarto-toc-toggle` "convert TOC to a
  floating menu" in `quarto.js` is an overlap-avoidance feature for wide screens,
  not a mobile feature (on a phone the margin sidebar is already `display:none`,
  so it never fires).
- **A cloned within-chapter TOC must NOT carry `role="doc-toc"`.**
Quarto's mobile
  CSS includes a bare `nav[role=doc-toc] { display: none }` (inside the `md` media
  query), so any clone with that role stays hidden even when you mean to show it.
  Use a plain `<nav aria-label="…">` instead.
- **Navbar headroom = reveal-on-scroll-up.**
Quarto attaches Headroom to
  `#quarto-header`; on scroll it toggles `sidebar-unpinned` on the header AND on
  every `.sidebar` / `.headroom-target` element (see `quarto-nav.js`).
To make a
  custom element hide-on-scroll-down / reappear-on-scroll-up in step with the
  navbar, place it inside `#quarto-header` (it inherits the header's transform) or
  give it `.headroom-target`. (Used to put a "Contents" TOC button in the navbar.)
- **`quarto render` auto-modifies `.gitignore`.**
On first render, Quarto appends
  `/.quarto/` and `**/*.quarto_ipynb` to `.gitignore`.
If `.quarto/` is already
  present, `/.quarto/` is redundant (the unanchored form already covers the root).
  Remove `/.quarto/` only when `.quarto/` is already present; keep `**/*.quarto_ipynb`.
- **Proof-like divs (`proof`, `remark`, `solution`) emit `.proof-title`, not `.theorem-title`, with trailing whitespace inside the span.**
  Quarto's `theorem.lua` outputs `<span class="theorem-title">` followed by a sibling `pandoc.Space()`,
  leaving the title span with no trailing whitespace.
  In contrast, `proof.lua` puts `pandoc.Str(". ")` inside `<span class="proof-title">` and immediately follows with the body text without leading whitespace.
  Any client-side anchor relocation (such as `div-anchors.js`) must query `.proof-title` alongside `.theorem-title`,
  trim trailing whitespace from the title's last text node before appending the non-breaking separator (`\u00A0`) and anchor link,
  and insert a separating space before subsequent sibling nodes to prevent anchor and body text from colliding
  (1st occurrence, 2026-10-06 on `Morrison-Lab/qwt` #160).
- **Manuscript projects do NOT support `repo-url` / `repo-actions` natively.**
  `book` and `website` inherit `base-website` schema (which includes these keys);
  `manuscript-schema` is `closed: true` with no `super`, so the keys are silently
  ignored even when placed under `website:` or `format: html:` in `_quarto.yml`.
  Workaround: a Lua filter that reads those keys from metadata and injects the links
  via inline JS — see `Morrison-Lab/qmt/_repo-links.lua` for a full implementation.
  Upstream issue: quarto-dev/quarto-cli#14627.
- **In Quarto Lua filters, use `quarto.doc.input_file` (not `PANDOC_STATE.input_files[1]`)
  to get the real source path.**
Quarto preprocesses `.qmd` files into temp files before
  passing them to Pandoc; `PANDOC_STATE.input_files[1]` gives the temp path, not the
  original `.qmd`.
`quarto.doc.input_file` reads the `quarto-source` param and returns
  the real path.
To compute the repo-relative path: strip `os.getenv("QUARTO_PROJECT_DIR")`
  from the front (`abs_input:sub(#project_root + 2)`). (Learned while writing `_repo-links.lua`
  for Morrison-Lab/qmt.)
- **A plain project-wide `quarto render` (no `--to`) DOES render every format a
  document's own front matter lists** — even formats the project's `_quarto.yml`
  doesn't configure.
Verified from a clean state (`rm -rf _site .quarto` first,
  no priming single-file renders) on `d-morrison/macros`: `_quarto.yml` there
  configures only `format: html:`, yet a bare `quarto render` still produced
  `.pdf`, `.docx`, and reveal.js `.html` output for every doc whose own front
  matter lists those formats — the project config sets the *default* for docs
  with no local `format:` override, it doesn't cap docs that declare their own.
  So a CI step that just runs `quarto render` **likely already exercises** the
  PDF/other-format renders a `CONTRIBUTING.md` separately documents as
  `quarto render <doc>.qmd --to pdf` — don't assume a bare project render is
  HTML-only without checking. (Corrected in ai-config#408 after re-verifying
  from a clean state; the empirical result contradicted both an earlier claim
  logged here and a reviewer's proposed replacement.)
The durable lesson
  survives: don't write "CI covers this" in a PR description from assumption —
  verify what CI *actually* does before asserting either that it does or
  doesn't cover a given check.
- **Custom Quarto shortcode Lua files belong under YAML `shortcodes:`, not
  `filters:`.**
A Lua file that returns a shortcode table (for example
  `return { ['slidebreak'] = slidebreak }`) does **not** register that
  shortcode when listed under `filters:`; Quarto treats it as a Pandoc filter,
  leaves `{{< slidebreak >}}` literal in rendered HTML, and warns
  `Shortcode 'slidebreak' not found`.
Put the path under front-matter or
  project metadata `shortcodes:` instead (e.g.
  `shortcodes: [../_extensions/d-morrison/slidebreak/slidebreak.lua]`), even
  when the file lives inside `_extensions/`. (Observed directly in
  UCD-SERG/serocalculator, 2026-07-22: switching the same Lua path from
  `filters:` to `shortcodes:` made the shortcode render and removed the
  warning in a standalone `quarto render` smoke test.)
- **A Lua file under `_extensions/` does not show that the site runs it.**
  A site runs a filter only when a `filters:` list names it, by path or through an extension that contributes it.
  A lab callout class also needs its entry in the `custom-callout:` block:
  `coatless-quarto/custom-callout` makes the box, and qwx's `watch-callouts.lua` only makes it foldable and anchored.
  On 2026-12-30 rme vendored `watch-callouts.lua` but did not list it, and its `custom-callout:` block had no `reading:` entry,
  so a `::: {.reading}` note there got no box, with no error.
  sds has both.
  - **Do:** before using a div class, check the `filters:` lists (in `_quarto*.yml`, `_metadata.yml`, front matter,
    and the `_extension.yml` of each listed extension) and, for a callout class, the `custom-callout:` block.
  - **Don't:** infer support from a file's presence in `_extensions/`.
- **Large site renders crash Deno's default 8 GB V8 heap — deterministically,
  not flakily.**
Quarto's launcher script hardcodes
  `--max-old-space-size=8192,--max-heap-size=8192` and *prepends* those
  defaults before any user-supplied `$QUARTO_DENO_V8_OPTIONS` inside one
  `--v8-flags=` argument; V8 lets the last occurrence of a flag win, so
  setting `QUARTO_DENO_V8_OPTIONS=--max-old-space-size=12288,--max-heap-size=12288`
  in the environment is the supported override.
The crash signature: all
  chapters render fine individually, then `Fatal JavaScript out of memory:
  Ineffective mark-compacts near heap limit` late in the ~35-40-file site
  render (cumulative heap, worst in finalization/search-indexing), exit code
  133 — SIGTRAP, not the SIGABRT (134) a classic `abort()` would give:
  V8's fatal-error handler dies on a trap instruction, and the launcher's
  own log line confirms it (`Trace/breakpoint trap (core dumped)` followed
  by `Process completed with exit code 133`, observed identically in both
  failing runs).
Reproducible on every re-run.
Fixed fleet-wide in gha#263 (the
  `preview`/`quarto-publish` composites export the 12 GB override; standard
  runners have 16 GB).
To validate a heap-flag change without a 20-minute
  render: run Quarto's own bundled deno
  (`/opt/quarto/bin/tools/x86_64/deno eval` with the launcher-composed flag
  string) against a >8 GB JS-heap allocation loop — crashes under the
  default string, survives with the override appended, minutes instead of
  hours. (rme #1040/#1042, 2026-07-17: four identical CI OOMs across two
  PRs; not a Quarto version change — v1.9.38 predated both green and red
  runs.)
- **`aliases:` is a per-format option, so a document-level one lets the LAST
  format win --- on a multi-format doc the redirect can point at the slides.**
  A `.qmd` rendering to both `html` and `revealjs` with a document-level
  `aliases:` generates a redirect stub aimed at the *revealjs* output, not the
  article.
  That is silently wrong rather than broken: the stub exists, the link
  resolves, and the reader lands on slides.
  Scope it under `format: html:` instead.
  Measured on quarto 1.9.36, the same doc rendered both ways, by reading the
  `var redirects` line the stub emits (it is a JS `window.location.replace`,
  not a `<meta http-equiv=refresh>` --- so grep for `var redirects`, not
  `url=`):

  | `aliases:` location | `var redirects` in the stub |
  |---|---|
  | document level | `{"":"doc-slides.html"}` |
  | under `format: html:` | `{"":"doc.html"}` |

  Also: the alias path resolves relative to the **document's** directory, not
  the site root --- `sub/doc.qmd` with `aliases: [old-name.html]` puts the stub
  at `_site/sub/old-name.html`.
- **Verify a redirect on a site build, not on a single-file render.**
  An alias stub is an artifact of the *site* build, so a local single-format
  `quarto render <file>.qmd` cannot surface a per-format bug in it at all ---
  there is only one format for the last one to win over.
  Rendering the multi-format collision locally also needs an `output-file:`
  rename on the second format before it will build at all: without one, both
  formats claim `doc.html` and the project render dies with a
  `rename ... No such file or directory` Deno stack trace rather than a
  readable message.
  Read the built stub out of the PR preview per `r-cloud-sessions.md`'s
  `pr-preview/pr-<N>/` recipe.
  (`UCD-SERG/serocalculator` #633/#635, 2026-08: shipped wrong and caught only
  on the deployed preview.)
- **`altdoc::render_docs()` builds the site locally, so a project-config
  artifact can be checked without waiting for CI.**
  `quarto render <file>.qmd` does not read `altdoc/quarto_website.yml`, so
  anything declared there --- project-level `filters:`, shortcodes, extensions
  staged under `altdoc/_extensions/`, the sidebar and navbar --- is simply
  absent from a single-file render.
  That makes a single-file render the wrong instrument for those, and it fails
  in the direction that reads as a defect in the document: a shortcode whose
  extension is registered project-wide comes out unresolved locally and
  resolves fine on the deployed site.
  Reach for `altdoc::render_docs()` before concluding the deployed preview is
  the only way to see a site-build artifact.
  It is slower than a single-file render, so keep using
  `quarto render <file>.qmd` for per-document work (chunk output, per-format
  `echo`, figures) where the project config is not involved.

## Phone-width overflow: a callout's flex body stretches to its widest child

A Quarto HTML page that scrolls sideways on a phone usually does not owe it to the wide element itself.
`.callout-body-container` is a flex item, and a flex item's default `min-width: auto` lets any wide child stretch it, so one wide display equation, code span or URL inside a theorem, definition or example callout widens the callout, and the callout widens the page.
Measured on `Morrison-Lab/pds` at 390px before `pds#18`: 7 of 9 pages overflowed, up to 1258px, and paragraphs of short text reported widths near 1000px because their callout had been stretched.

The fix is four rules in `styles.css` (`pds#18`, verbatim in `Morrison-Lab/qwt#144`):
`min-width: 0` on `.callout-body-container`;
display math as its own scroll box (`mjx-container[display="true"]` with `max-width: 100%`, `overflow-x: auto`, and `min-width: 0 !important`, because MathJax writes an inline `min-width` on numbered equations);
`overflow-wrap: break-word` on `main a`, which unlike `anywhere` leaves table column sizing alone;
and `display: block; overflow-x: auto` on `main table` below Bootstrap's `sm` breakpoint only, since on wider screens it shrinks full-width tables.

**Measure with MathJax rendered, or the widths are wrong.**
Unrendered TeX is long plain text, so a page can read as overflowing when it is not, or the reverse.
Whether `cdn.jsdelivr.net` is reachable depends on the environment's network policy:
it was blocked in an earlier cloud session, and reachable through the agent proxy on 2026-10-05 (curl 200, and MathJax loaded in Chromium once the proxy CA was trusted).
Check first with `curl -sS -o /dev/null -w '%{http_code}' https://cdn.jsdelivr.net/npm/mathjax@4/tex-chtml.js`.
Anything but 200 means blocked:
a policy block prints `000` with `CONNECT tunnel failed, response 403`, not a 403 status.
`en.wiktionary.org` was blocked this way on 2026-12-01, and WebFetch could not resolve it either.
To confirm a Wiktionary entry exists before citing it, as psw's naming-terms chapter requires,
run WebSearch with `allowed_domains: ["en.wiktionary.org"]` and look for the entry's own page in the results.
Only when it is blocked, install `mathjax@4` and `@mathjax/mathjax-newcm-font` from npm into the scratchpad, and have Playwright `route()` every `https://cdn.jsdelivr.net/npm/<pkg>@<ver>/<path>` request to the matching `node_modules/<pkg>/<path>`.
In a cloud (CCR) container, Chromium does not trust the agent proxy's CA by default:
`/root/.ccr/README.md` says the browser NSS store is set up, but on 2026-10-05 `~/.pki/nssdb` held no certificates and remote assets failed with `net::ERR_CERT_AUTHORITY_INVALID`.
Trusting the CA clears that error and lets the web fonts load (they also change widths).
Do not disable certificate verification instead.
To trust it:
`apt-get install -y libnss3-tools`, then `certutil -d sql:$HOME/.pki/nssdb -A -t "C,," -n ccr-agent-proxy -i /root/.ccr/agent-proxy-ca.crt`
(if the directory has no database files yet, run `certutil -d sql:$HOME/.pki/nssdb -N --empty-password` first).
Separately, launch Playwright Chromium with `proxy: {server: process.env.HTTPS_PROXY, bypass: '127.0.0.1,localhost'}` so its traffic reaches the agent proxy at all.
Keep serving the render over HTTP, as [`debugging.md`](debugging.md) says (`file://` blocks Quarto's `type=module` scripts),
but set `PLAYWRIGHT_DISABLE_FORCED_CHROMIUM_PROXIED_LOOPBACK=1` in the environment:
Playwright appends `<-loopback>` to Chromium's proxy bypass list,
so without the variable even `http://127.0.0.1` requests go to the proxy, which answers 405.
The `bypass` option alone does not override that.
(Measured 2026-10-05: 405 without the variable.
With it, 200, and MathJax and Quarto's scripts ran.)
Then wait on `MathJax.startup.promise` before reading `document.documentElement.scrollWidth`.

- **Do:** walk up from an overflowing leaf to the first ancestor wider than its parent.
  That ancestor names the cause.
- **Do:** check vertical clipping by glyph boxes (`mjx-c`, `mjx-mo`, `mjx-line`), not by `scrollHeight`, which counts the line box's invisible strut.
- **Don't:** report widths from a page whose `mjx-container` count is zero.

## Quarto crossref labels are PAGE-scoped, so an include fragment can only reference labels on its own including page

In a Quarto **website** project a `@sec-` (or `@fig-`, `@tbl-`) label resolves
only within the page that renders it.
A `{{< include >}}` fragment has no page of its own --- it is spliced into
whichever chapter transcludes it --- so it can reference a label defined in
that chapter, or in another fragment the *same* chapter includes, and nothing
else.
Reference a label defined in a different chapter and the render emits a
literal broken `?@sec-...` into the page rather than failing the build.

The consequence is a design constraint rather than a formatting nit: **a
shared fragment's crossrefs decide which chapter can transclude it.**
A fragment whose topic reads as belonging to chapter A, but which references
two labels defined in chapter B, belongs in B --- or has to stop referencing
them.
That question is settled before the fragment is placed, and re-placing it
later means rewriting its cross-references.

Two things make this easy to get wrong.
The failure is a **rendering** defect, not a build failure, so CI stays green
and the broken ref reaches the deployed page --- which is the same
green-CI-with-a-broken-artifact shape the `check-rendered-refs` skill exists
to sweep for, and the reason that skill greps rendered HTML for `?@` rather
than trusting the build.
And the label being referenced is perfectly real and perfectly defined, just
on another page, so grepping the source for its definition finds it and
suggests the reference is fine.

The same scoping is why such fragments are excluded from standalone rendering.
`Morrison-Lab/wai`'s `_quarto-website.yml:15-18` states it directly, as the
reason for its `- "!chapters/ai-tools/"` exclusion:

> `chapters/ai-tools/*.qmd` are `{{< include >}}` fragments transcluded by
> `chapters/*.qmd`, not standalone pages.
> Their `@sec-ai-*` crossrefs are only defined on the including page, so
> rendering them standalone also produces broken crossref warnings.

Note that comment establishes the **standalone-render** direction; the
cross-page direction above is the same page-scoping property met from the
other side, so a project carrying that exclusion has already conceded the
constraint this section describes.

- **Do:** before placing a shared fragment, list the labels it references and
  confirm every one is defined on the chapter that will include it.
- **Do:** check a rendered page for literal `?@` text after adding a fragment,
  since the build will not fail on one.
- **Don't:** infer a crossref resolves because `grep` finds its label
  somewhere in the project --- the question is which *page* defines it.
- **Don't:** choose the including chapter by topic alone when the fragment
  carries cross-references.

(`Morrison-Lab/wai#54`, 2026-08-09: a new PR-activity fragment read as
belonging to `pr-workflow-with-agents.qmd` by topic, but referenced
`@sec-ai-claude-cloud-env` and `@sec-ai-mcp-server-setup`, both defined in
`coding-agents.qmd`.
Including it from the PR-workflow chapter would have emitted two broken
`?@sec-` refs, so it was transcluded from `coding-agents.qmd` instead.)

## Place cross-repository concept anchors at the concept definition or heading, not downstream in worked examples

When establishing an anchor (such as `[]{#sec-...}`) representing a concept or section target for cross-repository links (such as linking from `lds` or `mlds` into `pds`):
- **Place the anchor at the start of the concept's definition or section heading** (e.g., immediately before `:::{#def-cind}` or the section heading).
- **Never place the anchor inside or immediately before a later worked example, remark, or subsection.**

Downstream examples or applications are not the concept definition interface.
An anchor named for a concept (`#sec-conditional-independence`) placed mid-section before a worked example causes incoming cross-repository links to scroll past the definition and introductory exposition, landing readers mid-chapter without context.

- **Do:** place concept-level anchors at the definition boundary (`[]{#sec-concept}` immediately before `:::{#def-concept}`) or directly at the section heading that introduces the topic.
- **Don't:** place a concept anchor immediately before a later worked example, calculation, or subsection.

([`Morrison-Lab/pds#43`](https://github.com/Morrison-Lab/pds/pull/43), 2026-09-29.)

## A project's `_quarto.yml` `format:` block is not the set of formats the project renders

Per-document front matter **overrides** the project-level `format:` key rather than adding to it, so a project declaring `format: html` alone can still render PDF, docx, and revealjs --- and will, on any document whose own front matter says so.

The consequence is a CI toolchain you cannot infer from the config file.
Dropping TinyTeX because `_quarto.yml` names only `html` is a change that passes every local check, passes review, and breaks the first publish after merge, on a document nobody opened.

This is [`verify-the-right-artifact`](../shared/workflow/verify-the-right-artifact.md)'s "a neighbour for the target" shape, and it is a comfortable one to fall into: `_quarto.yml` is the project's configuration, it is the file you would name if asked where a project's formats are declared, and reading it feels like checking rather than assuming.
The format set is a property of the **document population**, though, so only a sweep over the documents answers it.

```bash
shopt -s globstar   # bash: ** does not recurse without this, and it is off by default
for f in **/*.qmd; do
  # Print only the YAML front matter, terminated at its closing ---, so the
  # range cannot run on into body text that happens to start at column 0.
  fm=$(awk 'NR==1 && $0 == "---" {inside=1; next} inside && $0 == "---" {exit} inside' "$f")
  case "$fm" in *format:*) echo "== $f"; echo "$fm";; esac
done
```

Note what the toolchain question actually turns on: a `pdf:` anywhere in that sweep requires TinyTeX, and a `revealjs:` may require Chrome, regardless of what the project file says.

- **Do:** derive the rendered format set from every document's front matter before removing a toolchain from CI.
- **Do:** read a demo or example document as a likely format outlier --- it exists to exercise a format, which is exactly why its front matter differs from the project's.
- **Don't:** read the project-level `format:` block as the format set --- a per-document block replaces it.
- **Don't:** expect `freeze: auto` to remove the toolchain requirement --- freeze skips chunk *execution*, not the pandoc/LaTeX render, so a frozen PDF document still needs TinyTeX on the runner.

(Measured 2026-08-24 on `d-morrison/macros`, whose `_quarto.yml` declares `format: html` only while `demo-shortcode.qmd` and `demo-include-in-header.qmd` each declare their own `pdf:` and `revealjs:` blocks --- demonstrating the macros reaching the LaTeX preamble being the entire point of those two pages.
Caught in self-review on [macros#83](https://github.com/d-morrison/macros/pull/83) before the TinyTeX removal merged.)

## The project `format:` block reaches every document that declares no `format:` of its own

The section above is about which **formats** a project renders, and says the project block understates that set.
This is the other axis: which **documents** a given entry in that block reaches.
The answer is every document that declares no `format:` of its own, since the block is those documents' *default* --- so adding a format there to give **one** document a slide deck silently gives it to every such page in the site.
A document carrying its own `format:` block escapes it, which is the same override rule read from the other side, and is why the one page you meant to change may be the only page unaffected.

Both axes fall out of the single rule that section states --- per-document front matter *overrides* the project block rather than adding to it --- so the block understates the format set and overstates the document set at the same time.
What is surprising is the scope rather than the behaviour: the block does exactly what it is documented to do, and the edit was wider than the intent behind it.

The failure is the filename collision already recorded twice in this corpus, reached from the project side with no document edited at all.
Both formats claim `<stem>.html`, and the render dies rather than rendering something wrong.
The "Verify a redirect on a site build" bullet above carries the remedy: an explicit `output-file:` on the second format.
[`debugging.md`](debugging.md)'s "Reproduce heavy-tool project bugs minimally" carries a two-file, R-free reproducer for the same `safeMoveSync`/`renderProject` collision --- reach for that before rendering a real project twice.

Three things the new observation adds to those two records.

**The blast radius is the whole site, and the error names one page.**
Measured on Quarto 1.9.36 / macOS, a `revealjs:` block added under the top-level `format:` key of a website project:

```
ERROR: NotFound ... rename 'docs/design-decisions.html' -> '_site/docs/design-decisions.html'
```

The output directory was left missing `index.html`, `styles.css`, `search.json`, and `site_libs/`.
The page named is not the page the format was added for, and that mismatch is itself the tell that the scope is project-wide rather than per-document.
Don't read the named page as the first one rendered either, or as the last.
The name tracks a *colliding* document --- one inheriting both formats --- rather than render position.
Measured on Quarto 1.9.36 / macOS in a three-page project where `index.qmd` alone declares no `format:` of its own: the render reports `[1/3] docs/design-decisions.md`, `[2/3] index.qmd`, `[3/3] aaa.qmd`, and the error names `index.html`, which is neither first nor last.
Note what that discriminator does and does not settle.
With exactly one colliding document it rules out the name being the first or the last document rendered, which is the misreading worth ruling out.
It says nothing about which colliding document gets named when several collide, since only one could be named here;
render order may well decide that, and this case cannot tell you.
Which stage picks the reported path was not established, and is not needed: the name identifies a document that inherited the project's formats, which tells you the entry is reaching further than you intended.
Read it as the symptom rather than the site of the fix.
The remedy is in the project block and in the front matter of the document you meant to serve --- narrow the one, and give the other an explicit `output-file:` --- not in the page the error happens to name.

**A green CI check here was not weak evidence that the block was fine --- it was no evidence either way.**
Two runs on [ucdavis/hac.sap#9](https://github.com/ucdavis/hac.sap/pull/9) carried that top-level block: run `33432191485` (job `99619966191`) at `8c40c4db`, and run `33567826907` (job `100054940478`) at `e6d9e8a`.
Both `build` checks passed, and both render steps dump the same inputs: `FORMATS` empty, `RENDER_PROFILE` empty, `TINYTEX: false`, and `HAS_LABEL_PDF`, `HAS_LABEL_DOCX`, `HAS_LABEL_REVEALJS` all false.
Read `TINYTEX` as part of that input rather than the labels alone: the action's pdf branch fires on `TINYTEX = true` **or** `HAS_LABEL_PDF = true`, so a false label does not exclude pdf by itself.
On those inputs `Morrison-Lab/gha`'s `preview@v2` takes its no-formats branch, builds `FORMAT_LIST=("html")`, and issues one command: `quarto render . --to html --output-dir _site`.
The runner never echoes the resolved command line, so that reconstruction of the `quarto render` invocation is a derivation over the script text and the `env:` block the runner does print, rather than an observation of the command itself.
Within the project render that command produces one output per document, so no two formats can contend for `<stem>.html`, and the collision was impossible in that phase by construction.
Scope that to the project render deliberately: the same run renders `sap-template.qmd` twice more afterwards, through the `post-render` hook described below.
Those extra renders cannot collide either, for a different reason --- each carries an explicit `output-file:`, so they claim `sap-template-revealjs.html` and `sap-template.docx` rather than a name any other output wants.

**The later run's log reads like a multi-format render, and that is the trap.**
Run `33567826907` carries `Output created: _site/sap-template-revealjs.html` and `_site/sap-template.docx` next to `_site/index.html`, which looks like the project block's revealjs rendering cleanly.
Those two come from the project's `post-render: Rscript scripts/post-render.R`, which runs `quarto render sap-template.qmd --to revealjs` and the same to `docx`: two single-document renders of the one document whose front matter declares its own `format:` block, with an explicit `output-file:`.
The log's ordering settles that without needing any prior belief about the project render, since both lines fall after `Running script 'Rscript'` and before the project render's own `Output created: _site/index.html`.
By this section's own rule `sap-template.qmd` is precisely the document the project block does *not* reach, so those outputs are evidence about per-document front matter and say nothing about the project block.
The earlier run carries no such lines, because `scripts/post-render.R` did not exist at `8c40c4db`.

The reflex explanation is the version, and it is wrong: CI ran Quarto 1.10.18 on Linux against a local 1.9.36 on macOS, but installing 1.10.18 on macOS collides identically, so the version explains nothing.
The difference that mattered was the render command, sitting in the same log as the environment dump.
Reach for the command a check actually ran before reaching for its platform or its version.
[`metacognitive-monitoring.md`](../shared/workflow/metacognitive-monitoring.md) states the general form: a claim about cause owes an alternative you can name and reject.
Reading the deployed preview would not have rescued this either, which is worth knowing before reaching for the `pr-preview/pr-<N>/` recipe the bullet above cites.
Run `33567826907` wrote every page the project declares, so the preview had nothing partial to show;
a preview can only expose what the render command it came from actually built.

- **Do:** put a single document's extra format in that document's own front matter, with an explicit `output-file:`.
- **Do:** render the project locally before trusting CI on a `_quarto.yml` `format:` change.
- **Do:** read a green render check by asking which formats it rendered, and treat a single-format run as silent on any collision between formats.
- **Do:** check a project's `post-render` step before reading an output in the log as the project render's work.
- **Do:** compare the error's source path against the document the format was added for;
  a different path means the entry is reaching documents you did not intend.
- **Don't:** read a green render check as evidence the config is right without asking which formats it rendered.
- **Don't:** read an `Output created:` line as the project render's work before checking the project's `post-render` step.
- **Don't:** add a format to the top-level `format:` key for one document's benefit.
- **Don't:** read the page named in a `rename ... NotFound` as the one whose front matter you edited.
  It names a document that inherited the format, not the one you meant to give it to.

(Measured 2026-09-01 while reviewing a pull request on `ucdavis/hac.sap`, a Quarto website project: a `revealjs:` block added under the top-level `format:` key made `index.qmd` and `docs/design-decisions.md` each render to revealjs as well, colliding with their own HTML outputs.
Tracked as [ai-config#2984](https://github.com/Morrison-Lab/ai-config/issues/2984).)

## quarto-actions/setup with tinytex — two shared-runner failure signatures (win, 2026-07)

- **`ERROR: Unable to determine latest release for rstudio/tinytex-releases / 403 - Forbidden`**
  during "Set up Quarto": `quarto install tinytex`'s latest-release lookup is an
  unauthenticated GitHub API call, and shared runners intermittently rate-limit it.
  Fix: `env: GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}` (or `${{ github.token }}`) on the
  setup step.
gha's `preview` composite already does this;
`quarto-publish` gap filed
  as gha#270.
(Broke ucdavis/win's preview/publish repeatedly;
fixed in win PR #69.)
- **`renv::restore()` fails compiling `curl` ("libcurl was not found")** on
  current ubuntu runner images: the R build libs are no longer preinstalled, so any
  renv repo needs an explicit apt step.
Working set for a typical
  curl/openssl/xml2/gert/V8/igraph/ragg/textshaping lockfile:
  `libcurl4-openssl-dev libssl-dev libxml2-dev libgit2-dev libnode-dev libglpk-dev
  libfontconfig1-dev libfreetype6-dev libharfbuzz-dev libfribidi-dev libpng-dev
  libtiff5-dev libjpeg-dev` (gha's `preview` reusable workflow's default
  `apt-packages` list is the fuller reference).
  2nd occurrence, 2026-11-24, without renv: psw's `lint-changed-files` ran a bare
  `install.packages(c("lintr", "gh", ...))` on ubuntu-latest (26.04, resolute).
  Posit Package Manager had no resolute binary of curl 8.2.0, so curl built from
  source, failed on `curl/curl.h`, and `gh` would not load.
  Fixed by an apt step for `libcurl4-openssl-dev` before the install (psw#707).
  Any workflow that installs R packages, renv or not, needs the apt step.
  3rd occurrence, 2026-11-29, a different failure on the same image change:
  vds's `lint-project` and `lint-changed-files` (qwt-derived) loaded a cached noble
  binary of xml2, which failed with `libxml2.so.2: cannot open shared object file`.
  `setup-r` with `use-public-rspm: true` exports `RSPM` as the runner's own
  (resolute) binary repo but does not set `repos` for an `Rscript {0}` step.
  Fixed with `install.packages(..., repos = Sys.getenv("RSPM"))` (vds#41);
  dropping `repos` instead fails with "trying to use CRAN without setting a mirror".
  Third recurrence, so the fix belongs in the qwt template, not repo by repo.
- **lintr lints `{ojs}` chunks as R** and reports `unexpected '/'` on each
  `//|` option line: lintr skips only chunks whose engine knitr knows.
  Register the engine in `.lintr.R` with
  `knitr::knit_engines$set(ojs = function(options) NULL)`, as lds's `.lintr.R` does.
  vds lacked it until its first OJS page (vds#39, 2026-11-29);
  any qwt-derived repo adding an `{ojs}` chunk hits it.
- Diagnostic order matters: the TinyTeX 403 masks the renv gap — fixing the first
  failure surfaces the second on the next run, so read each new failed run's log
  fresh instead of assuming the prior diagnosis still applies.

## Rendering one format at a time prunes the OTHER formats' supporting files, `--no-clean` or not

A multi-format Quarto site (`html` + `revealjs` + `pdf`) can be rendered either as
one `quarto render` or as a sequence of `quarto render --to <fmt>`.
They are not equivalent, and the difference is silent.

`--no-clean` preserves other formats' **pages**, which is what its name suggests
and what makes the sequence look safe.
It does **not** preserve their **supporting files**: each render rewrites
`_site/site_libs/` for the format it is producing and removes the directories it
does not need.
So the last render wins, and every other format is served with no CSS and no
JavaScript while its pages sit there intact.

Measured 2026-09-15 on `Morrison-Lab/machine_learning_lecture_materials`
(Quarto 1.10.18), in both directions:

- `--to html` then `--to revealjs --no-clean` leaves `site_libs/bootstrap`,
  `quarto-nav`, `quarto-search` gone.
The website pages render as unstyled bullet lists.
- `--to revealjs` then `--to html --no-clean` leaves `site_libs/revealjs` gone.
All 21 slide decks are still written and every one fails with
  `ReferenceError: Reveal is not defined`.

**`--output-dir` does not change this**, which matters because that is the form
`Morrison-Lab/gha`'s composites use --- the second measurement above was taken
with `--output-dir _site` specifically to check.

**The fix is one bare `quarto render`**, which emits every declared format and
keeps all of their assets.
Splitting per format exists to reset the Deno heap between formats on a large
book (see the `QUARTO_DENO_V8_OPTIONS` note above); a site small enough not to
need that should not pay this cost.

**What makes it hard to catch:** the render exits 0, the pages exist, the page
count is right, and a source diff shows nothing.
Only a check over the rendered `_site/` that resolves `<link>` and `<script>`
hrefs finds it.
A page-existence check does not, and neither does opening the format that
happened to render last.

**`gha`'s `quarto-publish` composite runs the same pattern**, so this is not
only a preview-side concern: give its `formats` input a list and it renders the
first format plain and each later one with `--no-clean`, exactly as measured
above (`quarto-publish/action.yml`, the `else` branch of its render step).
Its own input description offers `'pdf docx revealjs html'` as the example.

**But the trigger is narrower than the mechanism**, and the counter-example is a
live production site.
`Morrison-Lab/rme` renders by hand, in its own `publish.yml` run block, the
sequence `--to pdf`, `--to docx --no-clean`, `--to revealjs --no-clean`,
`--to html --no-clean` --- the same shape that pruned `site_libs/revealjs` in
the measurement above.
Its published `gh-pages` nevertheless carries both `site_libs/bootstrap` and
`site_libs/revealjs/dist/reveal.js` (107,670 bytes, checked 2026-09-15), so
nothing was pruned there.
Why rme escapes it is not established --- candidate differences include the
explicit `--output-dir` and `--profile` flags the measurement used and rme's CI
does not, and the Quarto version.

**Three more outputs are lost the same way**, measured 2026-12-25 on itds (35 pages, Quarto 1.11.10):

- `sitemap.xml` holds only the last pass's pages.
  After `--to html` then `--to revealjs`, it listed 35 slide decks and no page.
- `llms.txt` is rewritten the same way, and listed no page after those two passes.
- Figures: after `--to revealjs` then `--to html`, the slides pointed at `<page>_files/figure-revealjs/`, which the html pass had removed.
  With html first, both formats share `figure-html/` and nothing is missing.

`gha`'s scripts put `site_libs` back, but not these ([gha#2875](https://github.com/Morrison-Lab/gha/issues/2875)).
A preview can live with a wrong site map, so list html first there.
A published site keeps the bare render, or uses `quarto-publish`'s `parallel-formats: true` with html first.
That input renders each format in its own job and keeps the html job's copy of a file that several formats write, such as the site map and `llms.txt`.
On itds, 2026-12-25, one render of the whole site ran out of its 12 GB heap ([itds#324](https://github.com/Morrison-Lab/itds/issues/324)).
With `parallel-formats` the publish took 9 minutes ([run](https://github.com/Morrison-Lab/itds/actions/runs/51834216202)),
and the live site map and `llms.txt` listed html pages only, as they should.

`quarto render --to html,revealjs` renders both in one pass and matched the bare render exactly,
but only because every itds page declares both formats, with its own `output-file` for the slides.
A page with no `format:` of its own fails with `Unknown format html,revealjs`,
and a page that declares only html fails when its slides take the same file name.

- **Do:** compare the site map and every figure path, as well as the pages, when you change how formats are split.
- **Don't:** take equal pages and an equal file list for an equal site.

So treat a per-format split as **suspect rather than broken**: check the rendered
output of the specific site rather than inferring from the command sequence, in
either direction.

- **Do:** render every format in one `quarto render`.
- **Do:** check rendered `<link>`/`<script>` targets resolve, not just that pages exist.
- **Don't:** read `--no-clean` as preserving anything beyond pages.
- **Don't:** assume a site is affected because it splits per format --- rme does
  and is not.
- **Don't:** assume one is safe because rme is --- the measurement above is real
  and was taken twice.

## `pandoc` loses LaTeX content on the way to Markdown, silently and selectively

Converting `.tex` sources to `.qmd` with `pandoc` exits 0 and produces
plausible Markdown while dropping content outright.
Measured 2026-09-15 converting `Morrison-Lab/machine_learning_lecture_materials`
(19 chapters), each of these on real sources:

- **`\begin{tikzpicture}` is dropped entirely**, emitting nothing whatever.
  Any empty element left behind is the surviving **wrapper**, not a
  placeholder for the diagram.
  Measured on pandoc 3.1.3: a bare `tikzpicture` produces no output at all, one
  inside `\begin{center}` leaves an empty `<div class="center">`, and one
  inside a `figure` leaves an empty `<figure>` **still carrying its caption**.
  That last case is the dangerous one, because a caption describing a diagram
  that is not there reads as a rendering glitch rather than as lost content.
  That was all 25 diagrams in the notes.
  Pre-render them to SVG instead (`pdflatex` with the `standalone` class, then
  `pdftocairo -svg`), which also frees the website build from needing a LaTeX
  toolchain at all.
- **A `{\color{c}X}` group loses its colour everywhere, and loses its *text*
  when a `\quad`, `\qquad`, or `\hfill` precedes it.**
  Measured on pandoc 3.1.3, and both halves matter separately.
  The colour goes in prose and in a `tabular` cell alike --- pandoc emits a
  bare `<span>` with no `style` --- whereas `\textcolor{c}{X}` keeps it in
  both, so the distinction is the **macro**, never the surrounding context.
  On top of that, a `\quad`, `\qquad`, or `\hfill` immediately before the group
  makes the group's text vanish outright;
  `\hspace{...}`, `\;` and `\,` do not, and plain text after a `\quad` survives.
  So the erasure needs the switch **and** one of those three spacing commands.
  In this conversion all four `{\color{red}Suspect: ...}` caveats in a results
  table followed a `\quad`, so all four vanished and four numbers the author had
  flagged as unreliable were published with nothing marking them.
  Rewrite to `\textcolor{c}{X}` before the pandoc pass, which fixes both halves
  at once.
- **The row before the second `\hline` is read as a header.**
  A table that rules *every* row has no header at all, so its first data row
  is promoted to a column heading.
  Strip the interior rules from a fully-ruled table first.
- **`colour!percent` is copied into `style` attributes**, where
  `background-color: green!30` is not valid CSS and the browser drops it.

**The selectivity is what makes the second one dangerous.**
Spot-checking a colour in prose confirms colour works, so the table case reads
as covered.
The general shape is worse than an ordinary lossy conversion: every one of
these is invisible in the rendered output unless you already know what the
source said, and a diff review cannot catch them when the conversion deletes
the `.tex` in the same change.
Diff a chapter's rendered text against the original PDF, or check the
conversion script's own counters, rather than reading the output for
plausibility.

- **Do:** pre-render TikZ, and repair colour groups and fully-ruled tables
  before pandoc sees them.
- **Do:** check the converted output against the original render, since
  comparing it against the `.tex` source is exactly what these losses survive.
- **Don't:** infer from a construct surviving in prose that it survives in a
  table.
- **Don't:** read a clean `pandoc` exit, or plausible-looking Markdown, as
  evidence nothing was lost.

## Math portable across one format is not portable across the others, and the two directions fail oppositely

Quarto typesets HTML math client-side with MathJax and PDF math with LaTeX, so
a multi-format project renders the same expression through two engines that
accept different commands.
**This applies to any repo rendering both HTML and PDF, `Morrison-Lab/rme`
included --- not only to a conversion.**

- **MathJax-only**, such as `\bbox`: renders on the website and **fails the
  PDF build loudly**.
- **LaTeX-only**, such as an xcolor `orange!80!black` mix: compiles into the
  PDF and is **silently dropped by the browser** --- the same
  xcolor-syntax-is-not-CSS failure the section above records for `style`
  attributes, reaching math this time rather than a table cell.
- `\boxed` works in both, and is the portable choice where either would do.

**The asymmetry is the whole point.**
The first direction turns a build red and gets fixed within the hour.
The second ships a website missing emphasis the author wrote, with nothing red
anywhere --- so the failure that survives is the one no instrument reports.

A third case belongs here because it looks like neither: **a blank line inside
a `$$...$$` block** is legal in a LaTeX source and tolerated by MathJax, and is
fatal to the PDF render (`\begin{aligned} allowed only in math mode`).

Because MathJax fails silently at build time, a malformed expression is
invisible to the render.
Check the equations in a browser --- a headless pass over the built site
counting `mjx-container` elements against `mjx-merror` ones is the instrument,
and is what `.github/workflows/check-equation-renders.yml` automates in the
consuming repos.

- **Do:** prefer a construct both engines accept, and check a new one in both
  outputs.
- **Do:** run the equation check over the rendered site rather than reading
  the source.
- **Don't:** read a green PDF build as evidence the website shows the same
  thing --- that is the direction that fails silently.

A fourth case is a macro whose body ends in a subscript or superscript:
`\def\foo{\eigval_{\max}}` used as `\foo_i` gives MathJax's "Double subscript"
error, because the second `_` attaches to the same atom.

- **Do:** brace the body, `\def\foo{{\eigval_{\max}}}`, so the macro is one atom
  (the same fix as `{\paren{#1}}^{-1}` in `Morrison-Lab/macros`).
- **Don't:** leave a macro body as a bare `base_sub` or `base^sup` and then
  subscript the macro (seen in [Morrison-Lab/lds#1534](https://github.com/Morrison-Lab/lds/pull/1534), 2026-10-29).

(Both measured 2026-09-15 on
[machine_learning_lecture_materials#2](https://github.com/Morrison-Lab/machine_learning_lecture_materials/pull/2);
tracked as [ai-config#3717](https://github.com/Morrison-Lab/ai-config/issues/3717).)

## A green build does not show that the PDF and Word outputs are right

On a site whose pages also render PDF and DOCX, the CI build check can pass
while those outputs are wrong in ways nothing reports.
Measured on `Morrison-Lab/psw` (2026-10-27):

- **PDF:** LuaLaTeX printed a blank for each character Latin Modern lacks,
  such as the ❌/✅ markers on example lines, and the build still succeeded
  ([psw#387](https://github.com/Morrison-Lab/psw/issues/387); fixed in [psw#389](https://github.com/Morrison-Lab/psw/pull/389)
  with `\tracinglostchars=3` and a `newunicodechar` map).
- **DOCX:** the shared math macros came through unexpanded,
  because Word output has no MathJax or LaTeX preamble to define them
  (fixed in [psw#390](https://github.com/Morrison-Lab/psw/pull/390) with a Lua filter).

So check those outputs yourself:

- **Do:** before merging a content change on such a site, download the changed page's PDF and DOCX
  from the PR preview on `gh-pages`
  (see [`read-published-html-from-gh-pages`](../shared/workflow/read-published-html-from-gh-pages.md))
  and open them.
- **Do:** make a lost glyph fail the PDF build (`\tracinglostchars=3`)
  so the next one turns CI red.
- **Don't:** read a green `build` check as evidence the non-HTML outputs are correct.

## `Rscript pipe is being closed (os error 232)` from Quarto means read the full log for the missing-package message

`quarto render` shells out to an `Rscript` it resolves itself, and when that
`Rscript` belongs to an R installation whose library lacks a package the
render needs (`knitr`, `rmarkdown`), Quarto's own top-level error is

```
Error executing Rscript: The pipe is being closed (os error 232)
```

That line names the symptom (the child process's stdout pipe closed because
Rscript exited early) rather than the cause, and reads like an OS-level or
IPC fault --- nothing in it mentions a package.
The actual reason is in the block Quarto prints right after that line:
an `R installation:` summary listing `knitr: (None)` and `rmarkdown: (None)`,
then `The knitr package is not available in this R installation.`

On a machine with more than one R installation, Quarto's own R discovery can
resolve an `Rscript` whose library was never set up for this project ---
independent of whichever R version `Rscript` on `PATH` would report.
`QUARTO_R` overrides that resolution.
Quarto's documentation gives it as the R installation's `bin` directory;
pointing it at the `Rscript.exe` inside that directory also worked on
2026-09-28, with Quarto 1.x on Windows.
Use the directory form, since it is the documented one.

- **Do:** read the full render log past Quarto's own `Error executing
  Rscript: ...` line rather than debugging the pipe/OS-error message itself
  --- the real cause is the R error underneath it.
- **Do:** set `QUARTO_R` to the right R installation's `bin` directory when
  a machine has more than one R and Quarto resolves the wrong one.
- **Don't:** read "pipe is being closed (os error 232)" as an environment or
  IPC problem to work around --- it is Quarto's generic wrapper for "the R
  child process exited," and the specific reason is the missing-package
  report printed right after it.

(Measured 2026-09-28 on a Windows machine with multiple R installations,
working in `Morrison-Lab/mln`; the local, machine-specific `QUARTO_R` path
and R-version details live in that machine's own Claude Code project memory,
not here, since they are not reusable across machines.)

## Unnumbered sections bind Quarto PDF theorem counters to 0 (`\thesection` is 0)

When `number-sections: false` is used in Quarto PDF output, Quarto's default LaTeX template defines theorem and exercise environments using `[section]` (e.g. `\newtheorem{exercise}{Exercise}[section]`).
Because unnumbered sections do not advance the LaTeX `section` counter (`\c@section`), `\thesection` remains 0.
This causes environments to render as "Exercise 0.1", "Exercise 0.2", etc., and reset to 0.1 at each subsequent section heading rather than numbering consecutively across the document.

The systemic remedy is unbinding the theorem counters from `section` via `format.pdf.include-in-header`:

```latex
\makeatletter
\AtBeginDocument{%
  \@for\thm:=theorem,lemma,corollary,proposition,conjecture,definition,example,exercise,algorithm,refremark,refsolution\do{%
    \@ifundefined{c@\thm}{}{\counterwithout{\thm}{section}}%
  }%
}
\makeatother
```

- **Do:** unbind theorem counters (`\counterwithout{\thm}{section}`) when compiling PDF documents with unnumbered sections.
- **Don't:** settle for manual numbering or live with "Exercise 0.x" artifacts in unnumbered PDF handouts or worksheets.

## Multi-format Quarto websites and CI PDF rendering (avoiding 404 links and solution leaks)

In a Quarto website project configuring both `html` and `pdf` in `_quarto.yml`, Quarto generates sidebar links and download buttons from the HTML pages directly to the corresponding `.pdf` artifacts.
If CI renders only with `quarto render --to html`, the referenced PDF files are never built, leaving dead download links (404 errors) on the deployed site.

Furthermore, rendering PDF formats in multi-format publishing pipelines introduces leak vectors when student worksheets and instructor solutions share common source files or includes.

Systemic practices for multi-format Quarto CI:

1. **Enable TinyTeX in CI:** Configure `tinytex: true` in `quarto-dev/quarto-actions/setup` so the runner environment has a complete LaTeX engine available for PDF generation.
2. **Run bare `quarto render`:** Run a single project-wide `quarto render` without `--to html` so all configured formats (`html`, `pdf`) are built and supporting assets are preserved.
3. **Verify artifact existence and verify absence of solution leaks:** In CI validation steps, verify that expected PDF files exist in the publish directory and audit their text content using `pdftotext` (from `poppler-utils`) to confirm that private solution blocks or instructor materials have not leaked into public student outputs.

- **Do:** run bare `quarto render` with TinyTeX enabled in CI when `_quarto.yml` specifies multi-format outputs.
- **Do:** verify both PDF existence and absence of leaked solutions via `pdftotext` in CI checks.
- **Don't:** use `quarto render --to html` on a multi-format website where HTML pages link to downloadable PDFs.

## Notation macros in probability course sites: PMFs, PDFs, and events (`Morrison-Lab/pds`)

In `Morrison-Lab/pds` and related course sites, adhere to the strict macro-level notation distinctions:
- **PMF** (probability mass function for discrete variables): use `\P(...)` (e.g. `\P(x)`, `\P(x, y)`, `\P(d=1)`).
- **PDF** (probability density function for continuous variables): use `\p(...)` (e.g. `\p(x)`, `\p(y)`, `\p(x, y)`).
- **Event probability**: use `\Pr(...)` (e.g. `\Pr(X \in \mathbb{A})`).
- **Never use bare un-macroed italic `p(...)`** for PMFs or PDFs in `pds`.
Bare italic `p(x)` creates notation inconsistency across chapters and subfiles and bypasses repository macro definitions.

- **Do:** use `\P(...)` for discrete distributions and `\p(...)` for continuous densities.
- **Don't:** write un-macroed italic `p(x)` or `p(x, y)` when defining or evaluating PMFs or PDFs.

([`Morrison-Lab/pds#43`](https://github.com/Morrison-Lab/pds/pull/43), 2026-09-29.)

Two macro-collision gotchas to watch for in `macros.qmd` itself: matrix and vector shorthands like `\mA` and `\vw` are undefined and break LuaLaTeX during PDF compilation (use `\matr{A}` and `\vec{w}` / `\vecf{w}` instead), and `\vb` expands to Greek `\vec{\beta}` rather than Latin vector $b$ (use `\vec{b}`).

## A `@` crossref inside math (`\text{by @def-x}`) does not resolve

Quarto resolves crossrefs in Markdown text, and math is passed through to MathJax/KaTeX untouched.
So a justification written inside a display equation, such as `&= a + b && \text{by @def-cdev}`, renders the literal `@def-cdev` rather than a link, and the build raises no warning.
Put the justification in the prose around the equation, or in a plain-text `\text{}` naming the step, and keep the `@` crossref outside the `$$ ... $$`.

- **Do:** cite a definition or exercise in the sentence that introduces or follows the derivation.
- **Don't:** put `@def-...`, `@thm-...` or `@exr-...` inside `\text{}` in math and trust it to link.

([`Morrison-Lab/sds#54`](https://github.com/Morrison-Lab/sds/pull/54), 2026-10-05: caught on the rendered preview, not by the build.)

A Markdown link inside `\text{}` fails the same way: `\text{([Theorem](page.qmd#id))}` prints its brackets and URL as typed (measured 2026-12-24).

## A markdown link whose target is `@sec-...` is not a cross-reference; confirm a link form against the rendered HTML

Quarto resolves `@sec-foo` written as running text, and `[text](#sec-foo)` is a plain in-page anchor.
The hybrid `[text](@sec-foo)` is neither: Quarto leaves the href as the literal string `@sec-foo`, so the link is broken.
Measured 2026-10-10 on <https://ucd-serg.github.io/lab-manual/communication.html>, which renders `<a href="@sec-collab-dev">`.
The build does not fail, and the `?@` sweep in the `check-rendered-refs` skill does not match it, because nothing is unresolved from Quarto's point of view.
An automated reviewer and the lab manual's own `CLAUDE.md` both called the form valid, so agreement between a reviewer and a project doc is not evidence about what the renderer does.
Tracked in [UCD-SERG/lab-manual#553](https://github.com/UCD-SERG/lab-manual/issues/553).
No ai-config fragment recommends the form (grepped `shared/`, `memories/`, and `skills/` for a `](@` target on 2026-10-10).

- **Do:** write `@sec-foo` bare for a cross-reference, or `[text](#sec-foo)` for custom link text within one page, and grep the rendered HTML for `href="@` after adding either.
- **Do:** confirm a link form against the rendered HTML before recommending it in a review or writing it into a project doc.
- **Don't:** recommend `[text](@sec-...)` as a cross-reference, or accept it because a reviewer or a repo's `CLAUDE.md` says it is valid.

## Link stub chapters to the new site by explicit heading ids, not by Quarto's automatic ones

When chapters move to a new Quarto website and the old repo keeps stubs that link into the new site, a link such as `new-site/page.html#some-heading` relies on the id Quarto generates from the heading text.
Rewording the heading changes the id, and the link still loads the page, just not the section.
`lychee` checks that the page exists and does not check fragments, so the link check stays green.

- **Do:** give every heading a stub links to an explicit `{#sec-...}` id in the new site, and link to that id.
- **Don't:** link to an automatically generated heading id and rely on the link checker to notice when a rewording breaks it.

([`Morrison-Lab/psc#6`](https://github.com/Morrison-Lab/psc/issues/6), 2026-10-10: tracks adding the ids to the headings the lab-manual stubs link to.)

## Omitting `format:` from `_quarto.yml` in a profiled project invalidates every `.quarto/idx/` entry during link resolution

In Quarto 1.10.18 (`src/project/project-index.ts`),
`inputTargetIndex()` writes `.quarto/idx/<file>.qmd.json` with `projectFormats` set to the merged `context.config.format` keys
(for example `["html", "revealjs"]` when rendering under `--profile website` with `_quarto-website.yml`).
When `resolveProjectInputLinks()` resolves cross-chapter `.qmd` links during HTML rendering,
`readInputTargetIndex()` reads bare `_quarto.yml` via `projectConfigFile()` without merging the active `--profile` configuration,
and checks `isEqual(index.projectFormats, Object.keys(_quarto.yml.format))`.

When `_quarto.yml` omits `format:` and leaves format declarations to `_quarto-website.yml`,
`Object.keys(_quarto.yml.format)` is `[]`,
so `isEqual(["html", "revealjs"], [])` returns `false` (`missingReason: "formats"`).
Every cross-chapter `.qmd` link in `resolveProjectInputLinks()` (`src/project/types/website/website-utils.ts`) then misses the `.quarto/idx/` cache in `resolveInputTarget()` and re-runs `inputTargetIndex()`,
which executes a full markdown parse and Pandoc title/crossref render of the target chapter on every link reference.
On a book-scale website with dozens of cross-chapter links (`Morrison-Lab/lds`, 12 chapters and ~800 subfiles),
this multiplies into hundreds of repeated full-chapter parses per build,
exhausting the 12 GB V8 heap or hitting the 45-minute CI job timeout
([`Morrison-Lab/lds#1227`](https://github.com/Morrison-Lab/lds/pull/1227), [`Morrison-Lab/lds#1229`](https://github.com/Morrison-Lab/lds/issues/1229), 2026-10-20;
reducing full-site HTML + RevealJS render time from >45 minutes to 55 seconds once fixed).

A second defect in the same function compounds the miss when a pre-render script (such as `tools/skip-pdf-in-previews.py`) strips `pdf:` between passes:
`readInputTargetIndexIfStillCurrent()` caches the on-disk `.quarto/idx/<file>.qmd.json` object in the in-memory `inputTargetIndexCache` map *before* checking `isEqual(formats2, projFormats)`,
and `inputTargetIndex()` overwrites `.quarto/idx/<file>.qmd.json` on disk *without* updating `inputTargetIndexCache`.
If `.quarto/idx/` on disk still holds entries written before `pdf:` was stripped (`projectFormats: ["html", "revealjs", "pdf"]`),
the first `readInputTargetIndex()` call caches the 3-format entry in `inputTargetIndexCache`,
rejects it because `_quarto.yml` now has 2 formats,
re-indexes the file on disk with 2 formats,
and leaves the stale 3-format object in `inputTargetIndexCache` for every subsequent lookup in the same process.

- **Do:** declare matching top-level `format:` keys (`html: default`, `revealjs: default`, `pdf: default`) in `_quarto.yml` even when `_quarto-website.yml` supplies the per-format options,
  so `readInputTargetIndex()` sees the same format keys as `inputTargetIndex()`.
- **Do:** when a preview helper script (`skip-pdf-in-previews.py`) strips `pdf:` from `_quarto-website.yml`,
  strip `pdf:` from `_quarto.yml` too and delete `.quarto/idx/` so stale `projectFormats` entries do not poison `inputTargetIndexCache`.
- **Don't:** put `format:` keys only in a `--profile` file (`_quarto-website.yml`) while leaving `_quarto.yml` without a `format:` map.

## Tabset labels are real headings in PDF and Word output

Quarto turns each heading at a `.panel-tabset`'s first heading level into a tab in HTML.
For LaTeX and DOCX its tabset filter (`render_tabset_with_l4_headings` in `/opt/quarto/share/filters/main.lua`) emits each label as a `pandoc.Header`, capped at level 4 (read 2026-11-29 on [ai-config#6210](https://github.com/Morrison-Lab/ai-config/pull/6210)).
So a section shifted past its own tab labels changes the PDF handout's outline while the web page looks the same.

- **Do:** treat tab labels as headings in any check of a page's outline.
- **Don't:** skip them as HTML-only labels.

## `page-navigation` needs a sidebar, and a sidebar breaks navbar highlighting

Measured 2026-10-05 on Quarto 1.10.18 while adding sidebars to qwt, mds, rme and lbt ([ai-config#4307](https://github.com/Morrison-Lab/ai-config/issues/4307)):

- `website.page-navigation: true` does nothing without a `website.sidebar`.
- Once a sidebar exists, Quarto marks the first top-level navbar link whose address appears anywhere in the sidebar as active, on every page.
  With Home in both places, "Home" is highlighted everywhere.

Two settings avoid the wrong highlight:

- Leave Home out of the sidebar and make the other navbar items dropdowns.
  The home page then has no previous or next link.
- Include `page-navigation.html`, a script in the qwt template that sets the active link from the current page.

A script like that sets two things on two elements when a dropdown item matches the page.
The `active` class goes on the dropdown toggle, and `aria-current="page"` goes on the matching link itself.
It also clears `aria-current` from every other navbar link.

## Mute a control with a color, not with `opacity`

`opacity: 0.4` on qwt's page arrows faded the border and the icon to about 2.2:1 against the page, below the 3:1 that [WCAG 1.4.11](https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html) asks of a control ([ai-config#4307](https://github.com/Morrison-Lab/ai-config/issues/4307)).

- **Do:** use a muted color at full opacity, such as Bootstrap's `--bs-secondary-color`, which measured at least 5.2:1 in all four of the lab's themes.
- **Don't:** lower the opacity of a button, arrow or link to make it less prominent.

## A public repository's link to a private one fails its link check

A link from qwt's `CLAUDE.md` to a private Morrison-Lab repository returned a 404 to the lychee check ([ai-config#4307](https://github.com/Morrison-Lab/ai-config/issues/4307)).

- **Do:** name the private repository in plain text, and say that it is private.
- **Don't:** add the address to the link checker's exceptions.
