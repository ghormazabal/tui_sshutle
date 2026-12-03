"""TunnelManager – Gestiona procesos sshuttle / ssh -R en segundo plano.

Responsabilidades:
- Lanzar y monitorear procesos (Popen + hilos por túnel)
- Probe de alcanzabilidad con ansible ping antes de conectar
- Watchdog de liveness y muestreo de tráfico vía /proc/PID/io
- Mantener status/output/historial consultables por TUI y API

No conoce Squid ni depends_on: eso vive en ``TunnelService``.
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from collections import deque
from typing import Literal

from src.core.secret_store import (
    VaultLockedError,
    get_storage,
    has_password,
    prepare_askpass,
    unlink_ephemeral_askpass,
    vault_status,
)

# Muestras de historial de tráfico por túnel (segundos)
_TRAFFIC_HISTORY = 60

TunnelStatus = Literal["disconnected", "connecting", "connected", "error", "probing", "unreachable", "slow"]

# Umbral en segundos para considerar una respuesta lenta
SLOW_THRESHOLD_S = 10.0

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

    @staticmethod
    def _auth_child_env(
        tunnel_id: str,
        remote: str,
        auth_mode: str,
    ) -> dict[str, str]:
        """Env por proceso (no muta os.environ: hay varios túneles a la vez)."""
        env = os.environ.copy()
        mode = (auth_mode or "key").strip() or "key"
        env["TUI_SSHUTLE_TUNNEL_ID"] = tunnel_id
        env["TUI_SSHUTLE_AUTH_MODE"] = mode
        try:
            path, ephemeral = prepare_askpass(tunnel_id, remote)
        except VaultLockedError:
            path, ephemeral = None, False
        if path is not None:
            env["SSH_ASKPASS_PASSWORD_FILE"] = str(path)
            if ephemeral:
                # tmpfs: ansible + sshuttle pueden leer más de una vez.
                env["TUI_SSHUTLE_ASKPASS_EPHEMERAL"] = "1"
        return env

    @staticmethod
    def _schedule_askpass_cleanup(env: dict[str, str] | None, *, delay: float = 25.0) -> None:
        """Borra el ASKPASS de tmpfs; no toca archivos 0600 del almacén plano."""
        if not env or env.get("TUI_SSHUTLE_ASKPASS_EPHEMERAL") != "1":
            return
        unlink_ephemeral_askpass(env.get("SSH_ASKPASS_PASSWORD_FILE"), delay=delay)

    @staticmethod
    def _probe_ansible(
        remote: str,
        *,
        env: dict[str, str] | None = None,
        batch_mode: bool = True,
    ) -> tuple[bool, float, str]:
        """Ejecuta 'ansible -m ping' contra el host remoto.
        Retorna (reachable, latency_seconds, motivo_error).
        """
        ssh_config = os.environ.get("SSH_CONFIG_FILE")
        ssh_args = "-o ConnectTimeout=10"
        if batch_mode:
            ssh_args += " -o BatchMode=yes"
        if ssh_config:
            ssh_args += f" -F {ssh_config}"

        extra = json.dumps({
            "ansible_ssh_common_args": ssh_args,
            "ansible_python_interpreter": "auto_silent",
        })
        cmd = [
            "ansible", "-i", f"{remote},", remote,
            "-m", "ping",
            "-e", extra,
        ]
        t0 = time.monotonic()
        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=30, env=env,
            )
            latency = time.monotonic() - t0
            if result.returncode == 0:
                return True, latency, ""
            stderr = (result.stderr or result.stdout or "").strip()
            return False, latency, stderr[:200] if stderr else f"ansible ping retornó {result.returncode}"
        except FileNotFoundError:
            return False, time.monotonic() - t0, "ansible no encontrado en el PATH"
        except subprocess.TimeoutExpired:
            return False, 30.0, "timeout esperando respuesta de ansible ping"
        except Exception as exc:
            return False, time.monotonic() - t0, str(exc)

    def _vault_blocked_error(
        self,
        tunnel_id: str,
        auth_mode: str,
    ) -> bool:
        """password/key_password + vault bloqueado → error inmediato, sin ASKPASS."""
        mode = (auth_mode or "key").strip() or "key"
        if mode not in ("password", "key_password"):
            return False
        if get_storage() != "vault":
            return False
        meta = vault_status()
        if not meta.get("locked"):
            return False
        self.mark_error(tunnel_id, "vault bloqueado")
        return True

    def _missing_password_error(
        self,
        tunnel_id: str,
        remote: str,
        auth_mode: str,
        *,
        lookup_id: str | None = None,
    ) -> bool:
        """Si auth_mode=password y no hay secreto, marca error y retorna True."""
        if (auth_mode or "key") != "password":
            return False
        stored = has_password(lookup_id or tunnel_id, remote)
        if stored:
            return False
        with self._lock:
            info = self._tunnels.get(tunnel_id, {
                "process": None,
                "output": [],
            })
            info["process"] = None
            info["status"] = "error"
            info.setdefault("output", []).append(
                "No hay contraseña guardada para este túnel "
                "(auth_mode=password). Configúrala desde la TUI o el panel GNOME."
            )
            self._tunnels[tunnel_id] = info
        return True

    def connect(
        self,
        tunnel_id: str,
        remote: str,
        networks: list[str],
        skip_probe: bool = False,
        auth_mode: str = "key",
    ) -> None:
        """Verifica alcanzabilidad con ansible ping y luego lanza sshuttle.

        Si skip_probe=True omite la sonda ansible y lanza directamente
        (útil cuando la ruta está garantizada por un túnel padre).
        """
        with self._lock:
            info = self._tunnels.get(tunnel_id, {})
            if info.get("status") in ("connecting", "connected", "probing"):
                return

        mode = (auth_mode or "key").strip() or "key"
        if self._vault_blocked_error(tunnel_id, mode):
            return
        if self._missing_password_error(tunnel_id, remote, mode):
            return

        child_env = self._auth_child_env(tunnel_id, remote, mode)

        if skip_probe:
            with self._lock:
                self._tunnels[tunnel_id] = {
                    "process": None,
                    "status": "connecting",
                    "output": ["[skip-probe] Ruta garantizada por túnel padre — iniciando sshuttle"],
                }
            self._launch_sshuttle(
                tunnel_id, remote, networks, env=child_env,
            )
            return

        with self._lock:
            self._tunnels[tunnel_id] = {
                "process": None,
                "status": "probing",
                "output": [f"[probe] Verificando alcanzabilidad de {remote}..."],
            }

        def _probe_then_connect() -> None:
            ok, latency, reason = self._probe_ansible(
                remote,
                env=child_env,
                batch_mode=mode not in ("password", "key_password"),
            )
            with self._lock:
                if tunnel_id not in self._tunnels or self._tunnels[tunnel_id]["status"] != "probing":
                    self._schedule_askpass_cleanup(child_env, delay=2.0)
                    return  # cancelado por el usuario
                if not ok:
                    self._tunnels[tunnel_id]["status"] = "unreachable"
                    self._tunnels[tunnel_id]["output"].append(
                        f"[probe] {remote} inaccesible: {reason}"
                    )
                    self._schedule_askpass_cleanup(child_env, delay=2.0)
                    return
                if latency > SLOW_THRESHOLD_S:
                    self._tunnels[tunnel_id]["status"] = "slow"
                    self._tunnels[tunnel_id]["latency"] = latency
                    self._tunnels[tunnel_id]["output"].append(
                        f"[probe] {remote} respuesta lenta ({latency:.1f}s) — conectando de todas formas"
                    )
                else:
                    self._tunnels[tunnel_id]["output"].append(
                        f"[probe] {remote} OK ({latency:.1f}s) — iniciando sshuttle"
                    )
            # Para slow: mostrar aviso brevemente antes de conectar
            if ok and latency > SLOW_THRESHOLD_S:
                time.sleep(1.5)
                with self._lock:
                    if tunnel_id not in self._tunnels or self._tunnels[tunnel_id]["status"] != "slow":
                        self._schedule_askpass_cleanup(child_env, delay=2.0)
                        return  # cancelado durante el aviso
            self._launch_sshuttle(
                tunnel_id, remote, networks, env=child_env,
            )

        threading.Thread(target=_probe_then_connect, daemon=True).start()

    def _launch_sshuttle(
        self,
        tunnel_id: str,
        remote: str,
        networks: list[str],
        env: dict[str, str] | None = None,
    ) -> None:
        """Lanza el proceso sshuttle real (ya sin probe)."""
        ssh_config = os.environ.get("SSH_CONFIG_FILE")
        cmd = ["sshuttle", "-r", remote] + list(networks)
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
                env=env,
            )
        except Exception as exc:
            self._schedule_askpass_cleanup(env, delay=0)
            with self._lock:
                if tunnel_id in self._tunnels:
                    self._tunnels[tunnel_id]["process"] = None
                    self._tunnels[tunnel_id]["status"] = "error"
                    self._tunnels[tunnel_id]["output"].append(f"Error al lanzar sshuttle: {exc}")
            return

        self._schedule_askpass_cleanup(env, delay=25.0)
        with self._lock:
            if tunnel_id in self._tunnels:
                self._tunnels[tunnel_id]["process"] = proc
                self._tunnels[tunnel_id]["status"] = "connecting"
                self._tunnels[tunnel_id]["output"].append(f"$ {' '.join(cmd)}")
            else:
                # Fue desconectado mientras esperábamos
                proc.terminate()
                self._schedule_askpass_cleanup(env, delay=0)
                return

        t = threading.Thread(target=self._monitor, args=(tunnel_id,), daemon=True)
        t.start()

    def connect_reverse(
        self,
        tunnel_id: str,
        remote: str,
        local_port: int = 3128,
        remote_port: int = 3128,
        auth_mode: str = "key",
    ) -> None:
        """Verifica alcanzabilidad y lanza un túnel SSH inverso."""
        with self._lock:
            info = self._tunnels.get(tunnel_id, {})
            if info.get("status") in ("connecting", "connected", "probing"):
                return

        mode = (auth_mode or "key").strip() or "key"
        logical_id = tunnel_id[:-4] if tunnel_id.endswith(":rev") else tunnel_id
        if self._vault_blocked_error(tunnel_id, mode):
            return
        if self._missing_password_error(tunnel_id, remote, mode, lookup_id=logical_id):
            return

        child_env = self._auth_child_env(logical_id, remote, mode)

        with self._lock:
            self._tunnels[tunnel_id] = {
                "process": None,
                "status": "probing",
                "output": [f"[probe] Verificando alcanzabilidad de {remote}..."],
                "tunnel_type": "reverse",
            }

        def _probe_then_reverse() -> None:
            ok, latency, reason = self._probe_ansible(
                remote,
                env=child_env,
                batch_mode=mode not in ("password", "key_password"),
            )
            with self._lock:
                if tunnel_id not in self._tunnels or self._tunnels[tunnel_id]["status"] != "probing":
                    self._schedule_askpass_cleanup(child_env, delay=2.0)
                    return
                if not ok:
                    self._tunnels[tunnel_id]["status"] = "unreachable"
                    self._tunnels[tunnel_id]["output"].append(
                        f"[probe] {remote} inaccesible: {reason}"
                    )
                    self._schedule_askpass_cleanup(child_env, delay=2.0)
                    return
                if latency > SLOW_THRESHOLD_S:
                    self._tunnels[tunnel_id]["status"] = "slow"
                    self._tunnels[tunnel_id]["latency"] = latency
                    self._tunnels[tunnel_id]["output"].append(
                        f"[probe] {remote} respuesta lenta ({latency:.1f}s) — conectando de todas formas"
                    )
                else:
                    self._tunnels[tunnel_id]["output"].append(
                        f"[probe] {remote} OK ({latency:.1f}s) — iniciando ssh -R"
                    )
            if ok and latency > SLOW_THRESHOLD_S:
                time.sleep(1.5)
                with self._lock:
                    if tunnel_id not in self._tunnels or self._tunnels[tunnel_id]["status"] != "slow":
                        self._schedule_askpass_cleanup(child_env, delay=2.0)
                        return
            self._launch_reverse_ssh(
                tunnel_id, remote, local_port, remote_port, env=child_env,
            )

        threading.Thread(target=_probe_then_reverse, daemon=True).start()

    def _launch_reverse_ssh(
        self,
        tunnel_id: str,
        remote: str,
        local_port: int = 3128,
        remote_port: int = 3128,
        env: dict[str, str] | None = None,
    ) -> None:
        """Lanza el proceso ssh -R real (ya sin probe)."""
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
                env=env,
            )
        except Exception as exc:
            self._schedule_askpass_cleanup(env, delay=0)
            with self._lock:
                if tunnel_id in self._tunnels:
                    self._tunnels[tunnel_id]["process"] = None
                    self._tunnels[tunnel_id]["status"] = "error"
                    self._tunnels[tunnel_id]["output"].append(f"Error al lanzar ssh: {exc}")
            return

        self._schedule_askpass_cleanup(env, delay=25.0)
        with self._lock:
            if tunnel_id in self._tunnels:
                self._tunnels[tunnel_id]["process"] = proc
                self._tunnels[tunnel_id]["status"] = "connecting"
                self._tunnels[tunnel_id]["output"].append(f"$ {' '.join(cmd)}")
            else:
                proc.terminate()
                self._schedule_askpass_cleanup(env, delay=0)
                return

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
        """Termina el proceso del túnel dado (y su reverse si existe).
        También cancela un probe/slow en curso.
        """
        with self._lock:
            for key in (tunnel_id, tunnel_id + ":rev"):
                info = self._tunnels.get(key)
                if info is None:
                    continue
                if info.get("process"):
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

    def get_latency(self, tunnel_id: str) -> float | None:
        """Retorna la latencia del último probe en segundos, o None si no hay."""
        with self._lock:
            return self._tunnels.get(tunnel_id, {}).get("latency")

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

    def has_runtime(self, tunnel_id: str) -> bool:
        """True si existe entrada de runtime para este id (aunque esté disconnected)."""
        with self._lock:
            return tunnel_id in self._tunnels

    def mark_error(self, tunnel_id: str, message: str, tunnel_type: str | None = None) -> None:
        """Registra un error sin proceso asociado (p.ej. fallo al preparar Squid).

        Usado por TunnelService / API cuando un pre-requisito falla antes de
        lanzar sshuttle o ssh -R. Así el panel GNOME y la TUI ven status=error
        y el mensaje aparece en el log del túnel.
        """
        with self._lock:
            info = self._tunnels.get(tunnel_id, {
                "process": None,
                "status": "error",
                "output": [],
            })
            info["process"] = None
            info["status"] = "error"
            info.setdefault("output", []).append(message)
            if tunnel_type:
                info["tunnel_type"] = tunnel_type
            self._tunnels[tunnel_id] = info
