#!/usr/bin/env bash
# Launch GitHub's official MCP server (github/github-mcp-server) over stdio.
#
# Registered at user scope by scripts/install-github-mcp.sh under the name
# `github`, so its tools are named mcp__github__*, the names the hooks in
# hooks/ already gate (ai-config#6265).
#
# The binary: $GITHUB_MCP_SERVER_BIN, else `github-mcp-server` on PATH, else
# the pinned release below, downloaded once into the cache and checked against
# its sha256 before it is ever run. To use another release, set
# GITHUB_MCP_SERVER_VERSION and GITHUB_MCP_SERVER_SHA256 (that release's
# archive checksum for this platform, from its checksums file).
#
# The token is read at launch, never stored: $GITHUB_PERSONAL_ACCESS_TOKEN,
# else $GH_TOKEN, else $GITHUB_TOKEN, else `gh auth token`. In a Claude Code
# cloud container GH_TOKEN is a placeholder that the agent proxy replaces with
# the session's real credential, so the proxy's repository scope still applies.
#
# Toolsets: $GITHUB_TOOLSETS, which the server reads itself, defaults here to
# "default,actions". A selection replaces the default set rather than adding
# to it, so the default is named explicitly (use-mcp-servers.md).
set -euo pipefail

VERSION="${GITHUB_MCP_SERVER_VERSION:-2.3.0}"
CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/ai-config/github-mcp-server/$VERSION"

die() {
  echo "github-mcp-server.sh: $*" >&2
  exit 1
}

platform() {
  local os arch
  os="$(uname -s)"
  arch="$(uname -m)"
  case "$arch" in
    aarch64) arch=arm64 ;;
  esac
  printf '%s_%s\n' "$os" "$arch"
}

# sha256 of each v2.3.0 release archive, from
# github-mcp-server_2.3.0_checksums.txt on the release page. A case statement
# rather than an associative array, since macOS ships bash 3.2.
pinned_sha256() {
  case "$1" in
    Linux_x86_64) echo c420926e6a59bf29b18eb80c36f0f48fafb733c3c008bb1d487c294f4d3c6fd7 ;;
    Linux_arm64) echo 6f79d97406ab6ac5a19f418f25ad5eca2a739f8d651d3b59595cbb90c0b8b648 ;;
    Darwin_arm64) echo dbe8322b27ab50af8e378e0ceebabb98512ac481e498bd5d239d95a8c2a8a93e ;;
    Darwin_x86_64) echo 38acb7d9794fde8e0bfe808ac2e6e3c99cd5d8191b7704758da7f9e6a476edf4 ;;
  esac
}

sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then
    # From stdin: given a name with a backslash in it, as a Windows path has,
    # sha256sum starts its line with one, and no checksum then matches.
    sha256sum <"$1" | cut -d' ' -f1
  else
    shasum -a 256 "$1" | cut -d' ' -f1
  fi
}

# The body runs in a subshell, so its EXIT trap removes the temporary
# directory on every exit path, a failed tar or install included.
# Every step that can fail carries its own `|| die`: a normal launch calls this
# inside `$(resolve_binary)`, where bash clears errexit, so `set -e` alone would
# let a failed extraction go on to install and run what it left behind.
download() (
  local plat want tmp url
  plat="$(platform)"
  if [ -n "${GITHUB_MCP_SERVER_SHA256:-}" ]; then
    # Another version, with the checksum the caller read from its release.
    want="$GITHUB_MCP_SERVER_SHA256"
  elif [ "$VERSION" = "2.3.0" ]; then
    want="$(pinned_sha256 "$plat")"
    if [ -z "$want" ]; then
      die "no pinned checksum for platform '$plat'; install github-mcp-server and put it on PATH, or set GITHUB_MCP_SERVER_BIN"
    fi
  else
    die "GITHUB_MCP_SERVER_VERSION=$VERSION has no pinned checksum here; set GITHUB_MCP_SERVER_SHA256 to its archive's sha256, or GITHUB_MCP_SERVER_BIN to a binary you installed"
  fi
  url="https://github.com/github/github-mcp-server/releases/download/v${VERSION}/github-mcp-server_${plat}.tar.gz"
  tmp="$(mktemp -d)" || die "could not make a temporary directory"
  trap 'rm -rf "$tmp" "$CACHE_DIR/.github-mcp-server.$$"' EXIT
  curl -fsSL -o "$tmp/server.tar.gz" "$url" || die "download failed: $url"
  if [ "$(sha256_of "$tmp/server.tar.gz")" != "$want" ]; then
    die "checksum mismatch for $url; refusing to run it"
  fi
  tar -xzf "$tmp/server.tar.gz" -C "$tmp" github-mcp-server || die "could not extract github-mcp-server from $url"
  mkdir -p "$CACHE_DIR" || die "could not create $CACHE_DIR"
  # Install under a temporary name and rename it into place, so a session that
  # starts while another is installing runs either no cached binary or a whole one.
  install -m 0755 "$tmp/github-mcp-server" "$CACHE_DIR/.github-mcp-server.$$" || die "could not install into $CACHE_DIR"
  mv -f "$CACHE_DIR/.github-mcp-server.$$" "$CACHE_DIR/github-mcp-server" || die "could not install into $CACHE_DIR"
)

resolve_binary() {
  if [ -n "${GITHUB_MCP_SERVER_BIN:-}" ]; then
    [ -x "$GITHUB_MCP_SERVER_BIN" ] || die "GITHUB_MCP_SERVER_BIN=$GITHUB_MCP_SERVER_BIN is not executable"
    printf '%s\n' "$GITHUB_MCP_SERVER_BIN"
    return
  fi
  local on_path
  on_path="$(command -v github-mcp-server || true)"
  if [ -n "$on_path" ]; then
    printf '%s\n' "$on_path"
    return
  fi
  if [ ! -x "$CACHE_DIR/github-mcp-server" ]; then
    download || exit 1
  fi
  printf '%s\n' "$CACHE_DIR/github-mcp-server"
}

resolve_token() {
  local token="${GITHUB_PERSONAL_ACCESS_TOKEN:-${GH_TOKEN:-${GITHUB_TOKEN:-}}}"
  if [ -z "$token" ] && command -v gh >/dev/null 2>&1; then
    token="$(gh auth token || true)"
  fi
  [ -n "$token" ] || die "no GitHub token: set GITHUB_PERSONAL_ACCESS_TOKEN or GH_TOKEN, or run 'gh auth login'"
  printf '%s\n' "$token"
}

main() {
  if [ "${1:-}" = "--fetch" ]; then
    resolve_binary
    return
  fi
  local server token
  server="$(resolve_binary)"
  token="$(resolve_token)"
  export GITHUB_PERSONAL_ACCESS_TOKEN="$token"
  export GITHUB_TOOLSETS="${GITHUB_TOOLSETS:-default,actions}"
  exec "$server" stdio "$@"
}

main "$@"
