# Visuals everywhere

Include a visual (graph, diagram, figure) wherever one helps a reader, in new work and in existing content (Ezra, 2026-10-14: "going forward, we want to include visuals (graphs, etc) everywhere relevant (including backfilling the existing content)").

Where a visual helps:

- the example after a definition that describes a shape or a relationship (a loss function, a decision boundary, a distribution);
- a worked example that fits a model to data (plot the data and the fit);
- a result whose statement a picture makes obvious (a bound, a convergence rate, a bias-variance tradeoff);
- a procedure with steps or a structure (a flowchart or a network diagram).

Draw graphs with plotly where feasible (Ezra, 2026-10-14: "use plotly graphs where feasible, including 3d graphs where relevant"):
an interactive widget on the website and slides, and a 3D plotly surface or scatter where a third dimension shows the idea, such as a risk surface over two parameters.
Keep a static fallback for PDF and Word, which cannot show a widget;
lds#642 (`chapters/_subfiles/big-ideas/_fig-risk-surface.qmd`) is the worked pattern: a plotly chunk for HTML output and a static image for the other formats.
Use plain `ggplot2` or an SVG only where plotly is not feasible, such as a diagram.

A visual follows these figure rules:

- figures that show estimates carry confidence intervals (error bars or ribbons);
- axis ticks are in the variable's original measurement scale and print plain numbers, not scientific notation ([details](axis-tick-labels.md));
- an axis is extended to show important reference values when they matter, such as the null value 1 for a ratio;
- every axis that shows a ratio variable includes zero, whatever the mark ([details](#axis-at-zero-in-every-format));
- every figure has alt text ([`alt-text`](../../skills/alt-text/SKILL.md)) and a numbered caption;
- the code chunk comments what it does and why;
- colors are colorblind-safe.

Every example gets one (Ezra, 2026-10-23, [psw rule](https://morrison-lab.github.io/psw/chapters/teaching-illustrations.html#show-each-idea-applied-and-in-a-figure)):
give each `#exm-` div a figure of its data, model or results in the same PR that writes or edits it, without being asked.
Put the figure in the div or in a `_fig` subfile it includes.
When there is nothing to plot, such as a single number, put `<!-- no-figure: reason -->` in the div.
A figure or example elsewhere that draws the same thing is not a reason: it shows the example could be drawn (Ezra, 2026-12-11, on lds `exm-hyperplane`, whose reason pointed at a later contour plot).
gha `check-exm-figures` fails such a reason ([gha#2422](https://github.com/Morrison-Lab/gha/pull/2422)), and `hooks/warn-example-without-figure.py` warns when one is written.

- **Do:** draw the example's own case in its div, even when a later figure on the page draws something related.
- **Don't:** write `<!-- no-figure: the level-set figure of this section draws the hyperplane -->`.

Each notes repo enforces this by calling the gha `check-exm-figures` workflow (warn-only, diff-scoped),
so an example without a figure is flagged at review once that repo's caller has merged.

Every definition is followed by an example with a figure (Ezra, 2026-12-01, [psw rule](https://morrison-lab.github.io/psw/chapters/defining-terms.html#guidelines-for-defining-terms)): put the figure in the first `#exm-` div after each `#def-` div, drawing that example's specific case, and keep the definition itself general.
A figure has to plot something specific, so a figure inside a definition narrows it to one case or is a vague schematic.
For a function of one or two inputs, the example graphs one specific function, in 2D or 3D.
A schematic of the general idea (a tangent line on a generic curve) may stay in a definition, but it is optional and never replaces the example's figure;
when nothing can be drawn, put `<!-- no-figure: reason -->` in the definition.
It replaces the 2026-11-10 rule to graph a function of one or two inputs inside its definition.
[Morrison-Lab/gha#2257](https://github.com/Morrison-Lab/gha/pull/2257) (in `v3` since 2026-12-01) adds the enforcement: a `definitions: all` input for `check-geometric-figures`, and an example-graph requirement in `check-function-graphs` for function definitions.

- **Do:** write the definition in general terms, then an example whose figure shows one instance.
- **Don't:** put a graph of one particular instance inside the definition, such as plotting $e^x$ in the definition of a Taylor polynomial.

Backfilling existing content (an explicit ask, so an exception to [`no-sweeps-by-default`](../workflow/no-sweeps-by-default.md);
other rules are not backfilled unless Ezra says to):

1. Audit the chapters for definitions, examples and results that lack a visual, and save the audit list where other sessions can find it.
2. Open one PR per chapter with the figures, so each is reviewable alone.
3. Check the open PRs and issues first, so a figure another PR is adding is not duplicated.

- **Do:** ask of every definition, example and result whether a picture would help, and draw it in the same PR.
- **Don't:** leave a visual for a later pass, or add a decorative figure that shows nothing the text does not.

The human-facing version is in the psw chapter [Slides, posters, and figures](https://morrison-lab.github.io/psw/chapters/slides-posters-figures.html#sec-scientific-figures).

## Axis at zero in every format

The figure rules apply to every figure in every output format: a Quarto chunk, a matplotlib or plotly figure saved for a `.pptx` or Word file, a native PowerPoint chart, a Shiny app.
A rule written while drafting notes still binds a slide built from a Python script (ai-config#5614: a slide session read this page as covering Quarto and R chunks only).

Every axis that shows a ratio variable includes zero, horizontal and vertical alike, whatever the mark: bars, lines, dots and scatter plots (Ezra, 2026-12-18: "include 0 for all ratio variables").
A ratio variable has a true zero, meaning none of the quantity: miles per gallon, horsepower, counts, lengths, prices, rates and proportions.
A temperature in Celsius, a calendar year and an index have no true zero, so their axes need not include it.
A logarithmic axis cannot show zero, so the rule does not reach one.
A bar chart's value axis always starts at zero, because the bar's length is the value it shows.
Plotting libraries fit the axis to the data by default, so a scatter or line plot needs the limit written out:
`expand_limits(x = 0, y = 0)` in ggplot2, `ax.set_xlim(left=0)` and `ax.set_ylim(bottom=0)` in matplotlib, `rangemode="tozero"` on a plotly axis.
Name only the axes that show ratio variables.
To show a small difference clearly, plot the difference itself, or use dots with intervals, rather than cutting the axis.

A distortion you notice gets fixed, never captioned.
A speaker note or caption warning that the axis does not start at zero leaves the misleading picture in place for every reader who skips the note.

`hooks/no-truncated-bar-axis.py` denies the decidable case: a bar chart (matplotlib, seaborn, pandas, ggplot2, base R, plotly, altair, python-pptx) whose value axis gets a literal lower limit above zero.
A comment `axis-zero: allow <reason>` exempts the rare bar chart of a quantity with no meaningful zero.
The other marks stay prose, because whether a variable has a true zero depends on what it measures, which no pattern in the code can decide.
The reviewer's checklist item is in [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#figures-with-a-cut-value-axis).

- **Do:** start the value axis at zero, and if the difference then looks small, show the difference directly.
- **Do:** add `expand_limits(x = 0, y = 0)` to a scatter plot of miles per gallon against horsepower.
- **Don't:** keep a cut axis and add a caution in a caption or speaker note.
- **Don't:** leave a scatter plot's axes at the library's default range because the rule sounds like one for bar charts.

## Try hard to add figures

Treat a figure as part of every notes task, not an extra (Ezra, 2026-12-19: "let's try harder to add figures").
When you work any notes issue, look for a passage in the content you touch that a figure would make clearer, and add the figure in the same PR.
Draw it with code from the page's real data where the page has data.

When a figure's source is hard to reach (a blocked host, an HTTP 429, an image that will not download), try every other route before dropping it:

- draw an equivalent figure yourself in a code chunk;
- fetch the source through the linked computer's built-in browser, or in a Remote Control session;
- ask Ezra on a card for the one step no other route covers.

If a figure still cannot be made, file an issue for it in the same turn, naming every route you tried.

- **Do:** add a figure to the passage you edit, and try each route above when a source will not fetch.
- **Don't:** skip the figure, or ship the issue without it, because the first fetch failed.

The case behind the rule: the school emblems of [lds#413](https://github.com/Morrison-Lab/lds/issues/413) went unfetched after Wikimedia returned HTTP 429 to the cloud when the issue was filed, and on 2026-12-19 a thread skipped that issue for the same reason.
