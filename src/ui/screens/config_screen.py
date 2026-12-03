"""ConfigScreen – Gestión de túneles (añadir, editar, eliminar)."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Header, Footer, Static, ListView, ListItem, Label, Input

from src.core.config_manager import get_tunnels, save_tunnels
from src.core.password_vault import get_vault
from src.core.secret_store import (
    VaultLockedError,
    delete_password,
    get_storage,
    set_password,
    set_storage,
)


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

    #config-search {
        margin: 0 2 1 2;
        border: solid #333355;
    }

    #config-search:focus {
        border: solid #0055cc;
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
        yield Input(placeholder="Buscar por nombre, host o descripción...", id="config-search")
        yield ListView(id="config-list")
        yield Static(
            "[bold]A[/bold] Añadir  [bold]E[/bold] Editar  "
            "[bold]D[/bold] Eliminar  [bold]Esc[/bold] Volver",
            id="config-hint",
        )
        yield Footer()

    def on_mount(self) -> None:
        self._all_tunnels: list[dict] = []
        self._tunnels: list[dict] = []
        self._reload_list()

    def on_input_changed(self, event: Input.Changed) -> None:
        q = event.value.strip().lower()
        if q:
            self._tunnels = [
                t for t in self._all_tunnels
                if q in t["name"].lower()
                or q in t["remote"].lower()
                or q in t.get("description", "").lower()
            ]
        else:
            self._tunnels = list(self._all_tunnels)
        self._rebuild_list()

    def _reload_list(self) -> None:
        self._all_tunnels = get_tunnels()
        q = ""
        try:
            q = self.query_one("#config-search", Input).value.strip().lower()
        except Exception:
            pass
        if q:
            self._tunnels = [
                t for t in self._all_tunnels
                if q in t["name"].lower()
                or q in t["remote"].lower()
                or q in t.get("description", "").lower()
            ]
        else:
            self._tunnels = list(self._all_tunnels)
        self._rebuild_list()

    def _rebuild_list(self) -> None:
        lv = self.query_one("#config-list", ListView)
        lv.clear()
        for t in self._tunnels:
            t_type = t.get("type", "sshuttle")
            if t_type == "both":
                nets = ", ".join(t.get("networks", [])[:2])
                if len(t.get("networks", [])) > 2:
                    nets += f" (+{len(t['networks']) - 2} más)"
                detail = f"{nets}  :{t.get('local_port', 3128)}→:{t.get('remote_port', 3128)}  [dim cyan][BOTH][/dim cyan]"
            elif t_type == "reverse":
                detail = f":{t.get('local_port', 3128)}→:{t.get('remote_port', 3128)}  [dim cyan][REV][/dim cyan]"
            else:
                nets = ", ".join(t.get("networks", [])[:2])
                if len(t.get("networks", [])) > 2:
                    nets += f" (+{len(t['networks']) - 2} más)"
                detail = nets
            lv.append(
                ListItem(
                    Label(f"[bold]{t['name']}[/bold]  [dim]-> {t['remote']}[/dim]", classes="cfg-name"),
                    Label(f"{t.get('description', '')}  |  {detail}", classes="cfg-meta"),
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
        tid = tunnel["id"]
        tunnels = [t for t in get_tunnels() if t["id"] != tid]
        save_tunnels(tunnels)
        try:
            delete_password(tid, tunnel.get("remote"))
        except VaultLockedError:
            self.notify("Túnel borrado; la entrada del vault sigue (vault bloqueado).", severity="warning")
        self._reload_list()

    def _on_edit_done(self, result: dict | None) -> None:
        if result is None:
            return
        password = result.pop("_password", None)
        delete_pw = bool(result.pop("_delete_password", False))
        tunnels = get_tunnels()
        # Actualizar o añadir
        existing_ids = [t["id"] for t in tunnels]
        if result["id"] in existing_ids:
            tunnels = [result if t["id"] == result["id"] else t for t in tunnels]
        else:
            tunnels.append(result)
        save_tunnels(tunnels)
        tid = result["id"]
        if password:
            from src.ui.screens.vault_dialogs import StorageChoiceScreen

            self.app.push_screen(
                StorageChoiceScreen(),
                lambda choice, t=tid, p=password: self._after_storage_choice(t, p, choice),
            )
            return
        try:
            if delete_pw:
                delete_password(tid)
        except VaultLockedError:
            self.notify("Vault bloqueado: desbloqueá antes de borrar la contraseña.", severity="error")
        except ValueError:
            pass
        self._reload_list()

    def _after_storage_choice(self, tid: str, password: str, choice: str | None) -> None:
        if choice not in ("plain", "vault"):
            self._reload_list()
            return
        if get_storage() != choice:
            try:
                set_storage(choice)
            except ValueError:
                pass
        if choice == "vault" and get_vault().is_locked():
            from src.ui.screens.vault_dialogs import VaultUnlockScreen

            self.app.push_screen(
                VaultUnlockScreen(),
                lambda ok, t=tid, p=password: self._set_pw_after_unlock(t, p, ok),
            )
            return
        self._write_password(tid, password)

    def _set_pw_after_unlock(self, tid: str, password: str, ok: bool) -> None:
        if not ok:
            self.notify("Vault bloqueado: la contraseña no se guardó.", severity="error")
            self._reload_list()
            return
        self._write_password(tid, password)

    def _write_password(self, tid: str, password: str) -> None:
        try:
            set_password(tid, password)
        except VaultLockedError:
            self.notify("Vault bloqueado: desbloqueá antes de guardar.", severity="error")
        except ValueError:
            pass
        self._reload_list()

    def action_go_back(self) -> None:
        self.app.pop_screen()
