"""ConfigScreen – Gestión de túneles (añadir, editar, eliminar)."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Header, Footer, Static, ListView, ListItem, Label

from src.core.config_manager import get_tunnels, save_tunnels


class ConfigScreen(Screen):
    """Pantalla de configuración de túneles."""

    BINDINGS = [
        Binding("escape", "go_back",     "Volver"),
        Binding("a",      "add_tunnel",  "Añadir"),
        Binding("e",      "edit_tunnel", "Editar"),
        Binding("d",      "del_tunnel",  "Eliminar"),
    ]

    CSS = """
    ConfigScreen {
        layout: vertical;
    }

    #config-title {
        text-align: center;
        color: #0088ff;
        text-style: bold;
        padding: 1 0;
        width: 100%;
    }

    #config-list {
        margin: 0 2;
        height: 1fr;
    }

    .cfg-item {
        padding: 0 2;
        height: 4;
    }

    .cfg-item:focus {
        background: $accent;
    }

    .cfg-name {
        text-style: bold;
    }

    .cfg-meta {
        color: $text-muted;
    }

    #config-hint {
        text-align: center;
        color: #555555;
        padding: 0;
    }
    """

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static("── ⚙️  Configuración de Túneles ──", id="config-title")
        yield ListView(id="config-list")
        yield Static(
            "[bold]A[/bold] Añadir  [bold]E[/bold] Editar  "
            "[bold]D[/bold] Eliminar  [bold]Esc[/bold] Volver",
            id="config-hint",
        )
        yield Footer()

    def on_mount(self) -> None:
        self._reload_list()

    def _reload_list(self) -> None:
        self._tunnels = get_tunnels()
        lv = self.query_one("#config-list", ListView)
        # clear() funciona sin DuplicateIds porque los ListItem ya no tienen IDs
        lv.clear()
        for t in self._tunnels:
            nets = ", ".join(t.get("networks", [])[:3])
            if len(t.get("networks", [])) > 3:
                nets += f" (+{len(t['networks']) - 3} más)"
            lv.append(
                ListItem(
                    Label(f"[bold]{t['name']}[/bold]  [dim]-> {t['remote']}[/dim]", classes="cfg-name"),
                    Label(f"{t.get('description', '')}  |  {nets}", classes="cfg-meta"),
                    classes="cfg-item",
                )
            )

    def _selected_tunnel(self) -> dict | None:
        lv = self.query_one("#config-list", ListView)
        idx = lv.index
        if idx is None or idx < 0 or idx >= len(self._tunnels):
            return None
        return self._tunnels[idx]

    def action_add_tunnel(self) -> None:
        from src.ui.screens.tunnel_edit_screen import TunnelEditScreen
        self.app.push_screen(TunnelEditScreen(None), self._on_edit_done)

    def action_edit_tunnel(self) -> None:
        tunnel = self._selected_tunnel()
        if tunnel is None:
            return
        from src.ui.screens.tunnel_edit_screen import TunnelEditScreen
        self.app.push_screen(TunnelEditScreen(tunnel), self._on_edit_done)

    def action_del_tunnel(self) -> None:
        tunnel = self._selected_tunnel()
        if tunnel is None:
            return
        tunnels = [t for t in self._tunnels if t["id"] != tunnel["id"]]
        save_tunnels(tunnels)
        self._reload_list()

    def _on_edit_done(self, result: dict | None) -> None:
        if result is None:
            return
        tunnels = get_tunnels()
        # Actualizar o añadir
        existing_ids = [t["id"] for t in tunnels]
        if result["id"] in existing_ids:
            tunnels = [result if t["id"] == result["id"] else t for t in tunnels]
        else:
            tunnels.append(result)
        save_tunnels(tunnels)
        self._reload_list()

    def action_go_back(self) -> None:
        self.app.pop_screen()
