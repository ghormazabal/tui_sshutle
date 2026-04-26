"""TuiSshuttle – Punto de entrada principal."""

from __future__ import annotations

import sys


def main() -> None:
    if not sys.stdin.isatty():
        print("TuiSshuttle requiere una terminal interactiva (TTY).")
        sys.exit(1)

    from src.ui.app import TuiSshuttleApp
    app = TuiSshuttleApp()
    app.run()


if __name__ == "__main__":
    main()
