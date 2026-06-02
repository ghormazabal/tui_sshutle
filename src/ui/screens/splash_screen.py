"""SplashScreen – Pantalla de bienvenida."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Static, Footer
from textual.containers import Center, Middle, Vertical

from src.build_info import BUILD_DATE, VERSION


class SplashScreen(Screen):
    """Pantalla de inicio."""

    BINDINGS = [
        Binding("enter",  "continue",  "Continuar"),
        Binding("escape", "quit_app",   "Salir"),
    ]

    CSS = """
    SplashScreen {
        align: center middle;
        background: #060018;
    }

    #splash-box {
        width: 52;
        height: auto;
        padding: 1 2;
        border: heavy #ff2d95;
        background: #0f0528;
    }

    #splash-inner {
        width: 100%;
        height: auto;
        padding: 1 2;
        border: round #00e5ff;
        background: #120830;
    }

    #banner {
        text-align: center;
        width: 100%;
        padding: 0 0 1 0;
    }

    #app-desc {
        text-align: center;
        color: #c8d6ff;
        width: 100%;
    }

    #app-tagline {
        text-align: center;
        color: #7a8cff;
        width: 100%;
        padding: 0 0 1 0;
    }

    #app-version {
        text-align: center;
        color: #ffd166;
        text-style: bold;
        width: 100%;
    }

    #app-build {
        text-align: center;
        color: #5eead4;
        width: 100%;
        padding: 0 0 1 0;
    }

    #hint {
        text-align: center;
        color: #9aa0c8;
        margin-top: 1;
        width: 100%;
    }
    """

    def _banner(self) -> str:
        return (
            "[bold #00e5ff]╔[/][#0099cc]════════════════════════════════════[/][bold #00e5ff]╗[/]\n"
            "[bold #00e5ff]║[/]  [bold #ffd166]✦[/] "
            "[bold bright_white]TUI[/] [bold #ff2d95]SSHUTTLE[/] "
            "[bold #ffd166]✦[/]  [bold #00e5ff]║[/]\n"
            "[bold #00e5ff]╚[/][#0099cc]════════════════════════════════════[/][bold #00e5ff]╝[/]"
        )

    def _hint(self) -> str:
        return (
            "[bold #00ff88][ ENTER ][/] Continuar    "
            "[bold #ffaa00][ ESC ][/] Salir"
        )

    def compose(self) -> ComposeResult:
        with Center():
            with Middle():
                with Vertical(id="splash-box"):
                    with Vertical(id="splash-inner"):
                        yield Static(self._banner(), id="banner")
                        yield Static("SSHuttle Connection Manager", id="app-desc")
                        yield Static("Gestor de túneles seguros vía SSH", id="app-tagline")
                        yield Static(f"v{VERSION}", id="app-version")
                        yield Static(f"Contenedor generado: {BUILD_DATE}", id="app-build")
                        yield Static(self._hint(), id="hint")
        yield Footer()

    def action_continue(self) -> None:
        from src.ui.screens.main_menu_screen import MainMenuScreen
        self.app.switch_screen(MainMenuScreen())

    def action_quit_app(self) -> None:
        self.app.exit()
