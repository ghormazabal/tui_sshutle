"""ActiveScreen – Conexiones activas con tráfico en tiempo real."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Header, Footer, Static, Sparkline, Label
from textual.containers import Vertical, Horizontal, ScrollableContainer

from src.core.config_manager import get_tunnels
from src.core.tunnel_manager import TunnelManager, TunnelStatus


def _fmt_rate(bps: int) -> str:
    if bps < 1024:
        return f"{bps} B/s"
    elif bps < 1024 * 1024:
        return f"{bps / 1024:.1f} KB/s"
    else:
        return f"{bps / 1024 / 1024:.2f} MB/s"


_STATUS_TAG: dict[TunnelStatus, str] = {
    "connected":    "[bold green] conectado [/bold green]",
    "connecting":   "[bold yellow] conectando [/bold yellow]",
    "probing":      "[bold cyan] verificando [/bold cyan]",
    "slow":         "[bold black on yellow] ⚡ LENTO [/bold black on yellow]",
    "error":        "[bold red] error [/bold red]",
    "unreachable":  "[bold white on red] ✗ INACCESIBLE [/bold white on red]",
    "disconnected": "[dim] desconectado [/dim]",
}


class TunnelRow(Vertical):
    """Fila por proceso: encabezado + sparkline.

    Para túneles tipo 'both' se crean dos instancias:
      - is_reverse=False → sshuttle (display_id = tid)
      - is_reverse=True  → ssh -R   (display_id = tid + ':rev')
    """

    DEFAULT_CSS = """
    TunnelRow {
        height: auto;
        padding: 0 1;
        border-bottom: solid #1a1a3a;
    }

    TunnelRow:focus {
        background: #0d2040;
    }

    .tr-header {
        height: 1;
    }

    .tr-name {
        width: 10;
        color: #ffffff;
        text-style: bold;
    }

    .tr-remote {
        width: 28;
        color: #44aaff;
    }

    .tr-nets {
        width: 8;
        color: #666688;
    }

    .tr-status {
        width: 16;
    }

    .tr-rate {
        width: 14;
        text-align: right;
    }

    Sparkline {
        height: 3;
        margin: 0 0;
    }

    Sparkline > .sparkline--min-color {
        color: #001133;
    }

    Sparkline > .sparkline--max-color {
        color: #00aaff;
    }

    .sparkline-rev > .sparkline--min-color {
        color: #1a0800;
    }

    .sparkline-rev > .sparkline--max-color {
        color: #ff8800;
    }
    """

    def __init__(
        self,
        tunnel: dict,
        display_id: str | None = None,
        is_reverse: bool = False,
    ) -> None:
        super().__init__()
        self._t          = tunnel
        self._display_id = display_id if display_id is not None else tunnel["id"]
        self._is_reverse = is_reverse
        # CSS IDs no pueden contener ':'
        self._safe       = self._display_id.replace(":", "-")
        self.can_focus   = True

    def compose(self) -> ComposeResult:
        t = self._t
        if self._is_reverse:
            detail = f"↩ :{t.get('remote_port', 3128)}"
            name   = f"  {t['name']}"   # indentado para mostrar que es sub-fila
        else:
            t_type = t.get("type", "sshuttle")
            if t_type in ("sshuttle", "both"):
                detail = f"{len(t.get('networks', []))} red(s)"
            else:
                detail = f":{t.get('remote_port', 3128)}↩"
            name = t["name"]

        sp_classes = "sparkline-rev" if self._is_reverse else ""

        with Horizontal(classes="tr-header"):
            yield Label(name,                                    classes="tr-name")
            yield Label(t["remote"][:26],                        classes="tr-remote")
            yield Label(detail,                                  classes="tr-nets")
            yield Label("", id=f"ts-{self._safe}",              classes="tr-status")
            yield Label("", id=f"tr-{self._safe}",              classes="tr-rate")
        yield Sparkline([], id=f"sp-{self._safe}",
                        summary_function=max, classes=sp_classes)

    def refresh_data(self) -> None:
        tm      = TunnelManager.get()
        status: TunnelStatus = tm.get_status(self._display_id)
        history = tm.get_traffic_history(self._display_id)
        current = tm.get_traffic_current(self._display_id)

        try:
            self.query_one(f"#ts-{self._safe}", Label).update(
                _STATUS_TAG.get(status, status)
            )
        except Exception:
            pass

        try:
            rate_lbl = self.query_one(f"#tr-{self._safe}", Label)
            if status == "connected":
                color = "yellow" if self._is_reverse else "green"
                rate_lbl.update(f"[{color}]{_fmt_rate(current)}[/{color}]")
            else:
                rate_lbl.update("")
        except Exception:
            pass

        try:
            self.query_one(f"#sp-{self._safe}", Sparkline).data = history
        except Exception:
            pass


class ActiveScreen(Screen):
    """Pantalla de conexiones activas con sparklines de tráfico integrados."""

    BINDINGS = [
        Binding("escape", "go_back",        "Volver"),
        Binding("d",      "disconnect_sel",  "Desconectar"),
        Binding("x",      "disconnect_all",  "Desconectar todo"),
        Binding("l",      "view_log",        "Log"),
    ]

    CSS = """
    ActiveScreen {
        layout: vertical;
    }

    #active-title {
        text-align: center;
        color: #1a8cff;
        text-style: bold;
        padding: 1 0;
        width: 100%;
    }

    #col-header {
        height: 1;
        padding: 0 2;
        background: #0a0a2a;
    }

    .ch-name   { width: 10; color: #888899; text-style: bold; }
    .ch-remote { width: 28; color: #888899; }
    .ch-nets   { width: 8;  color: #888899; }
    .ch-status { width: 16; color: #888899; }
    .ch-rate   { width: 14; color: #888899; text-align: right; }

    #tunnel-scroll {
        height: 1fr;
        padding: 0 1;
    }

    #no-active {
        text-align: center;
        color: #555577;
        margin: 4 0;
    }

    #active-hint {
        text-align: center;
        color: #444466;
        padding: 0;
    }
    """

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static("-- Conexiones Activas --", id="active-title")
        with Horizontal(id="col-header"):
            yield Label("Nombre",  classes="ch-name")
            yield Label("Remoto",  classes="ch-remote")
            yield Label("Redes",   classes="ch-nets")
            yield Label("Estado",  classes="ch-status")
            yield Label("Trafico", classes="ch-rate")
        yield ScrollableContainer(id="tunnel-scroll")
        yield Static(
            "[bold]D[/bold] Desconectar  "
            "[bold]X[/bold] Desconectar todo  "
            "[bold]L[/bold] Log  "
            "[bold]Esc[/bold] Volver",
            id="active-hint",
        )
        yield Footer()

    def on_mount(self) -> None:
        self._tunnels_map = {t["id"]: t for t in get_tunnels()}
        self._rows: dict[str, TunnelRow] = {}
        self._active_ids: set[str] = set()
        self._build_rows()
        self.set_interval(1, self._refresh)

    # ------------------------------------------------------------------

    def _active_tunnels(self) -> list[dict]:
        """Túneles lógicos activos (excluye :rev — se expanden en _build_rows)."""
        tm = TunnelManager.get()
        return [
            t for t in self._tunnels_map.values()
            if tm.get_status(t["id"]) in ("connected", "connecting", "error")
        ]

    def _build_rows(self) -> None:
        scroll = self.query_one("#tunnel-scroll", ScrollableContainer)
        scroll.remove_children()
        self._rows.clear()

        active = self._active_tunnels()
        self._active_ids = {t["id"] for t in active}

        if not active:
            scroll.mount(Static(
                "[dim]Sin conexiones activas.[/dim]",
                id="no-active",
            ))
            return

        for t in active:
            t_type = t.get("type", "sshuttle")
            if t_type == "both":
                # Fila sshuttle
                row_ssh = TunnelRow(t, display_id=t["id"], is_reverse=False)
                self._rows[t["id"]] = row_ssh
                scroll.mount(row_ssh)
                # Fila reverse (indentada, naranja)
                row_rev = TunnelRow(t, display_id=t["id"] + ":rev", is_reverse=True)
                self._rows[t["id"] + ":rev"] = row_rev
                scroll.mount(row_rev)
            else:
                row = TunnelRow(t)
                self._rows[t["id"]] = row
                scroll.mount(row)

    def _refresh(self) -> None:
        current_ids = {
            tid for tid, st in TunnelManager.get().active_tunnels().items()
            if st in ("connected", "connecting", "error")
        }
        if current_ids != self._active_ids:
            self._build_rows()
            return
        for row in self._rows.values():
            row.refresh_data()

    # ------------------------------------------------------------------

    def _focused_tunnel_id(self) -> str | None:
        """Devuelve el id lógico del TunnelRow con foco (sin :rev)."""
        for tid, row in self._rows.items():
            if row.has_focus:
                # devolver siempre el ID lógico para disconnect
                return tid.replace(":rev", "") if tid.endswith(":rev") else tid
        if self._rows:
            tid = next(iter(self._rows))
            return tid.replace(":rev", "") if tid.endswith(":rev") else tid
        return None

    def action_disconnect_sel(self) -> None:
        tid = self._focused_tunnel_id()
        if tid:
            TunnelManager.get().disconnect(tid)

    def action_disconnect_all(self) -> None:
        TunnelManager.get().disconnect_all()

    def action_view_log(self) -> None:
        tid = self._focused_tunnel_id()
        if not tid:
            return
        t = self._tunnels_map.get(tid, {})
        from src.ui.screens.log_screen import LogScreen
        self.app.push_screen(LogScreen(tid, t.get("name", tid)))

    def action_go_back(self) -> None:
        self.app.pop_screen()
