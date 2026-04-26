"""TrafficScreen – Gráfico de tráfico en tiempo real por túnel."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Header, Footer, Static, Sparkline, Label
from textual.containers import Vertical, ScrollableContainer

from src.core.config_manager import get_tunnels
from src.core.tunnel_manager import TunnelManager


def _fmt_rate(bps: int) -> str:
    """Formatea bytes/s a una cadena legible."""
    if bps < 1024:
        return f"{bps} B/s"
    elif bps < 1024 * 1024:
        return f"{bps / 1024:.1f} KB/s"
    else:
        return f"{bps / 1024 / 1024:.2f} MB/s"


class TunnelTrafficWidget(Vertical):
    """Widget compuesto: etiqueta + sparkline para un túnel."""

    DEFAULT_CSS = """
    TunnelTrafficWidget {
        height: auto;
        border: solid #1a1a3e;
        margin: 0 2 1 2;
        padding: 0 1;
    }

    TunnelTrafficWidget:focus-within {
        border: solid #0055cc;
    }

    .traffic-header {
        text-style: bold;
        color: #1a8cff;
        padding: 0 0;
    }

    .traffic-rate {
        color: #00cc66;
        padding: 0 0;
    }

    Sparkline {
        height: 4;
        margin: 0 0;
    }

    Sparkline > .sparkline--min-color {
        color: #003366;
    }

    Sparkline > .sparkline--max-color {
        color: #00aaff;
    }
    """

    def __init__(self, tunnel: dict) -> None:
        super().__init__()
        self._tunnel = tunnel

    def compose(self) -> ComposeResult:
        t = self._tunnel
        yield Label(
            f"[bold white]{t['name']}[/bold white]  "
            f"[dim cyan]{t['remote']}[/dim cyan]  "
            f"[dim]{t.get('description', '')}[/dim]",
            classes="traffic-header",
        )
        yield Label("-- B/s", id=f"rate-{t['id']}", classes="traffic-rate")
        yield Sparkline([], id=f"spark-{t['id']}", summary_function=max)

    def refresh_data(self) -> None:
        tid = self._tunnel["id"]
        tm = TunnelManager.get()
        history = tm.get_traffic_history(tid)
        current = tm.get_traffic_current(tid)
        status = tm.get_status(tid)

        try:
            spark = self.query_one(f"#spark-{tid}", Sparkline)
            spark.data = history
        except Exception:
            pass

        try:
            rate_lbl = self.query_one(f"#rate-{tid}", Label)
            if status == "connected":
                rate_lbl.update(f"[green]{_fmt_rate(current)}[/green]")
            elif status == "connecting":
                rate_lbl.update("[yellow]conectando...[/yellow]")
            elif status == "error":
                rate_lbl.update("[red]error[/red]")
            else:
                rate_lbl.update("[dim]desconectado[/dim]")
        except Exception:
            pass


class TrafficScreen(Screen):
    """Pantalla de monitoreo de tráfico en tiempo real."""

    BINDINGS = [
        Binding("escape", "go_back", "Volver"),
    ]

    CSS = """
    TrafficScreen {
        layout: vertical;
    }

    #traffic-title {
        text-align: center;
        color: #1a8cff;
        text-style: bold;
        padding: 1 0;
        width: 100%;
    }

    #traffic-hint {
        text-align: center;
        color: #444466;
        padding: 0 0 0 0;
    }

    #no-active {
        text-align: center;
        color: #555577;
        margin: 4 0;
    }

    ScrollableContainer {
        height: 1fr;
    }
    """

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static("-- Trafico por Tunel (ultimo minuto) --", id="traffic-title")
        yield ScrollableContainer(id="traffic-scroll")
        yield Static("[bold]Esc[/bold] Volver", id="traffic-hint")
        yield Footer()

    def on_mount(self) -> None:
        self._build_widgets()
        self.set_interval(1, self._refresh_all)

    def _build_widgets(self) -> None:
        scroll = self.query_one("#traffic-scroll", ScrollableContainer)
        scroll.remove_children()
        tunnels = get_tunnels()
        tm = TunnelManager.get()
        active = [
            t for t in tunnels
            if tm.get_status(t["id"]) in ("connected", "connecting", "error")
        ]
        if not active:
            scroll.mount(
                Static(
                    "[dim]No hay tuneles activos.\nConecta un tunel desde la pantalla de Conexiones.[/dim]",
                    id="no-active",
                )
            )
            return
        self._widgets: dict[str, TunnelTrafficWidget] = {}
        for t in active:
            w = TunnelTrafficWidget(t)
            self._widgets[t["id"]] = w
            scroll.mount(w)

    def _refresh_all(self) -> None:
        tm = TunnelManager.get()
        # Reconstruir si cambió el número de activos
        current_active = {
            tid for tid, st in tm.active_tunnels().items()
            if st in ("connected", "connecting", "error")
        }
        if current_active != set(getattr(self, "_widgets", {}).keys()):
            self._build_widgets()
            return
        for w in getattr(self, "_widgets", {}).values():
            w.refresh_data()

    def action_go_back(self) -> None:
        self.app.pop_screen()
