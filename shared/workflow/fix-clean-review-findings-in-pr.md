---
name: fix-clean-review-findings-in-pr
description: A finding in a Clean review about content the PR touches is fixed in that PR, not filed as an issue.
keywords: clean review, non-blocking finding, same PR, sibling PRs, final head
---

# Fix a Clean review's findings about the PR's own content in the same PR

A Clean verdict can still list non-blocking findings.
When a finding concerns content the PR touches or documents, fix it in that PR before reporting the head as final, instead of filing an issue.
On 2026-11-08 the coordinator treated [dl#21](https://github.com/Morrison-Lab/dl/pull/21) as not clean for this reason: its Clean review carried a finding about stale preview-label text in `README.Rmd` and `README.md`, and the owner thread was told to fix it in the PR.
Agents had been filing such findings as issues ([ai-config#5120](https://github.com/Morrison-Lab/ai-config/issues/5120)).

## What to do

1. Read the findings list of the Clean review on the current head, not only the verdict line.
2. For each finding, decide whether it is about content this PR touches or documents.
   Fix it in the PR, push, and wait for the review of the new head.
3. Search sibling PRs for the same stale text and apply the same fix there.
4. File an issue only for a finding about content the PR neither touches nor documents, and link it in the PR.

- **Do:** fix an in-scope non-blocking finding in the PR before calling the head final.
- **Don't:** file an issue for a finding about text your own diff left stale.

This is a writer rule.
No hook decides whether a finding concerns the PR's content, so reviewers apply it by reading the findings list.
