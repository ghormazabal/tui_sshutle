"""SplashScreen – Pantalla de bienvenida."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Static, Footer
from textual.containers import Center, Middle, Vertical


class SplashScreen(Screen):
    """Pantalla de inicio."""

    BINDINGS = [
        Binding("enter",  "continue",  "Continuar"),
        Binding("escape", "quit_app",   "Salir"),
    ]

    CSS = """
    SplashScreen {
        align: center middle;
        background: #050510;
    }

    #splash-box {
        width: 48;
        height: auto;
        padding: 2 3;
        border: double #0055cc;
        background: #0a0a1e;
    }

    #top-bar {
        text-align: center;
        color: #003399;
        width: 100%;
    }

    #app-title {
        text-align: center;
        color: #1a8cff;
        text-style: bold;
        padding: 1 0;
        width: 100%;
    }

    #mid-bar {
        text-align: center;
        color: #003399;
        width: 100%;
    }

    #app-desc {
        text-align: center;
        color: #8888aa;
        margin-top: 1;
        width: 100%;
    }

    #app-version {
        text-align: center;
        color: #444466;
        width: 100%;
    }

    #hint {
        text-align: center;
        color: #555577;
        margin-top: 2;
    }
    """

    _BAR = "=" * 38

    def compose(self) -> ComposeResult:
        with Center():
            with Middle():
                with Vertical(id="splash-box"):
                    yield Static(self._BAR,               id="top-bar")
                    yield Static(" >> TUI  SSHUTTLE << ", id="app-title")
                    yield Static(self._BAR,               id="mid-bar")
                    yield Static("SSHuttle Connection Manager", id="app-desc")
                    yield Static("v1.0.0",                 id="app-version")
                    yield Static("[ ENTER ] Continuar  [ ESC ] Salir", id="hint")
        yield Footer()

    def action_continue(self) -> None:
        from src.ui.screens.main_menu_screen import MainMenuScreen
        self.app.switch_screen(MainMenuScreen())

    def action_quit_app(self) -> None:
        self.app.exit()
