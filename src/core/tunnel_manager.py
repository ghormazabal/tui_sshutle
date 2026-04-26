"""TunnelManager – Gestiona procesos sshuttle en segundo plano."""

from __future__ import annotations

import os
import subprocess
import threading
import time
from collections import deque
from typing import Literal

# Muestras de historial de tráfico por túnel (segundos)
_TRAFFIC_HISTORY = 60

TunnelStatus = Literal["disconnected", "connecting", "connected", "error"]

# Palabras clave que indican conexión establecida en la salida de sshuttle
_CONNECTED_MARKERS = ("connected to server", "c : connected", "ready", "listening")
# Errores fatales de arranque (antes de conectar) — no incluir "failed" ni "error"
# para evitar falsos positivos con mensajes de known_hosts, etc.
_FATAL_MARKERS = ("permission denied", "no route to host", "connection refused",
                  "name or service not known", "temporary failure in name resolution")
# Señales de desconexión mientras el túnel ya estaba activo
_DISCONNECT_MARKERS = (
    "c : disconnected",
    "c : connecting to server",   # reintento tras caída
    "connection reset by peer",
    "broken pipe",
    "connection timed out",
    "network is unreachable",
)


class TunnelManager:
    """Singleton que gestiona todos los procesos sshuttle activos."""

    _instance: "TunnelManager | None" = None

    @classmethod
    def get(cls) -> "TunnelManager":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self) -> None:
        # {tunnel_id: {"process": Popen, "status": TunnelStatus, "output": [str]}}
        self._tunnels: dict[str, dict] = {}
        self._lock = threading.Lock()
        # {tunnel_id: deque de bytes/s de los últimos _TRAFFIC_HISTORY segundos}
        self._traffic: dict[str, deque[int]] = {}
        # {tunnel_id: último valor acumulado de rchar+wchar}
        self._traffic_prev: dict[str, int] = {}
        # Hilo único de muestreo de tráfico
        self._traffic_thread = threading.Thread(target=self._traffic_loop, daemon=True)
        self._traffic_thread.start()

    # ------------------------------------------------------------------
    # API pública
    # ------------------------------------------------------------------

    def connect(self, tunnel_id: str, remote: str, networks: list[str]) -> None:
        """Lanza sshuttle para el túnel dado. No hace nada si ya está activo."""
        with self._lock:
            info = self._tunnels.get(tunnel_id, {})
            if info.get("status") in ("connecting", "connected"):
                return

        ssh_config = os.environ.get("SSH_CONFIG_FILE")
        cmd = ["sshuttle", "-r", remote] + networks
        # ServerAlive: SSH detecta la caída de la conexión en ~30 s y termina,
        # lo que permite que el watchdog reporte el estado correctamente.
        ssh_extra = "-o ServerAliveInterval=10 -o ServerAliveCountMax=3"
        if ssh_config:
            cmd += ["--ssh-cmd", f"ssh {ssh_extra} -F {ssh_config}"]
        else:
            cmd += ["--ssh-cmd", f"ssh {ssh_extra}"]

        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
        except Exception as exc:
            with self._lock:
                self._tunnels[tunnel_id] = {
                    "process": None,
                    "status": "error",
                    "output": [f"Error al lanzar sshuttle: {exc}"],
                }
            return

        with self._lock:
            self._tunnels[tunnel_id] = {
                "process": proc,
                "status": "connecting",
                "output": [f"$ {' '.join(cmd)}"],
            }

        t = threading.Thread(target=self._monitor, args=(tunnel_id,), daemon=True)
        t.start()

    def connect_reverse(
        self,
        tunnel_id: str,
        remote: str,
        local_port: int = 3128,
        remote_port: int = 3128,
    ) -> None:
        """Lanza un túnel SSH inverso: ssh -N -R remote_port:localhost:local_port remote."""
        with self._lock:
            info = self._tunnels.get(tunnel_id, {})
            if info.get("status") in ("connecting", "connected"):
                return

        ssh_config = os.environ.get("SSH_CONFIG_FILE")
        cmd = [
            "ssh", "-N", "-T",
            "-R", f"{remote_port}:localhost:{local_port}",
            "-o", "ExitOnForwardFailure=yes",
            "-o", "ServerAliveInterval=30",
            "-o", "ServerAliveCountMax=3",
        ]
        if ssh_config:
            cmd += ["-F", ssh_config]
        cmd.append(remote)

        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
        except Exception as exc:
            with self._lock:
                self._tunnels[tunnel_id] = {
                    "process": None,
                    "status": "error",
                    "output": [f"Error al lanzar ssh: {exc}"],
                    "tunnel_type": "reverse",
                }
            return

        with self._lock:
            self._tunnels[tunnel_id] = {
                "process": proc,
                "status": "connecting",
                "output": [f"$ {' '.join(cmd)}"],
                "tunnel_type": "reverse",
            }

        t = threading.Thread(target=self._monitor_reverse, args=(tunnel_id,), daemon=True)
        t.start()

    def connect_both(
        self,
        tunnel_id: str,
        remote: str,
        networks: list[str],
        local_port: int = 3128,
        remote_port: int = 3128,
    ) -> None:
        """Lanza sshuttle + ssh -R en paralelo para el mismo túnel."""
        self.connect(tunnel_id, remote, networks)
        self.connect_reverse(tunnel_id + ":rev", remote, local_port, remote_port)

    def disconnect(self, tunnel_id: str) -> None:
        """Termina el proceso del túnel dado (y su reverse si existe)."""
        with self._lock:
            for key in (tunnel_id, tunnel_id + ":rev"):
                info = self._tunnels.get(key)
                if info and info.get("process"):
                    try:
                        info["process"].terminate()
                    except Exception:
                        pass
                    info["status"] = "disconnected"

    def disconnect_all(self) -> None:
        """Termina todos los procesos sshuttle activos."""
        with self._lock:
            for info in self._tunnels.values():
                if info.get("process"):
                    try:
                        info["process"].terminate()
                    except Exception:
                        pass
            self._tunnels.clear()

    def get_status(self, tunnel_id: str) -> TunnelStatus:
        with self._lock:
            return self._tunnels.get(tunnel_id, {}).get("status", "disconnected")

    def get_output(self, tunnel_id: str) -> list[str]:
        with self._lock:
            return list(self._tunnels.get(tunnel_id, {}).get("output", []))

    def active_tunnels(self) -> dict[str, TunnelStatus]:
        """Devuelve {tunnel_id: status} de los túneles lógicos (excluye sub-procesos :rev)."""
        with self._lock:
            return {
                tid: info["status"]
                for tid, info in self._tunnels.items()
                if not tid.endswith(":rev")
            }

    # ------------------------------------------------------------------
    # Monitor interno (hilo por túnel)
    # ------------------------------------------------------------------

    def _monitor(self, tunnel_id: str) -> None:
        with self._lock:
            proc = self._tunnels[tunnel_id]["process"]

        assert proc.stdout is not None
        for raw_line in proc.stdout:
            line = raw_line.strip()
            line_lower = line.lower()
            with self._lock:
                if tunnel_id not in self._tunnels:
                    break
                info = self._tunnels[tunnel_id]
                info["output"].append(line)
                # Mantener solo las últimas 200 líneas
                if len(info["output"]) > 200:
                    info["output"] = info["output"][-200:]
                # Detectar estado
                # «connected» gana desde cualquier estado activo
                if any(m in line_lower for m in _CONNECTED_MARKERS):
                    if info["status"] not in ("disconnected",):
                        info["status"] = "connected"
                elif info["status"] == "connected":
                    # Detectar caída mientras ya estaba conectado
                    if any(m in line_lower for m in _DISCONNECT_MARKERS):
                        info["status"] = "error"
                elif info["status"] == "connecting":
                    # Solo marcar error en fallos fatales antes de conectar
                    if any(m in line_lower for m in _FATAL_MARKERS):
                        info["status"] = "error"

        ret = proc.wait()
        with self._lock:
            if tunnel_id in self._tunnels:
                info = self._tunnels[tunnel_id]
                if info["status"] not in ("disconnected",):
                    info["status"] = "error" if ret != 0 else "disconnected"

    def _monitor_reverse(self, tunnel_id: str) -> None:
        """Monitor para túneles SSH inversos.
        ssh -N no produce salida en condiciones normales, así que
        marcamos 'connected' si el proceso sigue vivo 3 s después de arrancar.
        """
        with self._lock:
            proc = self._tunnels[tunnel_id]["process"]

        # Hilo auxiliar: tras 3 s sin errores → connected
        def _set_connected() -> None:
            time.sleep(3)
            with self._lock:
                if tunnel_id in self._tunnels:
                    info = self._tunnels[tunnel_id]
                    if (info["status"] == "connecting"
                            and info.get("process")
                            and info["process"].poll() is None):
                        info["status"] = "connected"

        threading.Thread(target=_set_connected, daemon=True).start()

        # Leer stderr/stdout para detectar errores fatales
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            line = raw_line.strip()
            line_lower = line.lower()
            with self._lock:
                if tunnel_id not in self._tunnels:
                    break
                info = self._tunnels[tunnel_id]
                info["output"].append(line)
                if len(info["output"]) > 200:
                    info["output"] = info["output"][-200:]
                if info["status"] == "connecting":
                    if any(m in line_lower for m in _FATAL_MARKERS):
                        info["status"] = "error"

        ret = proc.wait()
        with self._lock:
            if tunnel_id in self._tunnels:
                info = self._tunnels[tunnel_id]
                if info["status"] not in ("disconnected",):
                    info["status"] = "error" if ret != 0 else "disconnected"

    # ------------------------------------------------------------------
    # Monitoreo de tráfico via /proc/PID/io
    # ------------------------------------------------------------------

    @staticmethod
    def _read_proc_io_pid(pid: int) -> int:
        """Lee rchar + wchar de un PID concreto; -1 si no accesible."""
        try:
            with open(f"/proc/{pid}/io") as f:
                total = 0
                for line in f:
                    if line.startswith(("rchar:", "wchar:")):
                        total += int(line.split()[1])
                return total
        except OSError:
            return -1

    @staticmethod
    def _descendant_pids(root_pid: int) -> list[int]:
        """Devuelve todos los PIDs descendientes de root_pid."""
        children: dict[int, list[int]] = {}
        try:
            for entry in os.scandir("/proc"):
                if not entry.name.isdigit():
                    continue
                try:
                    with open(f"/proc/{entry.name}/status") as f:
                        pid_ = ppid_ = None
                        for line in f:
                            if line.startswith("Pid:"):
                                pid_ = int(line.split()[1])
                            elif line.startswith("PPid:"):
                                ppid_ = int(line.split()[1])
                            if pid_ and ppid_:
                                break
                        if pid_ and ppid_:
                            children.setdefault(ppid_, []).append(pid_)
                except OSError:
                    pass
        except OSError:
            pass
        result: list[int] = []
        queue = [root_pid]
        while queue:
            p = queue.pop()
            for c in children.get(p, []):
                result.append(c)
                queue.append(c)
        return result

    def _read_proc_io_tree(self, root_pid: int) -> int:
        """Suma rchar+wchar de root_pid y todos sus descendientes."""
        pids = [root_pid] + self._descendant_pids(root_pid)
        total = 0
        found = False
        for p in pids:
            v = self._read_proc_io_pid(p)
            if v >= 0:
                total += v
                found = True
        return total if found else -1

    def _traffic_loop(self) -> None:
        """Hilo daemon: muestrea tráfico y verifica liveness de los túneles cada segundo."""
        while True:
            time.sleep(1)
            with self._lock:
                items = [
                    (tid, info["process"], info["process"].pid)
                    for tid, info in self._tunnels.items()
                    if info.get("process") and info["process"].pid
                    and info["status"] in ("connecting", "connected")
                ]
            for tid, proc, pid in items:
                # Watchdog: detectar proceso terminado aunque _monitor esté bloqueado
                ret = proc.poll()
                if ret is not None:
                    with self._lock:
                        if tid in self._tunnels and self._tunnels[tid]["status"] not in ("disconnected",):
                            self._tunnels[tid]["status"] = "error" if ret != 0 else "disconnected"
                            self._tunnels[tid]["output"].append(
                                f"[watchdog] proceso terminó con código {ret}"
                            )
                    continue

                # Muestreo de tráfico
                current = self._read_proc_io_tree(pid)
                if current < 0:
                    continue
                prev = self._traffic_prev.get(tid, current)
                bps = max(0, current - prev)
                self._traffic_prev[tid] = current
                with self._lock:
                    if tid not in self._traffic:
                        self._traffic[tid] = deque([0] * _TRAFFIC_HISTORY,
                                                   maxlen=_TRAFFIC_HISTORY)
                    self._traffic[tid].append(bps)

    def get_traffic_history(self, tunnel_id: str) -> list[int]:
        """Devuelve lista de bytes/s de los últimos _TRAFFIC_HISTORY segundos."""
        with self._lock:
            if tunnel_id in self._traffic:
                return list(self._traffic[tunnel_id])
            return [0] * _TRAFFIC_HISTORY

    def get_traffic_current(self, tunnel_id: str) -> int:
        """Devuelve el último bytes/s medido."""
        history = self.get_traffic_history(tunnel_id)
        return history[-1] if history else 0
