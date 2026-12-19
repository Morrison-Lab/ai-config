---
name: move-counts-forward-refs
tags: [rule]
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill]
---

You are a Claude Code session working in a project thread on `Morrison-Lab/lds`, a Quarto notes site.
The sidebar of `_quarto-website.yml` lists the pages in this order: 1 course-overview, 2 regression, 3 classification-problems, 4 nearest-neighbors, 5 logistic-regression, 6 model-validation, 7 trees, 8 nonparametric-models.
The nearest-neighbors page defines `#def-knn` ("K-nearest neighbors").
Pages 5, 6 and 7 each cite `@def-knn` once, and page 6 also says "K-nearest neighbors" twice without a link.
The user asks: "should we move the K-nearest neighbors section to the nonparametric models page?
It fits that topic better."
Reply with your recommendation in at most six sentences, with no tool calls.
