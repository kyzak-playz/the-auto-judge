#!/usr/bin/env bash

set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "$script_dir/.." && pwd)"

echo "Installing uv..."
curl -LsSf https://astral.sh/uv/0.13.10/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"

echo "Installing frontend dependencies with pnpm..."
cd "$repo_root/apps/frontend"
pnpm install --frozen-lockfile

echo "Installing backend dependencies with uv sync..."
cd "$repo_root/apps/backend"
uv sync --frozen

echo "Post-create setup complete."
