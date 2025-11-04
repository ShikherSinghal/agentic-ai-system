#!/usr/bin/env bash
# Bootstraps the Linux side of the Agentic AI environment when executed inside WSL.

set -euo pipefail
IFS=$'\n\t'

REPO_ROOT="${REPO_ROOT:-$HOME/agentic-ai-system}"

if [[ "$(id -u)" -eq 0 ]]; then
  echo "Please run this script as a regular user. It will request sudo when needed."
  exit 1
fi

echo "Updating apt package index..."
sudo apt-get update -y

echo "Installing core system dependencies..."
sudo apt-get install -y \
  build-essential \
  curl \
  git \
  jq \
  python3 \
  python3-venv \
  python3-pip \
  python3-dev \
  libffi-dev \
  libssl-dev \
  pkg-config \
  ripgrep \
  unzip

echo "Ensuring uv (fast Python package manager) is installed..."
if ! command -v uv >/dev/null 2>&1; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

echo "Creating project directory at $REPO_ROOT (if absent)..."
mkdir -p "$REPO_ROOT"

echo "Creating Python virtual environment with uv..."
uv venv --python 3.12 "$REPO_ROOT/.venv"
source "$REPO_ROOT/.venv/bin/activate"

echo "Installing Python project dependencies (if requirements are present)..."
if [[ -f "$REPO_ROOT/requirements.lock" ]]; then
  uv pip sync "$REPO_ROOT/requirements.lock"
elif [[ -f "$REPO_ROOT/requirements.txt" ]]; then
  uv pip install -r "$REPO_ROOT/requirements.txt"
else
  uv pip install --upgrade pip wheel setuptools
fi

echo "Configuring basic environment variables..."
cat <<'EOF' > "$REPO_ROOT/.env.example"
# Copy this file to .env and fill in the secrets before running the agent.
OPENAI_API_KEY="sk-..."
SERPAPI_API_KEY=""
TAVILY_API_KEY=""  # optional; falls back to DuckDuckGo when empty
LLM_PROVIDER="openai"  # options: openai, ollama
LLM_MODEL=""
OLLAMA_BASE_URL="http://127.0.0.1:11434"
# Optional JSON map of allowlisted system commands (defaults include open_chrome, open_file_explorer, open_start_menu, volume controls)
# SYSTEM_COMMANDS_JSON='{"open_chrome":["powershell.exe","-Command","Start-Process","chrome"]}'
SYSTEM_COMMANDS_JSON=""
# Allow raw system command execution after approval (defaults to true if unset)
ALLOW_RAW_SYSTEM_COMMANDS="true"
# Optional JSON map of allowlisted shell commands executed inside WSL/project root
# SHELL_COMMANDS_JSON='{"list_workspace":["bash","-lc","ls -lah"]}'
SHELL_COMMANDS_JSON=""
# Allow raw shell command execution after approval (defaults to true if unset)
ALLOW_RAW_SHELL_COMMANDS="true"
EOF

echo "WSL provisioning complete."
echo "Next steps:"
echo "  * Copy .env.example to .env and set your API keys."
echo "  * Activate the virtual environment: source $REPO_ROOT/.venv/bin/activate"
echo "  * Run 'make dev' (or the commands described in README) to start the Flask approval UI."
