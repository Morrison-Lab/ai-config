# Axis titles and tick labels: plain words, original units, no scientific notation

Name each axis in plain words, put ticks at round values in the variable's original scale, and print them as plain numbers.
Ezra set the three rules on 2026-10-26 (titles), 2026-10-15 (ticks), and 2026-10-13 (plain numbers).

psw holds the rules: [Scientific figures](https://morrison-lab.github.io/psw/chapters/slides-posters-figures.html#sec-scientific-figures), in its list "Before you share a figure".
Read that section for the wording of an axis title, the scale of the ticks, the number format, and units such as "dollars (millions)".
For names that come from data columns, read [Label variables in plain words](https://morrison-lab.github.io/psw/chapters/paper-organization.html#label-variables-in-plain-words).

This file holds only what an agent needs in addition.

## The check for axis titles

The gha check `check-axis-titles` ([Morrison-Lab/gha#1240](https://github.com/Morrison-Lab/gha/pull/1240))
flags a title with no plain word in it.
It reads ggplot2 `labs()`, `xlab()` and `ylab()`, matplotlib `set_xlabel()` and `set_ylabel()`, and plotly axis titles.

- **Do:** label the axes of a logistic curve "Log-odds, η" and "Probability, p".
- **Don't:** label them "η" and "p".

## Ticks in the original scale, by tool

psw's rule for a fit on scaled or standardized values covers log-transformed values too.
Say in the text that the fit uses the transformed values, and why, rather than leaving the transformed scale on the axis.

- **Do:** label a horsepower axis 50, 100, 150, 200, with the scaled value 0 to 1 only in the code.
- **Don't:** label an axis "mpg (standardized)" or "horsepower (scaled to 0 to 1)" when the reader needs to read miles per gallon and horsepower.

The code depends on the tool:

- ggplot2, when the plotted column is transformed (scaled, standardized):
  plot the back-transformed values (`aes(x * sd + mean)`),
  or give `breaks` at the transformed positions and `labels` with the original-value text.
  Bare `breaks` in original units against a scaled column draws an empty axis.
- ggplot2, when the axis uses a `scale_*(transform = ...)` such as `"log10"`: set `breaks` in the original units.
- Observable Plot: pass `ticks` at the scaled positions and a `tickFormat` that maps back, as the lds Big Ideas helpers `biHpAxis` and `biMpgAxis` do.

## Plain numbers, by tool

Ezra asked for plain numbers "where feasible".
psw leaves that phrase out, so follow psw's stricter wording.

- ggplot2: `scales::label_comma()` or `scales::label_number()` in the `labels` argument of the scale.
- matplotlib: `ax.xaxis.set_major_formatter("{x:,.0f}")`, and `set_minor_formatter` for a log axis, whose minor ticks also carry labels.
- plotly: `tickformat`.
- Observable Plot: a `tickFormat` that calls `toLocaleString`, or `d3.format(",~f")`.

A log axis with a small range prints a few unlabelled minor ticks by default.
Check the render, since a formatter can crowd or clip the labels (widen the margin if so).
