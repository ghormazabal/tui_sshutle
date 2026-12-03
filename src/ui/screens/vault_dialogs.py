"""Diálogos TUI: plano vs vault, y desbloqueo de la maestra."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, Static

from src.core.password_vault import VaultError, get_vault
from src.core.secret_store import get_storage

VAULT_WARNING = (
    "Advertencia: si usás el vault cifrado, cada vez que arranque el daemon "
    "habrá que ingresar la contraseña maestra en la extensión GNOME o en esta "
    "TUI para desbloquearlo. La extensión/TUI NO guardan la maestra."
)


class StorageChoiceScreen(ModalScreen[str | None]):
    """Pregunta almacén simple vs vault. Devuelve ``plain``, ``vault`` o None."""

    BINDINGS = [
        Binding("escape", "cancel", "Cancelar"),
    ]

    CSS = """
    StorageChoiceScreen {
        align: center middle;
    }
    #choice-box {
        width: 72;
        height: auto;
        padding: 1 2;
        border: round #555555;
        background: #1a1a1a;
    }
    #choice-warn {
        color: #e5a50a;
        margin: 1 0;
    }
    #choice-row {
        height: auto;
        margin-top: 1;
        align: center middle;
    }
    """

    def compose(self) -> ComposeResult:
        current = get_storage()
        with Vertical(id="choice-box"):
            yield Label("¿Dónde guardar la contraseña SSH?")
            yield Static(
                f"Actual: {'almacén simple (plano)' if current == 'plain' else 'vault cifrado'}."
            )
            yield Static(
                "Almacén simple: archivos 0600 en el directorio de passwords (default).",
            )
            yield Static(VAULT_WARNING, id="choice-warn")
            with Horizontal(id="choice-row"):
                yield Button("Almacén simple", variant="primary", id="plain")
                yield Button("Vault cifrado", variant="warning", id="vault")
                yield Button("Cancelar", id="cancel")

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "plain":
            self.dismiss("plain")
        elif event.button.id == "vault":
            self.dismiss("vault")
        else:
            self.dismiss(None)


class VaultUnlockScreen(ModalScreen[bool]):
    """Pide la maestra (enmascarada). No la persiste. True si desbloqueó."""

    BINDINGS = [
        Binding("escape", "cancel", "Cancelar"),
    ]

    CSS = """
    VaultUnlockScreen {
        align: center middle;
    }
    #unlock-box {
        width: 64;
        height: auto;
        padding: 1 2;
        border: round #555555;
        background: #1a1a1a;
    }
    #unlock-warn {
        color: #e5a50a;
        margin: 1 0;
    }
    #unlock-err {
        color: #e01b24;
        margin: 0 0 1 0;
    }
    #unlock-row {
        height: auto;
        margin-top: 1;
        align: center middle;
    }
    """

    def __init__(self, *, creating: bool | None = None) -> None:
        super().__init__()
        vault = get_vault()
        self._creating = vault.exists() is False if creating is None else creating

    def compose(self) -> ComposeResult:
        title = "Crear vault cifrado" if self._creating else "Desbloquear vault"
        with Vertical(id="unlock-box"):
            yield Label(title)
            yield Static(VAULT_WARNING, id="unlock-warn")
            yield Label("Contraseña maestra")
            yield Input(placeholder="••••••••", password=True, id="inp-master")
            if self._creating:
                yield Label("Confirmá la maestra")
                yield Input(placeholder="••••••••", password=True, id="inp-confirm")
            yield Static("", id="unlock-err")
            with Horizontal(id="unlock-row"):
                yield Button("Desbloquear", variant="success", id="ok")
                yield Button("Cancelar", id="cancel")

    def action_cancel(self) -> None:
        self.dismiss(False)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id != "ok":
            self.dismiss(False)
            return
        master = self.query_one("#inp-master", Input).value
        confirm = None
        if self._creating:
            confirm = self.query_one("#inp-confirm", Input).value
        err = self.query_one("#unlock-err", Static)
        try:
            get_vault().unlock(master, confirm)
        except VaultError as exc:
            err.update(str(exc))
            return
        self.dismiss(True)
