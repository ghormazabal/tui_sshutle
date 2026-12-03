"""Vault de contraseñas SSH (AES-256-GCM + scrypt).

No usamos Fernet (AES-CBC+HMAC, no es GCM) ni ansible-vault (formato
atado a Ansible). GCM es AEAD estándar; scrypt deriva la clave con salt
aleatorio por vault. La maestra nunca se escribe a disco: solo vive en
memoria del proceso. El daemon arranca con el vault bloqueado.
"""

from __future__ import annotations

import base64
import json
import os
import tempfile
import threading
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from src.core.password_store import UnsafeTunnelIdError, _restore_host_ownership, _safe_id

DEFAULT_VAULT_PATH = Path("/app/config/ssh/passwords.vault")

# scrypt: ~16 MiB (n=2**14, r=8, p=1). Suficiente para escritorio; no atasca el unlock.
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_KEY_LEN = 32
_SALT_LEN = 16
_NONCE_LEN = 12
_VAULT_VERSION = 1


class VaultError(Exception):
    """Error del vault (mensaje seguro: sin secretos)."""


class VaultLockedError(VaultError):
    """El vault está bloqueado; hace falta la maestra."""


class VaultAuthError(VaultError):
    """Contraseña maestra incorrecta; el vault sigue bloqueado."""


class VaultCorruptError(VaultError):
    """Archivo ausente con formato inesperado, o ilegible."""


def _vault_path(path: Path | None = None) -> Path:
    if path is not None:
        return Path(path)
    env = os.environ.get("TUI_SSHUTLE_VAULT_PATH", "").strip()
    return Path(env) if env else DEFAULT_VAULT_PATH


def _b64e(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _b64d(text: str, *, what: str) -> bytes:
    try:
        return base64.b64decode(str(text).encode("ascii"), validate=True)
    except Exception as exc:
        raise VaultCorruptError(f"vault corrupto: {what} inválido") from exc


def _derive_key(master: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    kdf = Scrypt(salt=salt, length=_KEY_LEN, n=n, r=r, p=p)
    return kdf.derive(master.encode("utf-8"))


class PasswordVault:
    """Un archivo JSON no secreto + ciphertext. Maestra solo en memoria."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = _vault_path(path)
        self._lock = threading.RLock()
        self._key: bytes | None = None
        self._passwords: dict[str, str] | None = None

    def exists(self) -> bool:
        try:
            return self.path.is_file() and self.path.stat().st_size > 0
        except OSError:
            return False

    def is_unlocked(self) -> bool:
        return self._key is not None and self._passwords is not None

    def is_locked(self) -> bool:
        return not self.is_unlocked()

    def entry_count(self) -> int:
        with self._lock:
            if self._passwords is not None:
                return len(self._passwords)
            env = self._read_envelope()
            if env is None:
                return 0
            try:
                return max(0, int(env.get("entry_count") or 0))
            except (TypeError, ValueError):
                return 0

    def status(self) -> dict:
        with self._lock:
            exists = self.exists()
            unlocked = self.is_unlocked()
            return {
                "exists": exists,
                "unlocked": unlocked,
                "locked": (not unlocked) if exists else (not unlocked),
                "entry_count": self.entry_count(),
            }

    def lock(self) -> None:
        with self._lock:
            self._key = None
            self._passwords = None

    def unlock(self, master: str, confirm: str | None = None) -> None:
        """Desbloquea. Si el archivo no existe, lo crea (exige confirmación)."""
        master = str(master or "")
        if not master:
            raise VaultError("la contraseña maestra no puede estar vacía")
        with self._lock:
            if not self.exists():
                if confirm is None or str(confirm) != master:
                    raise VaultError(
                        "para crear el vault hace falta master y confirm (o master_confirm) iguales"
                    )
                self._key = None
                self._passwords = {}
                salt = os.urandom(_SALT_LEN)
                key = _derive_key(master, salt, _SCRYPT_N, _SCRYPT_R, _SCRYPT_P)
                self._key = key
                self._persist(salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P)
                return

            envelope = self._read_envelope()
            if envelope is None:
                raise VaultCorruptError("vault corrupto o ilegible")
            salt, n, r, p, nonce, ciphertext = self._parse_envelope(envelope)
            try:
                key = _derive_key(master, salt, n, r, p)
                plain = AESGCM(key).decrypt(nonce, ciphertext, None)
            except VaultCorruptError:
                raise
            except Exception as exc:
                self._key = None
                self._passwords = None
                raise VaultAuthError("contraseña maestra incorrecta") from exc
            try:
                data = json.loads(plain.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                self._key = None
                self._passwords = None
                raise VaultCorruptError("vault corrupto: plaintext inválido") from exc
            passwords = data.get("passwords") if isinstance(data, dict) else None
            if not isinstance(passwords, dict):
                self._key = None
                self._passwords = None
                raise VaultCorruptError("vault corrupto: mapa ausente")
            clean: dict[str, str] = {}
            for k, v in passwords.items():
                try:
                    tid = _safe_id(str(k))
                except UnsafeTunnelIdError:
                    continue
                if v is None:
                    continue
                secret = str(v)
                if secret.strip():
                    clean[tid] = secret
            self._key = key
            self._passwords = clean

    def rekey(self, old: str, new: str, new_confirm: str | None = None) -> None:
        old = str(old or "")
        new = str(new or "")
        if not old or not new:
            raise VaultError("old y new son obligatorios")
        if new_confirm is None or str(new_confirm) != new:
            raise VaultError("new y new_confirm deben coincidir")
        with self._lock:
            if not self.exists():
                raise VaultError("el vault no existe")
            envelope = self._read_envelope()
            if envelope is None:
                raise VaultCorruptError("vault corrupto o ilegible")
            salt, n, r, p, nonce, ciphertext = self._parse_envelope(envelope)
            try:
                old_key = _derive_key(old, salt, n, r, p)
                plain = AESGCM(old_key).decrypt(nonce, ciphertext, None)
            except Exception as exc:
                raise VaultAuthError("contraseña maestra actual incorrecta") from exc
            try:
                data = json.loads(plain.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise VaultCorruptError("vault corrupto: plaintext inválido") from exc
            passwords = data.get("passwords") if isinstance(data, dict) else None
            if not isinstance(passwords, dict):
                raise VaultCorruptError("vault corrupto: mapa ausente")
            clean: dict[str, str] = {}
            for k, v in passwords.items():
                try:
                    tid = _safe_id(str(k))
                except UnsafeTunnelIdError:
                    continue
                if v is None:
                    continue
                secret = str(v)
                if secret.strip():
                    clean[tid] = secret
            new_salt = os.urandom(_SALT_LEN)
            new_key = _derive_key(new, new_salt, _SCRYPT_N, _SCRYPT_R, _SCRYPT_P)
            self._key = new_key
            self._passwords = clean
            self._persist(salt=new_salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P)

    def _require_unlocked(self) -> tuple[bytes, dict[str, str]]:
        if self._key is None or self._passwords is None:
            raise VaultLockedError("vault bloqueado")
        return self._key, self._passwords

    def has(self, tunnel_id: str) -> bool:
        with self._lock:
            _, passwords = self._require_unlocked()
            try:
                tid = _safe_id(tunnel_id)
            except UnsafeTunnelIdError:
                return False
            return bool(passwords.get(tid, "").strip())

    def get(self, tunnel_id: str) -> str | None:
        with self._lock:
            _, passwords = self._require_unlocked()
            try:
                tid = _safe_id(tunnel_id)
            except UnsafeTunnelIdError:
                return None
            secret = passwords.get(tid)
            return secret if secret and str(secret).strip() else None

    def set(self, tunnel_id: str, password: str) -> None:
        tid = _safe_id(tunnel_id)
        with self._lock:
            _, passwords = self._require_unlocked()
            if password is None or not str(password).strip():
                passwords.pop(tid, None)
            else:
                passwords[tid] = str(password)
            self._persist()

    def delete(self, tunnel_id: str) -> None:
        try:
            tid = _safe_id(tunnel_id)
        except UnsafeTunnelIdError:
            return
        with self._lock:
            _, passwords = self._require_unlocked()
            passwords.pop(tid, None)
            self._persist()

    def ids(self) -> list[str]:
        with self._lock:
            _, passwords = self._require_unlocked()
            return list(passwords.keys())

    def import_map(self, mapping: dict[str, str]) -> int:
        """Importa pares id→secreto. Devuelve cuántos se escribieron."""
        imported = 0
        with self._lock:
            _, passwords = self._require_unlocked()
            for key, value in mapping.items():
                try:
                    tid = _safe_id(str(key))
                except UnsafeTunnelIdError:
                    continue
                if value is None or not str(value).strip():
                    continue
                passwords[tid] = str(value)
                imported += 1
            if imported:
                self._persist()
        return imported

    def _read_envelope(self) -> dict | None:
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except OSError as exc:
            raise VaultCorruptError("no se pudo leer el vault") from exc
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise VaultCorruptError("vault corrupto: JSON inválido") from exc
        if not isinstance(data, dict):
            raise VaultCorruptError("vault corrupto: raíz inválida")
        return data

    def _parse_envelope(
        self, envelope: dict,
    ) -> tuple[bytes, int, int, int, bytes, bytes]:
        try:
            version = int(envelope.get("version") or 0)
        except (TypeError, ValueError) as exc:
            raise VaultCorruptError("vault corrupto: version") from exc
        if version != _VAULT_VERSION:
            raise VaultCorruptError("vault: versión no soportada")
        kdf = str(envelope.get("kdf") or "")
        if kdf != "scrypt":
            raise VaultCorruptError("vault: kdf no soportado")
        try:
            n = int(envelope.get("n") or _SCRYPT_N)
            r = int(envelope.get("r") or _SCRYPT_R)
            p = int(envelope.get("p") or _SCRYPT_P)
        except (TypeError, ValueError) as exc:
            raise VaultCorruptError("vault corrupto: parámetros scrypt") from exc
        salt = _b64d(str(envelope.get("salt") or ""), what="salt")
        nonce = _b64d(str(envelope.get("nonce") or envelope.get("iv") or ""), what="nonce")
        ciphertext = _b64d(str(envelope.get("ciphertext") or ""), what="ciphertext")
        if len(salt) < 8 or len(nonce) != _NONCE_LEN or not ciphertext:
            raise VaultCorruptError("vault corrupto: campos de cifrado")
        return salt, n, r, p, nonce, ciphertext

    def _persist(
        self,
        *,
        salt: bytes | None = None,
        n: int = _SCRYPT_N,
        r: int = _SCRYPT_R,
        p: int = _SCRYPT_P,
    ) -> None:
        key, passwords = self._require_unlocked()
        if salt is None:
            envelope = self._read_envelope() if self.exists() else None
            if envelope is not None:
                salt, n, r, p, _nonce, _ct = self._parse_envelope(envelope)
            else:
                raise VaultError("no hay salt para persistir el vault")
        nonce = os.urandom(_NONCE_LEN)
        payload = json.dumps(
            {"passwords": passwords},
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        ciphertext = AESGCM(key).encrypt(nonce, payload, None)
        envelope = {
            "version": _VAULT_VERSION,
            "kdf": "scrypt",
            "n": n,
            "r": r,
            "p": p,
            "salt": _b64e(salt),
            "nonce": _b64e(nonce),
            "ciphertext": _b64e(ciphertext),
            "entry_count": len(passwords),
        }
        parent = self.path.parent
        parent.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(parent, 0o700)
        except OSError:
            pass
        fd, tmp_name = tempfile.mkstemp(
            prefix=".vault.", suffix=".tmp", dir=str(parent),
        )
        tmp_path = Path(tmp_name)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(envelope, fh, ensure_ascii=False, separators=(",", ":"))
                fh.write("\n")
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_path, self.path)
        except Exception:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        _restore_host_ownership(self.path, 0o600)


_default: PasswordVault | None = None
_default_lock = threading.Lock()


def get_vault() -> PasswordVault:
    global _default
    with _default_lock:
        if _default is None:
            _default = PasswordVault()
        return _default


def reset_vault_singleton() -> None:
    """Solo tests: olvida el singleton (p.ej. tras cambiar TUI_SSHUTLE_VAULT_PATH)."""
    global _default
    with _default_lock:
        if _default is not None:
            _default.lock()
        _default = None
