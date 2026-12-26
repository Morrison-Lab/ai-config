# Visuals everywhere

Include a visual (graph, diagram, figure) wherever one helps a reader, in new work and in existing content (Ezra, 2026-10-14: "going forward, we want to include visuals (graphs, etc) everywhere relevant (including backfilling the existing content)").

psw holds the rules:

- [Scientific figures](https://morrison-lab.github.io/psw/chapters/slides-posters-figures.html#sec-scientific-figures) for plotly graphs and their static versions, captions, axes, tick labels, colors, and confidence intervals.
- [Show each idea applied and in a figure](https://morrison-lab.github.io/psw/chapters/teaching-illustrations.html#show-each-idea-applied-and-in-a-figure) for a figure in nearly every example, and for which structures to draw.
- [Guidelines for defining terms](https://morrison-lab.github.io/psw/chapters/defining-terms.html#guidelines-for-defining-terms) for the example with a figure that follows every definition.
- [Match sizes on the page to the numbers](https://morrison-lab.github.io/psw/chapters/slides-posters-figures.html#sec-misleading-scales) for zero on the axis of every ratio variable.

Read those sections for the rules, the exceptions, and the examples.
This file holds only what an agent needs in addition.

## Which passages and which tool

Where a visual helps:

- the example after a definition that describes a shape or a relationship (a loss function, a decision boundary, a distribution);
- a worked example that fits a model to data (plot the data and the fit);
- a result whose statement a picture makes obvious (a bound, a convergence rate, a bias-variance tradeoff);
- a procedure with steps or a structure (a flowchart or a network diagram).

Draw graphs with plotly where feasible (Ezra, 2026-10-14: "use plotly graphs where feasible, including 3d graphs where relevant").
`chapters/_subfiles/big-ideas/_fig-risk-surface.qmd` of lds#642 is the worked pattern: a plotly chunk for HTML output and a static image for the other formats.
Use `ggplot2` or an SVG without plotly only where plotly is not feasible, such as for a diagram.

Draw confidence intervals as error bars or ribbons.
Beyond psw's rules, extend an axis to show an important reference value when it matters, such as the null value 1 for a ratio.
For tick labels, see [`axis-tick-labels`](axis-tick-labels.md), and for alt text, see the [`alt-text`](../../skills/alt-text/SKILL.md) skill.

- **Do:** ask of every definition, example, and result whether a picture would help, and draw it in the same PR.
- **Don't:** leave a visual for a later pass, or add a decorative figure that shows nothing the text does not.

## Figures in examples and definitions

Give each `#exm-` div its figure in the same PR that writes or edits it, without being asked (Ezra, 2026-10-23).

A `<!-- no-figure: reason -->` comment is for a div with nothing to plot.
A figure or example elsewhere that draws the same content is not a reason: it shows the example could be drawn (Ezra, 2026-12-11, on lds `exm-hyperplane`, whose reason pointed at a later contour plot).
gha's `check-exm-figures` fails such a reason ([gha#2422](https://github.com/Morrison-Lab/gha/pull/2422)), and `hooks/warn-example-without-figure.py` warns when one is written.
A notes repo gets `check-exm-figures` once its caller of the workflow has merged.

gha's `check-geometric-figures` looks by default only at definitions of geometric objects.
Set its `definitions: all` input to require a figured example after every definition ([gha#2257](https://github.com/Morrison-Lab/gha/pull/2257)).

- **Do:** draw the example's own case in its div, even when a later figure on the page draws something related.
- **Do:** write a definition in general terms, then an example whose figure shows one instance (Ezra, 2026-12-01).
- **Don't:** write `<!-- no-figure: the level-set figure of this section draws the hyperplane -->`.
- **Don't:** put a graph of one particular instance inside the definition, such as plotting $e^x$ in the definition of a Taylor polynomial.

## Backfill existing content

Ezra asked for visuals in existing content too.
That makes this rule an exception to [`no-sweeps-by-default`](../workflow/no-sweeps-by-default.md);
other rules are not backfilled unless Ezra says to.
Work in this order:

1. Audit the chapters for definitions, examples, and results that lack a visual, and save the audit list where other sessions can find it.
2. Check the open PRs and issues, so a figure another PR is adding is not duplicated.
3. Open one PR per chapter with the figures, so each is reviewable alone.

## Axis at zero in every format

All the figure rules, including psw's axis rule (Ezra, 2026-12-18: "include 0 for all ratio variables"), apply to every figure in every output format: a Quarto chunk, a matplotlib or plotly figure saved for a `.pptx` or Word file, a native PowerPoint chart, or a Shiny app.
A rule written while drafting notes still binds a slide built from a Python script (ai-config#5614: a slide session read this page as covering Quarto and R chunks only).

Miles per gallon, horsepower, counts, lengths, prices, rates, and proportions are ratio variables.
A temperature in Celsius, a calendar year, and an index are not.
Plotting libraries fit the axis to the data by default, so a scatter or line plot needs the limit written out:
`expand_limits(x = 0, y = 0)` in ggplot2, `ax.set_xlim(left=0)` and `ax.set_ylim(bottom=0)` in matplotlib, `rangemode="tozero"` on a plotly axis.
Name only the axes that show ratio variables.

A distortion you notice gets fixed, never captioned.
A speaker note or caption warning that the axis does not start at zero leaves the misleading picture in place for every reader who skips the note.

`hooks/no-truncated-bar-axis.py` denies the decidable case: a bar chart (matplotlib, seaborn, pandas, ggplot2, base R, plotly, altair, python-pptx) whose value axis gets a literal lower limit above zero.
A comment `axis-zero: allow <reason>` exempts the rare bar chart of a quantity with no meaningful zero.
The other marks stay prose, because whether a variable has a true zero depends on what it measures, which no pattern in the code can decide.
The reviewer's checklist item is in [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#figures-with-a-cut-value-axis).

- **Do:** start the value axis at zero, and if the difference then looks small, plot the difference itself or use dots with intervals.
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
