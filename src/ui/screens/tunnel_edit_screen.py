"""TunnelEditScreen – Formulario para añadir o editar un túnel."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Header, Footer, Static, Input, TextArea, Button, Label
from textual.containers import Vertical, Horizontal, ScrollableContainer

from src.core.config_manager import slugify


class TunnelEditScreen(Screen):
    """Formulario de edición de túnel."""

    BINDINGS = [
        Binding("escape", "cancel", "Cancelar"),
        Binding("ctrl+s", "save",   "Guardar"),
    ]

    CSS = """
    TunnelEditScreen {
        layout: vertical;
        align: center top;
    }

    #edit-title {
        text-align: center;
        color: #0088ff;
        text-style: bold;
        padding: 1 0;
        width: 100%;
    }

    #edit-form {
        width: 80;
        height: auto;
        padding: 1 3;
        border: round #333333;
        margin: 0 4;
    }

    .field-label {
        color: #aaaaaa;
        margin-top: 1;
        margin-bottom: 0;
    }

    Input {
        margin-bottom: 1;
        width: 100%;
    }

    TextArea {
        height: 10;
        width: 100%;
        margin-bottom: 1;
    }

    #btn-row {
        layout: horizontal;
        margin-top: 1;
        height: auto;
        align: center middle;
    }

    Button {
        margin: 0 1;
    }

    #edit-hint {
        text-align: center;
        color: #555555;
        padding: 0 0 1 0;
    }

    #networks-hint {
        color: #666666;
        margin-bottom: 0;
    }
    """

    def __init__(self, tunnel: dict | None) -> None:
        super().__init__()
        self._tunnel = tunnel  # None → nuevo túnel

    def compose(self) -> ComposeResult:
        t = self._tunnel or {}
        title = "Editar túnel" if self._tunnel else "Nuevo túnel"
        nets_text = "\n".join(t.get("networks", []))

        yield Header()
        yield Static(f"── ⚙️  {title} ──", id="edit-title")
        with ScrollableContainer():
            with Vertical(id="edit-form"):
                yield Label("Nombre (corto, p.ej. CCS)", classes="field-label")
                yield Input(value=t.get("name", ""), placeholder="Nombre", id="inp-name")

                yield Label("Descripción", classes="field-label")
                yield Input(value=t.get("description", ""), placeholder="Descripción opcional", id="inp-desc")

                yield Label("Host remoto SSH (alias o user@host)", classes="field-label")
                yield Input(value=t.get("remote", ""), placeholder="prov-ccs  o  user@host", id="inp-remote")

                yield Label("Redes (una por línea, CIDR)", classes="field-label")
                yield Static("Ejemplo: 10.229.78.0/24", id="networks-hint")
                yield TextArea(text=nets_text, id="ta-networks")

                with Horizontal(id="btn-row"):
                    yield Button("Guardar  [Ctrl+S]", variant="success", id="btn-save")
                    yield Button("Cancelar [Esc]",    variant="default", id="btn-cancel")

        yield Static("[bold]Ctrl+S[/bold] Guardar  [bold]Esc[/bold] Cancelar", id="edit-hint")
        yield Footer()

    def _build_result(self) -> dict | None:
        name = self.query_one("#inp-name", Input).value.strip()
        desc = self.query_one("#inp-desc", Input).value.strip()
        remote = self.query_one("#inp-remote", Input).value.strip()
        nets_raw = self.query_one("#ta-networks", TextArea).text.strip()

        if not name or not remote:
            self.notify("Nombre y host remoto son obligatorios.", severity="error")
            return None

        networks = [ln.strip() for ln in nets_raw.splitlines() if ln.strip()]
        if not networks:
            self.notify("Debes añadir al menos una red CIDR.", severity="error")
            return None

        # Preservar el id original si es edición, generar uno nuevo si es alta
        tunnel_id = self._tunnel["id"] if self._tunnel else slugify(name)

        return {
            "id": tunnel_id,
            "name": name,
            "description": desc,
            "remote": remote,
            "networks": networks,
        }

    def action_save(self) -> None:
        result = self._build_result()
        if result is not None:
            self.dismiss(result)

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-save":
            self.action_save()
        elif event.button.id == "btn-cancel":
            self.action_cancel()
