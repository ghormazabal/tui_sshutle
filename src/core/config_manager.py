"""ConfigManager – Carga y guarda config/tunnels.yaml."""

from __future__ import annotations

import os
import re
from pathlib import Path

import yaml

CONFIG_FILE = Path("/app/config/tunnels.yaml")


def _default_config() -> dict:
    return {"tunnels": []}


def _restore_host_ownership(*paths: Path) -> None:
    """Tras escribir desde el contenedor (root), reasigna UID/GID del bind mount.

    Si no se hace, ``tunnels.yaml`` queda ``root:root`` / ``nobody`` y el
    usuario del host no puede editarlo en el IDE. Usamos el dueño del
    directorio ``config/`` (normalmente el UID del operador en el host).
    """
    try:
        st = CONFIG_FILE.parent.stat()
    except OSError:
        return
    for path in paths:
        if not path.exists():
            continue
        try:
            os.chown(path, st.st_uid, st.st_gid)
            os.chmod(path, 0o664)
        except OSError:
            # Sin privileged / capabilities: el archivo igual se guarda.
            pass


def load_config() -> dict:
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE, encoding="utf-8") as f:
            data = yaml.safe_load(f)
        return data if isinstance(data, dict) else _default_config()
    return _default_config()


def save_config(config: dict) -> None:
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    bak = CONFIG_FILE.with_suffix(".yaml.bak")
    # Copia de seguridad antes de sobreescribir
    if CONFIG_FILE.exists():
        CONFIG_FILE.rename(bak)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        yaml.dump(config, f, default_flow_style=False, allow_unicode=True, sort_keys=False)
    _restore_host_ownership(CONFIG_FILE, bak)


def slugify(name: str) -> str:
    """Convierte un nombre en un id seguro."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def get_tunnels() -> list[dict]:
    return load_config().get("tunnels", [])


def get_squid_config() -> dict:
    """Devuelve la configuración del contenedor Squid (sección 'squid' del yaml)."""
    defaults = {
        "name": "squid",
        "image": "ubuntu/squid",
        "port": 3128,
        "dns": "",
    }
    saved = load_config().get("squid", {})
    return {**defaults, **saved}


def save_tunnels(tunnels: list[dict]) -> None:
    """Guarda túneles preservando el resto del config (p.ej. sección squid)."""
    config = load_config()
    config["tunnels"] = tunnels
    save_config(config)
