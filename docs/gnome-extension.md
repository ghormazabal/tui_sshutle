# Extensión GNOME Shell

UUID: `tui-sshutle@local`
Nombre en la barra: **TUI Sshuttle**

La extensión no ejecuta sshuttle en el host. Es un cliente del **daemon**
Docker: habla con la API HTTP local (por defecto `http://127.0.0.1:18765`)
y, para Start/Stop, lanza `./daemon.sh` en el directorio del repo.

## Manual paso a paso: de cero a tu primer túnel

Esta sección lleva a alguien desde un Ubuntu/GNOME vacío hasta conectar un
túnel con la extensión. El resto del documento detalla el popup, las
preferencias, la actualización y el troubleshooting.

### 1. Prerrequisitos

Necesitas:

- Ubuntu con **GNOME Shell 46, 47 u 48** (Wayland es lo habitual en 24.04)
- **Docker** y el plugin **Docker Compose**, y tu usuario en el grupo `docker`
- **git** y **curl** (para clonar y comprobar la API)

Comprueba las versiones:

```bash
gnome-shell --version
docker --version
docker compose version
git --version
curl --version | head -n 1
groups
```

Deberías ver una línea `GNOME Shell 46.x` (o 47/48), `docker compose`
respondiendo sin error, y `docker` en la salida de `groups`.

Si tu usuario no está en el grupo `docker`:

```bash
sudo usermod -aG docker "$USER"
```

Cierra sesión y vuelve a entrar (o `newgrp docker`) y verifica con
`docker info` que no pide `sudo`.

### 2. Clonar el repo

```bash
git clone https://github.com/ghormazabal/tui_sshutle.git
cd tui_sshutle
```

Deberías ver, entre otros, `daemon.sh`, `install-gnome-extension.sh`,
`config/tunnels.yaml.example` y `gnome-extension/tui-sshutle@local/`.

### 3. Preparar la configuración

`config/tunnels.yaml` y `config/ssh/` están en `.gitignore`: no se suben
al repo. Empieza por las plantillas públicas.

```bash
cp config/tunnels.yaml.example config/tunnels.yaml
mkdir -p config/ssh
cp -a config/ssh.example/. config/ssh/
chmod 700 config/ssh
find config/ssh -type d -exec chmod 700 {} \;
find config/ssh -type f -exec chmod 600 {} \;
```

Las claves deben quedar en modo `600` y los directorios en `700` (el mismo
criterio que usa `./copy-ssh-config.sh`).

Si ya tienes un `~/.ssh` real y quieres usarlo en lugar del ejemplo:

```bash
./copy-ssh-config.sh
```

Ese script copia `~/.ssh` a `config/ssh/` resolviendo symlinks y aplica
esos permisos. Revisa el resultado antes de continuar.

Edita `config/tunnels.yaml` y deja al menos un túnel con datos **tuyos**
(el ejemplo es solo una plantilla). Campos mínimos para un túnel
`sshuttle`:

```yaml
tunnels:
  - id: mi-servidor          # identificador estable (no se cambia desde el panel)
    type: sshuttle           # sshuttle | reverse | both
    name: MI-SERVIDOR
    description: Servidor de ejemplo
    remote: user@192.168.1.100   # alias de config/ssh/config, o user@host
    networks:
      - 10.10.0.0/24         # subredes que sshuttle debe enrutar
```

`remote` tiene que resolver con tu `config/ssh/config` (un `Host` o un
`user@host`). Ajusta `IdentityFile` y el host en `config/ssh/` para que
apunten a una clave y un destino reales. En `reverse` o `both` hacen falta
además `local_port`, `remote_port` y, si corresponde, `squid: true`.
Detalle de todos los campos: [configuration.md](configuration.md).

### 4. Token de la API (opcional)

Por defecto la API en localhost no exige token. Si quieres uno, crea un
archivo `.env` en la raíz del repo (está en `.gitignore`). `./daemon.sh start`
corre `docker compose` desde esa raíz, y Compose interpola las variables
de `.env` en `TUI_SSHUTLE_API_TOKEN`:

```bash
printf 'TUI_SSHUTLE_API_TOKEN=elige-un-secreto\n' > .env
chmod 600 .env
```

También puedes exportarla en la shell (`export TUI_SSHUTLE_API_TOKEN=…`)
antes de `./daemon.sh start`. Si defines un token, tendrás que ponerlo
igual en las preferencias de la extensión y en el header de `curl`.

### 5. Levantar el daemon y comprobar la API

```bash
./daemon.sh start
```

Deberías ver algo como:

```
Daemon iniciado. API: http://127.0.0.1:18765/api/health
Logs: ./daemon.sh logs
```

El script construye la imagen si hace falta, levanta el contenedor
`tui_sshutle_daemon` y espera hasta 30 s a que responda
`GET /api/health`. Comprueba tú mismo:

```bash
curl -sS http://127.0.0.1:18765/api/health
./daemon.sh status
```

La respuesta de health es un JSON con `"ok": true`, `"service": "tui_sshutle"`
y `"mode": "daemon"`. `./daemon.sh status` muestra el contenedor y el
mismo ping.

Si configuraste un token:

```bash
curl -sS -H "X-Tui-Sshuttle-Token: $TUI_SSHUTLE_API_TOKEN" \
  http://127.0.0.1:18765/api/health
```

Sin el header, la API responde `401` (`token inválido o ausente`).

Si `./daemon.sh start` aborta porque existe el contenedor `tui_sshutle`,
cierra la TUI (`./run.sh`) primero: no uses ambos a la vez.

### 6. Instalar la extensión

Desde la raíz del repo:

```bash
./install-gnome-extension.sh
```

El script copia `gnome-extension/tui-sshutle@local` a
`~/.local/share/gnome-shell/extensions/tui-sshutle@local`, compila los
schemas con `glib-compile-schemas` e intenta
`gnome-extensions enable tui-sshutle@local`. Deberías ver
`Extensión instalada en: …` y, si el Shell está listo, `Extensión habilitada.`

Si no quedó habilitada:

```bash
gnome-extensions enable tui-sshutle@local
```

A mano (copia o symlink), los comandos están más abajo, en
[Instalación](#instalación).

### 7. Cerrar sesión y comprobar el icono

En **Wayland**, cierra sesión y vuelve a entrar (el JS de una extensión
nueva no se carga en caliente). En **Xorg**, Alt+F2 → `r`.

En la barra superior debería aparecer el icono
`network-transmit-receive-symbolic` (red) con un punto de color a la
derecha: gris si el daemon responde pero no hay túneles arriba, verde si
hay alguno conectado, rojo si la API no responde.

Puedes confirmar:

```bash
ls ~/.local/share/gnome-shell/extensions/tui-sshutle@local
gnome-extensions list --enabled | grep tui-sshutle
```

### 8. Configurar las preferencias

Ábrela con Extension Manager o:

```bash
gnome-extensions prefs tui-sshutle@local
```

Revisa:

- **URL base**: `http://127.0.0.1:18765` (salvo que hayas cambiado host o puerto)
- **Token**: el mismo valor que `TUI_SSHUTLE_API_TOKEN`, o vacío si no usas token
- **Ruta del proyecto**: ruta absoluta del clone (donde está `daemon.sh`).
  Si la dejas vacía, la extensión busca en rutas típicas bajo `$HOME`
  (`Github/tui_sshutle`, `Projects/…`, etc.) y la guarda al acertar

El refresco por defecto es 3 s y el ancho del panel 520 px. Los cambios
de preferencias se aplican en caliente; no hace falta volver a cerrar
sesión.

### 9. Primer uso: conectar y desconectar

1. Pulsa el icono de la barra. El popup debe mostrar **DAEMON** con el
   badge **Online** y, en **TUNNELS**, los túneles de tu `tunnels.yaml`.
   Si sale **Offline**, usa **▶ Start** o revisa `./daemon.sh status`.
2. Escribe en el buscador (nombre, id o host) o usa los filtros
   **Todos** / **Connected** / **In progress** / **Down**.
3. En la fila, pulsa el badge de estado (**Offline**). Eso llama a
   `POST /api/tunnels/{id}/toggle` y el badge pasa a **Connecting**
   (o **Probing** / **Slow** mientras corre la sonda) y, si el SSH y el
   destino responden, a **Connected** (verde). El punto de la barra
   también debería ponerse verde.
4. Pulsa **Log**: abajo, en **DETAIL / LOG**, ves las sparklines y las
   últimas líneas de salida del túnel.
5. Vuelve a pulsar el badge (**Connected**) para desconectar. El estado
   vuelve a **Offline**.

Si el badge se queda en **Error** o **Unreachable**, mira el Log del
panel o `./daemon.sh logs` (SSH, sonda o redes).

### 10. Editar un túnel desde el panel

La extensión **no crea** túneles nuevos (eso se hace en
`config/tunnels.yaml` o en la TUI). Sí permite **editar** uno existente:

1. Pulsa **Edit** en la fila. Se abre el formulario a la izquierda.
2. Cambia nombre, descripción, remote, tipo, redes CIDR, puertos, Squid
   o `depends_on`. El `id` no se puede cambiar.
3. **Guardar** envía `PUT /api/tunnels/{id}` y reescribe
   `config/tunnels.yaml` (deja un `.bak`). La lista se refresca.
   **Cancelar** o **Cerrar** descartan el formulario.

### 11. Desinstalar

```bash
gnome-extensions disable tui-sshutle@local
gnome-extensions uninstall tui-sshutle@local
./daemon.sh stop
```

`uninstall` quita la extensión del usuario. Si el directorio quedara
atrás:

```bash
rm -rf ~/.local/share/gnome-shell/extensions/tui-sshutle@local
```

`./daemon.sh stop` detiene y elimina el contenedor `tui_sshutle_daemon`.
En Wayland, cierra sesión para descargar el JS por completo.

Las preferencias pueden quedar en dconf. Para borrarlas:

```bash
dconf reset -f /org/gnome/shell/extensions/tui-sshutle/
```

`config/tunnels.yaml` y `config/ssh/` no se tocan: son archivos locales
tuyos.

### Checklist de verificación

- [ ] `gnome-shell --version` es 46, 47 u 48, y `groups` incluye `docker`
- [ ] Existen `config/tunnels.yaml` y `config/ssh/` (gitignored), con un
      túnel y un `remote` reales, y permisos `700`/`600` en `config/ssh/`
- [ ] `./daemon.sh start` termina con «Daemon iniciado» y
      `curl -sS http://127.0.0.1:18765/api/health` devuelve `"ok": true`
- [ ] `tui-sshutle@local` está habilitada y, tras cerrar sesión en
      Wayland, el icono aparece en la barra
- [ ] Preferencias: URL `http://127.0.0.1:18765`, token alineado (o vacío)
      y ruta del proyecto apuntando al clone
- [ ] El popup muestra **Online**, puedes buscar un túnel, conectarlo
      hasta **Connected**, ver el **Log** y desconectarlo
- [ ] **Edit** → **Guardar** actualiza ese túnel en `tunnels.yaml`

## Requisitos

- GNOME Shell **46, 47 u 48** (`metadata.json` → `shell-version`)
- El daemon y su API escuchando en **`127.0.0.1:18765`** (o la URL que
  configures en preferencias). Arranque típico: `./daemon.sh start`
- Para los botones **Start** / **Stop**: Docker y la ruta del clone (donde
  está `daemon.sh`). Ver [Preferencias](#preferencias-y-gsettings)
- En **Wayland** (Ubuntu 24.04 por defecto): tras instalar o actualizar el
  JS hay que **cerrar sesión y volver a entrar**. En **Xorg** basta
  Alt+F2 → `r`

No uses la TUI (`./run.sh`) y el daemon a la vez sobre los mismos túneles.

## Qué muestra el popup

Al pulsar el icono de red de la barra (`network-transmit-receive-symbolic`)
se abre un panel. A la izquierda puede aparecer el formulario **Edit**
(~340 px); a la derecha va la columna principal (ancho por defecto 520 px,
ajustable).

```
┌─ Edit (izq., opcional) ─────────┬─ Columna principal ──────────────────┐
│ EDIT · NOMBRE                   │ TUI Sshuttle + resumen               │
│ campos + Guardar / Cancelar     │ DAEMON: Start / Stop / Online        │
│                                 │ TUNNEL ACTIONS: Disconnect all       │
│                                 │ TUNNELS: buscador, filtros, lista    │
│                                 │ DETAIL / LOG                         │
└─────────────────────────────────┴──────────────────────────────────────┘
```

### Badge de la barra

Junto al icono hay un punto de color que se actualiza aunque el menú esté
cerrado (polling silencioso):

| Color | Cuándo |
|-------|--------|
| Verde | Al menos un túnel `connected` y ninguno en error |
| Ámbar | Hay túneles en `connecting` / `probing` / `slow` |
| Rojo | Error, inalcanzable, o la API no responde |
| Gris | Daemon ok, pero ningún túnel arriba |

El badge de la cabecera del popup resume lo mismo en texto, por ejemplo
`2/10 up`, `1 connecting`, `1 issue(s)` o `10 tunnels`.

### DAEMON

- **▶ Start** y **■ Stop** ejecutan `./daemon.sh start` o `stop` en el
  host (cwd = repo, PATH enriquecido porque GNOME Shell suele traer uno
  mínimo). El timeout es de 180 s
- Tras **Start**, la extensión espera hasta ~45 s a que `GET /api/health`
  responda. Si falla, el error se mantiene unos 8 s (el refresco no lo
  tapa al instante con «conexión rehusada»)
- El badge **Online** / **Offline** refleja si la última consulta a la
  API tuvo éxito. Debajo hay una línea de estado (URL, mensajes de
  Start/Stop, errores HTTP)

Si no está definido **Ruta del proyecto**, se buscan `daemon.sh` en rutas
típicas bajo `$HOME` (`Github/tui_sshutle`, `Projects/…`, `proyectos/…`,
`src/…`, `code/…`) y, si hay un acierto, se guarda en GSettings.

### TUNNEL ACTIONS

- **Disconnect all** → `POST /api/tunnels/disconnect-all`
- El icono de refresco vuelve a pedir `GET /api/tunnels` y redibuja el
  panel

### TUNNELS

- **Buscador**: filtra por nombre, id, host (`remote`), descripción o tipo
- **Filtros de estado**:
  - **Todos**
  - **Connected** (`connected`)
  - **In progress** (`connecting`, `probing`, `slow`)
  - **Down** (`disconnected`, `error`, `unreachable`)
- **Paginación**: 5 filas por página, botones **‹ Ant** / **Sig ›**, texto
  `Pág. N / M`. El pie indica `N total · U up · F filtrados · K en página`
- El filtro y la búsqueda se aplican **sobre el orden que envía la API**
  (ver [Orden por uso](#orden-por-uso)), y después se pagina

Cada fila muestra:

- Nombre del túnel
- Una línea `VPN · user@host · N net` (`VPN`, `REV` o `BOTH` según el
  tipo)
- Si hay tráfico o está conectado: sparkline (últimas muestras) y bytes/s
- Botones **Edit**, **Log** y el badge de estado (**Offline**,
  **Connected**, **Connecting**, etc.). Un clic en el badge hace
  **Connect** o **Disconnect** (`POST …/toggle`)

### Edit

**Edit** abre el panel izquierdo (no alarga el menú hacia abajo). Campos:
nombre, descripción, remote (`alias` o `user@host`), tipo
(`sshuttle` / `reverse` / `both`), redes CIDR (una por fila, con **×** y
**+ Añadir red**), puertos local/remoto y Squid (en `reverse`/`both`), y
`depends_on`. El `id` no se cambia.

**Guardar** hace `PUT /api/tunnels/{id}` y reescribe `config/tunnels.yaml`
(con `.bak`). **Cancelar**, **Cerrar** o cerrar el popup ocultan el
formulario y restauran el ancho.

### DETAIL / LOG

**Log** carga el detalle del túnel elegido: sparklines de VPN y, si el
tipo es `both` o `reverse`, del túnel inverso, más las últimas líneas de
salida (sanitizadas, sin ANSI). El refresco periódico actualiza el
tráfico del túnel seleccionado.

## Instalación

El daemon tiene que estar (o vas a poder levantarlo con **Start**).

### Con el script del repo (copia)

```bash
./daemon.sh start
./install-gnome-extension.sh
# si no quedó habilitada:
gnome-extensions enable tui-sshutle@local
```

El script copia `gnome-extension/tui-sshutle@local` a
`~/.local/share/gnome-shell/extensions/tui-sshutle@local` y ejecuta
`glib-compile-schemas` en `schemas/` (hace falta `libglib2.0-bin`).

### A mano (copia o symlink)

```bash
UUID=tui-sshutle@local
DEST="$HOME/.local/share/gnome-shell/extensions/${UUID}"
mkdir -p "$(dirname "$DEST")"

# Copia (igual que el script):
cp -a gnome-extension/${UUID} "$DEST"

# O symlink (útil al desarrollar; el JS se actualiza con git pull,
# pero igual hay que recargar GNOME Shell):
# ln -sfn "$PWD/gnome-extension/${UUID}" "$DEST"

glib-compile-schemas "${DEST}/schemas"
gnome-extensions enable "$UUID"
```

En **Wayland**, cierra sesión y vuelve a entrar. En **Xorg**, Alt+F2 → `r`.

Abre **Preferencias** de la extensión (Extension Manager, o
`gnome-extensions prefs tui-sshutle@local`) y, si Start/Stop no
auto-detectan el repo, indica **Ruta del proyecto**.

## Preferencias y GSettings

Esquema: `org.gnome.shell.extensions.tui-sshutle`
(ruta `/org/gnome/shell/extensions/tui-sshutle/`).
Las preferencias (`prefs.js`) y el schema viven con la extensión; hay que
pasar `--schemadir` si usas `gsettings` a mano:

```bash
SCHEMA="$HOME/.local/share/gnome-shell/extensions/tui-sshutle@local/schemas"
gsettings --schemadir "$SCHEMA" list-keys org.gnome.shell.extensions.tui-sshutle
```

| Clave | Default | Uso |
|-------|---------|-----|
| `api-base-url` | `http://127.0.0.1:18765` | URL de la API. Debe coincidir con `TUI_SSHUTLE_API_HOST` / `TUI_SSHUTLE_API_PORT` del contenedor |
| `api-token` | *vacío* | Si el daemon define `TUI_SSHUTLE_API_TOKEN`, pon el mismo valor. Se envía en el header `X-Tui-Sshuttle-Token`. Si el token del daemon está vacío, la API es abierta en localhost y esta clave puede quedar en blanco |
| `project-path` | *vacío* | Ruta absoluta del clone (donde está `daemon.sh`). Obligatoria para Start/Stop si la auto-detección no acierta. Ejemplo: `/home/USUARIO/proyectos/tui_sshutle` |
| `refresh-seconds` | `3` | Intervalo de refresco (1–60 s). Con el menú cerrado solo se actualiza el punto de la barra |
| `panel-width` | `520` | Ancho en px de la columna principal (360–900) |

Los cambios de preferencias se aplican en caliente (timer y ancho); no
hace falta recargar GNOME Shell.

### Cómo arranca y se detiene el daemon

1. La extensión resuelve `project-path` (preferencia o auto-detección)
2. Ejecuta `/bin/bash daemon.sh start|stop` con cwd en el repo
3. En **start**, espera `GET /api/health` hasta ~45 s
4. El contenedor es `tui_sshutle_daemon` (`./daemon.sh`). **Stop** lo
   detiene; los túneles activos de ese contenedor se cortan

Detalle del contenedor: [daemon.md](daemon.md). Contrato HTTP: [api.md](api.md).

## Orden por uso

`GET /api/tunnels` devuelve la lista ya ordenada:

1. `connect_count` descendente (conexiones **iniciadas** con éxito de
   arranque, desde la extensión, la TUI o la API)
2. `last_used` descendente (ISO 8601 con zona; sin uso al final)
3. `name` (o `id`) A-Z, sin distinguir mayúsculas

La extensión **no reordena**: filtra, busca y pagina en ese orden.

El estado **no** va en `tunnels.yaml`. Se guarda en
`config/tunnel_usage.json` (bind mount `./config` del contenedor; en el
host, junto a la config del repo). El archivo está en `.gitignore`. Si no
existe o está corrupto, se trata como vacío: todos empiezan en
`connect_count: 0` y, hasta que conectes algún túnel, la lista se ve
alfabética por nombre.

Este comportamiento lo implementa el daemon. Si tu imagen es anterior,
reconstruye y reinicia el daemon cuando no haya túneles activos
(`./daemon.sh start` reconstruye; o `./reinstall.sh --daemon`). No hace
falta tocar la extensión solo por el orden.

## Actualizar después de un `git pull`

```bash
# Solo cambió la extensión (JS, CSS, schemas):
./reinstall.sh

# Solo cambió el daemon / la API / el Dockerfile:
./reinstall.sh --daemon

# Ambos:
./reinstall.sh --all
```

`./reinstall.sh` (sin flags) deshabilita la extensión, vuelve a copiar
`gnome-extension/tui-sshutle@local`, compila los schemas y la habilita de
nuevo. Las preferencias en GSettings no se borran.

Si instalaste con **symlink**, no hace falta copiar: el pull ya deja el
JS nuevo en el destino, pero sí debes correr `glib-compile-schemas` si
cambió el schema, y **recargar GNOME Shell**.

En **Wayland**, cierra sesión y vuelve a entrar para cargar el JS nuevo.
En **Xorg**, Alt+F2 → `r`.

`--daemon` reconstruye la imagen y reinicia el contenedor: corta los
túneles que estuvieran activos. Hazlo cuando no haya ninguno conectado.

## Solución de problemas

| Síntoma | Comprobación |
|---------|--------------|
| Badge rojo / «Daemon offline» | `./daemon.sh status` y `curl -sS http://127.0.0.1:18765/api/health`. Si está parado: **Start** o `./daemon.sh start` |
| Start no levanta el contenedor | Preferencias → **Ruta del proyecto**, o deja que auto-detecte. Mira la línea de estado bajo las acciones |
| HTTP 401 / token inválido | Alinea el token de Preferencias con `TUI_SSHUTLE_API_TOKEN` del daemon. Si el daemon no usa token, deja la preferencia vacía |
| Extensión no aparece en la barra | `ls ~/.local/share/gnome-shell/extensions/tui-sshutle@local` y `gnome-extensions enable tui-sshutle@local`. Luego recarga el Shell |
| UI antigua después de un pull | `./reinstall.sh` (o schemas si usas symlink) y recarga el Shell. El JS no se recarga solo en Wayland |
| La lista no cambia de orden | El orden lo decide el daemon. Reconstruye/reinicia el contenedor cuando no haya túneles activos |
| Errores JS de la extensión | `journalctl /usr/bin/gnome-shell -b --user` (o `-f` para seguir el log). En algunos escritorios el journal es de sesión de usuario |
| Connect no avanza | `./daemon.sh logs` (probe SSH, sshuttle, Squid) |
| No puedo editar `tunnels.yaml` en el IDE | Quedó `root:root`: al guardar vía API/TUI se corrige el dueño; si no, `chown` del archivo en `config/` |
| `glib-compile-schemas` no está | Instala `libglib2.0-bin` |
| Conflicto de red / iptables | No tengas `./run.sh` (TUI) abierto a la vez que el daemon |

## Estructura del código

```
gnome-extension/tui-sshutle@local/
├── metadata.json
├── extension.js          # layout edit\|main, timer, Start/Stop, badge
├── apiClient.js          # Soup → GET/POST/PUT (timeout 5 s)
├── daemonControl.js      # resolve path, spawn daemon.sh, waitForApi
├── prefs.js              # Adw + Gtk 4 (GNOME 46+)
├── stylesheet.css
├── schemas/org.gnome.shell.extensions.tui-sshutle.gschema.xml
└── panels/
    ├── HeaderPanel.js    # Start/Stop, Disconnect all, resumen
    ├── TunnelsPanel.js   # búsqueda, filtros, paginación, Edit/Log
    ├── EditPanel.js      # formulario lateral
    └── TrafficPanel.js   # sparklines + log
```
