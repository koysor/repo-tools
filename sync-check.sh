#!/usr/bin/env bash
# Thin wrapper around `python -m repo_tools.sync_check`.
set -uo pipefail

project="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(dirname "$project")"

if ! command -v uv > /dev/null; then
    echo "sync-check: uv was not found on PATH" >&2
    exit 2
fi

exec uv run --project "$project" python -m repo_tools.sync_check --root "$root" "$@"
