"""MainMenuScreen – Menú principal."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Header, Footer, Static, ListView, ListItem, Label
from textual.containers import Vertical

from src.core.tunnel_manager import TunnelManager


MENU_OPTIONS = [
    ("connect",  "⚡  Conectar",             "Iniciar o detener túneles sshuttle"),
    ("active",   "📡  Conexiones activas",    "Ver túneles activos con gráfico de tráfico"),
    ("config",   "⚙️   Configuración",         "Añadir, editar o eliminar túneles"),
    ("vault",    "🔐  Vault SSH",             "Desbloquear / bloquear almacén cifrado"),
    ("quit",     "✖   Salir",                 "Desconectar todo y cerrar"),
]


class MainMenuScreen(Screen):
    """Menú principal de TUI Sshuttle."""

    BINDINGS = [
        Binding("escape", "quit_app", "Salir"),
    ]

    CSS = """
    MainMenuScreen {
        layout: vertical;
    }

    #menu-title {
        text-align: center;
        color: #0088ff;
        text-style: bold;
        padding: 1 0;
        width: 100%;
    }

    #menu-list {
        margin: 1 4;
        height: 1fr;
    }

    .menu-item {
        padding: 1 2;
        margin: 0 2;
        height: 3;
    }

    .menu-item:focus {
        background: $accent;
    }

    .menu-item-title {
        text-style: bold;
    }

    .menu-item-desc {
        color: $text-muted;
    }

    #active-badge {
        text-align: center;
        color: #00cc66;
        padding: 0 0 1 0;
    }
    """

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static("── Menú Principal ──", id="menu-title")
        yield Static("", id="active-badge")
        with ListView(id="menu-list"):
            for key, title, desc in MENU_OPTIONS:
                with ListItem(id=f"menu-{key}", classes="menu-item"):
                    yield Label(title, classes="menu-item-title")
                    yield Label(desc, classes="menu-item-desc")
        yield Footer()

    def on_mount(self) -> None:
        self.set_interval(2, self._refresh_badge)
        self._refresh_badge()

    def _refresh_badge(self) -> None:
        active = TunnelManager.get().active_tunnels()
        badge = self.query_one("#active-badge", Static)
        connected = [tid for tid, st in active.items() if st == "connected"]
        connecting = [tid for tid, st in active.items() if st == "connecting"]
        parts = []
        if connected:
            parts.append(f"[bold green]{len(connected)} conectado(s)[/bold green]")
        if connecting:
            parts.append(f"[bold yellow]{len(connecting)} conectando...[/bold yellow]")
        badge.update("  " + "  |  ".join(parts) if parts else "")

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        key = (event.item.id or "").replace("menu-", "")
        if key == "connect":
            from src.ui.screens.connect_screen import ConnectScreen
            self.app.push_screen(ConnectScreen())
        elif key == "active":
            from src.ui.screens.active_screen import ActiveScreen
            self.app.push_screen(ActiveScreen())
        elif key == "config":
            from src.ui.screens.config_screen import ConfigScreen
            self.app.push_screen(ConfigScreen())
        elif key == "vault":
            from src.ui.screens.vault_screen import VaultScreen
            self.app.push_screen(VaultScreen())
        elif key == "quit":
            self.action_quit_app()

    def action_quit_app(self) -> None:
        TunnelManager.get().disconnect_all()
        self.app.exit()
