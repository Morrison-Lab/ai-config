# Graph and display equation defaults

Defaults for analysis figures, visuals and display math: `ggplot2`, worded axes and plain-number ticks, a visual wherever one helps, one equation per display line, labelled display equations, and the shared semantic macros.

Follow pdv ([*Principles of Data Visualization*](https://morrison-lab.github.io/pdv/), named vds until 2026-12-07) for every figure, in any repo, as psw is followed for prose and psc for code (Ezra, 2026-12-01: "does cai include instructions to follow vds?").
Its [Interactive Figures](https://morrison-lab.github.io/pdv/chapters/interactive-figures.html) page holds the rules for interactive figures, among them fixed axes under a slider, controls between the rows of a multi-row figure ([pdv#43](https://github.com/Morrison-Lab/pdv/issues/43)), and controls that hide each layer and group ([pdv#45](https://github.com/Morrison-Lab/pdv/issues/45)).
Put a figure's legend below its plotting area by default, so the figure keeps its width on a phone;
the exceptions are direct labels, no groups to name, and an inset legend that covers no data
(Ezra, 2026-12-07; [Placing Legends](https://morrison-lab.github.io/pdv/chapters/legends.html), [pdv#48](https://github.com/Morrison-Lab/pdv/pull/48)).
`hooks/require-guide-rules.py` denies a figure edit until the session has read pdv's colors, interactive-figures and legends pages, and a code edit until it has read psc's coding-style and coding-practices rules.
psc's chapter `.qmd` files hold only include lines, so read the rendered page or the subfiles that cover the edit, not the chapter file ([ai-config#6825](https://github.com/Morrison-Lab/ai-config/issues/6825)).
When authoring analysis figures, prefer `ggplot2` over base graphics wherever the dependency is available or appropriate to add.
Title axes in words, not symbols; print ticks as plain numbers ([details](axis-tick-labels.md)).
Include 0 on every axis that shows a ratio variable (one with a true zero, such as a count, length, price or rate), whatever the mark, scatter plots included, in every tool and output format, slides and Word included
(Ezra, 2026-12-18, "include 0 for all ratio variables", [details](visuals-everywhere.md#axis-at-zero-in-every-format)).
One equation per display line unless a reason favors more;
one `=` per math line ([details](https://morrison-lab.github.io/psw/chapters/derivations.html#one-equals-sign-per-line)).
Include a visual wherever one helps a reader, in new work and in existing content you touch, as plotly where feasible with a static fallback.
Give every `#exm-` div a figure, or a `<!-- no-figure: reason -->` comment, unasked ([details](visuals-everywhere.md)).
Follow every `#def-` div with an example that has a figure, rather than relying on a figure in the definition, where only an optional schematic belongs (Ezra, 2026-12-01).
psw's [3D graphs](https://morrison-lab.github.io/psw/chapters/slides-posters-figures.html#sec-3d-graphs) section holds the rules for contour, level-set, and 3D surface plots.
One of them is easy to miss: a plot of one level set of a function of two variables, such as a decision boundary drawn among the inputs, needs a 3D plot of the function beside it that draws the plane at that level and the curve where it cuts the surface
(Ezra, 2026-12-11, on the lds hyperplane example;
[psw#813](https://github.com/Morrison-Lab/psw/pull/813)).
gha's `check-contour-3d` catches only contour calls: a level set drawn as a line or a boundary is a figure no text check can tell from any other line plot, so reviewers check it.
Draw a discrete distribution's CDF and quantile function as step functions that show their jumps:
one horizontal segment per flat piece, with no vertical connector, a closed dot at the end of a piece that holds the value and an open dot at the end that skips it
(Ezra, 2026-12-14, on the pmf, CDF and quantile figure in pds `random-variables`).
A CDF is right-continuous, so its closed dot is at the top of each jump;
a quantile function is left-continuous, so its closed dot is at the bottom.
Build the segments and dots from the same probabilities the figure's pmf uses, not from typed numbers, and make the caption and alt text say which end is closed.
`geom_step()`, `stat_ecdf()` and `line_shape = "hv"` draw the vertical connectors, so they are the tells.
The worked example is the coin-flip panels of the [pmf, CDF and quantile figure](https://morrison-lab.github.io/pds/random-variables.html#fig-pmf-cdf-quantile) in pds.
gha's [`check-cdf-steps`](https://morrison-lab.github.io/gha/reference/check-cdf-steps.html) warns on an added line that draws one that way,
when the call always draws a CDF or its chunk names a CDF or quantile function ([ai-config#6734](https://github.com/Morrison-Lab/ai-config/issues/6734)).
A step plot of something else, such as a survival curve, passes.
The check cannot see a CDF that the chunk never names, or whether the open and closed dots are right, so reviewers check those.

- **Do:** `geom_segment()` per flat piece, plus `geom_point(shape = 21, fill = "white")` for each open dot and `geom_point()` for each closed one.
- **Don't:** `geom_step()` through a discrete CDF, which joins the pieces with vertical lines and leaves the reader unable to tell which value a jump takes.

Label every display equation so it receives an equation number and a stable URL.
Write all LaTeX math, in any repo or format, with the shared semantic macros: [`use-math-macros`](../../skills/use-math-macros/SKILL.md).
An interactive figure keeps the reader's view when a slider or other control moves:
never reset its camera, rotation, zoom or pan on a redraw, in any figure or library
(Ezra, 2026-11-30, on the lds RSS bowls of [lds#3481](https://github.com/Morrison-Lab/lds/pull/3481)).
In plotly, set `uirevision` and read the live camera back before each redraw, or update the traces without re-creating the scene.
lds enforces its plotly 3D case with `tools/check_plotly_camera.py` ([lds#3487](https://github.com/Morrison-Lab/lds/issues/3487), [lds#3490](https://github.com/Morrison-Lab/lds/pull/3490));
other repos have no check, because a text check can see a fixed camera but not a view a library resets on its own.

These rules moved verbatim from `AGENTS.md`'s section of the same name (ai-config#5310), which keeps a one-sentence summary and links here.
