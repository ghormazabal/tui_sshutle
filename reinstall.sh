#!/usr/bin/env bash
# reinstall.sh — Reinstala tras modificar el código (extensión y/o daemon).
#
# Uso típico después de editar la extensión GNOME:
#   ./reinstall.sh
#
# Tras cambiar Python/API/Dockerfile y querer levantar de nuevo el daemon:
#   ./reinstall.sh --all
#   ./reinstall.sh --daemon          # solo imagen + contenedor
#   ./reinstall.sh --extension       # solo extensión (igual que sin flags)
#
# Qué hace la parte de extensión:
#   1. Deshabilita tui-sshutle@local (si está activa)
#   2. Borra ~/.local/share/gnome-shell/extensions/tui-sshutle@local
#   3. Copia gnome-extension/tui-sshutle@local de nuevo
#   4. Compila schemas GSettings (glib-compile-schemas)
#   5. Vuelve a habilitar la extensión
#
# En Wayland hace falta cerrar sesión (o reiniciar GNOME) para cargar JS nuevo.
# En Xorg: Alt+F2 → r
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

UUID="tui-sshutle@local"
SRC="${SCRIPT_DIR}/gnome-extension/${UUID}"
DEST="${HOME}/.local/share/gnome-shell/extensions/${UUID}"

DO_EXTENSION=0
DO_DAEMON=0

usage() {
    cat <<EOF
Uso: $0 [opciones]

Sin opciones equivale a --extension.

Opciones:
  --extension, -e   Reinstala la extensión GNOME desde gnome-extension/
  --daemon, -d      Rebuild + restart del contenedor daemon (./daemon.sh)
  --all, -a         Extensión + daemon
  -h, --help        Esta ayuda

Ejemplos:
  $0                # solo extensión (después de tocar .js / CSS / schemas)
  $0 --daemon       # solo API/contenedor (después de tocar src/ o Dockerfile)
  $0 --all          # todo el stack de escritorio
EOF
}

# --- parse args ---
if [[ $# -eq 0 ]]; then
    DO_EXTENSION=1
else
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --extension|-e) DO_EXTENSION=1 ;;
            --daemon|-d)    DO_DAEMON=1 ;;
            --all|-a)       DO_EXTENSION=1; DO_DAEMON=1 ;;
            -h|--help)      usage; exit 0 ;;
            *)
                echo "Opción desconocida: $1" >&2
                usage
                exit 1
                ;;
        esac
        shift
    done
fi

log() { printf '==> %s\n' "$*"; }
warn() { printf '!!  %s\n' "$*" >&2; }

# ------------------------------------------------------------------
# Extensión GNOME
# ------------------------------------------------------------------
reinstall_extension() {
    if [[ ! -d "$SRC" ]]; then
        echo "No se encuentra el código fuente: ${SRC}" >&2
        exit 1
    fi

    log "Reinstalando extensión ${UUID}"

    if command -v gnome-extensions &>/dev/null; then
        if gnome-extensions list --enabled 2>/dev/null | grep -qx "$UUID"; then
            log "Deshabilitando extensión activa…"
            gnome-extensions disable "$UUID" 2>/dev/null || true
            # Breve pausa para que GNOME Shell suelte los módulos.
            sleep 1
        fi
    fi

    log "Copiando ${SRC} → ${DEST}"
    mkdir -p "$(dirname "$DEST")"
    rm -rf "$DEST"
    cp -a "$SRC" "$DEST"

    SCHEMA_DIR="${DEST}/schemas"
    if [[ -d "$SCHEMA_DIR" ]]; then
        if ! command -v glib-compile-schemas &>/dev/null; then
            warn "glib-compile-schemas no está en PATH (instala libglib2.0-bin)."
            exit 1
        fi
        glib-compile-schemas "$SCHEMA_DIR"
        log "Esquemas compilados: ${SCHEMA_DIR}/gschemas.compiled"
    fi

    if command -v gnome-extensions &>/dev/null; then
        if gnome-extensions enable "$UUID" 2>/dev/null; then
            log "Extensión habilitada: ${UUID}"
        else
            warn "No se pudo habilitar automáticamente. Ejecuta:"
            warn "  gnome-extensions enable ${UUID}"
        fi
    else
        warn "comando gnome-extensions no disponible; habilita la extensión a mano."
    fi

    echo
    log "Extensión reinstalada en: ${DEST}"
    echo
    echo "Para cargar el código nuevo en GNOME Shell:"
    echo "  • Wayland: cierra sesión y vuelve a entrar (o reinicia)."
    echo "  • Xorg:    Alt+F2 → escribe r → Enter"
    echo
}

# ------------------------------------------------------------------
# Daemon Docker
# ------------------------------------------------------------------
reinstall_daemon() {
    if [[ ! -x "${SCRIPT_DIR}/daemon.sh" ]]; then
        echo "No se encuentra daemon.sh ejecutable." >&2
        exit 1
    fi

    log "Rebuild + restart del daemon"
    # build explícito para recoger cambios de src/Dockerfile, luego restart.
    "${SCRIPT_DIR}/daemon.sh" build
    "${SCRIPT_DIR}/daemon.sh" restart
    echo
    "${SCRIPT_DIR}/daemon.sh" status || true
    echo
}

# ------------------------------------------------------------------
# Main
# ------------------------------------------------------------------
[[ "$DO_DAEMON" -eq 1 ]] && reinstall_daemon
[[ "$DO_EXTENSION" -eq 1 ]] && reinstall_extension

log "Listo."
