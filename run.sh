#!/usr/bin/env bash
# run.sh — Launcher de la TUI interactiva (Textual).
#
# Para uso diario sin terminal, usa el daemon + extensión GNOME:
#   ./daemon.sh start && ./install-gnome-extension.sh
#
# No combinar con el contenedor tui_sshutle_daemon activo.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if ! command -v docker &>/dev/null; then
    echo "Error: Docker no está instalado."
    exit 1
fi

docker compose build --quiet
docker compose run --rm tui_sshutle "$@"
