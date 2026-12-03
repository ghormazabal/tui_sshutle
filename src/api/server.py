"""HTTP API del daemon TuiSshuttle (stdlib, sin frameworks).

Diseño
------
- Escucha solo en loopback (por defecto ``127.0.0.1:18765``) porque el
  contenedor usa ``network_mode: host``: el puerto queda en el host y la
  extensión GNOME puede hacer fetch sin Docker port-mapping.
- Autenticación opcional por token compartido (header
  ``X-Tui-Sshuttle-Token`` o query ``?token=``) vía env
  ``TUI_SSHUTLE_API_TOKEN``. Si el token está vacío, la API es abierta en
  localhost (aceptable en escritorio de un solo usuario).
- CORS permisivo en GET/OPTIONS para facilitar pruebas desde herramientas
  locales; la extensión GNOME usa Soup/Gio, no un navegador.

Hilos
-----
``ThreadingHTTPServer`` atiende cada request en un hilo. Las operaciones
largas (probe ansible, arranque reverse+Squid) ya son asíncronas dentro de
TunnelService/TunnelManager, así que los POST de connect responden al instante
con 202/200 y el cliente hace polling de ``GET /api/tunnels``.
"""

from __future__ import annotations

import json
import logging
import os
import re
import signal
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable
from urllib.parse import parse_qs, unquote, urlparse

from src.build_info import BUILD_DATE, VERSION
from src.core.secret_store import (
    api_lock,
    api_migrate,
    api_rekey,
    api_set_storage,
    api_unlock,
    vault_status,
)
from src.core.tunnel_service import TunnelService

logger = logging.getLogger("tui_sshutle.api")

# Puerto por defecto: 18765 = "TS" en teclado telefónico aproximado + sshutle.
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 18765

# Rutas con parámetro {id}: regex compiladas una vez.
_RE_TUNNEL = re.compile(r"^/api/tunnels/([^/]+)$")
_RE_CONNECT = re.compile(r"^/api/tunnels/([^/]+)/connect$")
_RE_DISCONNECT = re.compile(r"^/api/tunnels/([^/]+)/disconnect$")
_RE_TOGGLE = re.compile(r"^/api/tunnels/([^/]+)/toggle$")
_RE_TRAFFIC = re.compile(r"^/api/tunnels/([^/]+)/traffic$")
_RE_LOG = re.compile(r"^/api/tunnels/([^/]+)/log$")
_RE_PASSWORD = re.compile(r"^/api/tunnels/([^/]+)/password$")


def _env_host() -> str:
    return os.environ.get("TUI_SSHUTLE_API_HOST", DEFAULT_HOST)


def _env_port() -> int:
    raw = os.environ.get("TUI_SSHUTLE_API_PORT", str(DEFAULT_PORT))
    try:
        return int(raw)
    except ValueError:
        return DEFAULT_PORT


def _env_token() -> str:
    return os.environ.get("TUI_SSHUTLE_API_TOKEN", "").strip()


class ApiHandler(BaseHTTPRequestHandler):
    """Despacha rutas REST hacia TunnelService.

    No usa frameworks: el matching es explícito para que el contrato de la
    API quede documentado en un solo archivo (ver también docs/api.md).
    """

    server_version = f"TuiSshuttleAPI/{VERSION}"

    # ------------------------------------------------------------------
    # Infra HTTP
    # ------------------------------------------------------------------

    def log_message(self, fmt: str, *args: Any) -> None:
        # Redirige el log ruidoso de BaseHTTPRequestHandler a logging.
        # Nunca volcar el body de /password (el requestline no lo incluye;
        # igual no interpolamos el JSON).
        path = urlparse(self.path).path
        p = path.rstrip("/")
        if p.endswith("/password") or p.endswith("/unlock") or p.endswith("/rekey"):
            logger.info("%s - %s %s (body omitido)", self.address_string(), self.command, path)
            return
        logger.info("%s - %s", self.address_string(), fmt % args)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except (UnicodeDecodeError, json.JSONDecodeError):
            return {}

    def _send(
        self,
        status: int,
        body: Any,
        *,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        payload = json.dumps(body, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        # CORS: útil para depurar con curl/fetch desde el host.
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Tui-Sshuttle-Token")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS")
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self.end_headers()
        self.wfile.write(payload)

    def _unauthorized(self) -> None:
        self._send(401, {"ok": False, "error": "token inválido o ausente"})

    def _check_auth(self) -> bool:
        """Valida el token si ``TUI_SSHUTLE_API_TOKEN`` está definido."""
        expected = _env_token()
        if not expected:
            return True
        header = self.headers.get("X-Tui-Sshuttle-Token", "")
        if header == expected:
            return True
        # Fallback query string (útil en Soup sin headers custom en algunos paths).
        query = parse_qs(urlparse(self.path).query)
        tokens = query.get("token", [])
        return bool(tokens) and tokens[0] == expected

    def _path_only(self) -> str:
        return urlparse(self.path).path.rstrip("/") or "/"

    # ------------------------------------------------------------------
    # OPTIONS / GET / POST
    # ------------------------------------------------------------------

    def do_OPTIONS(self) -> None:  # noqa: N802 — nombre requerido por BaseHTTPRequestHandler
        self._send(204, {})

    def do_GET(self) -> None:  # noqa: N802
        if not self._check_auth():
            self._unauthorized()
            return
        path = self._path_only()
        routes: list[tuple[re.Pattern[str] | str, Callable[[re.Match[str] | None], None]]] = [
            ("/api/health", lambda _m: self._health()),
            ("/api/status", lambda _m: self._status()),
            ("/api/settings", lambda _m: self._settings_get()),
            ("/api/vault/status", lambda _m: self._vault_status()),
            ("/api/tunnels", lambda _m: self._list_tunnels()),
            ("/api/squid", lambda _m: self._squid()),
            (_RE_TRAFFIC, lambda m: self._traffic(unquote(m.group(1)) if m else "")),
            (_RE_LOG, lambda m: self._log(unquote(m.group(1)) if m else "")),
            (_RE_TUNNEL, lambda m: self._one_tunnel(unquote(m.group(1)) if m else "")),
        ]
        for pattern, handler in routes:
            if isinstance(pattern, str):
                if path == pattern:
                    handler(None)
                    return
            else:
                match = pattern.match(path)
                if match:
                    handler(match)
                    return
        self._send(404, {"ok": False, "error": f"ruta no encontrada: {path}"})

    def do_POST(self) -> None:  # noqa: N802
        if not self._check_auth():
            self._unauthorized()
            return
        body = self._read_json()
        path = self._path_only()

        pw_match = _RE_PASSWORD.match(path)
        if pw_match:
            self._put_password(unquote(pw_match.group(1)), body)
            return

        if path == "/api/vault/unlock":
            self._vault_unlock(body)
            return
        if path == "/api/vault/lock":
            ok, status, msg, payload = api_lock()
            self._send(status, {"ok": ok, "message": msg, **(payload or {})})
            return
        if path == "/api/vault/rekey":
            self._vault_rekey(body)
            return
        if path == "/api/vault/migrate":
            self._vault_migrate(body)
            return

        if path == "/api/tunnels/connect-all":
            result = TunnelService.connect_all()
            self._send(200, {"ok": True, **result})
            return
        if path == "/api/tunnels/disconnect-all":
            ok, msg = TunnelService.disconnect_all()
            self._send(200, {"ok": ok, "message": msg})
            return
        if path == "/api/reload":
            # La config se lee del YAML en cada snapshot/connect; este endpoint
            # existe para que el cliente fuerce un refresco explícito y reciba
            # el snapshot actualizado tras editar tunnels.yaml en disco.
            snap = TunnelService.snapshot()
            self._send(200, {"ok": True, "message": "configuración releída", **snap})
            return

        for pattern, action in (
            (_RE_CONNECT, "connect"),
            (_RE_DISCONNECT, "disconnect"),
            (_RE_TOGGLE, "toggle"),
        ):
            match = pattern.match(path)
            if not match:
                continue
            tunnel_id = unquote(match.group(1))
            if action == "connect":
                ok, msg = TunnelService.connect(tunnel_id)
            elif action == "disconnect":
                ok, msg = TunnelService.disconnect(tunnel_id)
            else:
                ok, msg = TunnelService.toggle(tunnel_id)
            status_code = 200 if ok else 400
            self._send(status_code, {"ok": ok, "message": msg, "id": tunnel_id})
            return

        self._send(404, {"ok": False, "error": f"ruta no encontrada: {path}"})

    def do_PUT(self) -> None:  # noqa: N802
        if not self._check_auth():
            self._unauthorized()
            return
        path = self._path_only()
        if path in ("/api/settings", "/api/vault/storage"):
            self._put_storage(self._read_json())
            return
        pw_match = _RE_PASSWORD.match(path)
        if pw_match:
            self._put_password(unquote(pw_match.group(1)), self._read_json())
            return
        self._update_tunnel(already_authed=True)

    def do_PATCH(self) -> None:  # noqa: N802
        self._update_tunnel()

    def do_DELETE(self) -> None:  # noqa: N802
        if not self._check_auth():
            self._unauthorized()
            return
        path = self._path_only()
        pw_match = _RE_PASSWORD.match(path)
        if not pw_match:
            self._send(404, {"ok": False, "error": f"ruta no encontrada: {path}"})
            return
        tunnel_id = unquote(pw_match.group(1))
        ok, status, msg, payload = TunnelService.delete_tunnel_password(tunnel_id)
        if not ok:
            self._send(status, {"ok": False, "error": msg, "id": tunnel_id})
            return
        self._send(status, {"ok": True, "message": msg, **(payload or {})})

    def _put_password(self, tunnel_id: str, body: dict) -> None:
        password = body.get("password") if isinstance(body, dict) else None
        auth_mode = body.get("auth_mode") if isinstance(body, dict) else None
        ok, status, msg, payload = TunnelService.set_tunnel_password(
            tunnel_id, password, auth_mode=auth_mode,
        )
        if not ok:
            self._send(status, {"ok": False, "error": msg, "id": tunnel_id})
            return
        self._send(status, {"ok": True, "message": msg, **(payload or {})})

    def _update_tunnel(self, *, already_authed: bool = False) -> None:
        """PUT/PATCH /api/tunnels/{id} — actualiza definición en tunnels.yaml."""
        if not already_authed and not self._check_auth():
            self._unauthorized()
            return
        path = self._path_only()
        match = _RE_TUNNEL.match(path)
        if not match:
            self._send(404, {"ok": False, "error": f"ruta no encontrada: {path}"})
            return
        tunnel_id = unquote(match.group(1))
        body = self._read_json()
        ok, msg, tunnel = TunnelService.update_definition(tunnel_id, body)
        if not ok:
            self._send(400, {"ok": False, "error": msg, "id": tunnel_id})
            return
        self._send(200, {"ok": True, "message": msg, "tunnel": tunnel})

    # ------------------------------------------------------------------
    # Handlers de lectura
    # ------------------------------------------------------------------

    def _health(self) -> None:
        self._send(
            200,
            {
                "ok": True,
                "service": "tui_sshutle",
                "mode": "daemon",
                "version": VERSION,
                "build_date": BUILD_DATE,
            },
        )

    def _status(self) -> None:
        snap = TunnelService.snapshot()
        self._send(
            200,
            {
                "ok": True,
                "version": VERSION,
                "counts": snap["counts"],
                "squid": snap["squid"],
                "password_storage": snap.get("password_storage", "plain"),
                "vault": snap.get("vault"),
            },
        )

    def _settings_get(self) -> None:
        st = vault_status()
        self._send(200, {"ok": True, "password_storage": st.get("storage", "plain"), "vault": st})

    def _vault_status(self) -> None:
        st = vault_status()
        self._send(200, {"ok": True, **st})

    def _vault_unlock(self, body: dict) -> None:
        master = body.get("master") if isinstance(body, dict) else None
        confirm = None
        if isinstance(body, dict):
            if "confirm" in body:
                confirm = body.get("confirm")
            elif "master_confirm" in body:
                confirm = body.get("master_confirm")
        ok, status, msg, payload = api_unlock(master, confirm)
        if not ok:
            self._send(status, {"ok": False, "error": msg})
            return
        self._send(status, {"ok": True, "message": msg, **(payload or {})})

    def _vault_rekey(self, body: dict) -> None:
        old = body.get("old") if isinstance(body, dict) else None
        new = body.get("new") if isinstance(body, dict) else None
        new_confirm = body.get("new_confirm") if isinstance(body, dict) else None
        ok, status, msg, payload = api_rekey(old, new, new_confirm)
        if not ok:
            self._send(status, {"ok": False, "error": msg})
            return
        self._send(status, {"ok": True, "message": msg, **(payload or {})})

    def _vault_migrate(self, body: dict) -> None:
        delete_plaintext = bool(body.get("delete_plaintext")) if isinstance(body, dict) else False
        ok, status, msg, payload = api_migrate(delete_plaintext=delete_plaintext)
        if not ok:
            self._send(status, {"ok": False, "error": msg})
            return
        self._send(status, {"ok": True, "message": msg, **(payload or {})})

    def _put_storage(self, body: dict) -> None:
        mode = body.get("password_storage") if isinstance(body, dict) else None
        ok, status, msg, payload = api_set_storage(mode)
        if not ok:
            self._send(status, {"ok": False, "error": msg})
            return
        self._send(status, {
            "ok": True,
            "message": msg,
            "password_storage": (payload or {}).get("storage"),
            **(payload or {}),
        })

    def _list_tunnels(self) -> None:
        snap = TunnelService.snapshot()
        self._send(200, {"ok": True, **snap})

    def _one_tunnel(self, tunnel_id: str) -> None:
        snap = TunnelService.snapshot()
        for item in snap["tunnels"]:
            if item["id"] == tunnel_id:
                self._send(200, {"ok": True, "tunnel": item})
                return
        self._send(404, {"ok": False, "error": f"túnel '{tunnel_id}' no encontrado"})

    def _traffic(self, tunnel_id: str) -> None:
        snap = TunnelService.snapshot()
        for item in snap["tunnels"]:
            if item["id"] == tunnel_id:
                self._send(
                    200,
                    {
                        "ok": True,
                        "id": tunnel_id,
                        "traffic_bps": item["traffic_bps"],
                        "traffic_history": item["traffic_history"],
                        "reverse_traffic_bps": item["reverse_traffic_bps"],
                        "reverse_traffic_history": item["reverse_traffic_history"],
                    },
                )
                return
        self._send(404, {"ok": False, "error": f"túnel '{tunnel_id}' no encontrado"})

    def _log(self, tunnel_id: str) -> None:
        # Aceptamos id lógico o id:rev
        base = tunnel_id[:-4] if tunnel_id.endswith(":rev") else tunnel_id
        if TunnelService.find_definition(base) is None and not tunnel_id.endswith(":rev"):
            self._send(404, {"ok": False, "error": f"túnel '{tunnel_id}' no encontrado"})
            return
        data = TunnelService.get_log(base if not tunnel_id.endswith(":rev") else tunnel_id)
        if tunnel_id.endswith(":rev"):
            # Solo líneas del reverse pedido
            from src.core.tunnel_manager import TunnelManager

            self._send(
                200,
                {
                    "ok": True,
                    "id": tunnel_id,
                    "lines": TunnelManager.get().get_output(tunnel_id),
                    "reverse_lines": [],
                },
            )
            return
        self._send(200, {"ok": True, **data})

    def _squid(self) -> None:
        snap = TunnelService.snapshot()
        self._send(200, {"ok": True, "squid": snap["squid"]})


class ApiServer:
    """Ciclo de vida del servidor HTTP del daemon."""

    def __init__(self, host: str | None = None, port: int | None = None) -> None:
        self.host = host or _env_host()
        self.port = port if port is not None else _env_port()
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def serve_forever(self) -> None:
        """Bloquea el hilo actual sirviendo requests (modo daemon principal)."""
        self._httpd = ThreadingHTTPServer((self.host, self.port), ApiHandler)
        # Reutilizar puerto tras reinicios rápidos del contenedor.
        self._httpd.allow_reuse_address = True
        logger.info(
            "API TuiSshuttle escuchando en http://%s:%s (version %s)",
            self.host,
            self.port,
            VERSION,
        )
        try:
            self._httpd.serve_forever()
        finally:
            self._httpd.server_close()

    def start_background(self) -> None:
        """Arranca el servidor en un hilo daemon (útil si se embebe en la TUI)."""
        self._thread = threading.Thread(target=self.serve_forever, daemon=True, name="api-server")
        self._thread.start()

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()


def run_daemon() -> None:
    """Punto de entrada del modo daemon (sin TTY).

    1. Configura logging a stdout (visible con ``docker logs``).
    2. Instala handlers SIGTERM/SIGINT para cortar túneles al parar el contenedor.
    3. Sirve la API hasta señal de parada.
    """
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        stream=sys.stdout,
    )

    server = ApiServer()

    def _shutdown(signum: int, _frame: Any) -> None:
        logger.info("Señal %s recibida — desconectando túneles y parando API", signum)
        try:
            TunnelService.disconnect_all()
        except Exception as exc:  # noqa: BLE001 — shutdown best-effort
            logger.warning("Error al desconectar túneles: %s", exc)
        server.stop()

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)

    # Fuerza creación del singleton TunnelManager (inicia hilo de tráfico).
    from src.core.tunnel_manager import TunnelManager

    TunnelManager.get()
    logger.info("TunnelManager listo — modo daemon headless")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        _shutdown(signal.SIGINT, None)
