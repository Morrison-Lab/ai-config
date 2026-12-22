# Pre-commit hooks for committed generated files

A repository that commits files a generator writes
(`man/` and `NAMESPACE` from roxygen comments, a calendar table from a YAML file)
can catch a stale copy before the commit with a local hook
([ai-config#1103](https://github.com/Morrison-Lab/ai-config/issues/1103)).
The hook is a fast local guard.
CI stays the authoritative check, because a hook runs only where someone installed it
and `git commit --no-verify` skips it.
For CI, call gha's [`check-generated-files`](https://github.com/Morrison-Lab/gha/blob/main/check-generated-files/action.yml),
as [one home per fact](structured-data-in-structured-formats.md#one-home-per-fact-and-generate-every-other-copy) requires.

## The pattern

Use the [pre-commit](https://pre-commit.com/) framework with a `local` hook,
so no repository needs a hand-written hook script.
Each repository sets three things: the command, the source paths that trigger it,
and the generated paths it writes.
Add this to `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: local
    hooks:
      - id: generated-files
        name: generated files match their source
        language: system
        pass_filenames: false
        files: ^(<source paths>|<generated paths>)
        entry: >-
          bash -c '<command> &&
          new=$(git ls-files --others --exclude-standard -- <generated paths>) &&
          { [ -z "$new" ] || { echo "new generated files, not staged: $new"; exit 1; }; }'
```

The hook refuses the commit in three cases:

- the command changes a tracked file, which pre-commit itself reports as
  "files were modified by this hook";
- the command writes a file git does not track yet,
  which pre-commit alone does not report, hence the `git ls-files` line;
- the command exits non-zero.

Unstaged changes are set aside while the hook runs,
so output that was regenerated but not staged is also refused.
The command leaves the regenerated files in the working tree,
so the fix is to stage them and commit again.
List the generated paths in `files` too, so a hand edit of an output also runs the hook.

Each contributor installs it once per clone:

```bash
pipx install pre-commit   # or: pip install --user pre-commit
pre-commit install
```

`pre-commit install` stops with an error when `core.hooksPath` is set.
Such a repository calls `pre-commit run` from its own hook script instead.

## First example: roxygen output in an R package

The case that prompted this is a hook in bcs that runs `devtools::document()`.
With the pattern above, the three values are:

- command: `Rscript -e "devtools::document()"`
- source paths: `R/` and `DESCRIPTION`
- generated paths: `man/`, `NAMESPACE` and `DESCRIPTION`

```yaml
files: ^(R/|man/|NAMESPACE$|DESCRIPTION$)
entry: >-
  bash -c 'Rscript -e "devtools::document()" &&
  new=$(git ls-files --others --exclude-standard -- man NAMESPACE) &&
  { [ -z "$new" ] || { echo "new generated files, not staged: $new"; exit 1; }; }'
```

The [`precommit`](https://lorenzwalthert.github.io/precommit/) R package also ships a `roxygenize` hook.
Prefer it in a repository that already uses that package's hooks.

The hook logic was run on 2026-12-22 with pre-commit 4.7.0 and a shell generator,
not with `devtools::document()`.
