# List every file the steps read in a workflow's `paths` filter

A [`paths` filter](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#onpushpull_requestpull_request_targetpathspaths-ignore) starts a workflow only when a commit or pull request changes a file it lists.
A change to a file that the steps read but the filter leaves out starts no run.
Nothing turns red, so the first sign is a later, unrelated run that fails.

## What to list

Start from each `run:` step and follow what it reads:

- the script it runs, and each file of the repository that the script imports or sources, then what those files import, until nothing new appears;
- the data, configuration, template and bibliography files that any of those open;
- the setup files that a tool reads without being told, such as `.Rprofile` for an `Rscript` run from the repository root, and the lockfile behind an install step;
- each local action or reusable workflow (`uses: ./...`) and the scripts it runs;
- the workflow file itself.

Search the code for the files it opens rather than recall them, since an import two files away is the one that gets missed.

When the workflow has a filter under both `push` and `pull_request`, compare each with the list.
When the list is long, or depends on the input, list whole folders (`tools/**`), or drop the filter and let the workflow always run.
An extra run costs minutes, while a missing one hides a failure.

When a later change makes a script import or open another file, add that file to the filter in the same pull request.

- **Do:** list every file the job's steps read: imports followed to the end, data and configuration files, and `.Rprofile` for an `Rscript` run from the repository root.
- **Don't:** list only the script named in the step.

## Case

In [lds#4558](https://github.com/Morrison-Lab/lds/pull/4558), the push filter of `check-lab-pages.yml` had to cover more than `tools/make_lab_stubs.py`, the script its step runs.
The run also read the Python files that script imports, the `_quarto-website.yml` that one of them opens, and `.Rprofile`.
A reviewer found that `.Rprofile` was missing (reported 2027-01-01 in [ai-config#8047](https://github.com/Morrison-Lab/ai-config/issues/8047)).

The reviewer's side is "Workflow filters that miss a file" in [`adversarial-reviewer`](../../.claude/agents/adversarial-reviewer.md#workflow-filters-that-miss-a-file).
