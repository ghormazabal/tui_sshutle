"""TuiSshuttleApp – Aplicación principal Textual."""

from __future__ import annotations

from textual.app import App, ComposeResult
from textual.binding import Binding

from src.core.tunnel_manager import TunnelManager


class TuiSshuttleApp(App):
    """TUI para gestionar conexiones sshuttle."""

    TITLE = "TUI Sshuttle"
    SUB_TITLE = "SSHuttle Connection Manager"

    CSS = """
    Screen {
        background: $surface;
    }

    .status-connected {
        color: #00cc66;
        text-style: bold;
    }
    .status-connecting {
        color: #ffaa00;
        text-style: bold;
    }
    .status-error {
        color: #ff4444;
        text-style: bold;
    }
    .status-disconnected {
        color: #666666;
    }
    """

    BINDINGS = [
        Binding("q", "quit", "Salir", show=True, priority=True),
    ]

    def on_mount(self) -> None:
        from src.ui.screens.splash_screen import SplashScreen
        self.push_screen(SplashScreen())

    def action_quit(self) -> None:
        TunnelManager.get().disconnect_all()
        self.exit()
