#!/usr/bin/env bash
# install-gnome-extension.sh — Instala tui-sshutle@local en el usuario actual.
#
# Copia la extensión a ~/.local/share/gnome-shell/extensions/, compila el
# esquema GSettings y recuerda habilitarla (Extension Manager / gnome-extensions).
#
# Tras instalar en sesión Wayland suele hacer falta cerrar sesión o Alt+F2 → r
# (solo Xorg) para recargar GNOME Shell.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC="${SCRIPT_DIR}/gnome-extension/tui-sshutle@local"
UUID="tui-sshutle@local"
DEST="${HOME}/.local/share/gnome-shell/extensions/${UUID}"

if [[ ! -d "$SRC" ]]; then
    echo "No se encuentra ${SRC}" >&2
    exit 1
fi

mkdir -p "$(dirname "$DEST")"
rm -rf "$DEST"
cp -a "$SRC" "$DEST"

# Compilar esquemas GSettings (requerido para getSettings() / prefs).
SCHEMA_DIR="${DEST}/schemas"
if [[ -d "$SCHEMA_DIR" ]]; then
    glib-compile-schemas "$SCHEMA_DIR"
    echo "Esquemas compilados en ${SCHEMA_DIR}"
fi

echo "Extensión instalada en: ${DEST}"
echo
echo "Siguiente paso:"
echo "  1. Levanta el daemon:  ./daemon.sh start"
echo "  2. Habilita la extensión:"
echo "       gnome-extensions enable ${UUID}"
echo "     o usa Extension Manager / GNOME Tweaks."
echo "  3. Recarga GNOME Shell (Xorg: Alt+F2 → r) o cierra sesión (Wayland)."
echo
if command -v gnome-extensions &>/dev/null; then
    gnome-extensions enable "$UUID" 2>/dev/null && echo "Extensión habilitada." || \
        echo "No se pudo habilitar automáticamente (¿Shell no listo?). Hazlo a mano."
fi
