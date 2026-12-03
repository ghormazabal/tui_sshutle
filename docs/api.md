# API HTTP

Base URL por defecto: `http://127.0.0.1:18765`

Todas las respuestas son JSON (`Content-Type: application/json`).
Autenticación opcional: header `X-Tui-Sshuttle-Token` (o `?token=`) si
está definido `TUI_SSHUTLE_API_TOKEN`.

Implementación: stdlib `http.server.ThreadingHTTPServer`
(`src/api/server.py`), sin frameworks externos.

## Endpoints

### Salud y resumen

| Método | Ruta | Descripción |
|--------|------|-------------|
| GET | `/api/health` | Liveness + versión |
| GET | `/api/status` | Contadores + estado Squid |
| GET | `/api/squid` | Solo bloque Squid |
| POST | `/api/reload` | Relee YAML y devuelve snapshot |

### Túneles

| Método | Ruta | Descripción |
|--------|------|-------------|
| GET | `/api/tunnels` | Snapshot completo |
| GET | `/api/tunnels/{id}` | Un túnel |
| GET | `/api/tunnels/{id}/traffic` | Historial bytes/s |
| GET | `/api/tunnels/{id}/log` | Últimas líneas de stdout |
| POST | `/api/tunnels/{id}/connect` | Inicia conexión (async) |
| POST | `/api/tunnels/{id}/disconnect` | Termina proceso(s) |
| POST | `/api/tunnels/{id}/toggle` | Connect ↔ disconnect |
| POST | `/api/tunnels/connect-all` | Intenta todos |
| POST | `/api/tunnels/disconnect-all` | Termina todos |
| PUT / PATCH | `/api/tunnels/{id}` | Actualiza definición en `tunnels.yaml` |

### Body de PUT/PATCH

Campos opcionales (solo los enviados se mezclan con la definición actual):

```json
{
  "name": "OFICINA",
  "description": "…",
  "remote": "bastion",
  "type": "sshuttle",
  "networks": ["10.10.0.0/24"],
  "local_port": 3128,
  "remote_port": 3128,
  "squid": true,
  "depends_on": null
}
```

El `id` no se puede cambiar. `depends_on: null` (o `""`) elimina la dependencia.
El archivo se reescribe con backup `.bak` y se intenta restaurar el UID/GID
del directorio `config/` para que el host pueda seguir editándolo.

`{id}` es el id lógico del YAML (sin `:rev`). En type=`both`, el reverse
runtime es `{id}:rev` (campos `reverse_status` / `reverse_traffic_*`).

La lista `tunnels` de `GET /api/tunnels` viene ordenada por uso:
`connect_count` descendente, luego `last_used` descendente (sin uso al
final), luego `name` A-Z. Cada ítem incluye `connect_count` (int ≥ 0) y
`last_used` (ISO 8601 con zona, o `null`).

## Ejemplo de snapshot (datos ficticios)

```json
{
  "ok": true,
  "counts": {
    "total": 2,
    "connected": 1,
    "connecting": 0,
    "error": 0,
    "unreachable": 0,
    "disconnected": 1,
    "other": 0
  },
  "squid": { "name": "squid", "status": "running", "port": 3128 },
  "tunnels": [
    {
      "id": "mi-servidor",
      "name": "MI-SERVIDOR",
      "type": "sshuttle",
      "remote": "bastion",
      "status": "connected",
      "latency": 1.2,
      "traffic_bps": 4096,
      "traffic_history": [0, 0, 1024, 4096],
      "reverse_status": null,
      "reverse_traffic_bps": 0,
      "reverse_traffic_history": [],
      "connect_count": 5,
      "last_used": "2026-12-03T19:10:00+00:00"
    }
  ]
}
```

## Códigos HTTP

| Código | Cuándo |
|--------|--------|
| 200 | OK |
| 400 | Connect/disconnect rechazado (dependencia, ya conectado, …) |
| 401 | Token inválido |
| 404 | Ruta o túnel inexistente |

Los POST de connect **no esperan** a `connected`: responden cuando se encola
el probe/arranque. El cliente hace polling de `GET /api/tunnels`.

## CORS

Cabeceras permisivas en localhost para depurar con herramientas del host.
La extensión GNOME usa libsoup, no un navegador.
