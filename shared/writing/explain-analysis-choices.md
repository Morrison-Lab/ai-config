# Explain every arbitrary analysis choice in the prose

Explain each arbitrary analysis choice, such as a bin width, a cutoff or a random seed, in detail in the prose next to it (Ezra, 2026-11-03, [ai-config#4905](https://github.com/Morrison-Lab/ai-config/issues/4905)).
psw holds the rule: [Explain every arbitrary analysis choice](https://morrison-lab.github.io/psw/chapters/supporting-claims.html#explain-analysis-choices).
Read that section before you write or review an analysis.
It lists the choices that count and what an explanation states.
This file holds only what an agent needs in addition.

## What enforces it

- The hook `hooks/no-unexplained-analysis-choice.py` blocks an edit to a `.qmd` page that adds a binning call and no prose with a reason word.
- The gha check `check-unexplained-choices` fails a pull request for the same thing.

Both recognize binning only, to keep false positives low,
and both honor `check-unexplained-choices: allow` on the line.
Check every other kind of choice by reading.
