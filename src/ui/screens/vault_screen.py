"""Pantalla TUI: estado, desbloqueo y bloqueo del vault (en proceso)."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import Button, Footer, Header, Static

from src.core.secret_store import set_storage, vault_status
from src.ui.screens.vault_dialogs import VAULT_WARNING, VaultUnlockScreen


class VaultScreen(Screen):
    """Lock/unlock local (esta TUI no habla con la API HTTP del daemon)."""

    BINDINGS = [
        Binding("escape", "go_back", "Volver"),
        Binding("u", "unlock", "Desbloquear"),
        Binding("l", "lock", "Bloquear"),
    ]

    CSS = """
    VaultScreen {
        layout: vertical;
        align: center top;
    }
    #vault-title {
        text-align: center;
        color: #0088ff;
        text-style: bold;
        padding: 1 0;
        width: 100%;
    }
    #vault-box {
        width: 72;
        height: auto;
        padding: 1 2;
        border: round #333333;
        margin: 0 4;
    }
    #vault-warn {
        color: #e5a50a;
        margin: 1 0;
    }
    #vault-status {
        margin: 1 0;
    }
    #vault-row {
        height: auto;
        margin-top: 1;
        align: center middle;
    }
    """

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static("── Vault de contraseñas SSH ──", id="vault-title")
        with Vertical(id="vault-box"):
            yield Static("", id="vault-status")
            yield Static(VAULT_WARNING, id="vault-warn")
            with Horizontal(id="vault-row"):
                yield Button("Desbloquear [U]", variant="success", id="btn-unlock")
                yield Button("Bloquear [L]", variant="warning", id="btn-lock")
                yield Button("Usar plano", id="btn-plain")
                yield Button("Usar vault", id="btn-vault")
        yield Footer()

    def on_mount(self) -> None:
        self._refresh()

    def _refresh(self) -> None:
        st = vault_status()
        storage = st.get("storage", "plain")
        if storage == "plain":
            line = "Almacén: plano"
            if st.get("exists"):
                line += " · Vault: desbloqueado" if st.get("unlocked") else " · Vault: bloqueado"
            else:
                line += " · Vault: no creado"
        elif not st.get("exists"):
            line = "Vault: no creado"
        elif st.get("unlocked"):
            line = "Vault: desbloqueado"
        else:
            line = "Vault: bloqueado"
        count = int(st.get("entry_count") or 0)
        self.query_one("#vault-status", Static).update(
            f"{line}  ·  entradas: {count}"
        )

    def action_go_back(self) -> None:
        self.app.pop_screen()

    def action_unlock(self) -> None:
        self.app.push_screen(VaultUnlockScreen(), self._after_unlock)

    def action_lock(self) -> None:
        from src.core.password_vault import get_vault

        get_vault().lock()
        self._refresh()
        self.notify("Vault bloqueado (maestra olvidada en este proceso).")

    def _after_unlock(self, ok: bool) -> None:
        self._refresh()
        if ok:
            self.notify("Vault desbloqueado.")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-unlock":
            self.action_unlock()
        elif event.button.id == "btn-lock":
            self.action_lock()
        elif event.button.id == "btn-plain":
            set_storage("plain")
            self._refresh()
            self.notify("password_storage=plain")
        elif event.button.id == "btn-vault":
            set_storage("vault")
            self._refresh()
            self.notify("password_storage=vault (no se migraron archivos en claro)")
