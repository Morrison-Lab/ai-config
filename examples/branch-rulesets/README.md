# Example branch rulesets

These are draft GitHub repository-ruleset payloads (the body of a `POST
/repos/{owner}/{repo}/rulesets` call) for the lab's repositories.
They did
not exist anywhere in the org before this PR -- a search of `ai-config` and
a read of its tree turned up no `rulesets/` or `examples/` directory
carrying one, so this PR is what creates the canonical example set rather
than restoring one that was exported earlier.
`psw.json`, added later, is the exception: it is a copy of a live ruleset.

## What every draft does

- `base.json` is the shared shape: on the default branch, block
  `deletion` and `non_fast_forward` (no force-push, no branch deletion)
  for **everyone**, including admins (`bypass_actors: []`), and require a
  pull request before merging.
- The `pull_request` rule's `required_approving_review_count` is `0`.
  Agents in this org merge through PRs (never a direct push to the
  default branch) but don't necessarily wait on a formal GitHub approval
  before an `mwc`-style merge, so the ruleset enforces "came in through a
  PR" without also enforcing "was approved", which would block the
  standing merge grants recorded in team memory.
- No `required_status_checks` rule is included in any of the drafts from [#4001](https://github.com/Morrison-Lab/ai-config/pull/4001) (`psw.json`, added later, has one).
  `ai-config`'s own `hooks/no-underived-required-check.py` warns for good
  reason: a required-check context is matched against a check-run name by
  exact string, and a wrong or renamed one sits as `Expected` forever and
  silently blocks every future merge.
  Confirm each repo's actual
  check-run names (a merged PR's checks, read from the Checks API) before
  adding this rule by hand.

## Per-repo notes

- `mln.json` -- deliberately carries **no** required-status-checks rule,
  matching the standing decision in `Morrison-Lab/mln#75` that this repo
  has no required CI checks.
- `mlg.json`, `mlr.json`, `gha.json`, `ai-config.json`, `islp.json`,
  `islp_labs.json` -- all use the shared `base.json` shape unmodified.
  None of these had their live ruleset read before drafting this file
  (repo-settings reads/writes are constrained for this session -- see
  team memory `repo-settings-writes-blocked-at-the-proxy`), so treat each
  as a proposal to reconcile against whatever that repo's ruleset
  actually holds today, not as a diff.

## Live-ruleset comparison (reported by the Mac session, 2026-09-26)

A locally-authenticated session read each repo's actual live ruleset and
applied this PR's base draft wherever a repo had none.
The comparison
below is as that session reported it to the coordinator; it has not been
independently re-verified from this session, since repo-settings reads
are blocked here too.

- `gha`, `islp_labs` -- live ruleset is identical to the draft.
- `mlg`, `mlr`, `islp` -- had no ruleset; the base draft was applied
  as-is, so the draft now matches live.
- `mln` -- live ruleset adds **2 bypass actors** beyond `base.json`'s
  empty list.
  Their identities weren't reported, so `mln.json` here is
  not updated to match -- filling in a guessed actor id would be worse
  than leaving the gap documented, per this file's own warning above
  about getting a rule's specific values wrong.
- `ai-config` (this repo) -- already carries a live ruleset stricter than
  the draft: 2 bypass actors, required status checks (`validate`,
  `new-line-breaks`), and linear history.
  `ai-config.json` in this PR is
  therefore a proposal for a repo with no ruleset, not this repo's own;
  its actual protection already exceeds what's drafted here.
- `araomm`, `mds`, `pds`, `sds`, `epi202`, `epi203` -- the Mac session
  applied the base ruleset directly to these repos (they were outside
  this cloud session's GitHub scope, so no draft files for them exist in
  this PR).
  `araomm`'s live ruleset additionally requires a Copilot
  review.
- `rme`, `epi204` -- outside this project's scope; noted only because the
  Mac session's report mentioned them (`rme` adds required checks
  `Spellcheck / spellcheck`, `check-render-headers`, `lint-changed-files`;
  `epi204` has no PR requirement at all).

## `psw.json`

`psw.json` is a copy of `psw`'s live ruleset (id 11739784), read on 2026-12-31,
without the fields that GitHub assigns, such as `id` and `created_at`.
It differs from `base.json` in three ways:

- The ruleset is named `main`, not `protect-default-branch`.
- It requires one status check, `Spellcheck`, from the GitHub Actions app (`integration_id` 15368).
  The check does not have to run against the latest default branch.
- Its `pull_request` rule also sets `require_extra_approval_for_unattributed_changes` to `true`,
  and lists an empty `required_reviewers` and a disabled `dismissal_restriction`.

`apply-all.sh` does not read this file.
To restore the ruleset after a deletion, `POST` `psw.json` as "Applying a draft" describes, and do not run `apply-all.sh --apply` on `psw`.
GitHub records no template for `psw`, so the script would apply `base.json`, without the `Spellcheck` requirement, and later report `psw` as `ok`.

## Applying a draft

Repository-settings writes (which is what creating a ruleset is) are
blocked from this cloud session's network path.
Apply from an
authenticated local `gh` session instead:

```bash
gh api --method POST /repos/<owner>/<repo>/rulesets \
  --input examples/branch-rulesets/<repo>.json
```

To update an existing ruleset instead of creating a duplicate, first list
the repo's rulesets (`gh api /repos/<owner>/<repo>/rulesets`), find the
matching `id`, and `PUT` to `/repos/<owner>/<repo>/rulesets/<id>` with the
same body.

`~DEFAULT_BRANCH` in `conditions.ref_name.include` is a real GitHub
ruleset special value -- it resolves to whatever the repo's actual default
branch is, so the same JSON works whether that branch is named `main` or
something else.

## Template examples and the org-wide audit

Each template repository (`qwt`, `qbt`, `rpt`, `qmt`, `qet` and `grt`) carries its own example in `.github/rulesets/main.json`;
a repo follows the example of the template it was made from (rule in [`shared/workflow/repo-templates.md`](../../shared/workflow/repo-templates.md)).
`apply-all.sh` reports which org repos have no ruleset and applies the matching example with `--apply`.
[`DECISIONS.md`](DECISIONS.md) records which repo got which example, and why.
