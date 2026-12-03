"""Almacén plano de contraseñas SSH por túnel (un archivo 0600 por id).

Sigue siendo el default (`password_storage: plain`). El vault cifrado
opcional vive en ``password_vault`` / ``secret_store``.

Ruta canónica: ``/app/config/ssh/passwords/<tunnel_id>`` (bind mount
``./config:/app/config``). No escribir en ``/root/.ssh`` (montado :ro).

Nunca loguea ni devuelve el secreto. ``tunnels.yaml`` solo guarda
``auth_mode`` (no es secreto).
"""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

AUTH_MODES = ("key", "password", "key_password")
DEFAULT_AUTH_MODE = "key"

DEFAULT_PASSWORDS_DIR = Path("/app/config/ssh/passwords")
_TMP_COPY_DIR = Path("/tmp/ssh_copy/passwords")
_CONFIG_DIR = Path("/app/config")

_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]+$")


class UnsafeTunnelIdError(ValueError):
    """``tunnel_id`` con caracteres o recorrido de ruta no permitidos."""


def normalize_auth_mode(value: object) -> str:
    """Devuelve un auth_mode válido; vacío → ``key``."""
    raw = str(value or DEFAULT_AUTH_MODE).strip().lower() or DEFAULT_AUTH_MODE
    if raw not in AUTH_MODES:
        raise ValueError("auth_mode debe ser key | password | key_password")
    return raw


def _passwords_dir(base_dir: Path | None = None) -> Path:
    if base_dir is not None:
        return Path(base_dir)
    env = os.environ.get("TUI_SSHUTLE_PASSWORDS_DIR", "").strip()
    return Path(env) if env else DEFAULT_PASSWORDS_DIR


def _safe_id(tunnel_id: str) -> str:
    tid = str(tunnel_id or "").strip()
    if not tid or ".." in tid or "/" in tid or "\\" in tid or not _SAFE_ID.fullmatch(tid):
        raise UnsafeTunnelIdError("tunnel_id inseguro")
    return tid


def _alias_from_remote(remote: str | None) -> str | None:
    """Alias SSH: parte después de ``@``, o el string entero si no hay ``@``."""
    if remote is None:
        return None
    s = str(remote).strip()
    if not s:
        return None
    if "@" in s:
        s = s.rsplit("@", 1)[-1]
    # user@host:port no es el formato habitual; recortar puerto si aparece.
    if s.startswith("[") and "]" in s:
        s = s[1:s.index("]")]
    elif ":" in s and s.rsplit(":", 1)[-1].isdigit():
        s = s.rsplit(":", 1)[0]
    if not s or ".." in s or "/" in s or "\\" in s or not _SAFE_ID.fullmatch(s):
        return None
    return s


def _restore_host_ownership(path: Path, mode: int) -> None:
    """Reasigna UID/GID del bind mount ``config/``; no usa 0664 (son secretos)."""
    try:
        st = _CONFIG_DIR.stat() if _CONFIG_DIR.exists() else path.parent.stat()
    except OSError:
        return
    try:
        os.chown(path, st.st_uid, st.st_gid)
        os.chmod(path, mode)
    except OSError:
        try:
            os.chmod(path, mode)
        except OSError:
            pass


def _ensure_dir(base: Path) -> None:
    base.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(base, 0o700)
    except OSError:
        pass
    _restore_host_ownership(base, 0o700)


def _file_has_secret(path: Path) -> bool:
    try:
        data = path.read_text(encoding="utf-8")
    except OSError:
        return False
    return bool(data.strip())


def password_file(tunnel_id: str, *, base_dir: Path | None = None) -> Path | None:
    """Ruta canónica si hay secreto no vacío; si no, ``None``."""
    try:
        tid = _safe_id(tunnel_id)
    except UnsafeTunnelIdError:
        return None
    path = _passwords_dir(base_dir) / tid
    return path if _file_has_secret(path) else None


def resolve_password_file(
    tunnel_id: str,
    remote: str | None = None,
    *,
    base_dir: Path | None = None,
) -> Path | None:
    """Archivo de contraseña: id canónico, luego alias de ``remote``.

    Orden de directorios: ``base_dir`` (o la ruta canónica), después
    ``/tmp/ssh_copy/passwords`` (copia al arranque del contenedor).
    """
    dirs: list[Path] = [_passwords_dir(base_dir)]
    use_tmp = (
        base_dir is None
        and not os.environ.get("TUI_SSHUTLE_PASSWORDS_DIR", "").strip()
    )
    tmp = _TMP_COPY_DIR
    if use_tmp:
        try:
            if tmp.is_dir() and tmp.resolve() != dirs[0].resolve():
                dirs.append(tmp)
        except OSError:
            if tmp.is_dir():
                dirs.append(tmp)

    names: list[str] = []
    try:
        names.append(_safe_id(tunnel_id))
    except UnsafeTunnelIdError:
        pass
    alias = _alias_from_remote(remote)
    if alias and alias not in names:
        names.append(alias)

    for directory in dirs:
        for name in names:
            path = directory / name
            if _file_has_secret(path):
                return path
    return None


def has_password(
    tunnel_id: str,
    remote: str | None = None,
    *,
    base_dir: Path | None = None,
) -> bool:
    """True si hay secreto para el id (o, si se pasa ``remote``, el alias)."""
    if remote:
        return resolve_password_file(tunnel_id, remote, base_dir=base_dir) is not None
    return password_file(tunnel_id, base_dir=base_dir) is not None


def get_password(
    tunnel_id: str,
    remote: str | None = None,
    *,
    base_dir: Path | None = None,
) -> str | None:
    """Lee el secreto del archivo plano. None si no hay. No loguear el valor."""
    path = resolve_password_file(tunnel_id, remote, base_dir=base_dir)
    if path is None:
        return None
    try:
        data = path.read_text(encoding="utf-8")
    except OSError:
        return None
    if data.endswith("\n"):
        data = data[:-1]
    return data if data.strip() else None


def iter_plaintext_files(*, base_dir: Path | None = None) -> list[tuple[str, Path]]:
    """Pares (nombre_archivo, ruta) del almacén plano, sin leer el contenido.

    Ignora temporales y el archivo ``.vault``. No lista nombres en logs.
    """
    base = _passwords_dir(base_dir)
    out: list[tuple[str, Path]] = []
    try:
        if not base.is_dir():
            return out
        for path in sorted(base.iterdir()):
            if not path.is_file():
                continue
            name = path.name
            if name.startswith(".") or name.endswith(".tmp") or name.endswith(".vault"):
                continue
            try:
                tid = _safe_id(name)
            except UnsafeTunnelIdError:
                continue
            out.append((tid, path))
    except OSError:
        return out
    return out


def set_password(tunnel_id: str, password: str, *, base_dir: Path | None = None) -> None:
    """Guarda el secreto (atómico, 0600). Vacío o solo espacios → borrar."""
    tid = _safe_id(tunnel_id)
    if password is None or not str(password).strip():
        delete_password(tid, base_dir=base_dir)
        return
    base = _passwords_dir(base_dir)
    _ensure_dir(base)
    dest = base / tid
    fd, tmp_name = tempfile.mkstemp(prefix=f".{tid}.", suffix=".tmp", dir=str(base))
    tmp_path = Path(tmp_name)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(str(password))
            if not str(password).endswith("\n"):
                fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, dest)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    _restore_host_ownership(dest, 0o600)


def _unlink_secret(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        return
    except OSError:
        return


def delete_password(
    tunnel_id: str,
    remote: str | None = None,
    *,
    base_dir: Path | None = None,
) -> None:
    """Borra el archivo canónico y, si aplica, el del alias de ``remote``.

    Solo elimina rutas cuyo padre es el directorio de passwords (o la
    copia en ``/tmp/ssh_copy/passwords``). Tolerante a ausencia.
    """
    parents = [_passwords_dir(base_dir), _TMP_COPY_DIR]

    def _allowed(path: Path) -> bool:
        try:
            parent = path.resolve().parent
            return any(parent == d.resolve() for d in parents)
        except OSError:
            return False

    try:
        tid = _safe_id(tunnel_id)
        _unlink_secret(_passwords_dir(base_dir) / tid)
    except UnsafeTunnelIdError:
        pass
    if remote:
        resolved = resolve_password_file(tunnel_id, remote, base_dir=base_dir)
        if resolved is not None and _allowed(resolved):
            _unlink_secret(resolved)
