"""TuiSshuttle – Punto de entrada principal.

Modos de ejecución
------------------
``tui`` (por defecto)
    Interfaz Textual interactiva. Requiere TTY (``docker compose run``).

``daemon``
    Proceso headless con API HTTP local para la extensión GNOME Shell.
    Pensado para ``docker compose --profile daemon up -d``.

Selección del modo (primera coincidencia):
1. Argumento CLI: ``python -m src.main daemon`` / ``tui``
2. Variable de entorno ``TUI_SSHUTLE_MODE=daemon|tui``
3. Si stdin es TTY → ``tui``; si no → error pidiendo modo explícito ``daemon``
"""

from __future__ import annotations

import os
import sys


def _resolve_mode(argv: list[str]) -> str:
    """Determina el modo de arranque a partir de argv y el entorno."""
    if len(argv) > 1 and argv[1] in ("daemon", "tui", "api"):
        # ``api`` es alias histórico/amigable de ``daemon``.
        return "daemon" if argv[1] in ("daemon", "api") else "tui"

    env_mode = os.environ.get("TUI_SSHUTLE_MODE", "").strip().lower()
    if env_mode in ("daemon", "api"):
        return "daemon"
    if env_mode == "tui":
        return "tui"

    if sys.stdin.isatty():
        return "tui"
    return ""


def main(argv: list[str] | None = None) -> None:
    args = list(argv) if argv is not None else sys.argv
    mode = _resolve_mode(args)

    if mode == "daemon":
        from src.api.server import run_daemon

        run_daemon()
        return

    if mode == "tui":
        if not sys.stdin.isatty():
            print(
                "TuiSshuttle (modo tui) requiere una terminal interactiva (TTY).\n"
                "Para segundo plano usa: python -m src.main daemon\n"
                "o: docker compose --profile daemon up -d",
                file=sys.stderr,
            )
            sys.exit(1)
        from src.ui.app import TuiSshuttleApp

        app = TuiSshuttleApp()
        app.run()
        return

    print(
        "TuiSshuttle: no hay TTY y no se indicó modo.\n"
        "  TUI:     python -m src.main tui   (requiere terminal)\n"
        "  Daemon:  python -m src.main daemon\n"
        "  Env:     TUI_SSHUTLE_MODE=daemon|tui",
        file=sys.stderr,
    )
    sys.exit(1)


if __name__ == "__main__":
    main()
