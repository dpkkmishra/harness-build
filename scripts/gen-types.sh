#!/usr/bin/env sh
# Regenerates the frontend's TypeScript types from the backend's Python models.
set -eu
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root/backend"
uv run python scripts/export_schemas.py
cd "$root/frontend"
pnpm gen:types
