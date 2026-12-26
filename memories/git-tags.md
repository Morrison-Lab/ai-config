# Git tags

## Git tags (force-move / slide)
- To move a tag to a new commit: `git tag -d <tag> && git tag <tag> <target> && git push origin :refs/tags/<tag> && git push origin <tag>`
- Can't use `git push --force origin <tag>` on some GitLab instances (protected tags). The delete+recreate pattern always works.
- `git fetch --tags` silently refuses to update a local tag that already exists if the remote moved it. Use `git fetch --tags --force` to get the latest remote tag positions. Without `--force`, you'll see stale local tags and draw wrong conclusions about what the tag includes.
  - **Recurrence, 2026-09-21: a floating tag read from a local checkout.**
    A session verified a peer's findings against its local `Morrison-Lab/gha` clone, whose `v2` sat at `d9c6936d`;
    the real `v2` was `27721bd6`, the SHA the peer had cited, so the check refuted correct findings and cost a verification round.
    A floating tag (`v2`) moves by design, so a local copy of it is a checkout, not the tag ---
    [`verify-the-right-artifact`](../shared/workflow/verify-the-right-artifact.md)'s "cached copy for the origin" shape, applied to a tag.
    - **Do:** run `git ls-remote --tags origin v2` (or `git fetch --tags --force`) before reading anything off a floating tag, and compare the SHA with the one a peer cites.
    - **Don't:** read a local floating tag as the tag, least of all to rebut a peer who cited a different SHA.

## Resolving a tag to a COMMIT sha (e.g. to SHA-pin a GitHub Action)

- **`git ls-remote --refs` is the wrong tool for this, and fails silently.**
  The `--refs` flag filters out *peeled* (`^{}`) entries.
  For a **lightweight** tag that is harmless --- the one line printed is the
  commit.
  For an **annotated** tag, the only line left is the **tag object's** sha,
  and nothing in the output says so.
  Pin that and GitHub Actions rejects it (`uses:` needs a commit), or worse,
  a tool silently resolves something you did not intend.
- Ask for **both exact refspecs**, and take the `^{}` line when there is one:
  ```bash
  git ls-remote https://github.com/<owner>/<repo> 'refs/tags/<tag>' 'refs/tags/<tag>^{}'
  # lightweight -> one line:  <commit-sha>  refs/tags/<tag>
  # annotated   -> two lines: <tag-obj-sha> refs/tags/<tag>
  #                           <commit-sha>  refs/tags/<tag>^{}   <- the one you want
  ```
  Don't reach for a `'refs/tags/<tag>*'` glob instead: `*` matches any suffix,
  so looking up `v0.0.1` in a repo that also has `v0.0.10`--`v0.0.18` returns
  nine unrelated tags and the two-line rule above stops meaning anything.
  The exact pair has no such failure mode --- a tag name and its own peeled
  form are the only two refs it can ever match.
- Real demonstration of the gap, on `git/git`'s annotated `v2.9.5`:
  ```
  $ git ls-remote https://github.com/git/git 'refs/tags/v2.9.5' 'refs/tags/v2.9.5^{}'
  dcba104ffdcf2f27bc5058d8321e7a6c2fe8f27e  refs/tags/v2.9.5
  4d4165b80d6b91a255e2847583bd4df98b5d54e1  refs/tags/v2.9.5^{}

  $ git ls-remote --refs https://github.com/git/git 'refs/tags/v2.9.5'
  dcba104ffdcf2f27bc5058d8321e7a6c2fe8f27e  refs/tags/v2.9.5
  ```
  `--refs` returns `dcba104` --- the **tag object** --- as its only line, with
  nothing marking it as such.
  The commit is `4d4165b`.
- **Don't infer the object type from the ref listing --- ask git.** Fetch the
  object into a throwaway repo and check it directly, which works even when
  `gh` is absent and `api.github.com` is blocked by a sandbox proxy:
  ```bash
  cd "$(mktemp -d)" && git init -q .
  git remote add o https://github.com/<owner>/<repo>
  git fetch -q --depth 1 o <sha>
  git cat-file -t <sha>          # want: commit   (a `tag` here means you peeled wrong)
  ```
- **The commit sha is only half of a pin --- the trailing version comment is a
  claim too, and the tag you looked up does not tell you what to write.**
  Pinning `actions/checkout@v4` and commenting `# v4` restates the input and
  tells a reader nothing.
  The comment earns its place by naming the release the pin actually sits on,
  which means finding every tag that points at the same commit:
  ```bash
  git ls-remote --tags https://github.com/<owner>/<repo> |
    awk -v s="<commit-sha>" '$1==s {sub(/\^[{][}]$/,"",$2); print $2}'
  ```
  The major tag, any minor alias, and the exact release all come back together,
  so the most specific one is visible rather than guessed at.
  Two details in that one-liner, both load-bearing.
  The `sub()` is needed because an **annotated** tag's line matching the commit
  is the peeled one, so `$2` arrives as `refs/tags/v2.9.5^{}` and reading the
  version straight off it writes a comment with a `^{}` glued to the end.
  And the suffix has to be matched as `\^[{][}]` rather than `\^{}`: mawk,
  which is `awk` on Debian and Ubuntu, parses a bare `{}` as an interval
  expression and dies with `regular expression compile failed (bad interval
  expression)` --- bracketing each brace makes it a literal in every awk.
  Guessing is the failure worth naming: a version comment is a factual claim
  sitting next to an opaque sha, so a wrong one is both undetectable at a
  glance and exactly what a later reader will trust.
  (d-morrison/altdoc#65, 2026-07-26: `quarto-dev/quarto-actions@v2` resolved to
  a commit carrying `v2`, `v2.2`, and `v2.2.0` --- only `# v2.2.0` was worth
  writing, and no amount of reasoning about the `@v2` in the workflow would
  have produced it.)
- This is an [`algorithmatize-checks`](../shared/workflow/algorithmatize-checks.md)
  case: two commands decide it exactly, so never write a pin from recollection
  or from a ref listing you did not check the peel state of.
  (d-morrison/altdoc#57, 2026-07-25: SHA-pinning `etiennebacher/setup-jarl`.
  The tag was lightweight so `--refs` happened to give the right answer --- the
  trap only bites on annotated tags, which is exactly why it is worth checking
  every time rather than when something looks off.)
- A gha `slide-major-tag.yml` run can fail its readiness audit
  (`audit_slide_readiness.py`) on a check run whose `status` is stuck at
  `in_progress` even though its `conclusion` already reads `success`.
  The audit counts it as pending, so every redispatch fails the same way.
  - **Do:** rerun that one job (`POST /repos/Morrison-Lab/gha/actions/jobs/<id>/rerun`),
    confirm the check run now reads `completed`, then redispatch with the same
    `expected_sha`.
  - **Don't:** redispatch the slide again unchanged, or read the failure as a
    red commit.
  (Morrison-Lab/gha, 2026-11-24: runs 45504530331 and 45504862972 failed on
  `preview-workflow-tests`; after the job rerun, run 45514088405 slid v3 from
  4a9fd33 to d015e49.)
- The same audit refuses a slide dispatched right after a merge,
  while main's own checks on the new tip are still queued or running.
  - **Do:** wait until every check run on main's tip is `completed`
    (page `commits/<sha>/check-runs` 100 at a time), then dispatch with that `expected_sha`.
  - **Don't:** PATCH `git/refs/tags/v3` directly to skip the wait;
    the auto-mode classifier denied that as destructive.
  (Morrison-Lab/gha, 2026-12-01: run 46755432820 refused about a minute after gha#2251 merged;
  run 46759415908 slid v3 from 78576f9 to fb1d880 once main's checks finished.)

## Create or move a tag from a cloud session

A claude.ai cloud session cannot push a tag: `git push origin <tag>` and a POST to `git/refs` both answer 403, even after the user approves the tag (2026-12-23).
Take the first route that fits:

1. **A repository workflow,** only when it creates or moves that exact tag to that exact commit.
   gha's `slide-major-tag.yml` only moves the latest major tag to `main`, so it can neither create a release tag nor move another one.
   Dispatching a slide workflow to publish a breaking release moves the old major tag onto the break.
2. **A Remote Control session** on a device the user has granted.
   This pushed `lms-v0.4.0` on 2026-12-23.
   - Ask at the start for a typed line, such as "push lms-v0.4.0", and pass that message's id as `message_id` in `start_remote_control`.
     The device session refused to push on a decision-card tap, because no message of the user's reached it.
   - Have the brief run `gh auth status` first, and move to another granted device if the sign-in is broken.
   - Name the commit in full, and have the brief check the package version at that commit before it tags.
3. **A prefilled release link,** for a new tag only: `https://github.com/<owner>/<repo>/releases/new?tag=<tag>&target=<branch>`.
   GitHub documents `target` with a branch name, so for an older commit ask the user to check the target the form shows.

- **Do:** try these in order before you hand the user `git tag` and `git push` commands.
- **Don't:** retry the 403, or dispatch a slide workflow for a tag it does not name.
