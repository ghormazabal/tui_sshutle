#!/usr/bin/env bash
# run.sh — Launcher de TuiSshuttle
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if ! command -v docker &>/dev/null; then
    echo "Error: Docker no está instalado."
    exit 1
fi

docker compose build --quiet
docker compose run --rm tui_sshutle "$@"
