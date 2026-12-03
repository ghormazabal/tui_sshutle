"""TunnelService – Orquestación de alto nivel sobre TunnelManager + Squid.

Este módulo concentra la lógica de negocio que antes vivía solo en la TUI
(ConnectScreen): comprobar dependencias entre túneles, arrancar Squid cuando
hace falta, y lanzar sshuttle / reverse / both según el tipo configurado.

Tanto la TUI como el daemon HTTP (API para la extensión GNOME) deben usar
esta capa, de modo que conectar un túnel desde el panel o desde la terminal
siga exactamente el mismo flujo.
"""

from __future__ import annotations

import threading
from typing import Any

from src.core.config_manager import get_squid_config, get_tunnels, save_tunnels
from src.core.docker_manager import DockerManager
from src.core.password_store import DEFAULT_AUTH_MODE, normalize_auth_mode
from src.core.secret_store import (
    VaultLockedError,
    delete_password,
    has_password,
    set_password,
    vault_status,
)
from src.core.tunnel_manager import TunnelManager, TunnelStatus
from src.core.usage_store import get_usage, record_connect, sort_tunnels_by_usage


# Estados en los que un túnel se considera "en curso" (no se vuelve a conectar).
_BUSY: frozenset[TunnelStatus] = frozenset(
    ("connecting", "connected", "probing", "slow")
)


class TunnelService:
    """Fachada estable para conectar / desconectar / consultar túneles.

    No mantiene estado propio: delega en TunnelManager (procesos) y en
    config_manager (definición YAML). Es thread-safe en la medida en que
    TunnelManager y DockerManager ya lo son.
    """

    # ------------------------------------------------------------------
    # Consultas (lectura)
    # ------------------------------------------------------------------

    @staticmethod
    def list_definitions() -> list[dict]:
        """Devuelve las entradas crudas de ``tunnels.yaml``."""
        return get_tunnels()

    @classmethod
    def find_definition(cls, tunnel_id: str) -> dict | None:
        """Busca un túnel por ``id`` lógico (sin sufijo ``:rev``)."""
        for tunnel in cls.list_definitions():
            if tunnel.get("id") == tunnel_id:
                return tunnel
        return None

    @classmethod
    def snapshot(cls) -> dict[str, Any]:
        """Estado completo para la API / UI externa.

        Incluye, por cada túnel definido en YAML:
        - metadatos de configuración
        - status / latency del proceso principal
        - status del reverse (si type=both)
        - tráfico actual e historial (bytes/s, últimos 60 s)
        - connect_count / last_used (uso persistente)

        La lista ``tunnels`` se ordena por uso (más usados primero).
        """
        tm = TunnelManager.get()
        vault_meta = vault_status()
        tunnels_out: list[dict[str, Any]] = []
        counts = {
            "total": 0,
            "connected": 0,
            "connecting": 0,
            "error": 0,
            "unreachable": 0,
            "disconnected": 0,
            "other": 0,
        }

        for tunnel in cls.list_definitions():
            tid = tunnel["id"]
            status = tm.get_status(tid)
            latency = tm.get_latency(tid)
            t_type = tunnel.get("type", "sshuttle")

            # Para type=both el reverse vive bajo tid:rev
            rev_status: TunnelStatus | None = None
            if t_type == "both":
                rev_status = tm.get_status(tid + ":rev")

            # Tráfico: principal + reverse (si aplica)
            traffic_main = tm.get_traffic_history(tid)
            traffic_rev = (
                tm.get_traffic_history(tid + ":rev") if t_type == "both" else []
            )

            usage = get_usage(tid)
            try:
                auth_mode = normalize_auth_mode(tunnel.get("auth_mode"))
            except ValueError:
                auth_mode = DEFAULT_AUTH_MODE
            stored = has_password(tid, tunnel.get("remote"))
            vault_locked = bool(vault_meta.get("storage") == "vault" and vault_meta.get("locked"))
            item = {
                "id": tid,
                "name": tunnel.get("name", tid),
                "description": tunnel.get("description", ""),
                "remote": tunnel.get("remote", ""),
                "type": t_type,
                "networks": tunnel.get("networks", []),
                "local_port": tunnel.get("local_port"),
                "remote_port": tunnel.get("remote_port"),
                "squid": bool(tunnel.get("squid")),
                "depends_on": tunnel.get("depends_on"),
                "auth_mode": auth_mode,
                "has_password": stored,
                "vault_locked": vault_locked,
                "connect_count": usage["connect_count"],
                "last_used": usage["last_used"],
                "status": status,
                "latency": latency,
                "reverse_status": rev_status,
                "traffic_bps": traffic_main[-1] if traffic_main else 0,
                "traffic_history": traffic_main,
                "reverse_traffic_bps": traffic_rev[-1] if traffic_rev else 0,
                "reverse_traffic_history": traffic_rev,
            }
            tunnels_out.append(item)

            counts["total"] += 1
            if status in counts:
                counts[status] += 1
            elif status in ("probing", "slow"):
                counts["connecting"] += 1
            else:
                counts["other"] += 1

        tunnels_out = sort_tunnels_by_usage(tunnels_out)

        squid_cfg = get_squid_config()
        return {
            "tunnels": tunnels_out,
            "counts": counts,
            "password_storage": vault_meta.get("storage", "plain"),
            "vault": vault_meta,
            "squid": {
                "name": squid_cfg.get("name", "squid"),
                "status": DockerManager.squid_status(squid_cfg.get("name", "squid")),
                "port": squid_cfg.get("port", 3128),
            },
        }

    @classmethod
    def get_log(cls, tunnel_id: str, include_reverse: bool = True) -> dict[str, Any]:
        """Salida capturada del proceso (y del reverse si type=both)."""
        tm = TunnelManager.get()
        definition = cls.find_definition(tunnel_id)
        lines = tm.get_output(tunnel_id)
        rev_lines: list[str] = []
        if include_reverse and definition and definition.get("type") == "both":
            rev_lines = tm.get_output(tunnel_id + ":rev")
        elif include_reverse and tunnel_id.endswith(":rev"):
            rev_lines = []
        return {
            "id": tunnel_id,
            "lines": lines,
            "reverse_lines": rev_lines,
        }

    # ------------------------------------------------------------------
    # Mutaciones (escritura)
    # ------------------------------------------------------------------

    @classmethod
    def connect(cls, tunnel_id: str) -> tuple[bool, str]:
        """Conecta un túnel por id.

        Returns:
            (ok, mensaje) — ok=False si no se puede iniciar (falta definición,
            dependencia no satisfecha, ya conectado, etc.). El arranque real
            es asíncrono: tras ok=True el status pasa por probing/connecting.
        """
        tunnel = cls.find_definition(tunnel_id)
        if tunnel is None:
            return False, f"Túnel '{tunnel_id}' no encontrado en la configuración"

        tm = TunnelManager.get()
        status = tm.get_status(tunnel_id)
        if status in _BUSY:
            return False, f"Túnel '{tunnel_id}' ya está en estado '{status}'"

        # Dependencia explícita (depends_on): el padre debe estar connected.
        depends_on = tunnel.get("depends_on")
        if depends_on and tm.get_status(depends_on) != "connected":
            parent = cls.find_definition(depends_on)
            parent_name = (parent or {}).get("name", depends_on)
            return False, f"Requiere que '{parent_name}' esté conectado primero"

        t_type = tunnel.get("type", "sshuttle")
        needs_sshuttle = t_type in ("sshuttle", "both")
        needs_reverse = t_type in ("reverse", "both")
        try:
            auth_mode = normalize_auth_mode(tunnel.get("auth_mode"))
        except ValueError:
            auth_mode = DEFAULT_AUTH_MODE

        if needs_sshuttle:
            tm.connect(
                tunnel_id,
                tunnel["remote"],
                tunnel.get("networks", []),
                skip_probe=bool(depends_on),
                auth_mode=auth_mode,
            )

        if needs_reverse:
            # Squid + ssh -R en hilo para no bloquear al llamador (API/TUI).
            threading.Thread(
                target=cls._start_reverse,
                args=(tunnel, t_type),
                daemon=True,
                name=f"reverse-{tunnel_id}",
            ).start()

        record_connect(tunnel_id)
        return True, f"Conexión de '{tunnel.get('name', tunnel_id)}' iniciada"

    @classmethod
    def _start_reverse(cls, tunnel: dict, t_type: str) -> None:
        """Arranca Squid (si squid:true) y luego el túnel SSH inverso."""
        tm = TunnelManager.get()
        rev_id = tunnel["id"] + (":rev" if t_type == "both" else "")

        if tunnel.get("squid"):
            ok, msg = DockerManager.ensure_squid(get_squid_config())
            if not ok:
                # Pre-requisito fallido: no lanzamos ssh -R; el panel verá error.
                tm.mark_error(rev_id, f"[squid] {msg}", tunnel_type="reverse")
                return

        try:
            auth_mode = normalize_auth_mode(tunnel.get("auth_mode"))
        except ValueError:
            auth_mode = DEFAULT_AUTH_MODE
        tm.connect_reverse(
            rev_id,
            tunnel["remote"],
            tunnel.get("local_port", 3128),
            tunnel.get("remote_port", 3128),
            auth_mode=auth_mode,
        )

    @classmethod
    def disconnect(cls, tunnel_id: str) -> tuple[bool, str]:
        """Desconecta un túnel (y su ``:rev`` si existe)."""
        tm = TunnelManager.get()
        if cls.find_definition(tunnel_id) is None and not tm.has_runtime(tunnel_id):
            return False, f"Túnel '{tunnel_id}' no encontrado"
        tm.disconnect(tunnel_id)
        return True, f"Desconexión de '{tunnel_id}' solicitada"

    @classmethod
    def connect_all(cls) -> dict[str, Any]:
        """Intenta conectar todos los túneles definidos.

        Respeta ``depends_on``: si el padre no está connected, se omite
        (el cliente puede reintentar tras conectar el padre).
        """
        started: list[str] = []
        skipped: list[dict[str, str]] = []
        for tunnel in cls.list_definitions():
            ok, msg = cls.connect(tunnel["id"])
            if ok:
                started.append(tunnel["id"])
            else:
                skipped.append({"id": tunnel["id"], "reason": msg})
        return {"started": started, "skipped": skipped}

    @classmethod
    def disconnect_all(cls) -> tuple[bool, str]:
        """Termina todos los procesos gestionados por TunnelManager."""
        TunnelManager.get().disconnect_all()
        return True, "Todos los túneles desconectados"

    @classmethod
    def toggle(cls, tunnel_id: str) -> tuple[bool, str]:
        """Alterna conexión: si está busy → disconnect; si no → connect."""
        status = TunnelManager.get().get_status(tunnel_id)
        if status in _BUSY:
            return cls.disconnect(tunnel_id)
        return cls.connect(tunnel_id)

    # ------------------------------------------------------------------
    # CRUD de definición YAML (para TUI / extensión GNOME)
    # ------------------------------------------------------------------

    @classmethod
    def update_definition(cls, tunnel_id: str, patch: dict[str, Any]) -> tuple[bool, str, dict | None]:
        """Actualiza atributos de un túnel en ``tunnels.yaml``.

        Campos editables: name, description, remote, type, networks,
        local_port, remote_port, squid, depends_on, auth_mode.
        El ``id`` no cambia (es la clave estable de la API /
        depends_on). La contraseña NO va en el YAML.

        Returns:
            (ok, mensaje, definición_resultante | None)
        """
        if not isinstance(patch, dict):
            return False, "cuerpo JSON inválido", None

        tunnels = list(cls.list_definitions())
        idx = next((i for i, t in enumerate(tunnels) if t.get("id") == tunnel_id), None)
        if idx is None:
            return False, f"Túnel '{tunnel_id}' no encontrado", None

        current = dict(tunnels[idx])
        # No permitir renombrar id desde el patch (rompe depends_on / runtime).
        patch = {k: v for k, v in patch.items() if k != "id"}

        allowed = {
            "name", "description", "remote", "type", "networks",
            "local_port", "remote_port", "squid", "depends_on",
            "auth_mode",
        }
        unknown = set(patch) - allowed
        if unknown:
            return False, f"campos no permitidos: {', '.join(sorted(unknown))}", None

        merged = {**current, **patch}

        # Normalizar / validar
        name = str(merged.get("name", "")).strip()
        remote = str(merged.get("remote", "")).strip()
        if not name or not remote:
            return False, "name y remote son obligatorios", None

        t_type = str(merged.get("type", "sshuttle")).strip().lower()
        if t_type not in ("sshuttle", "reverse", "both"):
            return False, "type debe ser sshuttle | reverse | both", None

        clean: dict[str, Any] = {
            "id": tunnel_id,
            "name": name,
            "description": str(merged.get("description", "") or ""),
            "remote": remote,
            "type": t_type,
        }

        if t_type in ("sshuttle", "both"):
            networks = merged.get("networks", [])
            if isinstance(networks, str):
                networks = [ln.strip() for ln in networks.splitlines() if ln.strip()]
            if not isinstance(networks, list):
                return False, "networks debe ser una lista de CIDR", None
            networks = [str(n).strip() for n in networks if str(n).strip()]
            if not networks:
                return False, "sshuttle/both requiere al menos una red en networks", None
            clean["networks"] = networks

        try:
            auth_mode = normalize_auth_mode(merged.get("auth_mode"))
        except ValueError as exc:
            return False, str(exc), None
        if auth_mode != DEFAULT_AUTH_MODE:
            clean["auth_mode"] = auth_mode

        if t_type in ("reverse", "both"):
            try:
                clean["local_port"] = int(merged.get("local_port", 3128))
                clean["remote_port"] = int(merged.get("remote_port", 3128))
            except (TypeError, ValueError):
                return False, "local_port y remote_port deben ser enteros", None
            clean["squid"] = bool(merged.get("squid", False))

        depends = merged.get("depends_on", current.get("depends_on"))
        # Explicit null / "" en el patch → eliminar depends_on
        if "depends_on" in patch:
            raw_dep = patch.get("depends_on")
            if raw_dep is None or str(raw_dep).strip() == "":
                depends = None
            else:
                depends = str(raw_dep).strip()

        if depends:
            dep = str(depends).strip()
            if dep == tunnel_id:
                return False, "depends_on no puede apuntar a sí mismo", None
            clean["depends_on"] = dep

        tunnels[idx] = clean
        try:
            save_tunnels(tunnels)
        except OSError as exc:
            return False, f"no se pudo guardar tunnels.yaml: {exc}", None

        return True, f"Túnel '{tunnel_id}' actualizado", cls._public_definition(clean)

    @classmethod
    def _public_definition(cls, tunnel: dict) -> dict[str, Any]:
        """Definición para API/UI: auth_mode + has_password, sin secreto."""
        tid = str(tunnel.get("id") or "")
        try:
            auth_mode = normalize_auth_mode(tunnel.get("auth_mode"))
        except ValueError:
            auth_mode = DEFAULT_AUTH_MODE
        out = dict(tunnel)
        out["auth_mode"] = auth_mode
        stored = has_password(tid, tunnel.get("remote")) if tid else False
        meta = vault_status()
        out["has_password"] = stored
        out["vault_locked"] = bool(meta.get("storage") == "vault" and meta.get("locked"))
        return out

    @classmethod
    def set_tunnel_password(
        cls,
        tunnel_id: str,
        password: object,
        auth_mode: object | None = None,
    ) -> tuple[bool, int, str, dict | None]:
        """Guarda o borra la contraseña. No devuelve el secreto.

        Returns:
            (ok, http_status, mensaje, payload | None)
        """
        tunnel = cls.find_definition(tunnel_id)
        if tunnel is None:
            return False, 404, f"túnel '{tunnel_id}' no encontrado", None
        try:
            set_password(tunnel_id, str(password or ""))
        except VaultLockedError:
            return False, 423, "vault bloqueado: desbloqueá con POST /api/vault/unlock", None
        except ValueError as exc:
            return False, 400, str(exc), None
        if auth_mode is not None and str(auth_mode).strip() != "":
            ok, msg, updated = cls.update_definition(
                tunnel_id, {"auth_mode": auth_mode},
            )
            if not ok:
                return False, 400, msg, None
            tunnel = updated or tunnel
        payload = {
            "id": tunnel_id,
            "has_password": has_password(tunnel_id),
            "auth_mode": (tunnel or {}).get("auth_mode") or DEFAULT_AUTH_MODE,
        }
        try:
            payload["auth_mode"] = normalize_auth_mode(payload["auth_mode"])
        except ValueError:
            payload["auth_mode"] = DEFAULT_AUTH_MODE
        return True, 200, "contraseña actualizada", payload

    @classmethod
    def delete_tunnel_password(cls, tunnel_id: str) -> tuple[bool, int, str, dict | None]:
        """Borra el archivo de contraseña. Idempotente si no existe."""
        tunnel = cls.find_definition(tunnel_id)
        if tunnel is None:
            return False, 404, f"túnel '{tunnel_id}' no encontrado", None
        try:
            delete_password(tunnel_id, tunnel.get("remote"))
        except VaultLockedError:
            return False, 423, "vault bloqueado: desbloqueá con POST /api/vault/unlock", None
        try:
            auth_mode = normalize_auth_mode(tunnel.get("auth_mode"))
        except ValueError:
            auth_mode = DEFAULT_AUTH_MODE
        return True, 200, "contraseña borrada", {
            "id": tunnel_id,
            "has_password": False,
            "auth_mode": auth_mode,
        }
