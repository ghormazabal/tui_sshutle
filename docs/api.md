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
| GET | `/api/status` | Contadores + Squid + `password_storage` + `vault` |
| GET | `/api/settings` | `password_storage` + estado del vault |
| GET | `/api/squid` | Solo bloque Squid |
| POST | `/api/reload` | Relee YAML y devuelve snapshot |
| PUT | `/api/settings` | `{ "password_storage": "plain"\|"vault" }` (también `PUT /api/vault/storage`) |

### Túneles

| Método | Ruta | Descripción |
|--------|------|-------------|
| GET | `/api/tunnels` | Snapshot completo |
| GET | `/api/tunnels/{id}` | Un túnel |
| GET | `/api/tunnels/{id}/traffic` | Historial bytes/s |
| GET | `/api/tunnels/{id}/log` | Últimas líneas de stdout |
| POST | `/api/tunnels/{id}/connect` | Inicia conexión (async). **200** si se encola, **400** si se rechaza |
| POST | `/api/tunnels/{id}/disconnect` | Termina proceso(s) |
| POST | `/api/tunnels/{id}/toggle` | Connect ↔ disconnect |
| POST | `/api/tunnels/connect-all` | Intenta todos |
| POST | `/api/tunnels/disconnect-all` | Termina todos |
| PUT / PATCH | `/api/tunnels/{id}` | Actualiza definición en `tunnels.yaml` |
| PUT / POST | `/api/tunnels/{id}/password` | Guarda contraseña SSH (plano o vault). No devuelve el secreto. **423** si `storage=vault` y está bloqueado |
| DELETE | `/api/tunnels/{id}/password` | Borra el secreto. **423** si vault bloqueado |

El logger de la API **no** vuelca el JSON de `/password`, `/vault/unlock` ni `/vault/rekey`.

### Vault (`/api/vault/…`)

Misma autenticación (`_check_auth`) que el resto. El vault es **opcional**:
el default es `password_storage: plain`.

| Método | Ruta | Descripción |
|--------|------|-------------|
| GET | `/api/vault/status` | `{ locked, exists, unlocked, storage, entry_count }` (conteo **sin** ids) |
| POST | `/api/vault/unlock` | `{ "master": "…" }`. Si el vault no existe, hay que crear: `{ "master", "confirm" }` (o `master_confirm`). 400 si faltan o no coinciden |
| POST | `/api/vault/lock` | Olvida la maestra en memoria |
| POST | `/api/vault/rekey` | `{ "old", "new", "new_confirm" }` |
| POST | `/api/vault/migrate` | Importa el almacén plano al vault (requiere desbloqueado). `{ "delete_plaintext": false }` por defecto; `true` borra los archivos en claro |

En modo `plain`, `locked` puede ser `false` y `exists` se refiere al archivo
del vault (por si se quiere migrar). Pasar a `vault` **no** migra solo:
deja el modo guardado y hay que llamar a migrate. La maestra **nunca**
va a disco. Unlock con maestra incorrecta → error, sigue bloqueado.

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
  "depends_on": null,
  "auth_mode": "key"
}
```

`auth_mode`: `key` (default, clave SSH), `password` (solo contraseña) o
`key_password` (clave primero, luego contraseña). No es un secreto: vive
en `tunnels.yaml`. La contraseña **nunca** va en este body ni en el YAML;
usa el endpoint `/password`.

El `id` no se puede cambiar. `depends_on: null` (o `""`) elimina la dependencia.
El archivo se reescribe con backup `.bak` y se intenta restaurar el UID/GID
del directorio `config/` para que el host pueda seguir editándolo.

`{id}` es el id lógico del YAML (sin `:rev`). En type=`both`, el reverse
runtime es `{id}:rev` (campos `reverse_status` / `reverse_traffic_*`).

La lista `tunnels` de `GET /api/tunnels` viene ordenada por uso:
`connect_count` descendente, luego `last_used` descendente (sin uso al
final), luego `name` A-Z. Cada ítem incluye `connect_count` (int ≥ 0) y
`last_used` (ISO 8601 con zona, o `null`). Cada ítem incluye `auth_mode`
(`key` \| `password` \| `key_password`) y `has_password` (bool, o `null`
si el vault está bloqueado). Si `storage=vault` y está bloqueado, cada
ítem puede traer `vault_locked: true`. El snapshot incluye
`password_storage` y `vault` (`locked` / `exists` / `unlocked` /
`entry_count`). **Nunca** incluye la contraseña ni la maestra.

### Contraseña SSH (`/api/tunnels/{id}/password`)

```json
PUT /api/tunnels/mi-servidor/password
{ "password": "…", "auth_mode": "password" }
```

`auth_mode` es opcional (si viene, se guarda en el YAML). Respuesta 200:

```json
{ "ok": true, "has_password": true, "auth_mode": "password", "id": "mi-servidor" }
```

`DELETE` responde `has_password: false`. 404 si el túnel no existe.
Con `password_storage: plain` el secreto va a `config/ssh/passwords/<id>`
(0600, gitignored). Con `vault`, al archivo cifrado (hace falta
desbloquear; si no, **423**). Vacío o solo espacios borra el secreto.
Nunca va en `tunnels.yaml`.

El daemon publicado hasta ahora no tenía vault: hace falta **rebuild de
la imagen**, reinstalar la extensión y logout en Wayland.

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
      "last_used": "2026-12-03T19:10:00+00:00",
      "auth_mode": "key",
      "has_password": false,
      "vault_locked": false
    }
  ],
  "password_storage": "plain",
  "vault": {
    "locked": false,
    "exists": false,
    "unlocked": false,
    "storage": "plain",
    "entry_count": 0
  }
}
```

## Códigos HTTP

| Código | Cuándo |
|--------|--------|
| 200 | OK, incluido POST de connect/toggle aceptado (el túnel puede seguir en `probing`/`connecting`) |
| 400 | Connect/disconnect rechazado (dependencia, ya conectado, …), confirm de vault inválido |
| 401 | Token inválido |
| 403 | Maestra incorrecta (unlock/rekey) |
| 404 | Ruta o túnel inexistente |
| 423 | Vault bloqueado (set/delete password o migrate) |

Los POST de connect **no esperan** a `connected`: responden **200** si se
pudo iniciar el probe/arranque (`ok: true`) o **400** si se rechaza
(`ok: false`; p.ej. ya conectado, falta el padre, id inexistente). El
arranque es asíncrono; el cliente hace polling de `GET /api/tunnels` o
`GET /api/tunnels/{id}` hasta `connected`, `unreachable` o `error`.

## CORS

Cabeceras permisivas en localhost para depurar con herramientas del host.
La extensión GNOME usa libsoup, no un navegador.
