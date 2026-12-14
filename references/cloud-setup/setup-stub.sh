#!/usr/bin/env bash
# Setup-script stub for Morrison-Lab claude.ai cloud environments (ai-config#6004, #6720).
# Revised 2026-12-14 for ai-config#6720: this stub no longer installs the
# ai-config marketplace plugin, and removes it if cloud-setup.sh installed it,
# so the claude.ai-synced copy is the only ai-config copy in the container.
set -u
url=https://raw.githubusercontent.com/Morrison-Lab/ai-config/main/references/cloud-setup/cloud-setup.sh
tmp="$(mktemp --suffix=.sh)"
if curl -fsSL "$url" -o "$tmp"; then
  bash "$tmp" || echo "WARNING: cloud-setup.sh exited $?; continuing" >&2
else
  echo "WARNING: could not fetch $url" >&2
fi
rm -f "$tmp"
if command -v claude >/dev/null 2>&1; then
  claude plugin uninstall ai-config@Morrison-Lab \
    || echo "ai-config@Morrison-Lab was not installed; nothing to remove." >&2
fi
exit 0
