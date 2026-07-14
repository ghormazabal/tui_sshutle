# Arquitectura

## Propósito

**TUI Sshuttle** gestiona, desde un contenedor Docker privilegiado:

- VPNs transparentes con **sshuttle** (subredes remotas → host)
- Túneles **SSH inversos** (`ssh -R`) hacia Squid u otro proxy local
- Tipo **both** (ambos procesos por entrada de configuración)

El host no necesita instalar sshuttle ni las dependencias Python: todo corre
en la imagen `tui_sshutle:latest`.

## Diagrama de componentes

```
┌─ Host (Linux + Docker [+ GNOME Shell opcional]) ─────────────────────┐
│                                                                      │
│  Extensión tui-sshutle@local ──HTTP──► 127.0.0.1:18765               │
│         │ Start/Stop                         ▲                       │
│         └──► ./daemon.sh ────────────────────┘                       │
│                                                                      │
│  Contenedor (network_mode: host, privileged)                         │
│    entrypoint.sh → python -m src.main [tui|daemon]                   │
│         │                                                            │
│         ├─ TunnelService     (orquestación: deps, Squid, tipos)      │
│         ├─ TunnelManager     (Popen sshuttle/ssh, probe, tráfico)    │
│         ├─ DockerManager     (contenedor Squid vía docker.sock)      │
│         └─ ConfigManager     (/app/config/tunnels.yaml)              │
└──────────────────────────────────────────────────────────────────────┘
```

## Capas de código

| Capa | Ruta | Rol |
|------|------|-----|
| Entrada | `src/main.py` | Elige modo `tui` o `daemon` |
| UI terminal | `src/ui/` | Textual (solo modo tui) |
| UI escritorio | `gnome-extension/` | GNOME Shell 46+ |
| API | `src/api/server.py` | REST JSON en loopback |
| Orquestación | `src/core/tunnel_service.py` | Connect/disconnect + **update YAML** + deps + Squid |
| Procesos | `src/core/tunnel_manager.py` | Popen, ansible probe, `/proc` I/O |
| Squid | `src/core/docker_manager.py` | Docker SDK |
| Config | `src/core/config_manager.py` | YAML load/save + **restaurar UID/GID del host** |

`TunnelService` es la fachada compartida: la TUI y la API no duplican la
lógica de negocio.

## Modos

### TUI (`./run.sh`)

- `docker compose run --rm` (efímero, con TTY)
- Ideal para configurar y depurar
- Al salir suelen cortarse los procesos del manager

### Daemon (`./daemon.sh start`)

- Profile compose `daemon`, `restart: unless-stopped`
- Sin TTY; API en `TUI_SSHUTLE_API_HOST:PORT`
- SIGTERM/SIGINT → `disconnect_all` + shutdown HTTP

## Estados de un túnel

`disconnected` → `probing` → (`slow` | `unreachable`) → `connecting` →
`connected` | `error`

Type `both` mantiene el reverse bajo el id runtime `{id}:rev`.

## Tráfico

Hilo daemon cada 1 s: suma `rchar+wchar` de `/proc/PID/io` del proceso y
descendientes; historial de 60 muestras (bytes/s) expuesto por la API y
dibujado como sparkline en TUI/extensión.

## Detección de caídas

1. SSH keepalive (`ServerAliveInterval` / `CountMax`)
2. Watchdog `proc.poll()` cada segundo
3. Marcadores en stdout de sshuttle

Tiempo típico máximo tras pérdida de red: ~30 s.

## Requisitos de privilegio

| Requisito | Motivo |
|-----------|--------|
| `network_mode: host` | sshuttle altera el stack de red del host |
| `privileged: true` | iptables |
| `/var/run/docker.sock` | Gestionar Squid hermano |
| API en `127.0.0.1` | Solo clientes locales (extensión / curl) |
