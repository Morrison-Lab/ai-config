# Check that an analysis report still says what its data say

Applies when you write or review a report, manuscript or notes page whose numbers and figures come from data that can be refreshed.
All four cases come from one review on 2026-09-15.
In each, the render succeeded and the page was wrong, or would have become wrong at the next data refresh.

## Prose that fixes a direction needs a check on the sign

A report called its result a "reduction" in the title, the abstract and the conclusion, and displayed the negated estimate.
Had a refresh turned the estimate positive, the page would have reported a negative reduction with no error
([ai-config#3713](https://github.com/Morrison-Lab/ai-config/issues/3713)).

- **Do:** assert the sign before the prose uses it, for example `stopifnot(att < 0)` before computing `reduction <- -att`, or write the direction word from the result.
- **Do:** when you negate an estimate, swap the ends of its confidence interval too.
- **Don't:** write "increase", "decrease" or "reduction" around an inline value that nothing checks.

## A log scale needs a check for zeros

A shared plotting helper applied `scale_y_log10()` to an outcome where 6,956 of 8,216 values were zero, in a chunk that hid warnings
([ai-config#3714](https://github.com/Morrison-Lab/ai-config/issues/3714)).

Measured with ggplot2 4.0.5 on the values 0, 1, 10 and 100:

- `geom_point()` puts the zero at negative infinity, which is the edge of the panel, and warns only that the transformation "introduced infinite values".
- `geom_boxplot()` removes the zero, so its median moves from 5.5 to 10.

- **Do:** count the values at or below zero before you use a log scale, and use a linear scale, or show the zeros separately, when there are any.
- **Do:** make the scale an argument of a shared plotting helper.
- **Don't:** hide warnings in a chunk that draws on a log scale.

## A retention figure needs its window and its cohort checked

A figure labeled people "active at month 1" by the interval from their first activity to one month later.
Everyone's latest activity is at or after their first, so everyone was active at month 1 by construction.
The same figure counted people who had never started as inactive at every step
([ai-config#3715](https://github.com/Morrison-Lab/ai-config/issues/3715)).

- **Do:** work one case at the edge of each labeled window by hand, such as a person whose only activity is on day 0.
- **Do:** state who is in the cohort, and filter to them, before you compute any denominator.
- **Do:** say in the caption whether "active" means activity inside the window or a latest activity after it.
- **Do:** test the counts at each step on a small fixture that holds both an active and an inactive person.
- **Don't:** take a figure that draws as evidence that its counts are right.

## Agreement in one data set does not make two estimands the same

A supplement called two rates interchangeable because a scatterplot showed them close.
One pooled all charges, so it weighted each charge equally.
The other averaged the proportions of encounters, so it weighted each encounter equally
([ai-config#3716](https://github.com/Morrison-Lab/ai-config/issues/3716)).

- **Do:** call the comparison an agreement or sensitivity check, name how the two weight the data, and say which one the later analyses use.
- **Don't:** write that two estimators are interchangeable because they agree in one data set.
