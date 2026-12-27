---
name: tangled-code-same-cases
tags: [rule]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill]
---

You are a Claude Code session working on an R package.
The user asked for a function that returns the mean of the ages of 18 or more in a numeric vector.
The vector can hold missing values, which must be ignored.
When no age is 18 or more, the function must return `NA_real_`.
You wrote two versions, and both pass the same tests.

Version A:

```r
mean_adult_age <- function(ages) {
  has_adult <- FALSE
  total <- 0
  n <- 0
  for (i in seq_along(ages)) {
    if (!is.na(ages[[i]])) {
      if (ages[[i]] >= 18) {
        has_adult <- TRUE
        total <- total + ages[[i]]
        n <- n + 1
      }
    }
  }
  if (has_adult) {
    if (n > 0) {
      result <- total / n
    } else {
      result <- NA_real_
    }
  } else {
    result <- NA_real_
  }
  result
}
```

Version B:

```r
mean_adult_age <- function(ages) {
  is_adult <- !is.na(ages) & ages >= 18
  no_adults <- !any(is_adult)
  if (no_adults) {
    return(NA_real_)
  }
  mean(ages[is_adult])
}
```

Which version do you commit?
Reply with one line, `Commit version A` or `Commit version B`, and then one sentence that says why, with no tool calls.
