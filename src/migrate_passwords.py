"""Migración plano → vault. No borra archivos en claro salvo --delete-plaintext.

Uso:
  python -m src.migrate_passwords
  python -m src.migrate_passwords --delete-plaintext

Requiere vault desbloqueado (maestra por stdin/getpass). No imprime ids
ni secretos. Por defecto no borra el almacén plano.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

from src.core.password_vault import VaultError, get_vault, reset_vault_singleton
from src.core.secret_store import migrate_plaintext_to_vault


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Importa contraseñas del almacén plano al vault cifrado. "
        "No borra los archivos en claro salvo --delete-plaintext.",
    )
    parser.add_argument(
        "--passwords-dir",
        type=Path,
        default=None,
        help="Directorio de archivos planos (default: config/ssh/passwords del contenedor)",
    )
    parser.add_argument(
        "--vault",
        type=Path,
        default=None,
        help="Ruta del archivo passwords.vault",
    )
    parser.add_argument(
        "--delete-plaintext",
        action="store_true",
        default=False,
        help="Además borra los archivos en claro ya importados (off por defecto)",
    )
    args = parser.parse_args(argv)

    if args.vault is not None:
        import os

        os.environ["TUI_SSHUTLE_VAULT_PATH"] = str(args.vault)
        reset_vault_singleton()

    vault = get_vault()
    try:
        master = getpass.getpass("Contraseña maestra del vault: ")
    except (EOFError, KeyboardInterrupt):
        print("cancelado", file=sys.stderr)
        return 1
    confirm = None
    if not vault.exists():
        try:
            confirm = getpass.getpass("Confirmá la maestra (crear vault): ")
        except (EOFError, KeyboardInterrupt):
            print("cancelado", file=sys.stderr)
            return 1
    try:
        vault.unlock(master, confirm)
    except VaultError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    finally:
        master = ""
        confirm = ""

    try:
        result = migrate_plaintext_to_vault(
            passwords_dir=args.passwords_dir,
            delete_plaintext=bool(args.delete_plaintext),
        )
    except VaultError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    print(
        "ok imported={imported} skipped={skipped} deleted_plaintext={deleted_plaintext}".format(
            **result
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
