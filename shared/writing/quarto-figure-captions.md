# Quarto figure and table captions

Label and caption figures and tables with Quarto's div syntax, and open each caption with a sentence that says what the float shows.

psw holds the rules for a caption and for a figure's contents:

- [Captions are captions, not headings](https://morrison-lab.github.io/psw/chapters/paper-organization.html#captions-are-captions-not-headings):
  a numbered caption on every figure and table, made with the tool's caption feature.
- [Scientific figures](https://morrison-lab.github.io/psw/chapters/slides-posters-figures.html#sec-scientific-figures):
  self-contained captions, alt text, axis labels and ticks, a legend at the bottom, ggplot2 with a plotly version, and confidence intervals.
- [Describe what the reader sees in a caption](https://morrison-lab.github.io/psw/chapters/slides-posters-figures.html#sec-describe-what-is-visible):
  the wording of a caption's first sentence, and of the descriptions of several panels.

This file holds only what an agent needs in addition.

## Div syntax, not chunk options

In Quarto `.qmd` files, label and caption figures and tables with **div syntax**,
not chunk-option syntax.
Wrap the code chunk in a `::: {#fig-...}` / `::: {#tbl-...}` fenced div and put
the caption as the last line before the closing `:::`:

````
::: {#fig-stage-at-dx}

```{r}
#| label: stage-at-dx-fig
#| code-fold: true

plot_stage_at_dx(pt_data)
```

Stage at diagnosis by screening frequency
:::
````

Do not use the chunk options `#| label: fig-...` / `#| fig-cap: "..."` for the
cross-reference id and caption.
The div id (`#fig-`/`#tbl-`) carries the cross-reference; the chunk `label` stays
a plain code label.
This keeps figures consistent with tables, which already use div syntax.

For where floats go in a journal-submission manuscript,
the page breaks around them,
and keeping each caption on its float's page,
see [`manuscript-float-layout`](manuscript-float-layout.md).

## Figure defaults in notes

These come from Ezra's reviews of the lab's notes repositories (2026-10-14 to 2026-10-15).

- **Set the legend position in code.**
  Use `theme(legend.position = "bottom")` in ggplot2 and `legend = list(orientation = "h", y = -0.2)` in plotly.
  Keep an inside or right legend only with a stated reason.
- **Put the alt text in the figure div.**
  Write `::: {#fig-x fig-alt="..."}` around the chunk, with the caption as the last paragraph, instead of the `fig-cap` and `fig-alt` chunk options.
  A caption paragraph can hold inline R, so its numbers stay computed.
  An attribute value cannot, so keep computed numbers out of the alt text.
  Break a long `fig-alt` over lines, one sentence per line.
- **Make one ggplot2 figure per subfile**, and let `plotly::ggplotly()` supply the interactive HTML version.
  Use plotly directly only for 3D.
  Add a package to the render workflows' `r-packages` in its own PR before a page relies on it.
- **Word a caption for the reader who sees only the float.**
  gha `check-self-contained-captions` checks only that the opening sentence is more than a pointer to an example or section ([gha#1241](https://github.com/Morrison-Lab/gha/pull/1241)).
  Whether that sentence describes something the reader can see is yours to check, with the test in the psw section above.
  Link each cross-reference or hyperlink target once per caption, as psw's
  [Define and link every technical term](https://morrison-lab.github.io/psw/chapters/referring-to-terms.html#define-and-link-every-technical-term-at-its-first-use-in-each-div) asks for terms.
- **Format axis ticks** as [`axis-tick-labels`](axis-tick-labels.md) shows for each tool.
- **Print no warning or message under a figure chunk** (Ezra, 2026-10-26): name `method` and `formula` in `geom_smooth()` and `bins`, `binwidth` or `breaks` in `geom_histogram()` ([`no-code-messages`](no-code-messages.md)).
