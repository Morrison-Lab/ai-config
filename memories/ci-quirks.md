# CI and reviewer quirks seen in the course repos

Measured in the Machine Learning course project's repos (lds, mlg, macros, pds, sds), 2026-10-12 to 2026-10-16.
Merge mechanics are in [`cloud-session-merge-gate.md`](cloud-session-merge-gate.md).
Terms: Argon is the cross-harness reviewer that runs on Ezra's XPS machine through the Antigravity agent (`agy`), the "XPS router" is the thread that relays reviews to it, and `dem-extra1` is the GitHub account the cloud sessions post as.

## Every Actions job fails in seconds

The general outage record is [`github-actions-outages`](github-actions-outages.md);
this section adds the zero-step failure seen in the course repos.

- Every workflow failed in 2-3 s with zero steps and a 404 on the log URL, on main and PRs alike (lds, 2026-10-16 about 08:24 UTC;
  lds#1058 at about 01:30 PDT).
  A one-line comment edit failed while the previous head had passed 15 minutes earlier.
  The cause was an account or Actions-side limit that Ezra fixed ("try again", 08:38 UTC).
  It was not a code defect, so no push fixes it.
- `rerun_failed_jobs` failed the same way for about 10 minutes.
  A full `gh api -X POST repos/OWNER/REPO/actions/runs/ID/rerun` on each run succeeded once Actions recovered.
- **Do:** confirm the jobs have no steps, post one PR comment saying so, re-run each failed run once, then retry promptly when Ezra says "try again".
- **Don't:** push commits to "kick" CI, or schedule a wake further than 10 minutes out.

## Claude review after a quota failure

The dispatch mechanics are in [`claude-review-dispatch`](claude-review-dispatch.md).
When the gha `Claude Code Review` run hits a 429 quota, the `claude-review` job "succeeds" with a quota-exhausted result and only `require-clean-verdict` fails.
`rerun_failed_jobs` then re-runs just the verdict job against that stale result (`QUOTA_EXHAUSTED=true`), which fails again at once.

- **Do:** use `rerun_workflow_run` (the whole run) after a quota reset or token rotation, or push a new commit (pds#177 to #184, sds, 2026-10-16).
- **Do:** compare a caller's `permissions:` with the reusable workflow's, since a reusable job cannot exceed its caller (sds#238 lacked `actions: read` for `cleanup-pr-previews`).
- **Do:** after pushing review fixes, comment `/review` again, because a Claude verdict is tied to a head SHA.

## `require-clean-verdict` fails on suggestions still listed as open

A review whose verdict reads clean can still fail `require-clean-verdict` as `unsettled-prior-findings`, when its body lists an earlier round's suggestion as still open (lds#3684, 2026-12-04).

- **Do:** settle each listed suggestion first: file it as an issue (lds#3718, lds#3719) or rebut it in a PR comment, then re-run the whole review run on the same head.
- **Don't:** push a no-op commit or re-run only the failed verdict job, which re-reads the same unsettled review.

## Flakes in `check-student-copy.yml` (mlg, 2026-10-13)

- The `check` job can fail on a 403 from GitHub's releases API while installing TinyTeX.
- The `pages` job can fail in about 2 s with no steps.
- `rerun_failed_jobs` once cleared both.
  A `pages` failure on a main push does not mean the render failed; read the `check` job.

## Cross-harness review tooling

- OpenCode `kimi-k3` returns empty text for very large diffs (91 KB on mlg#99) and sometimes for 25-40 KB parts.
  Split by file and treat an empty reply as "no review", not "no findings".
  When it did answer on mlg, it found three real slips in the reports.
- OpenCode Go via curl needs `--max-time` of at least 1500 s for reasoning models;
  400 s cut off reasoning-only streams (2026-10-15).
- OpenCode Go has a weekly limit (see [`delegate-to-opencode`](../skills/delegate-to-opencode/SKILL.md)).
  Look at the raw SSE file before blaming a model: an exhausted quota returns `GoUsageLimitError` in about 2 s with zero bytes parsed.
  A 502 "upstream request failed" is flaky, so retry other models;
  free OpenCode models refuse calls from outside the OpenCode app.
  The fallback that worked was routing the head to the Argon Remote Control session through the coordinator.
- Recurring kimi-k3 false positives on pds and sds PRs are rebutted in a PR comment, not prompted away: the `pds/_subfiles/...` include "mismatch" (pds is a symlink to the repo root), a "graded-answer leak" (those repos have no graded items), and inline `{r}` calls.
  Its real nits were worth fixing: softened overclaims, values computed in the visible chunk rather than a hidden one, and `which.min` ties.
- Every head change, even a main merge, needs a fresh cross-harness review of the shipping head.
  Batch nit fixes into one push, then bring the branch level with main last, only when it needs main and by a local merge ([`sync-with-main`](../shared/workflow/sync-with-main.md)).
  Check `git rev-list --count origin/<branch>..origin/main` after fetching the branch ref, since a stale local ref gives a false "behind".
- After a merge, the auto-mode classifier ("Merge Without Review") refused even read-only curl polls of main's check runs on macros.
  Use MCP tools or ask the coordinator instead of retrying.

## Smaller tool quirks

- `mcp__github__actions_list` ignores `per_page` and returns very large output; prefer `get_check_run` on a known id.
- Resolving a review thread from a cloud session is recorded in [`github-remote-sessions`](github-remote-sessions.md) (CCR route).
- MathJax lacks `\providecommand`, so a macro-equivalence harness must map it to `\newcommand` and convert definitions line by line.
- Slide decks: a theorem subfile included right under a section heading must not start with a slide break, or the heading gets an empty slide (pds#154).
- A shared macro added to `Morrison-Lab/macros` does not move a consumer's `latex-macros` gitlink, and PR previews skip the PDF.
  lds main went red on the PDF publish ("Undefined control sequence \dataset", 2026-10-15) until lds#999 bumped the pin.
  When a PR uses a recent macro, check the pin contains it (`git -C latex-macros merge-base --is-ancestor <macro-commit> HEAD`), and read the publish run on every merge commit.
- The fully-clean gate stays red until the `Build / build` job ends, which took 25 to 40 minutes on lds (2026-10-12 to 2026-10-15), so wait for the check-suite notification rather than polling.
- A new header partial in a repo whose `.gitignore` lists `*.html` needs a `!name.html` line, or it silently never commits (sds#217).
- Before recording a fact about how a CI job behaves (its duration, a step that looks hung), search open PRs that change that job.
  A fix in flight makes the note stale on merge (ai-config#4748 was closed for this reason, 2026-10-26).
  **Do:** search open PRs and issues for the job name first, and link the fix instead of writing a timing.
  **Don't:** record a measured duration for a job someone is already reworking.
- A generated file with a `--check` gate must be generated from the same inputs CI sees.
  CI checks out git submodules and a cloud clone does not, so `shared/sembr-skills` was empty locally and populated in CI, and `scripts/gen-topic-map.py --check` passed locally and failed in CI (ai-config#5037, 2026-11-06).
  **Do:** when you write the generator, have it skip every path listed in `.gitmodules`.
  **Do:** before you push, test it against a populated submodule, by putting a file inside the empty submodule folder and running `--check`.
  **Don't:** treat a green local `--check` as proof the committed output matches CI's tree.
- gha's `check-links` uses a caller's `lychee-config` in place of its bundled default, never merged with it,
  so an exclusion added in gha reaches no repo that has its own `lychee.toml` (pds#546, mds#930, 2026-12-01).
  **Do:** put a flaky external link (YouTube HTTP/2 errors, a site that answers 403) in each affected repo's own `lychee.toml`.
  **Don't:** fix a flaky link for every repo by editing gha's default config.
  A re-run of the failed check replays the PR's old merge commit, so merge `main` into the PR after the config fix lands ([`sync-with-main`](../shared/workflow/sync-with-main.md)).
- A `#` line inside a YAML block scalar such as `r-packages: |` is not a comment: it reaches pak as a package ref and fails with "Cannot parse packages" (sds#649, 2026-11-21).
  Put the comment above the key.
- A PR preview comment lands about two minutes before GitHub Pages serves the new page (2026-11-23).
  Before checking a preview, confirm the page's `last-modified` header is newer than the push, or wait for the page to return 200.
- A self-hosted runner applies its `.env` variables to the job's `Runner.Worker` process, not to `Runner.Listener` (cf463-02, 2026-11-06, ai-config#5041).
  After a restart, the listener's `/proc/<pid>/environ` lacks a correctly applied setting such as `WAIT_MAX_WORKERS=3`, so checking it reports a false "not applied".
  **Do:** verify a `.env` change in a live worker's environ (`pgrep -f <runner dir>/bin/Runner.Worker`) or in a job log.
  **Don't:** read the listener's environ to decide whether a restart took the setting.
