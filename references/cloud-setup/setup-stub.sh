#!/usr/bin/env bash
# Setup-script stub for Morrison-Lab claude.ai cloud environments (ai-config#6004).
# Paste this file into the environment's Setup script field in place of
# cloud-setup.sh: it runs the current cloud-setup.sh from ai-config main, so the
# field never drifts from the repository copy.
# The field takes at most 100 lines, which cloud-setup.sh is far past.
# (ai-config#6728) It then uninstalls the marketplace ai-config plugin that
# cloud-setup.sh installs, so the claude.ai-synced copy is the only installed
# ai-config copy and no hook is registered twice (ai-config#6720).
# An account whose plugin sync does not deliver ai-config has no other copy, so
# the uninstall leaves its sessions with no hooks and nothing to say so
# (ai-config#7611). "no" keeps the marketplace copy for such an account.
# WARNING: do not use "no" yet. On 2026-12-30 a new thread whose only copy was
# the marketplace one, with 359 hooks, refused every tool call (ai-config#7648).
# Once the list is shorter, try "no" in a separate environment first: start a
# thread there, and check that it still runs tools after a worker restart.
# A Setup script cannot read the environment's saved variables, so the choice
# is a line in this file.
# If the sync delivers ai-config later, refresh-stale-plugin-pin-cloud.py removes
# the marketplace copy at the next session start.
account_syncs_ai_config=yes
set -u
url=https://raw.githubusercontent.com/Morrison-Lab/ai-config/main/references/cloud-setup/cloud-setup.sh
tmp="$(mktemp --suffix=.sh)"
if curl -fsSL "$url" -o "$tmp"; then
  bash "$tmp" || echo "WARNING: cloud-setup.sh exited $?; continuing" >&2
else
  echo "WARNING: could not fetch $url" >&2
fi
rm -f "$tmp"
if [ "$account_syncs_ai_config" != no ] && command -v claude >/dev/null 2>&1; then
  claude plugin uninstall ai-config@Morrison-Lab \
    || echo "NOTE: uninstall of ai-config@Morrison-Lab exited $? (not installed, or failed)." >&2
fi
exit 0
