"""LogScreen – Muestra la salida de un túnel sshuttle."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Header, Footer, Static, RichLog

from src.core.tunnel_manager import TunnelManager


class LogScreen(Screen):
    """Visor de log para un túnel."""

    BINDINGS = [
        Binding("escape", "go_back", "Volver"),
        Binding("r",      "refresh",  "Actualizar"),
    ]

    CSS = """
    LogScreen {
        layout: vertical;
    }

    #log-title {
        text-align: center;
        color: #0088ff;
        text-style: bold;
        padding: 1 0;
        width: 100%;
    }

    #log-view {
        margin: 0 2;
        height: 1fr;
        border: solid #333333;
    }

    #log-hint {
        text-align: center;
        color: #555555;
        padding: 0;
    }
    """

    def __init__(self, tunnel_id: str, tunnel_name: str) -> None:
        super().__init__()
        self._tunnel_id = tunnel_id
        self._tunnel_name = tunnel_name

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static(f"── Log: {self._tunnel_name} ──", id="log-title")
        yield RichLog(id="log-view", highlight=False, markup=False, auto_scroll=True)
        yield Static("[bold]R[/bold] Actualizar  [bold]Esc[/bold] Volver", id="log-hint")
        yield Footer()

    def on_mount(self) -> None:
        self._render_log()
        self.set_interval(2, self._render_log)

    def _render_log(self) -> None:
        lines = TunnelManager.get().get_output(self._tunnel_id)
        log = self.query_one("#log-view", RichLog)
        log.clear()
        if lines:
            for line in lines:
                log.write(line)
        else:
            log.write("[Sin salida aún]")

    def action_refresh(self) -> None:
        self._render_log()

    def action_go_back(self) -> None:
        self.app.pop_screen()
