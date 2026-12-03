"""Fachada de secretos SSH: almacén plano (default) o vault cifrado.

``password_storage`` en ``tunnels.yaml`` (clave de primer nivel, no es
secreto) elige el backend. El plano de ``password_store`` no se elimina.
"""

from __future__ import annotations

import os
import tempfile
import threading
from pathlib import Path

from src.core.password_store import (
    DEFAULT_AUTH_MODE,
    DEFAULT_PASSWORDS_DIR,
    UnsafeTunnelIdError,
    _alias_from_remote,
    delete_password as plain_delete,
    get_password as plain_get,
    has_password as plain_has,
    iter_plaintext_files,
    resolve_password_file,
    set_password as plain_set,
)
from src.core.password_vault import (
    VaultAuthError,
    VaultCorruptError,
    VaultError,
    VaultLockedError,
    get_vault,
    reset_vault_singleton,
)

STORAGE_PLAIN = "plain"
STORAGE_VAULT = "vault"
DEFAULT_STORAGE = STORAGE_PLAIN
STORAGE_VALUES = (STORAGE_PLAIN, STORAGE_VAULT)

# ASKPASS en vault: archivo 0600 en tmpfs, no en el bind mount.
# ansible ping y sshuttle (y ProxyJump) pueden leer más de una vez; el
# daemon borra tras un delay, no en la primera lectura.
_ASKPASS_PREFIX = "tui-askpass-"
_ASKPASS_UNLINK_AFTER_S = 25.0
_TMPFS_CANDIDATES = (Path("/dev/shm"), Path("/run"), Path("/tmp"))

__all__ = [
    "DEFAULT_AUTH_MODE",
    "DEFAULT_STORAGE",
    "STORAGE_PLAIN",
    "STORAGE_VAULT",
    "STORAGE_VALUES",
    "UnsafeTunnelIdError",
    "VaultAuthError",
    "VaultCorruptError",
    "VaultError",
    "VaultLockedError",
    "delete_password",
    "get_password",
    "get_storage",
    "has_password",
    "migrate_plaintext_to_vault",
    "prepare_askpass",
    "reset_vault_singleton",
    "set_password",
    "set_storage",
    "unlink_ephemeral_askpass",
    "vault_status",
]


def normalize_storage(value: object) -> str:
    raw = str(value or DEFAULT_STORAGE).strip().lower() or DEFAULT_STORAGE
    if raw not in STORAGE_VALUES:
        raise ValueError("password_storage debe ser plain | vault")
    return raw


def get_storage() -> str:
    from src.core.config_manager import get_password_storage

    return get_password_storage()


def set_storage(mode: object) -> str:
    from src.core.config_manager import set_password_storage

    return set_password_storage(mode)


def vault_status() -> dict:
    """Estado del vault (exists aun en modo plano, por si se migra)."""
    storage = get_storage()
    vault = get_vault()
    try:
        st = vault.status()
    except VaultCorruptError:
        st = {
            "exists": vault.exists(),
            "unlocked": False,
            "locked": True,
            "entry_count": 0,
        }
    exists = bool(st.get("exists"))
    unlocked = bool(st.get("unlocked"))
    if storage == STORAGE_PLAIN:
        locked = False
    else:
        locked = not unlocked
    return {
        "locked": locked,
        "exists": exists,
        "unlocked": unlocked,
        "storage": storage,
        "entry_count": int(st.get("entry_count") or 0),
    }


def _lookup_names(tunnel_id: str, remote: str | None) -> list[str]:
    names: list[str] = []
    try:
        names.append(str(tunnel_id).strip())
    except Exception:
        pass
    alias = _alias_from_remote(remote)
    if alias and alias not in names:
        names.append(alias)
    return [n for n in names if n]


def has_password(
    tunnel_id: str,
    remote: str | None = None,
    *,
    base_dir: Path | None = None,
) -> bool | None:
    """True/False según backend. Vault bloqueado → ``None`` (no inventar)."""
    if get_storage() == STORAGE_VAULT:
        vault = get_vault()
        if vault.is_locked():
            return None
        for name in _lookup_names(tunnel_id, remote):
            try:
                if vault.has(name):
                    return True
            except VaultLockedError:
                return None
            except UnsafeTunnelIdError:
                continue
        return False
    return plain_has(tunnel_id, remote, base_dir=base_dir)


def get_password(
    tunnel_id: str,
    remote: str | None = None,
    *,
    base_dir: Path | None = None,
) -> str | None:
    """Secreto para ASKPASS/migración. No loguear. Vault bloqueado → error."""
    if get_storage() == STORAGE_VAULT:
        vault = get_vault()
        if vault.is_locked():
            raise VaultLockedError("vault bloqueado")
        for name in _lookup_names(tunnel_id, remote):
            try:
                secret = vault.get(name)
            except VaultLockedError:
                raise
            except UnsafeTunnelIdError:
                continue
            if secret:
                return secret
        return None
    return plain_get(tunnel_id, remote, base_dir=base_dir)


def set_password(tunnel_id: str, password: str, *, base_dir: Path | None = None) -> None:
    if get_storage() == STORAGE_VAULT:
        vault = get_vault()
        if vault.is_locked():
            raise VaultLockedError("vault bloqueado")
        vault.set(tunnel_id, password)
        return
    plain_set(tunnel_id, password, base_dir=base_dir)


def delete_password(
    tunnel_id: str,
    remote: str | None = None,
    *,
    base_dir: Path | None = None,
) -> None:
    if get_storage() == STORAGE_VAULT:
        vault = get_vault()
        if vault.is_locked():
            raise VaultLockedError("vault bloqueado")
        try:
            vault.delete(tunnel_id)
        except UnsafeTunnelIdError:
            pass
        alias = _alias_from_remote(remote)
        if alias and alias != tunnel_id:
            try:
                vault.delete(alias)
            except UnsafeTunnelIdError:
                pass
        return
    plain_delete(tunnel_id, remote, base_dir=base_dir)


def _tmpfs_dir() -> Path:
    for base in _TMPFS_CANDIDATES:
        try:
            if base.is_dir() and os.access(base, os.W_OK):
                return base
        except OSError:
            continue
    return Path("/tmp")


def _is_ephemeral_askpass(path: Path) -> bool:
    try:
        name = path.name
    except Exception:
        return False
    if not name.startswith(_ASKPASS_PREFIX):
        return False
    try:
        parent = path.parent.resolve()
        return any(parent == c.resolve() for c in _TMPFS_CANDIDATES if c.exists())
    except OSError:
        return path.parent in _TMPFS_CANDIDATES


def write_ephemeral_askpass(secret: str) -> Path:
    """Escribe el secreto en tmpfs (0600, nombre impredecible). No bind-mount."""
    base = _tmpfs_dir()
    fd, tmp_name = tempfile.mkstemp(prefix=_ASKPASS_PREFIX, dir=str(base))
    path = Path(tmp_name)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(secret)
            if not secret.endswith("\n"):
                fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
    except Exception:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return path


def unlink_ephemeral_askpass(
    path: str | Path | None,
    *,
    delay: float = 0.0,
) -> None:
    """Borra un ASKPASS temporal (no toca archivos persistentes del almacén plano)."""
    if not path:
        return
    target = Path(path)
    if not _is_ephemeral_askpass(target):
        return

    def _wipe() -> None:
        try:
            if not target.is_file():
                return
            size = target.stat().st_size
            with open(target, "r+b") as fh:
                fh.write(b"\x00" * max(size, 1))
                fh.flush()
                os.fsync(fh.fileno())
            target.unlink()
        except OSError:
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass

    if delay and delay > 0:
        timer = threading.Timer(delay, _wipe)
        timer.daemon = True
        timer.start()
        return
    _wipe()


def prepare_askpass(
    tunnel_id: str,
    remote: str | None = None,
    *,
    base_dir: Path | None = None,
) -> tuple[Path | None, bool]:
    """Ruta para ``SSH_ASKPASS_PASSWORD_FILE`` y si es efímera (tmpfs).

    Plano: archivo 0600 persistente. Vault: tmpfs; el llamador debe
    programar ``unlink_ephemeral_askpass`` tras arrancar ansible/sshuttle.
    """
    if get_storage() == STORAGE_VAULT:
        try:
            secret = get_password(tunnel_id, remote, base_dir=base_dir)
        except VaultLockedError:
            return None, False
        if not secret:
            return None, False
        return write_ephemeral_askpass(secret), True
    path = resolve_password_file(tunnel_id, remote, base_dir=base_dir)
    return path, False


def migrate_plaintext_to_vault(
    *,
    passwords_dir: Path | None = None,
    delete_plaintext: bool = False,
) -> dict:
    """Copia archivos planos al vault. No borra en claro salvo flag explícito.

    Requiere vault desbloqueado. No lista ids en el resultado.
    """
    vault = get_vault()
    if vault.is_locked():
        raise VaultLockedError("vault bloqueado")
    base = Path(passwords_dir) if passwords_dir is not None else DEFAULT_PASSWORDS_DIR
    mapping: dict[str, str] = {}
    skipped = 0
    for name, path in iter_plaintext_files(base_dir=base):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            skipped += 1
            continue
        if text.endswith("\n"):
            text = text[:-1]
        if not text.strip():
            skipped += 1
            continue
        mapping[name] = text
    imported = vault.import_map(mapping)
    deleted = 0
    if delete_plaintext:
        for name, path in iter_plaintext_files(base_dir=base):
            if name not in mapping:
                continue
            try:
                path.unlink()
                deleted += 1
            except OSError:
                skipped += 1
    return {
        "imported": imported,
        "skipped": skipped,
        "deleted_plaintext": deleted if delete_plaintext else 0,
        "delete_plaintext": bool(delete_plaintext),
    }


def api_unlock(master: object, confirm: object | None = None) -> tuple[bool, int, str, dict | None]:
    vault = get_vault()
    master_s = str(master or "")
    confirm_s = None if confirm is None else str(confirm)
    try:
        vault.unlock(master_s, confirm_s)
    except VaultAuthError as exc:
        return False, 403, str(exc), None
    except VaultCorruptError as exc:
        return False, 400, str(exc), None
    except VaultError as exc:
        return False, 400, str(exc), None
    return True, 200, "vault desbloqueado", vault_status()


def api_lock() -> tuple[bool, int, str, dict | None]:
    get_vault().lock()
    return True, 200, "vault bloqueado", vault_status()


def api_rekey(
    old: object, new: object, new_confirm: object | None = None,
) -> tuple[bool, int, str, dict | None]:
    try:
        get_vault().rekey(str(old or ""), str(new or ""), None if new_confirm is None else str(new_confirm))
    except VaultAuthError as exc:
        return False, 403, str(exc), None
    except VaultCorruptError as exc:
        return False, 400, str(exc), None
    except VaultError as exc:
        return False, 400, str(exc), None
    return True, 200, "vault recifrado", vault_status()


def api_set_storage(mode: object) -> tuple[bool, int, str, dict | None]:
    try:
        stored = set_storage(mode)
    except ValueError as exc:
        return False, 400, str(exc), None
    except OSError as exc:
        return False, 400, f"no se pudo guardar password_storage: {exc}", None
    st = vault_status()
    msg = f"password_storage={stored}"
    if stored == STORAGE_VAULT:
        msg += (
            "; no se migraron archivos en claro. "
            "POST /api/vault/migrate (vault desbloqueado) o python -m src.migrate_passwords"
        )
    return True, 200, msg, st


def api_migrate(delete_plaintext: bool = False) -> tuple[bool, int, str, dict | None]:
    try:
        result = migrate_plaintext_to_vault(delete_plaintext=bool(delete_plaintext))
    except VaultLockedError as exc:
        return False, 423, str(exc), None
    except VaultError as exc:
        return False, 400, str(exc), None
    return True, 200, "migración plano→vault completada", {**vault_status(), **result}
