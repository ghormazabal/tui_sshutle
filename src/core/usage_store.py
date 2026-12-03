"""Contador persistente de uso de túneles (conexiones iniciadas).

El estado vive en ``/app/config/tunnel_usage.json`` para compartir el bind
mount ``./config:/app/config``: el home de root dentro del contenedor no
persiste. En el host queda en ``config/tunnel_usage.json`` del repo.

No forma parte de ``tunnels.yaml`` (eso es definición, esto es estado local).
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path

from src.core.config_manager import _restore_host_ownership

USAGE_FILE = Path("/app/config/tunnel_usage.json")

_lock = threading.Lock()


def _empty() -> dict:
    return {"tunnels": {}}


def _normalize_entry(entry: object) -> dict:
    """Devuelve ``connect_count`` >= 0 y ``last_used`` str | None."""
    if not isinstance(entry, dict):
        return {"connect_count": 0, "last_used": None}
    try:
        count = int(entry.get("connect_count") or 0)
    except (TypeError, ValueError):
        count = 0
    if count < 0:
        count = 0
    last = entry.get("last_used")
    if not isinstance(last, str) or not last.strip():
        last = None
    return {"connect_count": count, "last_used": last}


def _load(path: Path) -> dict:
    """Lee el JSON; archivo ausente, vacío o corrupto → almacén vacío."""
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return _empty()
    if not raw.strip():
        return _empty()
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _empty()
    if not isinstance(data, dict):
        return _empty()
    tunnels = data.get("tunnels")
    if not isinstance(tunnels, dict):
        return _empty()
    return {"tunnels": tunnels}


def _atomic_write(path: Path, data: dict) -> None:
    """Escribe JSON con temp + rename y reasigna dueño del bind mount."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=".tunnel_usage.",
        suffix=".tmp",
        dir=str(path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp_path, 0o664)
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    _restore_host_ownership(path)


def record_connect(tunnel_id: str) -> None:
    """Incrementa ``connect_count`` y actualiza ``last_used`` (UTC ISO 8601).

    El id es el lógico del YAML, sin sufijo ``:rev``. Fallos de I/O no
    se propagan: el arranque del túnel no depende de este contador.
    """
    if not tunnel_id:
        return
    now = datetime.now(timezone.utc).isoformat()
    with _lock:
        data = _load(USAGE_FILE)
        current = _normalize_entry(data["tunnels"].get(tunnel_id))
        data["tunnels"][tunnel_id] = {
            "connect_count": current["connect_count"] + 1,
            "last_used": now,
        }
        try:
            _atomic_write(USAGE_FILE, data)
        except OSError:
            pass


def get_usage(tunnel_id: str) -> dict:
    """``{"connect_count": int, "last_used": str | None}`` para un id lógico."""
    with _lock:
        data = _load(USAGE_FILE)
    return _normalize_entry(data["tunnels"].get(tunnel_id))


def sort_tunnels_by_usage(tunnels: list[dict]) -> list[dict]:
    """Copia ordenada: más usados primero.

    1. ``connect_count`` descendente
    2. ``last_used`` descendente (None / ausente al final)
    3. ``name`` (o ``id``) ascendente, case-insensitive

    Si el dict ya trae ``connect_count`` se usa ese valor; si no, se
    consulta el almacén por ``id``.
    """
    with _lock:
        store = _load(USAGE_FILE)["tunnels"]

    def meta(tunnel: dict) -> tuple[int, str | None]:
        if "connect_count" in tunnel:
            usage = _normalize_entry(
                {
                    "connect_count": tunnel.get("connect_count"),
                    "last_used": tunnel.get("last_used"),
                }
            )
        else:
            usage = _normalize_entry(store.get(str(tunnel.get("id", ""))))
        return usage["connect_count"], usage["last_used"]

    def name_key(tunnel: dict) -> str:
        return str(tunnel.get("name") or tunnel.get("id") or "").lower()

    ordered = list(tunnels)
    # Sort estable: name → last_used → count (el último es el criterio primario).
    ordered.sort(key=name_key)
    ordered.sort(key=lambda t: meta(t)[1] or "", reverse=True)
    ordered.sort(key=lambda t: meta(t)[0], reverse=True)
    return ordered
