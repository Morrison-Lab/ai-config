#!/usr/bin/env bash
# Fetch the branch a CI run diffs against, into FETCH_HEAD and origin/<base>.
#
# Usage: fetch-ci-base.sh <base branch>
#
# A stacked PR's base branch is deleted when the PR below it merges. GitHub then
# retargets the PR to the default branch, but a run already started, and every
# re-run of it, still names the deleted branch (ai-config#5447). In that case the
# default branch is fetched under the old name, with a notice. Outside GitHub Actions
# a missing branch is an error: scripts/run-local-validation.py runs this in a worktree
# that shares the contributor's refs, where origin/<base> may be the only copy.
set -euo pipefail

base="${1:?usage: fetch-ci-base.sh <base branch>}"
from="$base"

status=0
git ls-remote --exit-code --heads origin "refs/heads/$base" > /dev/null || status=$?
if [ "$status" -eq 2 ]; then
  # Exit 2 means the remote answered and has no such branch.
  if [ "${GITHUB_ACTIONS:-}" != true ]; then
    echo "::error::origin has no branch $base to diff against." >&2
    exit 1
  fi
  head=$(git ls-remote --symref origin HEAD)
  if ! [[ "$head" =~ ^ref:\ refs/heads/([^[:space:]]+) ]]; then
    echo "::error::The base branch $base no longer exists, and origin names no default branch." >&2
    exit 1
  fi
  from="${BASH_REMATCH[1]}"
  echo "::notice::The base branch $base no longer exists, so this run diffs against $from."
elif [ "$status" -ne 0 ]; then
  echo "::error::Could not ask origin about the branch $base (git ls-remote exit $status)." >&2
  exit 1
fi
git fetch --quiet origin "+refs/heads/$from:refs/remotes/origin/$base"
