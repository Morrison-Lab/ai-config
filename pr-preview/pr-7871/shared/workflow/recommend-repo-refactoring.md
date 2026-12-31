Say when a repository's structure has become the problem, and recommend a change, without waiting to be asked.

Ezra asked for this on [#4022](https://github.com/Morrison-Lab/ai-config/issues/4022): recommend refactoring repositories, "including decomposing them into multiple repos when they get too large to navigate efficiently" or "contain naturally independent subunits".

## Signs to act on

Raise it when you meet one of these while doing other work, and measure the sign first:

- **Hard to navigate:** you, or a reviewer, needed several searches to find where a change belongs, or changed the wrong copy.
- **Independent parts:** two directories never change in the same pull request, share no code, and have different readers.
  `git log --name-only` shows this.
- **Unrelated checks:** a change to one part waits for the tests, render or release of another.
- **Another repository wants one part:** it copies the files, or clones everything to use a few.
- **Different access or license:** one part has to stay private, or carries terms that the rest does not.
- **Parts that always change together sit in two repositories:** each change needs a pull request in both.
  This one calls for a merge, not a split.

Size alone is not a sign.
A large repository that is easy to search and quick to check can stay as it is.

## Try the smaller change first

1. Rearrange files or split a long one, inside the repository.
2. Limit each check to the paths it reads, so that parts stop waiting for each other.
3. Move one part to its own directory with its own README and checks.
4. Move that part to its own repository.

Recommend the first step that removes the sign.

## What to bring

File one issue in that repository, or add to the one that is open, with:

- the sign and its measurement;
- the smallest step that removes it, and what moves where;
- the cost: redirects, repointed links and installs, open pull requests that would conflict, lost `git blame` unless the history moves too, and one more set of checks to maintain;
- a recommendation, which can be to leave the repository alone.

Splitting, merging or archiving a repository is Ezra's decision.
Rearranging files inside one is ordinary work, in its own pull request.

Two boundaries are already decided:
a notes site splits by topic ([`course-sequence`](../writing/course-sequence.md#when-a-full-render-runs-too-long-consider-splitting-the-repo)), and an R package and a notes site stay apart ([`repo-templates`](repo-templates.md#keep-an-r-package-and-a-notes-site-in-separate-repositories)).

- **Do:** raise a sign once, with its measurement, and carry on with the work you were doing.
- **Don't:** start a split in the middle of another change, or recommend one because the repository feels big.

[`tidy`](../../skills/tidy/SKILL.md) checks for these signs in a full audit.
No hook covers this, because whether two parts belong together is a judgment.
