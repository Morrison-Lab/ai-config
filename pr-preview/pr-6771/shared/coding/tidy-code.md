Write clean, tidy code, and hold code under review to the same bar. A change
should read as if it always belonged in the file: no leftover debug prints,
no dead branches, no needlessly long functions doing three things at once.

In R specifically, prefer concise **tidyverse** idioms over more verbose base
R or `{rlang}` paradigms when both do the job:

```r
# Preferred — tidyverse, concise and pipe-friendly
df |> dplyr::filter(x > 0) |> dplyr::pull(y)

# Avoid — base R subsetting/indexing for the same result
df[df$x > 0, "y"]
```

```r
# Preferred — purrr, concise
purrr::map_dbl(x, mean)

# Avoid — base R apply-family equivalent
vapply(x, mean, numeric(1))
```

```r
# Preferred — rlang's {{ }} embrace, when you do need tidy eval
my_fn <- function(data, col) data |> dplyr::summarise(mean({{ col }}))

# Avoid — spelling the same thing out with rlang::enquo()/!!
my_fn <- function(data, col) {
  col <- rlang::enquo(col)
  dplyr::summarise(data, mean(!!col))
}
```

When `lintr`'s `object_usage_linter` flags a data-masked column
(`no visible binding for global variable`), keep the tidyverse call and use the
`.data` pronoun, attached with `library(rlang, include.only = ".data")` so the
linter can see it.
Do not swap in base R subsetting to silence the warning
(Ezra rejected exactly that on lds#793, 2026-10-13).
A `# nolint` comment is the weaker fallback.

```r
# Preferred — the .data pronoun, visible to lintr
library(rlang, include.only = ".data")
df |> dplyr::filter(.data$group == which_group)

# Avoid — base R only to dodge a lint false positive
df[df$group == which_group, ]
```

`rlang::.data$x` written with the prefix instead fails inside `filter()`
(`stop_fake_data_subset`), so attach the pronoun rather than namespace it.

Subsetting a dataset is not a default but a rule
(Ezra, 2026-11-10: "psc: let's use dplyr's filter() and select() to subset datasets in R, instead of base [] (for example https://morrison-lab.github.io/lds/chapters/discriminant-analysis.html#sol-lab-knn-split)").
Use `dplyr::filter()` for rows, `dplyr::select()` for columns and `dplyr::pull()` for one column as a vector;
base `[]` stays for vectors, lists and matrices.
This holds when the surrounding file already uses `[]`: convert the lines you touch.

- **Do:** write `smarket |> dplyr::filter(Year < 2005) |> dplyr::select(Lag1, Lag2)`.
- **Don't:** write `smarket[smarket$Year < 2005, c("Lag1", "Lag2")]`.

As of 2026-11-10, [psc#112](https://github.com/Morrison-Lab/psc/pull/112) is open
and adds `lms::base_subset_linter()`, which flags `x[i, ]` and `x[, j]`.
Until it merges, no check enforces this rule.

**Name an R variable after the quantity it holds, in the notation of the math, with backticks when the name is not syntactic**
(Ezra, 2026-12-14, on [lds#4033](https://github.com/Morrison-Lab/lds/pull/4033): "use `Pr(y)` etc as variable names using backticks").
In a worked probability or statistics example, a chunk that computes `Pr(x1 | y)` from `Pr(x1, y)` and `Pr(y)` names those three objects `` `Pr(x1 | y)` ``, `` `Pr(x1, y)` `` and `` `Pr(y)` ``, one quantity per line, so the code reads as the formula.
Python has no backticked names, so its tab uses snake_case names that spell the same quantities (`pr_x1_given_y`).
`object_name_linter` flags these names, so wrap the block in `# nolint start: object_name_linter.` and `# nolint end`
until `lms` allows backticked names that match the math
(tracked in [ai-config#6739](https://github.com/Morrison-Lab/ai-config/issues/6739),
and psc's object-naming section still says snake_case).
The rule covers new and edited chunks only, with no sweep of existing code.

- **Do:** write `` `Pr(x1 | y)` <- `Pr(x1, y)` / `Pr(y)` ``.
- **Don't:** write `p <- mean(y) * (mean(x1 & y) / mean(y))`, which packs `Pr(y)`, `Pr(x1, y)` and `Pr(x1 | y)` into one line.

The rest of this section is a readability default, not an absolute rule: reach for base R when
the tidyverse equivalent pulls in a heavy dependency for a one-liner, when
performance in a hot loop matters, or when base R is already the idiom the
surrounding file uses throughout. `{rlang}`'s lower-level tidy-eval building
blocks (`enquo()`, `eval_tidy()`, `sym()`) are for package authors who need
that control; `{{ }}` and other tidyverse-facing shorthand covers nearly
everything else.

This complements [`prefer-packaged-functions`](prefer-packaged-functions.md)
(look for an existing package before hand-rolling) and
[`per-operation-grouping`](per-operation-grouping.md) (a specific dplyr
instance of the same conciseness preference) — this fragment is the general
statement: write tidy code, and in R lean tidyverse over base R/rlang for it.
