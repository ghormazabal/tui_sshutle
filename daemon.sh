#!/usr/bin/env bash
# daemon.sh — Gestiona el contenedor daemon (API HTTP) de TuiSshuttle.
#
# Uso:
#   ./daemon.sh start|stop|restart|status|logs|build
#
# El daemon expone http://127.0.0.1:18765 para la extensión GNOME.
# No levantar a la vez la TUI interactiva (./run.sh) sobre los mismos túneles.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

SERVICE="tui_sshutle_daemon"
API_URL="http://${TUI_SSHUTLE_API_HOST:-127.0.0.1}:${TUI_SSHUTLE_API_PORT:-18765}"

# ---------------------------------------------------------------------------
# Token de API para el health check (start/status).
# Prioridad: TUI_SSHUTLE_API_TOKEN ya exportado (no vacío) → si no, parseo
# de .env en la raíz del repo (o TUI_SSHUTLE_ENV_FILE). No se hace source
# del archivo (no se ejecutan expansiones ni comandos). El valor no se imprime.
# ---------------------------------------------------------------------------

_tui_trim() {
    local s="${1-}"
    s="${s#"${s%%[![:space:]]*}"}"
    s="${s%"${s##*[![:space:]]}"}"
    printf '%s' "$s"
}

tui_load_api_token() {
    if [ -n "${TUI_SSHUTLE_API_TOKEN:-}" ]; then
        return 0
    fi
    local env_file="${TUI_SSHUTLE_ENV_FILE:-$SCRIPT_DIR/.env}"
    [ -f "$env_file" ] || return 0
    local line value
    while IFS= read -r line || [ -n "$line" ]; do
        line="${line%$''}"
        line="$(_tui_trim "$line")"
        [ -z "$line" ] && continue
        [ "${line:0:1}" = "#" ] && continue
        if [ "${line#export }" != "$line" ]; then
            line="$(_tui_trim "${line#export }")"
        fi
        case "$line" in
            TUI_SSHUTLE_API_TOKEN=*)
                value="${line#TUI_SSHUTLE_API_TOKEN=}"
                value="$(_tui_trim "$value")"
                if [ "${#value}" -ge 2 ]; then
                    if [ "${value:0:1}" = '"' ] && [ "${value: -1}" = '"' ]; then
                        value="${value:1:${#value}-2}"
                    elif [ "${value:0:1}" = "'" ] && [ "${value: -1}" = "'" ]; then
                        value="${value:1:${#value}-2}"
                    fi
                fi
                TUI_SSHUTLE_API_TOKEN="$value"
                break
                ;;
        esac
    done < "$env_file"
}

tui_api_curl() {
    tui_load_api_token
    if [ -n "${TUI_SSHUTLE_API_TOKEN:-}" ]; then
        curl -fsS -H "X-Tui-Sshuttle-Token: ${TUI_SSHUTLE_API_TOKEN}" "$@"
    else
        curl -fsS "$@"
    fi
}

usage() {
    cat <<EOF
Uso: $0 <comando>

Comandos:
  start     Construye (si hace falta) y levanta el daemon en background
  stop      Detiene y elimina el contenedor daemon
  restart   stop + start
  status    Estado del contenedor + ping a la API
  logs      Sigue los logs del daemon (Ctrl+C para salir)
  build     Solo reconstruye la imagen

Variables opcionales:
  TUI_SSHUTLE_API_HOST   (default 127.0.0.1)
  TUI_SSHUTLE_API_PORT   (default 18765)
  TUI_SSHUTLE_API_TOKEN  (default vacío; si falta, se lee de .env)
EOF
}

cmd_start() {
    # Evita conflicto con la TUI efímera si sigue corriendo.
    if docker ps --format '{{.Names}}' | grep -qx 'tui_sshutle'; then
        echo "Aviso: el contenedor interactivo 'tui_sshutle' está en ejecución." >&2
        echo "        Páralo antes de usar el daemon (Ctrl+C en la TUI o docker stop)." >&2
        exit 1
    fi
    # PATH explícito por si nos invoca GNOME Shell con entorno mínimo.
    export PATH="/usr/local/bin:/usr/bin:/bin:${PATH:-}"
    docker compose --profile daemon build --quiet
    docker compose --profile daemon up -d "$SERVICE"
    # Esperar a que la API escuche (la extensión también hace polling).
    # Si hay token (entorno o .env), el curl lleva X-Tui-Sshuttle-Token.
    for i in $(seq 1 30); do
        if tui_api_curl "${API_URL}/api/health" >/dev/null 2>&1; then
            echo "Daemon iniciado. API: ${API_URL}/api/health"
            echo "Logs: ./daemon.sh logs"
            return 0
        fi
        sleep 1
    done
    echo "Contenedor arrancado pero la API aún no responde en ${API_URL}/api/health" >&2
    echo "Revisa: ./daemon.sh logs" >&2
    exit 1
}

cmd_stop() {
    docker compose --profile daemon stop "$SERVICE" 2>/dev/null || true
    docker compose --profile daemon rm -f "$SERVICE" 2>/dev/null || true
    echo "Daemon detenido."
}

cmd_status() {
    docker compose --profile daemon ps "$SERVICE" || true
    echo "---"
    if tui_api_curl "${API_URL}/api/health" 2>/dev/null; then
        echo
    else
        echo "API no responde en ${API_URL}/api/health"
    fi
}

cmd_logs() {
    docker compose --profile daemon logs -f "$SERVICE"
}

cmd_build() {
    docker compose --profile daemon build
}

tui_daemon_main() {
    cd "$SCRIPT_DIR"
    if ! command -v docker &>/dev/null; then
        echo "Error: Docker no está instalado." >&2
        exit 1
    fi
    case "${1:-}" in
        start)   cmd_start ;;
        stop)    cmd_stop ;;
        restart) cmd_stop; cmd_start ;;
        status)  cmd_status ;;
        logs)    cmd_logs ;;
        build)   cmd_build ;;
        -h|--help|help|"") usage; [[ -n "${1:-}" ]] || exit 1 ;;
        *) echo "Comando desconocido: $1" >&2; usage; exit 1 ;;
    esac
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    tui_daemon_main "$@"
fi
