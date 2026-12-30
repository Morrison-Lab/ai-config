[hook: no-merge-list-without-conflict-check] This message lists {prs} for merge, or says their order is free, and nothing this turn compared them with each other.

Ezra, 2026-12-02: before listing a PR as ready for merge, check its conflicts with the PRs merging ahead of it.
Each PR's own `mergeable` read compares it with main only, and two PRs can each be clean against main and still conflict with each other.
Run `python3 scripts/pr-overlap.py -R <owner>/<repo>` for each repo the list names, or a pairwise `git merge-tree --write-tree <head-a> <head-b>` of the listed heads.
Then send the list with any conflict or shared file named beside the PR it affects.
If the comparison cannot run here, or a subagent ran it, say the cross-PR conflicts are unverified.
See shared/workflow/surface-merge-order.md (ai-config#6330).
