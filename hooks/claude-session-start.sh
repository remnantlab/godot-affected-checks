#!/bin/bash
# Claude Code SessionStart hook for cloud (Linux) sessions: makes
# `godot-checks run` work as is in a fresh container.
#
# Installs uv and godot-affected-checks when missing, downloads the Godot Linux
# build (checked against Godot's published SHA-512 sums) when missing, and
# exports GODOT for the session. Does nothing on other systems.
#
# In .claude/settings.json:
#   "hooks": {"SessionStart": [{"hooks": [{"type": "command",
#     "command": "bash hooks/claude-session-start.sh"}]}]}
#
# GODOT_VERSION picks the build (default 4.7.2-stable). GODOT_CHECKS_SOURCE picks
# where the package comes from (default PyPI; a git+https:// URL works too).
set -euo pipefail

[ "$(uname -s)" = Linux ] || exit 0

VERSION="${GODOT_VERSION:-4.7.2-stable}"
case "$(uname -m)" in
  x86_64) ARCH=x86_64 ;;
  aarch64|arm64) ARCH=arm64 ;;
  *) echo "session-start: no Godot build for $(uname -m)" >&2; exit 0 ;;
esac
BIN_NAME="Godot_v${VERSION}_linux.${ARCH}"
DIR="$HOME/.local/share/godot/$VERSION"
GODOT_BIN="$DIR/$BIN_NAME"
URL="https://github.com/godotengine/godot/releases/download/$VERSION"

export PATH="$HOME/.local/bin:$PATH"
if ! command -v uv >/dev/null 2>&1; then
  echo "session-start: installing uv" >&2
  curl -LsSf https://astral.sh/uv/install.sh | sh >&2
fi
if ! command -v godot-checks >/dev/null 2>&1; then
  echo "session-start: installing godot-affected-checks" >&2
  uv tool install --quiet "${GODOT_CHECKS_SOURCE:-godot-affected-checks}" >&2
fi

if [ ! -x "$GODOT_BIN" ]; then
  echo "session-start: downloading Godot $VERSION" >&2
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  curl -fsSL -o "$tmp/$BIN_NAME.zip" "$URL/$BIN_NAME.zip"
  curl -fsSL -o "$tmp/SHA512-SUMS.txt" "$URL/SHA512-SUMS.txt"
  (cd "$tmp" && grep " $BIN_NAME.zip\$" SHA512-SUMS.txt | sha512sum -c --quiet -)
  mkdir -p "$DIR"
  python3 -m zipfile -e "$tmp/$BIN_NAME.zip" "$DIR"
  chmod +x "$GODOT_BIN"
fi
"$GODOT_BIN" --headless --version >&2

if [ -n "${CLAUDE_ENV_FILE:-}" ]; then
  {
    echo "export GODOT=\"$GODOT_BIN\""
    echo "export PATH=\"\$HOME/.local/bin:\$PATH\""
  } >> "$CLAUDE_ENV_FILE"
fi
