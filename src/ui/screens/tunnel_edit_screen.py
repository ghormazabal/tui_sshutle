"""TunnelEditScreen – Formulario para añadir o editar un túnel."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Header, Footer, Static, Input, TextArea, Button, Label, Switch, Select
from textual.containers import Vertical, Horizontal, ScrollableContainer

from src.core.config_manager import slugify
from src.core.password_store import AUTH_MODES, DEFAULT_AUTH_MODE, normalize_auth_mode
from src.core.secret_store import has_password


class TunnelEditScreen(Screen):
    """Formulario de edición de túnel.

    Un túnel puede tener activado sshuttle, reverse, o ambos a la vez.
    """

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
        height: 8;
        width: 100%;
        margin-bottom: 1;
    }

    .section-header {
        layout: horizontal;
        height: auto;
        padding: 0 0 0 0;
        margin-top: 1;
        border-top: solid #333333;
        padding-top: 1;
    }

    .section-title {
        color: #88ccff;
        text-style: bold;
        margin-left: 1;
        padding-top: 0;
    }

    .section-body {
        height: auto;
        padding-left: 2;
    }

    .squid-row {
        height: auto;
        margin-top: 1;
        margin-bottom: 1;
    }

    .squid-label {
        color: #aaaaaa;
        margin-left: 1;
        padding-top: 0;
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

    #pw-status {
        color: #888888;
        margin-bottom: 1;
    }

    Select {
        margin-bottom: 1;
        width: 100%;
    }

    #networks-hint {
        color: #666666;
        margin-bottom: 0;
    }
    """

    def __init__(self, tunnel: dict | None) -> None:
        super().__init__()
        self._tunnel = tunnel
        self._sw_sshuttle: Switch | None = None
        self._sw_reverse: Switch | None = None
        self._sshuttle_body: Vertical | None = None
        self._reverse_body: Vertical | None = None
        self._delete_password = False

    def compose(self) -> ComposeResult:
        t      = self._tunnel or {}
        t_type = t.get("type", "sshuttle")
        title  = "Editar túnel" if self._tunnel else "Nuevo túnel"

        sshuttle_on = t_type in ("sshuttle", "both")
        reverse_on  = t_type in ("reverse",  "both")

        nets_text = "\n".join(t.get("networks", []))

        yield Header()
        yield Static(f"── ⚙️  {title} ──", id="edit-title")
        with ScrollableContainer():
            with Vertical(id="edit-form"):

                yield Label("Nombre (corto, p.ej. Oficina)", classes="field-label")
                yield Input(value=t.get("name", ""), placeholder="Nombre", id="inp-name")

                yield Label("Descripción", classes="field-label")
                yield Input(value=t.get("description", ""), placeholder="Descripción opcional", id="inp-desc")

                yield Label("Host remoto SSH (alias o user@host)", classes="field-label")
                yield Input(value=t.get("remote", ""), placeholder="bastion  o  user@host", id="inp-remote")

                try:
                    auth_value = normalize_auth_mode(t.get("auth_mode"))
                except ValueError:
                    auth_value = DEFAULT_AUTH_MODE
                pw_saved = has_password(t["id"], t.get("remote")) if t.get("id") else False
                if pw_saved is None:
                    pw_label = "Vault bloqueado — desbloqueá antes de ver o guardar"
                elif pw_saved:
                    pw_label = "Hay una contraseña guardada"
                else:
                    pw_label = "Sin contraseña"
                yield Label("Autenticación SSH", classes="field-label")
                yield Select(
                    (
                        ("Clave (default)", "key"),
                        ("Contraseña", "password"),
                        ("Clave + contraseña", "key_password"),
                    ),
                    value=auth_value if auth_value in AUTH_MODES else DEFAULT_AUTH_MODE,
                    allow_blank=False,
                    id="sel-auth",
                )
                yield Label("Contraseña SSH (vacío = no cambiar)", classes="field-label")
                yield Input(placeholder="••••••••", password=True, id="inp-password")
                yield Static(pw_label, id="pw-status")
                yield Button("Borrar contraseña", variant="warning", id="btn-del-password")

                # ── Sección sshuttle ─────────────────────────────────────
                with Horizontal(classes="section-header"):
                    self._sw_sshuttle = Switch(value=sshuttle_on, id="sw-sshuttle")
                    yield self._sw_sshuttle
                    yield Label("Enrutar subredes (sshuttle)", classes="section-title")

                self._sshuttle_body = Vertical(id="sshuttle-body", classes="section-body")
                with self._sshuttle_body:
                    yield Label("Redes (una por línea, CIDR)", classes="field-label")
                    yield Static("Ejemplo: 10.10.0.0/24", id="networks-hint")
                    yield TextArea(text=nets_text, id="ta-networks")

                # ── Sección reverse ──────────────────────────────────────
                with Horizontal(classes="section-header"):
                    self._sw_reverse = Switch(value=reverse_on, id="sw-reverse")
                    yield self._sw_reverse
                    yield Label("Túnel inverso (ssh -R / proxy)", classes="section-title")

                self._reverse_body = Vertical(id="reverse-body", classes="section-body")
                with self._reverse_body:
                    yield Label("Puerto local  (en este equipo)", classes="field-label")
                    yield Input(value=str(t.get("local_port", 3128)), id="inp-local-port")

                    yield Label("Puerto remoto (en el servidor)", classes="field-label")
                    yield Input(value=str(t.get("remote_port", 3128)), id="inp-remote-port")

                    with Horizontal(classes="squid-row"):
                        yield Switch(value=bool(t.get("squid", False)), id="sw-squid")
                        yield Label("Iniciar contenedor Squid antes de conectar",
                                    classes="squid-label")

                with Horizontal(id="btn-row"):
                    yield Button("Guardar  [Ctrl+S]", variant="success", id="btn-save")
                    yield Button("Cancelar [Esc]",    variant="default", id="btn-cancel")

        yield Static("[bold]Ctrl+S[/bold] Guardar  [bold]Esc[/bold] Cancelar", id="edit-hint")
        yield Footer()

    def on_mount(self) -> None:
        self._sync_visibility()

    def _sync_visibility(self) -> None:
        if self._sshuttle_body is not None and self._sw_sshuttle is not None:
            self._sshuttle_body.display = self._sw_sshuttle.value
        if self._reverse_body is not None and self._sw_reverse is not None:
            self._reverse_body.display = self._sw_reverse.value

    def on_switch_changed(self, event: Switch.Changed) -> None:
        if event.switch.id in ("sw-sshuttle", "sw-reverse"):
            self._sync_visibility()

    # ------------------------------------------------------------------

    def _build_result(self) -> dict | None:
        name   = self.query_one("#inp-name",   Input).value.strip()
        desc   = self.query_one("#inp-desc",   Input).value.strip()
        remote = self.query_one("#inp-remote", Input).value.strip()

        sshuttle_on = self._sw_sshuttle.value if self._sw_sshuttle else False
        reverse_on  = self._sw_reverse.value  if self._sw_reverse  else False

        if not name or not remote:
            self.notify("Nombre y host remoto son obligatorios.", severity="error")
            return None

        if not sshuttle_on and not reverse_on:
            self.notify("Activa al menos un tipo de túnel.", severity="error")
            return None

        tunnel_id = self._tunnel["id"] if self._tunnel else slugify(name)

        result: dict = {
            "id":          tunnel_id,
            "name":        name,
            "description": desc,
            "remote":      remote,
        }

        if sshuttle_on and reverse_on:
            result["type"] = "both"
        elif sshuttle_on:
            result["type"] = "sshuttle"
        else:
            result["type"] = "reverse"

        if sshuttle_on:
            nets_raw = self.query_one("#ta-networks", TextArea).text.strip()
            networks = [ln.strip() for ln in nets_raw.splitlines() if ln.strip()]
            if not networks:
                self.notify("Agrega al menos una red CIDR para sshuttle.", severity="error")
                return None
            result["networks"] = networks

        if reverse_on:
            try:
                result["local_port"]  = int(self.query_one("#inp-local-port",  Input).value.strip())
                result["remote_port"] = int(self.query_one("#inp-remote-port", Input).value.strip())
            except ValueError:
                self.notify("Los puertos deben ser números enteros.", severity="error")
                return None
            result["squid"] = self.query_one("#sw-squid", Switch).value

        # Conservar campos WIP / no editados en este formulario.
        if self._tunnel:
            for key in ("depends_on", "remote_shell", "python"):
                val = self._tunnel.get(key)
                if val:
                    result[key] = val

        try:
            auth_mode = normalize_auth_mode(self.query_one("#sel-auth", Select).value)
        except (ValueError, Exception):
            auth_mode = DEFAULT_AUTH_MODE
        if auth_mode != DEFAULT_AUTH_MODE:
            result["auth_mode"] = auth_mode

        pwd = self.query_one("#inp-password", Input).value
        if pwd.strip():
            result["_password"] = pwd
        if self._delete_password and not pwd.strip():
            result["_delete_password"] = True

        return result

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
        elif event.button.id == "btn-del-password":
            self._delete_password = True
            self.query_one("#inp-password", Input).value = ""
            try:
                self.query_one("#pw-status", Static).update("Se borrará al guardar")
            except Exception:
                pass
