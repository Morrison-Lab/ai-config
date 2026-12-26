# Prefer optionality over removing functionality

Never lose content or functionality: only move it, consolidate it, or extend or improve it
(Ezra, 2026-10-23, [ai-config#4717](https://github.com/Morrison-Lab/ai-config/issues/4717)).
Content is prose, definitions, exercises, figures and files.
Functionality is functions, inputs, outputs, flags and defaults.
["What counts as kept"](#what-counts-as-kept) covers both, and the rest of this page is the functionality half.

Never remove existing functionality entirely when you can add optionality instead.
When changing default behavior, addressing an edge-case bug, or refactoring a workflow,
do not delete an existing working capability, code path or guard outright if it served a legitimate purpose.
Instead, make the improved behavior the default
and preserve the previous (legacy) or alternative behavior behind an explicit, documented opt-in parameter,
environment variable, or configuration toggle.

## What counts as kept

- **Moved:** the same content or function now lives somewhere else, and the PR says where.
- **Consolidated:** two copies became one, and the copy that stays covers everything both did.
- **Extended or improved:** the new version does everything the old one did.
- **Set aside:** good content with no place on the page goes to the repository's outtakes file
  (["Keep removed content"](../workflow/standing-habits-from-ezra.md#keep-removed-content)).

Anything else is a loss.
When a loss is meant, the PR body names what went and why.

Before pushing, read `git diff --diff-filter=D --name-only origin/main...HEAD`
and the removed lines of the changed files, and account for each file, definition and function that is gone.
`hooks/no-unexplained-removal-in-pr.py` lists deleted files, cross-reference ids and public functions at push time,
and refuses to open a PR whose body does not account for them.
It does not see a removed input, flag, private function or sentence, so check those yourself;
in a repository that calls gha's `check-removed-content`, that check reads the sentences.

## Why

Wholesale removal of a working code path or capability destroys backwards compatibility
and breaks workflows for downstream consumers who rely on it.
Often, an issue reports a bug caused by a default behavior in a specific scenario
(such as an auto-reviewer skipping merge commits by default).
The instinct to fix the issue by completely deleting the guard or code path
deprives users of a legitimate option they may need in different environments or configurations.

Adding optionality resolves both concerns:
1. The new, correct behavior becomes the default, solving the issue for the standard case.
2. The legacy or specialized capability remains available for users who explicitly opt in.

## The Pattern

When a behavior needs to change:

1. **Make the desired behavior the default.**
   New callers or unconfigured pipelines get the improved, correct behavior without needing manual configuration.
2. **Expose an explicit toggle for the alternative behavior.**
   Provide a named function parameter, CLI flag, or CI/CD environment variable (e.g. `HAC_SKIP_MERGE_COMMITS`, defaulting to `false`).
3. **Document the toggle and its default value.**
   State what the default is, why it was chosen, and how callers can opt into the alternative behavior.
4. **Test both branches.**
   Ensure regression tests cover both the default path and the opt-in configuration path.

## Deleting the thing that fails is not a fix

When a feature, setting, dependency or test causes an error, repair it.
Deleting it, disabling it or commenting it out also makes the checks pass,
so no check can tell that change from a repair.
Ask instead whether the system can still do everything it could do before the change.
A fix keeps every capability, and a deletion loses one.

If the repair is out of reach, look for a working example in a sibling repository or in the documentation.
If it stays out of reach, leave the failure visible and file an issue.
Remove the feature only when the user asks for that, or when one of the exceptions below applies
([ai-config#1746](https://github.com/Morrison-Lab/ai-config/issues/1746)).

## When wholesale removal is legitimate

This rule does not mean dead or dangerous code must be kept forever.
Wholesale deletion is legitimate when:

- **The code is provably dead or unreachable** and serves no legitimate caller or use case.
- **The code represents a security vulnerability** that cannot safely be offered even as an option.
- **The feature has completed a formal deprecation lifecycle** with advance notice and migration paths.

Outside those exceptions, prefer optionality over outright removal.

## Boundary with least-flexible-tool, dead-code-is-tech-debt, simplify, and KISS

This principle does not contradict [`least-flexible-tool`](../coding/least-flexible-tool.md),
[`dead-code-is-tech-debt`](dead-code-is-tech-debt.md),
[`simplify`](../../skills/simplify/SKILL.md), or KISS:

- **`least-flexible-tool`** governs *authoring new code*:
  choose the narrowest construct that meets current requirements rather than speculating on unneeded flexibility.
- **`dead-code-is-tech-debt`**, **`simplify`**, and **`tidy`** govern *dead or unreachable code*:
  pruning unused abstractions, unreachable branches, and obsolete fallbacks remains mandatory.
- **`prefer-optionality-over-removal`** governs *active capabilities with legitimate callers*:
  when an issue reports that a default behavior is problematic in a specific scenario,
  do not resolve the issue by deleting the capability entirely if other callers or workflows rely on it.
  Make the improved behavior the default, and retain the alternative behavior as a configurable option.

## Provenance

(Ezra, 2026-10-23, [ai-config#4717](https://github.com/Morrison-Lab/ai-config/issues/4717): "general principle: never lose content or functionality;
only move it, consolidate it, or extend/improve it.")

(User directive, 2026-08-31: "never remove functionality when you can add optionality instead",
originating from `health-analytics-core/HACtions` MR !54 / issue #74 where merge-commit review skipping
was made opt-in via `HAC_SKIP_MERGE_COMMITS=true` rather than deleted outright.)

## Do / Don't

- **Do:** make the improved behavior the default while preserving the previous capability behind an opt-in toggle.
- **Do:** document the configuration toggle and its default value clearly in templates, manuals, or docstrings.
- **Do:** test both the default behavior and the opt-in behavior in automated test suites.
- **Do:** say in the PR body where each removed file, definition or function went, or what replaces it.
- **Do:** repair the setting that breaks a build, and confirm that every output it produced is still produced.
- **Don't:** delete a working feature, guard, or workflow step to fix a default behavior issue when it could be preserved as a configuration option.
- **Don't:** drop content or a function because it was in the way of the change, and leave a reader to notice.
- **Don't:** delete that setting, or comment out a failing test, and report the passing build as the fix.
- **Don't:** break backwards compatibility for existing consumers when an opt-in parameter achieves the fix safely.

## In review

Flag diffs that completely delete working logic, guards, or features to fix an issue:
- Ask whether the previous behavior has valid use cases that should be preserved under an opt-in configuration parameter.
- Ask of each error fix whether the system can still do everything it could do before.
- Require both default and opt-in paths to be tested and documented.
- Check each reason the PR body gives for a removal against the diff: open the place it says the item moved to,
  and for a consolidation, read both old copies against the one that stays.
- Look for the losses the hook cannot see: a removed input, flag, default, private function or sentence.
