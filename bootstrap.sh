#!/usr/bin/env bash
# Bootstrap ai-config: register skills.json and plugins.json for Antigravity,
# wire every agent's user-level config, and run machine-specific dotfile
# installers.
#
# Note: Global symlink installations for Claude Code, Codex, and Cursor have
# been removed. Claude Code and Cursor install this repo as a native plugin;
# Codex has no replacement install path for skills yet (see ai-config#2352);
# scripts/wire-user-config.py (run below) links ~/.codex/AGENTS.md so Codex
# at least loads the rules, and wires Claude Code's user settings, Gemini
# CLI's GEMINI.md and opencode's instructions the same way (ai-config#4206).

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GEMINI_DIR="${GEMINI_HOME:-$HOME/.gemini}"
GEMINI_CONFIG_DIR="${GEMINI_CONFIG_HOME:-$GEMINI_DIR/config}"

# On Windows these paths go into JSON that a native program reads, which knows
# neither Git Bash's /c/Users/me nor an unescaped backslash. cygpath -m writes
# C:/Users/me, good for both. And `ln -s` in Git Bash copies unless told to link.
if command -v cygpath >/dev/null 2>&1; then
  SCRIPT_DIR="$(cygpath -m "$SCRIPT_DIR")"
  GEMINI_DIR="$(cygpath -m "$GEMINI_DIR")"
  GEMINI_CONFIG_DIR="$(cygpath -m "$GEMINI_CONFIG_DIR")"
  export MSYS="${MSYS:+$MSYS }winsymlinks:native"
fi

# Note: scripts/lib/link-one.sh (the symlink helper) is not sourced here.
# Nothing below uses it -- each dotfiles/*/install.sh that needs it sources
# its own copy with its own LINK_ONE_FIX_HINT, since a collision at
# e.g. ~/bin needs different advice than one under ~/.gemini would.

# --- Gemini CLI & Antigravity skills: register skills.json ---
if [ -d "$SCRIPT_DIR/skills" ]; then
  printf '\n--- Gemini CLI & Antigravity skills ---\n'
  mkdir -p "$GEMINI_CONFIG_DIR"
  SKILLS_JSON="$GEMINI_CONFIG_DIR/skills.json"
  if [ ! -f "$SKILLS_JSON" ]; then
    ALIAS_PATTERNS=""
    for _skill_dir in "$SCRIPT_DIR"/skills/*/; do
      [ -f "$_skill_dir/SKILL.md" ] || continue
      _skill_name=$(basename "$_skill_dir")
      if head -8 "$_skill_dir/SKILL.md" | grep -qiE '^description: *"?([→]|->|Alias for\b)'; then
        [ -z "$ALIAS_PATTERNS" ] || ALIAS_PATTERNS="$ALIAS_PATTERNS,
"
        ALIAS_PATTERNS="$ALIAS_PATTERNS$(printf '        "^%s$"' "$_skill_name")"
      fi
    done
    cat <<EOF > "$SKILLS_JSON"
{
  "entries": [
    {
      "path": "$SCRIPT_DIR/skills",
      "exclude": [
$ALIAS_PATTERNS
      ]
    }
  ]
}
EOF
    printf 'write skills.json (%s) -> %s/skills\n' "$SKILLS_JSON" "$SCRIPT_DIR"
  elif grep -q "$SCRIPT_DIR/skills" "$SKILLS_JSON" 2>/dev/null; then
    printf 'ok    skills.json (%s/skills already registered)\n' "$SCRIPT_DIR"
  elif grep -q "$GEMINI_DIR/skills" "$SKILLS_JSON" 2>/dev/null; then
    printf 'skip  skills.json (%s still names the old %s/skills symlink destination -- delete it and rerun to migrate to the checkout path)\n' "$SKILLS_JSON" "$GEMINI_DIR"
  else
    printf 'skip  skills.json (%s exists but does not register %s/skills)\n' "$SKILLS_JSON" "$SCRIPT_DIR"
  fi
fi

if [ -d "$SCRIPT_DIR/plugins/ai-config" ]; then
  printf '\n--- Antigravity plugins ---\n'
  mkdir -p "$GEMINI_CONFIG_DIR"
  PLUGINS_JSON="$GEMINI_CONFIG_DIR/plugins.json"
  PLUGIN_STAGING_DIR="$GEMINI_CONFIG_DIR/plugins/ai-config"

  # Establish a staging directory so Antigravity runtime rewrites do not dirty
  # the canonical git checkout.
  if [ -L "$PLUGIN_STAGING_DIR" ]; then
    rm -f "$PLUGIN_STAGING_DIR"
  fi
  mkdir -p "$PLUGIN_STAGING_DIR"

  # Copy the canonical plugin manifest to the staging runtime directory.
  cp -f "$SCRIPT_DIR/plugins/ai-config/plugin.json" "$PLUGIN_STAGING_DIR/plugin.json"

  # hooks.json is RENDERED rather than copied. The canonical file stays in the
  # portable POSIX form (`python3 ~/.gemini/...`), which Antigravity resolves
  # on macOS and Linux and cmd.exe resolves on neither count. Copying it
  # verbatim left the Windows install needing a hand repair, and that repair
  # introduced the quoting that broke every run_command hook (https://github.com/Morrison-Lab/ai-config/issues/3091).
  # The renderer refuses to emit a command carrying the quoting or the
  # unresolved prefix that broke the install; it does not check that the
  # interpreter it names exists, which check-agy-hook-commands.py does.
  # A failure here leaves hooks.json missing on a first install, or leaves
  # whatever the last successful render wrote on a re-run. It is warned
  # about and not fatal, so the installer loop and the symlinks below still
  # run. The checker and doctor.py report the missing case; neither
  # compares a present manifest against the canonical one, so a stale but
  # valid manifest is caught only by this warning.
  python3 "$SCRIPT_DIR/scripts/render-agy-hooks.py" --output "$PLUGIN_STAGING_DIR/hooks.json" ||
    printf 'warn  %s exited %d\n' "scripts/render-agy-hooks.py" "$?"

  # Symlink executable scripts and repository directories
  ln -sfn "$SCRIPT_DIR/plugins/ai-config/claude-hook-adapter.py" "$PLUGIN_STAGING_DIR/claude-hook-adapter.py"
  ln -sfn "$SCRIPT_DIR/plugins/ai-config/enforce-mwc-review-gate.py" "$PLUGIN_STAGING_DIR/enforce-mwc-review-gate.py"
  ln -sfn "$SCRIPT_DIR/hooks" "$PLUGIN_STAGING_DIR/hooks"
  ln -sfn "$SCRIPT_DIR/scripts" "$PLUGIN_STAGING_DIR/scripts"
  ln -sfn "$SCRIPT_DIR/skills" "$PLUGIN_STAGING_DIR/skills"
  ln -sfn "$SCRIPT_DIR/shared" "$PLUGIN_STAGING_DIR/shared"
  if [ -d "$SCRIPT_DIR/plugins/ai-config/rules" ]; then
    ln -sfn "$SCRIPT_DIR/plugins/ai-config/rules" "$PLUGIN_STAGING_DIR/rules"
  fi

  if [ ! -f "$PLUGINS_JSON" ]; then
    cat <<EOF > "$PLUGINS_JSON"
{
  "entries": [
    { "path": "$PLUGIN_STAGING_DIR" }
  ]
}
EOF
    printf 'write plugins.json (%s) -> %s\n' "$PLUGINS_JSON" "$PLUGIN_STAGING_DIR"
  elif grep -q "$PLUGIN_STAGING_DIR" "$PLUGINS_JSON" 2>/dev/null; then
    printf 'ok    plugins.json (%s already registered)\n' "$PLUGIN_STAGING_DIR"
  elif grep -q "$SCRIPT_DIR/plugins/ai-config" "$PLUGINS_JSON" 2>/dev/null; then
    python3 -c "
import json, sys
p = '$PLUGINS_JSON'
try:
    with open(p, 'r', encoding='utf-8') as f:
        d = json.load(f)
    entries = d.get('entries', [])
    updated = False
    for e in entries:
        if e.get('path') == '$SCRIPT_DIR/plugins/ai-config':
            e['path'] = '$PLUGIN_STAGING_DIR'
            updated = True
    if not updated:
        entries.append({'path': '$PLUGIN_STAGING_DIR'})
    d['entries'] = entries
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(d, f, indent=2)
except Exception:
    sys.exit(1)
" 2>/dev/null && printf 'migrated plugins.json (%s checkout path -> %s staging path)\n' "$SCRIPT_DIR" "$PLUGIN_STAGING_DIR" || printf 'skip  plugins.json (%s exists but could not migrate)\n' "$PLUGINS_JSON"
  else
    python3 -c "
import json, sys
p = '$PLUGINS_JSON'
try:
    with open(p, 'r', encoding='utf-8') as f:
        d = json.load(f)
    entries = d.get('entries', [])
    if not any(e.get('path') == '$PLUGIN_STAGING_DIR' for e in entries):
        entries.append({'path': '$PLUGIN_STAGING_DIR'})
        d['entries'] = entries
        with open(p, 'w', encoding='utf-8') as f:
            json.dump(d, f, indent=2)
except Exception:
    sys.exit(1)
" 2>/dev/null && printf 'updated plugins.json (registered %s)\n' "$PLUGIN_STAGING_DIR" || printf 'skip  plugins.json (%s exists)\n' "$PLUGINS_JSON"
  fi
fi

# Wire ai-config into each agent's user-level config (Claude Code plugin,
# Codex and Gemini global instruction files, opencode instructions), so a
# session in ANY repo on this machine loads the rules (ai-config#4206).
printf '\n--- user-level agent config ---\n'
python3 "$SCRIPT_DIR/scripts/wire-user-config.py" ||
  printf 'warn  %s exited %d\n' "scripts/wire-user-config.py" "$?"

# --- Machine-specific dotfiles ---
shopt -s nullglob
for installer in "$SCRIPT_DIR"/dotfiles/*/install.sh; do
  [ -x "$installer" ] || continue
  printf '\n--- dotfiles/%s ---\n' "$(basename "$(dirname "$installer")")"
  "$installer" || printf 'warn  %s exited %d\n' "$installer" "$?"
done
