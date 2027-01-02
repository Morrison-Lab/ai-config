---
name: quarto-authoring
description: Quarto document authoring and markdown conversion.
user-invocable: true
allowed-tools:
  - Read
  - Edit
  - Write
  - Bash
metadata:
  author: Mickaël Canouil (@mcanouil)
  version: "1.4"
license: MIT
---

# Quarto Authoring

> This skill is based on Quarto CLI v1.9.36, released 2026-03-19.

## When to Use What

Task: Write a new Quarto document Use: Follow "QMD Essentials" below, then see specific reference files

Task: Add cross-references Use: [references/cross-references.md](references/cross-references.md)

Task: Configure code cells Use: [references/code-cells.md](references/code-cells.md)

Task: Add figures with captions Use: [references/figures.md](references/figures.md)

Task: Create tables Use: [references/tables.md](references/tables.md)

Task: Add citations and bibliography Use: [references/citations.md](references/citations.md)

Task: Add callout blocks Use: [references/callouts.md](references/callouts.md)

Task: Add diagrams (Mermaid, Graphviz) Use: [references/diagrams.md](references/diagrams.md)

Task: Control page layout Use: [references/layout.md](references/layout.md)

Task: Use shortcodes Use: [references/shortcodes.md](references/shortcodes.md)

Task: Add conditional content Use: [references/conditional-content.md](references/conditional-content.md)

Task: Use divs and spans Use: [references/divs-and-spans.md](references/divs-and-spans.md)

Task: Configure YAML front matter Use: [references/yaml-front-matter.md](references/yaml-front-matter.md)

Task: Find and use extensions Use: [references/extensions.md](references/extensions.md)

Task: Apply markdown linting rules Use: [references/markdown-linting.md](references/markdown-linting.md)

Task: Choose or configure a compute engine (knitr, jupyter, julia) Use: [references/engines.md](references/engines.md)

### Migration (only when converting an existing project)

Do NOT read these references when writing new Quarto documents.
Only read the one matching the source format when the user explicitly asks to convert or migrate an existing project.

- R Markdown (.Rmd) to Quarto: [references/conversion-rmarkdown.md](references/conversion-rmarkdown.md)
- bookdown project: [references/conversion-bookdown.md](references/conversion-bookdown.md)
- xaringan slides: [references/conversion-xaringan.md](references/conversion-xaringan.md)
- distill article: [references/conversion-distill.md](references/conversion-distill.md)
- blogdown site: [references/conversion-blogdown.md](references/conversion-blogdown.md)
- Jupyter notebook (.ipynb) to/from Quarto: [references/conversion-jupyter.md](references/conversion-jupyter.md)

## QMD Essentials

### Basic Document Structure

```markdown
---
title: "Document Title"
author: "Author Name"
date: today
format: html
---

Content goes here.
```

A Quarto document consists of two main parts:

1. **YAML Front Matter**: Metadata and configuration at the top, enclosed by `---`.
2. **Markdown Content**: Main body using standard markdown syntax.

### Divs and Spans

Divs use fenced syntax with three colons:

```markdown
::: {.class-name}
Content inside the div.
:::
```

Spans use bracketed syntax:

```markdown
This is [important text]{.highlight}.
```

Details: [references/divs-and-spans.md](references/divs-and-spans.md)

In a lab notes repository, ask [the reader's questions](../../shared/writing/notes-content-rules.md#ask-the-readers-questions-of-each-definition) of each definition div you add or edit, before you open the PR.
Ask [two questions](../../shared/writing/notes-content-rules.md#ask-two-questions-of-each-example) of each example div too.

### Code Cell Options Syntax

A code cell starts with triple backticks and a language identifier between curly braces.
Code cells are code blocks that can be executed to produce output.

Quarto uses the language's comment symbol + `|` for cell options.
Options use **dashes, not dots** (e.g., `fig-cap` not `fig.cap`).

- R, Python, Julia: `#|`
- Mermaid: `%%|`
- Graphviz/DOT: `//|`

````markdown
```{{language}}
#| label: fig-example
#| echo: false
#| fig-cap: "A scatter plot example."

# code that produces a figure
```
````

Set document-level defaults in YAML front matter:

```yaml
execute:
  echo: false
  warning: false
```

**Caching --- critical engine difference:** Only suggest `#| cache: true` for R code cells (knitr engine).
Never suggest it for other language cells --- it does not work and will be silently ignored.
The only correct approach is `execute: cache: true` in the top-level YAML front matter when using engines other than `knitr`.
Python/Jupyter requires `jupyter-cache` (`pip install jupyter-cache`):

```yaml
execute:
  cache: true
```

Details: [references/code-cells.md](references/code-cells.md)

### Cross-References

Labels must start with a type prefix.
Reference with `@`:

- Figure: `fig-` prefix, e.g., `#| label: fig-plot` → `@fig-plot`
- Table: `tbl-` prefix, e.g., `#| label: tbl-data` → `@tbl-data`
- Section: `sec-` prefix, e.g., `{#sec-intro}` → `@sec-intro`
- Equation: `eq-` prefix, e.g., `{#eq-model}` → `@eq-model`

````markdown
```{{language}}
#| label: fig-plot
#| fig-cap: "A caption for the plot."

# code that produces a figure
```

See @fig-plot for the results.
````

Details: [references/cross-references.md](references/cross-references.md)

### Callout Blocks

Five types: `note`, `warning`, `important`, `tip`, `caution`.

```markdown
::: {.callout-note}
This is a note callout.
:::

::: {.callout-warning}

## Custom Title

This is a warning with a custom title.

:::
```

Details: [references/callouts.md](references/callouts.md)

In the lab's repositories, every block with a type (definition, result, proof, example, exercise, warning, tip, note) goes in the matching div or callout, and a recurring kind with no matching type gets a custom one: [`shared/writing/quarto-divs-for-typed-content.md`](../../shared/writing/quarto-divs-for-typed-content.md).

### Figures

```markdown
![Caption text](image.png){#fig-name fig-alt="Alt text"}
```

Subfigures:

```markdown
::: {#fig-group layout-ncol=2}
![Sub caption 1](image1.png){#fig-sub1}

![Sub caption 2](image2.png){#fig-sub2}

Main caption for the group.
:::
```

Details: [references/figures.md](references/figures.md)

### Tables

```markdown
::: {#tbl-example}

| Column 1 | Column 2 |
| -------- | -------- |
| Data 1   | Data 2   |

Table caption.
:::
```

Details: [references/tables.md](references/tables.md)

### Citations

```markdown
According to @smith2020, the results show...
Multiple citations [@smith2020; @jones2021].
```

Configure in YAML:

```yaml
bibliography: references.bib
csl: apa.csl
```

Details: [references/citations.md](references/citations.md)

## Common Workflows

### Rendering and Previewing Documents

Run standard Quarto CLI commands to render, preview, and inspect documents:

```bash
# Render a single document to HTML or PDF
quarto render document.qmd --to html
quarto render document.qmd --to pdf

# Live preview in browser with automatic reload on save
quarto preview document.qmd

# Render the entire project or book
quarto render

# Check Quarto installation, dependencies, and environment
quarto check
```

Render several files in one call, files first and options last: `quarto render a.qmd b.qmd --to html`.
Each call starts Quarto again, which cost about 3 seconds of CPU a file in a grading check:
passing 172 files to one call cut that step from a 45-minute timeout to 3.6 minutes ([gha#2703](https://github.com/Morrison-Lab/gha/pull/2703)).
One bad file fails the whole call.

- **Do:** collect the files and make one call, with `--to` after them.
- **Don't:** loop `quarto render` over files, or put `--to html` before several files, as an `xargs` command tends to: Quarto 1.11.10 refuses it.

Open each new or changed interactive figure in a browser before you call the pull request ready, and turn a 3D one to several angles, straight above included: the static PDF version cannot stand in for it ([`check-the-renders`](../../shared/workflow/check-the-renders.md#view-each-interactive-figure-in-a-browser-from-several-angles)).
Before you look at a page on a pull request's preview, run `python3 scripts/check-preview-deployed.py N -R OWNER/REPO` from an ai-config checkout and go on only at `PREVIEW DEPLOYED`:
until then the address can still show the previous build.
Write what you saw only after you have looked at it.

Render every format of a website in one bare `quarto render`, or publish with gha's `parallel-formats: true` when that render runs out of memory.
Separate `--to <format>` passes, even with `--no-clean`, overwrite the site map and `llms.txt` and can remove the other formats' files.
See [`memories/quarto-sites.md`](../../memories/quarto-sites.md) before you split a site's formats.

### Creating an HTML Document

```yaml
title: "My Report"
author: "Your Name"
date: today
format:
  html:
    toc: true
    code-fold: true
    theme: cosmo
```

### Creating a PDF Document

```yaml
title: "My Report"
format:
  pdf:
    documentclass: article
    papersize: a4
```

### Creating a RevealJS Presentation

```markdown
---
title: "My Presentation"
format: revealjs
---

## First Slide

Content here.

## Second Slide

More content.
```

Aim to fit each slide on one screen, even when the deck sets `scrollable: true`, but do not force it
([quarto-revealjs-div-styling](../../shared/writing/quarto-revealjs-div-styling.md#aim-for-one-screen-per-slide-but-do-not-force-it)).
After adding content, look at each slide of the rendered deck.
Where one runs past the bottom, make a change only where it improves the slide in its own right:
a `{{< slidebreak >}}` at a natural seam, a figure that reads as well smaller or side by side (`layout-ncol=2`), or a long paragraph moved into a speaker-notes remark.
No fix comes first, and none is done only to make the slide fit (Ezra, 2026-12-19: "don't overdo it with breaking up long slides", and "don't overdo it with forcing slides into one screen by any means").
A slide break inside a div does nothing, so a figure that does not sit well beside its example's text gets a new example of its own, after a `{{< slidebreak >}}`.
When no change improves the slide, leave it long and say why on the PR.

### Setting Up a Quarto Project

Create `_quarto.yml` in the project root:

```yaml
project:
  type: website

website:
  title: "My Site"
  navbar:
    left:
      - href: index.qmd
        text: Home
      - href: about.qmd
        text: About

format:
  html:
    theme: cosmo
```

## Relationship to other skills

This skill covers general Quarto authoring and documents the upstream chunk-option syntax (`#| label: fig-...`, `#| fig-cap: "..."`) that Quarto itself supports for figure and table captions.
This repo overrides that convention for its own `.qmd` files: [`shared/writing/quarto-figure-captions.md`](../../shared/writing/quarto-figure-captions.md) requires div syntax (`::: {#fig-...}` / `::: {#tbl-...}`) instead, and that lab-specific rule takes precedence over the chunk-option examples in this skill's [`references/figures.md`](references/figures.md) and [`references/tables.md`](references/tables.md) whenever the document under edit belongs to this repo.

For a journal-submission manuscript, [`shared/writing/manuscript-float-layout.md`](../../shared/writing/manuscript-float-layout.md) sets where figures and tables go (after the main text and references, before the supplement), the page break before the supplement, and how captions must paginate and render.

LaTeX math in any document uses the shared semantic macros, not raw LaTeX, wherever a macro names the concept;
[`use-math-macros`](../use-math-macros/SKILL.md) is the procedure, including adding a macro when none fits.

## Resources

- [Quarto Documentation](https://quarto.org/docs/)
- [Quarto Guide](https://quarto.org/docs/guide/)
- [Quarto Extensions](https://quarto.org/docs/extensions/)
- [Community Extensions List](https://m.canouil.dev/quarto-extensions/)
