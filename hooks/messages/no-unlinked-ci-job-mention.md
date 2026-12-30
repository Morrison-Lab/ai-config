[hook: no-unlinked-ci-job-mention] This post names a CI job, check run or workflow run ("{phrase}") in a paragraph or list item with no link to it.
Ezra, 2026-12-15: "always say which one and link to it" (ai-config#6781).
Name the job and link its page in the same paragraph or list item, for example `[validate](https://github.com/O/R/actions/runs/N/job/M), in the pull_request run on head abc1234`.
When two jobs share a name (a push run and a pull_request run), say which one.
A named job needs the link to its own run or job page.
A link to the PR, or to its list of checks, does not say which job.
A general mention ("all checks passed") may link the PR's or commit's checks page instead.
For a batch job on a cluster, name the scheduler or the cluster (Slurm, HTCondor, shiva) in the same paragraph.
Override for a false positive, such as "job" meaning something other than CI: ALLOW_UNLINKED_CI_MENTION=1.
