#!/usr/bin/env bash
# Cloud VM environment setup for Morrison-Lab/ai-config.
#
# Invoked from the repository root via .agents/environment.json on new cloud
# VMs. Idempotent and non-interactive: installs user-scoped tooling under
# $HOME/.local so packages persist across / resets while /home is retained.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

# 1. Ensure $HOME/.local/venv/bin (step 3's virtualenv, when one is needed) and
#    $HOME/.local/bin are on PATH for non-interactive shells that source
#    ~/.bashrc via BASH_ENV. The export goes on the FIRST line of ~/.bashrc,
#    above any interactive-only guard (`case $- in ... esac` returns early in
#    non-interactive shells), so it runs either way. The user's own lines,
#    guard included, are left untouched.
mkdir -p "$HOME/.local/bin"
touch "$HOME/.bashrc"
PATH_LINE='export PATH="$HOME/.local/venv/bin:$HOME/.local/bin:$PATH"'
if ! head -1 "$HOME/.bashrc" | grep -qxF "$PATH_LINE"; then
  BASHRC_TMP="$(mktemp)"
  { printf '%s\n' "$PATH_LINE"; cat "$HOME/.bashrc"; } > "$BASHRC_TMP"
  cat "$BASHRC_TMP" > "$HOME/.bashrc"
  rm -f "$BASHRC_TMP"
fi
export PATH="$HOME/.local/venv/bin:$HOME/.local/bin:$PATH"

# 2. Initialize vendored submodules (shared/sembr-skills).
git submodule update --init --recursive

# 3. Install Python validation dependencies pinned in validate.yml.
# read_pin FILE PATTERN prints the first match, or stops the script when the
# file no longer holds the pin, so a moved pin is never replaced by a stale copy.
read_pin() {
  local pin
  pin="$(grep -oE -m1 "$2" "$1" || true)"
  if [ -z "$pin" ]; then
    echo "install.sh: no pin matching '$2' in $1; update install.sh" >&2
    exit 1
  fi
  printf '%s\n' "$pin"
}
PYYAML_PIN="$(read_pin .github/workflows/validate.yml 'pyyaml==[0-9.]+')"
PYTEST_PIN="$(read_pin .github/workflows/validate.yml 'pytest==[0-9.]+')"
MARKDOWN_IT_PIN="$(read_pin .github/workflows/validate.yml 'markdown-it-py==[0-9.]+')"

PIP_USER_FLAG=()
if [ -z "${VIRTUAL_ENV:-}" ]; then
  # A PEP 668 system Python (EXTERNALLY-MANAGED in its stdlib directory)
  # refuses `pip install --user`. Install into a virtualenv under
  # $HOME/.local/venv instead, never with --break-system-packages. Its bin is
  # first on PATH (step 1), so later `python3` calls find the packages.
  STDLIB="$(python3 -c 'import sysconfig; print(sysconfig.get_path("stdlib"))')"
  if [ -e "$STDLIB/EXTERNALLY-MANAGED" ]; then
    if [ ! -x "$HOME/.local/venv/bin/python3" ]; then
      python3 -m venv "$HOME/.local/venv"
    fi
    hash -r  # drop the cached system python3 so the venv's is found next
    if [ "$(command -v python3)" != "$HOME/.local/venv/bin/python3" ]; then
      echo "install.sh: expected $HOME/.local/venv/bin/python3 first on PATH, found $(command -v python3)" >&2
      exit 1
    fi
  else
    PIP_USER_FLAG=(--user)
  fi
fi
python3 -m pip install ${PIP_USER_FLAG[@]+"${PIP_USER_FLAG[@]}"} --no-input --quiet --disable-pip-version-check \
  "$PYYAML_PIN" "$PYTEST_PIN" "$MARKDOWN_IT_PIN"

# 4. Install markdownlint-cli2 (pinned in .pre-commit-config.yaml) under
#    $HOME/.local so `npx --no-install markdownlint-cli2` works offline and
#    persists in /home.
if command -v npm >/dev/null 2>&1; then
  MDLINT_PIN="$(read_pin .pre-commit-config.yaml 'markdownlint-cli2@[0-9.]+')"
  MDLINT_VER="${MDLINT_PIN#*@}"
  # --prefix per call, not `npm config set prefix`, so the user's ~/.npmrc
  # and later `npm -g` installs are left alone.
  if ! npm ls -g --prefix "$HOME/.local" --depth=0 "markdownlint-cli2@${MDLINT_VER}" >/dev/null 2>&1; then
    npm install -g --prefix "$HOME/.local" --no-audit --no-fund --silent "$MDLINT_PIN"
  fi
fi

# 5. Wire Antigravity plugin staging and user-level agent config. bootstrap.sh
#    runs scripts/wire-user-config.py, which writes ~/.claude/settings.json:
#    it enables the ai-config plugin and adds its autoMode.allow rules.
bash "$REPO_ROOT/bootstrap.sh"
