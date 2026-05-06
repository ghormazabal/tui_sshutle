"""ConnectScreen – Lista de túneles para conectar/desconectar."""

from __future__ import annotations

import threading

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Header, Footer, Static, ListView, ListItem, Label, Input
from textual.containers import Vertical

from src.core.config_manager import get_tunnels, get_squid_config
from src.core.docker_manager import DockerManager
from src.core.tunnel_manager import TunnelManager, TunnelStatus

# Colores Rich por estado
_STATUS_COLOR: dict[TunnelStatus, str] = {
    "connected":    "bold green",
    "connecting":   "bold yellow",
    "probing":      "bold cyan",
    "slow":         "bold black on yellow",
    "error":        "bold red",
    "unreachable":  "bold white on red",
    "disconnected": "dim white",
}

_STATUS_ICON: dict[TunnelStatus, str] = {
    "connected":    "[+]",
    "connecting":   "[~]",
    "probing":      "[?]",
    "slow":         "[!]",
    "error":        "[!]",
    "unreachable":  "[x]",
    "disconnected": "[ ]",
}

_STATUS_LABEL: dict[TunnelStatus, str] = {
    "connected":    "conectado",
    "connecting":   "conectando...",
    "probing":      "verificando...",
    "slow":         "LENTO",
    "error":        "error",
    "unreachable":  "INACCESIBLE",
    "disconnected": "desconectado",
}


class ConnectScreen(Screen):
    """Pantalla para conectar y desconectar túneles individualmente."""

    BINDINGS = [
        Binding("escape", "go_back",       "Volver"),
        Binding("a",      "connect_all",   "Conectar todos"),
        Binding("x",      "disconnect_all","Desconectar todos"),
        Binding("l",      "view_log",      "Ver log"),
    ]

    CSS = """
    ConnectScreen {
        layout: vertical;
    }

    #connect-title {
        text-align: center;
        color: #1a8cff;
        text-style: bold;
        padding: 1 0;
        width: 100%;
    }

    #search {
        margin: 0 2 1 2;
        border: solid #333355;
    }

    #search:focus {
        border: solid #0055cc;
    }

    #tunnel-list {
        margin: 0 2;
        height: 1fr;
    }

    .tunnel-item {
        padding: 0 1;
        height: 3;
        border-bottom: solid #1a1a2e;
    }

    .tunnel-item:focus {
        background: #0d2240;
    }

    .tunnel-row {
        width: 100%;
    }

    .tunnel-desc {
        color: #555577;
        padding-left: 5;
    }

    #connect-hint {
        text-align: center;
        color: #444466;
        padding: 0 0 0 0;
    }
    """

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static("-- Tuneles --", id="connect-title")
        yield Input(placeholder="Buscar por nombre, host o descripcion...", id="search")
        yield ListView(id="tunnel-list")
        yield Static(
            "[bold]Enter[/bold] Conectar/Desconectar  "
            "[bold]A[/bold] Todos  [bold]X[/bold] Desconectar todo  "
            "[bold]L[/bold] Log  [bold]Esc[/bold] Volver",
            id="connect-hint",
        )
        yield Footer()

    def on_mount(self) -> None:
        self._all_tunnels = get_tunnels()
        self._filtered: list[dict] = list(self._all_tunnels)
        self._last_status: dict[str, TunnelStatus] = {}
        self._build_list()
        self.set_interval(1, self._refresh_statuses)

    # ------------------------------------------------------------------
    # Búsqueda
    # ------------------------------------------------------------------

    def on_input_changed(self, event: Input.Changed) -> None:
        q = event.value.strip().lower()
        if q:
            self._filtered = [
                t for t in self._all_tunnels
                if q in t["name"].lower()
                or q in t["remote"].lower()
                or q in t.get("description", "").lower()
            ]
        else:
            self._filtered = list(self._all_tunnels)
        self._build_list()

    # ------------------------------------------------------------------
    # Construcción de lista
    # ------------------------------------------------------------------

    def _row_text(self, t: dict, status: TunnelStatus, latency: float | None = None) -> str:
        col   = _STATUS_COLOR[status]
        icon  = _STATUS_ICON[status]
        label = _STATUS_LABEL[status]
        t_type = t.get("type", "sshuttle")
        if t_type == "reverse":
            detail = f"[dim cyan][REV]  :{t.get('remote_port', 3128)}↩[/dim cyan]"
        else:
            nets = len(t.get("networks", []))
            detail = f"[dim]{nets} red(s)[/dim]"

        # Badges con fondo coloreado para estados críticos
        if status == "unreachable":
            badge = f"[bold white on red] ✗ INACCESIBLE [/bold white on red]"
        elif status == "slow":
            lat_str = f" {latency:.1f}s" if latency else ""
            badge = f"[bold black on yellow] ⚡ LENTO{lat_str} [/bold black on yellow]"
        elif status == "probing":
            badge = f"[bold cyan] ∷ verificando... [/bold cyan]"
        elif status == "connecting":
            badge = f"[bold yellow] ~ conectando... [/bold yellow]"
        elif status == "connected":
            badge = f"[bold green] + conectado [/bold green]"
        elif status == "error":
            badge = f"[bold red] ! error [/bold red]"
        else:
            badge = f"[dim][ ] desconectado[/dim]"

        return (
            f"{badge}  "
            f"[bold white]{t['name']}[/bold white]  "
            f"[cyan]{t['remote']}[/cyan]  "
            f"{detail}"
        )

    def _build_list(self) -> None:
        lv = self.query_one("#tunnel-list", ListView)
        lv.clear()
        tm = TunnelManager.get()
        for t in self._filtered:
            status: TunnelStatus = tm.get_status(t["id"])
            latency = tm.get_latency(t["id"])
            lv.append(
                ListItem(
                    Label(self._row_text(t, status, latency), classes="tunnel-row"),
                    Label(t.get("description", ""), classes="tunnel-desc"),
                    classes="tunnel-item",
                )
            )

    def _refresh_statuses(self) -> None:
        """Actualiza los labels de estado e informa transiciones notables."""
        tm = TunnelManager.get()
        lv = self.query_one("#tunnel-list", ListView)
        items = list(lv.query(ListItem))
        for i, t in enumerate(self._filtered):
            if i >= len(items):
                break
            status: TunnelStatus = tm.get_status(t["id"])
            latency = tm.get_latency(t["id"])
            # Notificaciones al detectar transición de estado
            prev = self._last_status.get(t["id"])
            if status != prev:
                if status == "unreachable":
                    self.notify(
                        f"{t['name']}: inaccesible — verifica la VPN o red",
                        severity="error",
                        timeout=8,
                    )
                elif status == "slow" and latency:
                    self.notify(
                        f"{t['name']}: respuesta lenta ({latency:.1f}s) — conectando de todas formas",
                        severity="warning",
                        timeout=6,
                    )
                elif status == "error" and prev in ("connected", "connecting"):
                    self.notify(
                        f"{t['name']}: conexión perdida",
                        severity="error",
                        timeout=6,
                    )
                self._last_status[t["id"]] = status
            try:
                lbl = items[i].query_one(".tunnel-row", Label)
                lbl.update(self._row_text(t, status, latency))
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Selección / conexión  (ListView consume Enter → usamos el evento)
    # ------------------------------------------------------------------

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        """Enter sobre un item: alternar conexión (identificado por índice)."""
        lv = self.query_one("#tunnel-list", ListView)
        idx = lv.index
        if idx is None or idx < 0 or idx >= len(self._filtered):
            return
        self._toggle(self._filtered[idx])

    def _toggle(self, tunnel: dict) -> None:
        tm     = TunnelManager.get()
        status = tm.get_status(tunnel["id"])
        t_type = tunnel.get("type", "sshuttle")

        if status in ("connecting", "connected", "probing", "slow"):
            tm.disconnect(tunnel["id"])
            return

        # Verificar dependencia: el túnel padre debe estar conectado
        depends_on = tunnel.get("depends_on")
        if depends_on and tm.get_status(depends_on) != "connected":
            dep_name = next(
                (t["name"] for t in self._all_tunnels if t["id"] == depends_on),
                depends_on,
            )
            self.notify(
                f"Requiere que '[bold]{dep_name}[/bold]' esté conectado primero",
                severity="warning",
                timeout=6,
            )
            return

        needs_reverse  = t_type in ("reverse", "both")
        needs_sshuttle = t_type in ("sshuttle", "both")

        def _do_reverse() -> None:
            """Lanza el reverse (con o sin Squid) desde un hilo."""
            if tunnel.get("squid"):
                squid_cfg = get_squid_config()
                self.app.call_from_thread(self.notify, "Verificando Squid...", timeout=3)
                ok, msg = DockerManager.ensure_squid(squid_cfg)
                if not ok:
                    self.app.call_from_thread(
                        self.notify, f"Error Squid: {msg}", severity="error"
                    )
                    return
                self.app.call_from_thread(self.notify, msg)
            rev_id = tunnel["id"] + (":rev" if t_type == "both" else "")
            tm.connect_reverse(
                rev_id,
                tunnel["remote"],
                tunnel.get("local_port", 3128),
                tunnel.get("remote_port", 3128),
            )

        if needs_sshuttle:
            tm.connect(
                tunnel["id"], tunnel["remote"], tunnel.get("networks", []),
                skip_probe=bool(tunnel.get("depends_on")),
            )

        if needs_reverse:
            threading.Thread(target=_do_reverse, daemon=True).start()

    def _highlighted_tunnel(self) -> dict | None:
        lv = self.query_one("#tunnel-list", ListView)
        idx = lv.index
        if idx is None or idx < 0 or idx >= len(self._filtered):
            return None
        return self._filtered[idx]

    # ------------------------------------------------------------------
    # Acciones de teclado
    # ------------------------------------------------------------------

    def action_connect_all(self) -> None:
        tm = TunnelManager.get()
        for t in self._filtered:
            if tm.get_status(t["id"]) in ("connecting", "connected"):
                continue
            depends_on = t.get("depends_on")
            if depends_on and tm.get_status(depends_on) != "connected":
                continue  # el padre no está listo; se salta
            tm.connect(t["id"], t["remote"], t.get("networks", []))

    def action_disconnect_all(self) -> None:
        TunnelManager.get().disconnect_all()

    def action_view_log(self) -> None:
        tunnel = self._highlighted_tunnel()
        if tunnel is None:
            return
        from src.ui.screens.log_screen import LogScreen
        self.app.push_screen(LogScreen(tunnel["id"], tunnel["name"]))

    def action_go_back(self) -> None:
        self.app.pop_screen()
