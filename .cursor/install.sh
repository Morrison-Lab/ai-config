#!/usr/bin/env bash
# Cloud Agent install script for ai-config.
#
# Idempotent, non-interactive dependency refresh run after the repo is checked
# out. With environment builds it runs once at build time and is baked into the
# snapshot; without a build it runs while the agent is prepared. Keep it safe to
# rerun.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

# 0. Root / sudo detection guard (matches references/cloud-setup/cloud-setup.sh).
if [ "$(id -u)" -eq 0 ]; then
  SUDO=""
elif command -v sudo >/dev/null 2>&1; then
  SUDO="sudo"
else
  echo "ERROR: not running as root and 'sudo' is not installed; cannot install system packages." >&2
  exit 1
fi

# 1. Vendored sembr-skills plugin submodule. validate-skills.py warns and the
#    plugin-source check only reports its empty-directory branch without it.
git submodule update --init --recursive

# 2. Pins, read before anything is installed. read_pin FILE PATTERN prints the
#    first match, or stops the script when the file no longer holds the pin, so
#    a moved pin is never replaced by an unpinned or stale version.
read_pin() {
  local pin
  pin="$(grep -oE -m1 "$2" "$1" | head -1 || true)"
  if [ -z "$pin" ]; then
    echo "ERROR: no pin matching '$2' in $1; update .cursor/install.sh." >&2
    exit 1
  fi
  printf '%s\n' "$pin"
}
PYYAML_PIN="$(read_pin .github/workflows/validate.yml 'pyyaml==[0-9.]+')"
PYTEST_PIN="$(read_pin .github/workflows/validate.yml 'pytest==[0-9.]+')"
MARKDOWN_IT_PIN="$(read_pin .github/workflows/validate.yml 'markdown-it-py==[0-9.]+')"
MDLINT_PIN="$(read_pin .pre-commit-config.yaml 'markdownlint-cli2@[0-9.]+')"

# 3. System packages: the `python` shim, pip and venv, if missing.
#    test_compare_shell_forms.py spawns a real bash that invokes `python` (not `python3`).
if ! command -v python >/dev/null 2>&1 || ! command -v pip3 >/dev/null 2>&1 ||
  ! python3 -c 'import ensurepip' >/dev/null 2>&1; then
  $SUDO apt-get update -qq
  $SUDO apt-get install -y -qq python-is-python3 python3-pip python3-venv
fi

# 4. Put the user-level tools on PATH, now and in later shells. The export goes
#    on the first line of ~/.bashrc, above the guard that ends the file early in
#    a non-interactive shell. Every other line of the file is left as it is.
VENV="$HOME/.local/venv"
mkdir -p "$HOME/.local/bin"
touch "$HOME/.bashrc"
# shellcheck disable=SC2016  # $HOME and $PATH expand when ~/.bashrc runs
PATH_LINE='export PATH="$HOME/.local/venv/bin:$HOME/.local/bin:$PATH"'
if [ "$(head -1 "$HOME/.bashrc")" != "$PATH_LINE" ]; then
  bashrc_tmp="$(mktemp)"
  { printf '%s\n' "$PATH_LINE"; cat "$HOME/.bashrc"; } >"$bashrc_tmp"
  cat "$bashrc_tmp" >"$HOME/.bashrc"
  rm -f "$bashrc_tmp"
fi
export PATH="$VENV/bin:$HOME/.local/bin:$PATH"

# 5. Python tooling at the pins validate.yml uses, plus pre-commit. A Python
#    marked externally managed (PEP 668) refuses pip, so install into a virtual
#    environment there, never with --break-system-packages.
pip_flags=(--quiet --disable-pip-version-check --no-input)
stdlib="$(python3 -c 'import sysconfig; print(sysconfig.get_path("stdlib"))')"
if [ -e "$stdlib/EXTERNALLY-MANAGED" ]; then
  if [ ! -x "$VENV/bin/python3" ]; then
    python3 -m venv "$VENV"
  fi
  hash -r # forget the cached system python3, so the environment's is found
  if [ "$(command -v python3)" != "$VENV/bin/python3" ]; then
    echo "ERROR: expected $VENV/bin/python3 first on PATH, found $(command -v python3)." >&2
    exit 1
  fi
else
  pip_flags+=(--user)
fi
python3 -m pip install "${pip_flags[@]}" \
  "$PYYAML_PIN" "$PYTEST_PIN" "$MARKDOWN_IT_PIN" pre-commit

# 6. markdownlint-cli2, at the pin .pre-commit-config.yaml uses. --prefix on the
#    call leaves the user's npm configuration alone.
if command -v npm >/dev/null 2>&1; then
  if ! npm ls -g --prefix "$HOME/.local" --depth=0 "$MDLINT_PIN" >/dev/null 2>&1; then
    npm install -g --prefix "$HOME/.local" --no-audit --no-fund --silent "$MDLINT_PIN"
  fi
else
  echo "WARNING: npm is not installed, so markdownlint-cli2 was not installed." >&2
fi

# 7. Quarto renders and previews the documentation website. Pinned for
#    reproducibility; the version check keeps the install idempotent.
#    Uses apt-get install on the .deb to automatically resolve dependencies.
QUARTO_VERSION=1.10.18
if [ "$(quarto --version 2>/dev/null || true)" != "$QUARTO_VERSION" ]; then
  arch="$(dpkg --print-architecture)"
  deb="$(mktemp --suffix=.deb)"
  trap 'rm -f "$deb"' EXIT
  curl -fsSL -o "$deb" \
    "https://github.com/quarto-dev/quarto-cli/releases/download/v${QUARTO_VERSION}/quarto-${QUARTO_VERSION}-linux-${arch}.deb"
  $SUDO apt-get update -qq
  $SUDO apt-get install -y --no-install-recommends "$deb"
  rm -f "$deb"
  trap - EXIT
fi

# 8. User-level agent config. bootstrap.sh runs scripts/wire-user-config.py,
#    which enables the ai-config plugin in ~/.claude/settings.json and links the
#    rules into the other agents' config.
bash "$REPO_ROOT/bootstrap.sh"

echo "ai-config environment ready: $(python3 --version), quarto $(quarto --version)"
