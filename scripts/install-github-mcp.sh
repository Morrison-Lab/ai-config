#!/usr/bin/env bash
# Register GitHub's official MCP server for Claude Code at user scope, under
# the name `github`, so its tools are named mcp__github__* (ai-config#6265).
#
# The name is load-bearing. The hooks in hooks/ that gate merges, comments and
# PR writes match mcp__github__* tool names. A plugin-declared server would
# be named plugin:ai-config:github, and its tools mcp__plugin_ai-config_github__*,
# which none of those hooks match.
#
# The plugin cache path changes with every plugin update, so the launch
# wrapper is copied to a stable path first and registered from there.
# Re-running this script refreshes that copy and the registration.
#
# Usage: bash scripts/install-github-mcp.sh
# Run by references/cloud-setup/cloud-setup.sh at environment build time.
# The server connects at session start, so a session that runs this gets the
# tools in its next session, not this one.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/ai-config"
WRAPPER="$DEST_DIR/github-mcp-server.sh"

command -v claude >/dev/null 2>&1 || {
  echo "install-github-mcp.sh: claude is not on PATH" >&2
  exit 1
}

mkdir -p "$DEST_DIR"
# Stage the new wrapper beside the old one, fetch and verify its binary, and
# only then rename it into place, so a failed download leaves the wrapper a
# working registration already points at untouched. Fetching now also means the
# first session start does not wait on a download.
staged="$DEST_DIR/.github-mcp-server.sh.$$"
trap 'rm -f "$staged"' EXIT
install -m 0755 "$HERE/github-mcp-server.sh" "$staged"
"$staged" --fetch >/dev/null
mv -f "$staged" "$WRAPPER"

# `claude mcp add` refuses a name that exists, so replace any earlier user-scope
# entry. Keep a copy of it first, and put it back if the new add fails, so a
# failed re-install never leaves the server unregistered. Under `set -e` an
# unreadable config file stops the script at the assignment, and a failed
# `remove` stops it before anything was removed.
old_entry="$(python3 -I -c '
import json, os, sys
config_dir = os.environ.get("CLAUDE_CONFIG_DIR")
path = os.path.join(config_dir, ".claude.json") if config_dir else os.path.expanduser("~/.claude.json")
try:
    with open(path, encoding="utf-8") as fh:
        servers = json.load(fh).get("mcpServers", {})
except FileNotFoundError:
    sys.exit(0)
if "github" in servers:
    print(json.dumps(servers["github"]))
')"
if [ -n "$old_entry" ]; then
  claude mcp remove github --scope user
fi
if ! claude mcp add github --scope user -- "$WRAPPER"; then
  # Clear whatever a partly failed add may have left, so the restore can add.
  if claude mcp get github >/dev/null 2>&1 && ! claude mcp remove github --scope user; then
    echo "install-github-mcp.sh: the new registration failed and left an entry that could not be removed; run 'claude mcp list' and re-run this script" >&2
    exit 1
  fi
  if [ -z "$old_entry" ]; then
    echo "install-github-mcp.sh: registering the github MCP server failed" >&2
  elif claude mcp add-json github "$old_entry" --scope user; then
    echo "install-github-mcp.sh: the new registration failed; restored the earlier one" >&2
  else
    echo "install-github-mcp.sh: the new registration failed, and restoring the earlier one failed too; the github MCP server is now unregistered; re-run this script" >&2
  fi
  exit 1
fi
echo "Registered the github MCP server: $WRAPPER"
