# Configuración

## Archivos

| Ruta | En git | Descripción |
|------|--------|-------------|
| `config/tunnels.yaml` | **No** | Definición real de túneles (gitignore) |
| `config/tunnels.yaml.example` | Sí | Plantilla genérica |
| `config/ssh/` | **No** | Claves y SSH config reales |
| `config/ssh.example/` | Sí | Ejemplo sin secretos |

Preparación:

```bash
./copy-ssh-config.sh
cp config/tunnels.yaml.example config/tunnels.yaml
# editar tunnels.yaml con tus hosts (no lo subas a git)
```

## Esquema de `tunnels.yaml`

```yaml
squid:
  name: squid
  image: ubuntu/squid
  port: 3128
  dns: ""                    # opcional

password_storage: plain      # plain (default) | vault  — no es un secreto

tunnels:
  - id: mi-servidor          # id estable (API / depends_on)
    type: sshuttle           # sshuttle | reverse | both
    name: MI-SERVIDOR
    description: ...
    remote: bastion          # Host de SSH config o user@host
    networks:                # obligatorio en sshuttle/both
      - 10.10.0.0/24
    local_port: 3128         # reverse/both
    remote_port: 3128
    squid: true              # ensure Squid antes del reverse
    depends_on: otro-id      # opcional: padre debe estar connected
    auth_mode: key           # opcional: key (default) | password | key_password
                             # la contraseña NO va aquí; ver gnome-extension.md
```

### `password_storage`

Clave de primer nivel (junto a `squid`), **no es un secreto**. Default:
`plain` si falta.

| Valor | Dónde vive la contraseña SSH |
|-------|------------------------------|
| `plain` (default) | Archivos `0600` en `config/ssh/passwords/<id>` |
| `vault` | Un archivo cifrado `config/ssh/passwords.vault` (AES-256-GCM + scrypt) |

El vault arranca **bloqueado**. Hay que desbloquearlo con la maestra en
la extensión GNOME o en la TUI cada vez que arranca el daemon. La
extensión/TUI **no** guardan la maestra. Cambiar a `vault` **no** migra automáticamente
los archivos en claro: `POST /api/vault/migrate` o
`python -m src.migrate_passwords` (por defecto no borra el plano).
Advertencia: si elegís vault, cada arranque del daemon pide la maestra.

### Tipos

| `type` | Procesos | Notas |
|--------|----------|-------|
| `sshuttle` | `sshuttle -r remote nets…` | VPN transparente |
| `reverse` | `ssh -N -R rport:localhost:lport` | Proxy inverso |
| `both` | ambos | Reverse runtime: `id:rev` |

### `depends_on`

Si está definido, el padre debe estar `connected`. El probe ansible del hijo
se omite (`skip_probe`) porque la ruta ya la aporta el padre.

## Variables de entorno (contenedor)

| Variable | Default | Uso |
|----------|---------|-----|
| `TUI_SSHUTLE_MODE` | según argv/TTY | `tui` o `daemon` |
| `TUI_SSHUTLE_API_HOST` | `127.0.0.1` | Bind de la API |
| `TUI_SSHUTLE_API_PORT` | `18765` | Puerto de la API |
| `TUI_SSHUTLE_API_TOKEN` | _(vacío)_ | Si no vacío, exige `X-Tui-Sshuttle-Token` |
| `SSH_CONFIG_FILE` | puesto por `entrypoint.sh` | Config SSH en `/tmp` |
| `TERM` | `xterm-256color` | Relevante en TUI |

Exportarlas en el host antes de `./daemon.sh start` si hace falta; compose las
reenvía al servicio `tui_sshutle_daemon`.

## Preferencias de la extensión GNOME

Esquema `org.gnome.shell.extensions.tui-sshutle`:

| Clave | Default | Descripción |
|-------|---------|-------------|
| `api-base-url` | `http://127.0.0.1:18765` | Debe coincidir con host/port del daemon |
| `api-token` | `''` | Mismo valor que `TUI_SSHUTLE_API_TOKEN` |
| `project-path` | `''` | Ruta absoluta al clone (carpeta con `daemon.sh`) |
| `refresh-seconds` | `3` | Polling del panel / badge |
| `panel-width` | `520` | Ancho del popup |

Tras instalar la extensión, abre Preferencias y define **Ruta del proyecto**
(por ejemplo `$HOME/Github/tui_sshutle`). Si está vacía, la extensión intenta
auto-detectar carpetas típicas bajo `$HOME` que contengan `daemon.sh`.
Sin una ruta válida, ▶ Start / ■ Stop no pueden ejecutar el script.

## Permisos de `tunnels.yaml`

Cuando el daemon/TUI guarda desde el contenedor (proceso root), el archivo
podría quedar `root:root` y el IDE del host no lo editaría. `save_config`
intenta `chown`/`chmod` al UID/GID del directorio `config/` tras escribir.
Si aun así queda ilegible:

```bash
docker run --rm -v "$PWD/config:/config" alpine \
  chown "$(id -u):$(id -g)" /config/tunnels.yaml /config/tunnels.yaml.bak
```
