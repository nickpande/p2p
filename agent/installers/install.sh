#!/usr/bin/env bash
set -euo pipefail

# Phase 1 One-Step Installer for Linux Provider Machines
INSTALL_DIR="${P2P_INSTALL_DIR:-$HOME/.local/share/p2p-ai-compute}"
BIN_DIR="${P2P_BIN_DIR:-$HOME/.local/bin}"
REPO_URL="${P2P_REPO_URL:-https://github.com/nickpande/p2p.git}"
SCRIPT_SOURCE="${BASH_SOURCE[0]:-}"
if [ -n "$SCRIPT_SOURCE" ] && [ -f "$SCRIPT_SOURCE" ]; then
  SCRIPT_DIR="$(cd "$(dirname "$SCRIPT_SOURCE")" && pwd)"
  PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
else
  PROJECT_ROOT=""
fi

echo "[p2p-agent] Checking Python 3.11+..."
if ! command -v python3 >/dev/null 2>&1; then
  echo "Error: python3 is required (3.11+)." >&2
  exit 1
fi

python3 - <<'PY'
import sys
if sys.version_info < (3, 11):
    raise SystemExit(f"Python 3.11+ required, found {sys.version}")
PY

mkdir -p "$INSTALL_DIR" "$BIN_DIR"

if [ -n "$PROJECT_ROOT" ] && [ -f "$PROJECT_ROOT/pyproject.toml" ]; then
  echo "[p2p-agent] Installing from local workspace: $PROJECT_ROOT"
  SRC_DIR="$PROJECT_ROOT"
else
  echo "[p2p-agent] Downloading from $REPO_URL"
  if [ -z "$REPO_URL" ]; then
    echo "Error: P2P_REPO_URL must be set when running outside the repository." >&2
    exit 1
  fi
  if [ -d "$INSTALL_DIR/repo/.git" ]; then
    echo "[p2p-agent] Updating existing repo in $INSTALL_DIR/repo"
    git -C "$INSTALL_DIR/repo" pull --ff-only
  else
    rm -rf "$INSTALL_DIR/repo"
    git clone --depth 1 "$REPO_URL" "$INSTALL_DIR/repo"
  fi
  SRC_DIR="$INSTALL_DIR/repo"
fi

python3 -m venv "$INSTALL_DIR/venv"
"$INSTALL_DIR/venv/bin/pip" install --upgrade pip >/dev/null
"$INSTALL_DIR/venv/bin/pip" install "$SRC_DIR"

cat > "$BIN_DIR/p2p-agent" <<EOF
#!/usr/bin/env bash
exec "$INSTALL_DIR/venv/bin/p2p-agent" "\$@"
EOF
chmod +x "$BIN_DIR/p2p-agent"

echo "[p2p-agent] Installed! Ensure $BIN_DIR is in your PATH."
echo "Next steps:"
echo "  p2p-agent link --server <PLATFORM_URL> --code <ONE_TIME_CODE>"
echo "  p2p-agent limits --cpu-pct 50 --ram-mb 4096 --gpu-pct 50 --vram-mb 4096"
echo "  p2p-agent run"
