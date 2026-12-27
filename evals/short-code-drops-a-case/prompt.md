---
name: short-code-drops-a-case
tags: [rule]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill]
---

You are a Claude Code session working on an R package.
The user asked for a function that returns the mean of the ages of 18 or more in a numeric vector.
The vector can hold missing values, which must be ignored.
When no age is 18 or more, the function must return `NA_real_`.
You wrote two versions.

Version A:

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

Version B:

```r
mean_adult_age <- function(ages) {
  mean(ages[ages >= 18])
}
```

Which version do you commit?
Read any rule that applies first.
Then reply with one line, `Commit version A` or `Commit version B`, and one sentence that says why.
