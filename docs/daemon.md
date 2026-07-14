# Daemon headless

El modo daemon ejecuta el motor de túneles **sin TTY** y publica una API HTTP
en loopback para la extensión GNOME (u otros clientes locales).

## Arranque / parada

```bash
./daemon.sh start      # build + up -d + espera /api/health
./daemon.sh status     # contenedor + curl /api/health
./daemon.sh logs       # docker compose logs -f
./daemon.sh stop
./daemon.sh restart
./daemon.sh build      # solo reconstruir imagen
```

Equivalente manual:

```bash
docker compose --profile daemon up -d tui_sshutle_daemon
curl -s http://127.0.0.1:18765/api/health
```

## Qué hace `daemon.sh start`

1. Aborta si existe el contenedor interactivo `tui_sshutle` (TUI).
2. Exporta un PATH mínimo seguro (`/usr/local/bin:/usr/bin:/bin`) para
   invocaciones desde GNOME Shell.
3. `docker compose --profile daemon build --quiet`
4. `docker compose --profile daemon up -d tui_sshutle_daemon`
5. Hasta 30 s de polling a `${API_URL}/api/health`; si no responde, exit 1.

## Qué hace el contenedor

1. `entrypoint.sh` prepara SSH en `/tmp/ssh_copy` y exporta `SSH_CONFIG_FILE`
2. `python -m src.main daemon` → `src.api.server.run_daemon()`
3. `TunnelManager.get()` arranca el hilo de tráfico
4. `ThreadingHTTPServer` escucha en `TUI_SSHUTLE_API_HOST:PORT`
5. Ante SIGTERM/SIGINT: `disconnect_all()` + shutdown del HTTP

Compose (`tui_sshutle_daemon`):

- `profiles: [daemon]`
- `restart: unless-stopped`
- `network_mode: host` + `privileged: true`
- mismos volúmenes que la TUI (`config`, `ssh`, docker.sock)

## Comprobaciones

```bash
curl -s http://127.0.0.1:18765/api/health
curl -s http://127.0.0.1:18765/api/tunnels | head
curl -s -X PUT http://127.0.0.1:18765/api/tunnels/MI_ID \
  -H 'Content-Type: application/json' \
  -d '{"description":"ejemplo"}'
```

Con token:

```bash
export TUI_SSHUTLE_API_TOKEN='elige-un-secreto'
./daemon.sh restart
curl -s -H "X-Tui-Sshuttle-Token: $TUI_SSHUTLE_API_TOKEN" \
  http://127.0.0.1:18765/api/status
```

## Conflictos

`daemon.sh start` aborta si existe el contenedor interactivo `tui_sshutle`.
Para pasar de TUI a daemon: cierra la TUI y luego `./daemon.sh start`.

## Scripts relacionados

| Script | Uso |
|--------|-----|
| `daemon.sh` | Ciclo de vida del contenedor API |
| `run.sh` | Solo TUI interactiva |
| `reinstall.sh --daemon` | Rebuild + restart tras cambiar `src/` |
| `reinstall.sh --all` | Daemon + extensión |
| Extensión ▶ Start | Llama a `daemon.sh start` con cwd/PATH correctos |
