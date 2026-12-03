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

Copiar solo las plantillas `.example` **no basta para conectar**: hace
falta tu clave SSH (o una contraseña guardada; ver más abajo), un
`known_hosts` con la huella del servidor, red hasta el bastion o el
salto, y Python 3 en el remoto. Eso se detalla en
[Autenticación SSH](#autenticación-ssh) y
[Requisitos del servidor remoto](#requisitos-del-servidor-remoto).
El manual no puede darte una cuenta ni acceso de red a un host que no
controles.

### 1. Prerrequisitos

Necesitas:

- Ubuntu con **GNOME Shell 46, 47 u 48** (Wayland es lo habitual en 24.04)
- **Docker** y el plugin **Docker Compose**, y tu usuario en el grupo `docker`
- Permiso para levantar un contenedor con `privileged: true` y
  `network_mode: host` (sshuttle modifica iptables y el enrutamiento
  **del host**; no hace falta que ejecutes `sudo iptables` a mano)
- **git**, **curl** y `glib-compile-schemas` (paquete `libglib2.0-bin` en
  Ubuntu, lo usa el instalador de la extensión)
- El puerto **18765** libre en `127.0.0.1` (es el de la API; el contenedor
  se llama `tui_sshutle_daemon` y usa la red del host)

No instales `sshuttle` ni las dependencias Python en el host: van dentro
de la imagen Docker. El remoto sí necesita Python 3 (ver
[Requisitos del servidor remoto](#requisitos-del-servidor-remoto)).

Comprueba las versiones y el puerto:

```bash
gnome-shell --version
docker --version
docker compose version
git --version
curl --version | head -n 1
command -v glib-compile-schemas
groups
ss -ltn | grep 18765 || echo "puerto 18765 libre"
```

Deberías ver una línea `GNOME Shell 46.x` (o 47/48), `docker compose`
respondiendo sin error, `docker` en la salida de `groups`, y el puerto
libre (sin `LISTEN` en 18765).

Si tu usuario no está en el grupo `docker`:

```bash
sudo usermod -aG docker "$USER"
```

Cierra sesión y vuelve a entrar (o `newgrp docker`) y verifica con
`docker info` que no pide `sudo`. Sin ese relogin, `./daemon.sh start`
falla aunque el grupo ya figure en `/etc/group`.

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

`config/ssh.example/` **solo ilustra el formato**: no trae claves privadas
ni `known_hosts`. En el default (`auth_mode: key`) el daemon usa
`BatchMode=yes` y no hay TTY para pedir contraseña ni confirmar la
huella. Para password, ver [Autenticación SSH](#autenticación-ssh).
Si ya tienes un `~/.ssh` real, úsalo:

```bash
./copy-ssh-config.sh
```

Ese script copia `~/.ssh` a `config/ssh/` (incluye claves, `config`,
`config.d/` y `known_hosts` si existen), resuelve symlinks y aplica esos
permisos. Revisa el resultado antes de continuar. Si partes solo del
ejemplo, copia a `config/ssh/` tu clave privada y un `known_hosts` con
el host de destino (detalle en [Autenticación SSH](#autenticación-ssh)).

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
`user@host`). En el ejemplo, `IdentityFile ~/.ssh/id_ed25519` apunta al
archivo `config/ssh/id_ed25519` del host, porque el contenedor monta
`config/ssh/` en `/root/.ssh`. Coloca ahí la clave real (o cambia la
ruta). En `reverse` o `both` hacen falta además `local_port`,
`remote_port` y, si corresponde, `squid: true`. Si el túnel depende de
otro (`depends_on`) o usa un salto (`ProxyJump`), mira
[Requisitos del servidor remoto](#requisitos-del-servidor-remoto).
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
antes de `./daemon.sh start`. Compose interpola `.env` para el contenedor.
`./daemon.sh start` y `./daemon.sh status` leen el token del entorno o, si
no está, del `.env` (parseo seguro, **sin** hacer `source`) y lo envían en
el header `X-Tui-Sshuttle-Token` al consultar `/api/health`. Un `curl`
manual no usa ese helper: si hay token, poné el header o cargá el valor
en la shell (`set -a && source .env && set +a`).

El token es **opcional**. Lo que importa es que extensión y daemon
coincidan:

| Daemon (`TUI_SSHUTLE_API_TOKEN`) | Extensión (preferencia Token) | Resultado |
|----------------------------------|-------------------------------|-----------|
| Vacío | Vacío | API abierta en localhost; es el default |
| Vacío | Cualquier valor | Funciona: el daemon no exige token y el header de más se ignora |
| Definido | El mismo valor | Funciona (header `X-Tui-Sshuttle-Token`) |
| Definido | Vacío o distinto | `401`; el popup se ve **Offline** |

Si defines un token, ponlo igual en Preferencias y, si usas `curl`, en el
header.

### 5. Levantar el daemon y comprobar la API

```bash
./daemon.sh start
```

Deberías ver algo como:

```
Daemon iniciado. API: http://127.0.0.1:18765/api/health
Logs: ./daemon.sh logs
```

El script construye la imagen si hace falta (`docker compose --profile daemon build`),
levanta el contenedor `tui_sshutle_daemon` (`privileged` y red del host)
y espera hasta 30 s a que responda `GET /api/health` (con el header de
token si está en el entorno o en `.env`). La **primera** vez
baja la imagen base y las dependencias: necesita Internet y puede tardar
varios minutos. El puerto `127.0.0.1:18765` tiene que estar libre; si ya
hay otro proceso (u otra copia del daemon) el arranque falla o el health
no responde.

Comprueba tú mismo:

```bash
curl -sS http://127.0.0.1:18765/api/health
./daemon.sh status
```

La respuesta de health es un JSON con `"ok": true`, `"service": "tui_sshutle"`
y `"mode": "daemon"`. `./daemon.sh status` muestra el contenedor y el
mismo ping.

Si usás **vault** (`password_storage: vault` en `tunnels.yaml`), el
daemon arranca con el almacén **bloqueado**. En el popup, sección
**DAEMON**, pulsá **Desbloquear** e ingresá la maestra (enmascarada).
La extensión **no** la guarda: hay que repetirlo en cada arranque.
El default es almacén **plano** (archivos `0600`); en ese caso no hace
falta desbloquear.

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

Antes de pulsar el badge, si el túnel tiene `depends_on`, conecta
primero el túnel padre (si no, la API rechaza el connect).

Si el badge se queda en **Error** o **Unreachable**, mira el **Log** del
panel o `./daemon.sh logs`. Causas habituales: clave o usuario
incorrectos, `known_hosts` sin la huella del servidor (en modo `key` la
sonda usa `BatchMode=yes` y no puede preguntar), el remoto sin Python 3,
o el host inalcanzable (red, firewall o salto). Ver
[Autenticación SSH](#autenticación-ssh) y
[Requisitos del servidor remoto](#requisitos-del-servidor-remoto).

### 10. Editar un túnel desde el panel

La extensión **no crea** túneles nuevos (eso se hace en
`config/tunnels.yaml` o en la TUI). Sí permite **editar** uno existente:

1. Pulsa **Edit** en la fila. Se abre el formulario a la izquierda.
2. Cambia nombre, descripción, remote, tipo, redes CIDR, puertos, Squid,
   `depends_on` o el modo de autenticación SSH (`key` / `password` /
   `key+password`). El `id` no se puede cambiar.
3. **Guardar** envía `PUT /api/tunnels/{id}` (y, si el campo de
   contraseña no está vacío, `PUT …/password`). Al guardar una
   contraseña el panel pregunta **plano vs vault** y, si elegís vault,
   muestra la advertencia de la maestra en cada arranque. Vacío no borra
   la contraseña guardada. **Borrar contraseña** llama a `DELETE …/password`.
   Si el modo es vault y está bloqueado, hay que desbloquear en DAEMON
   primero (HTTP 423). **Cancelar** o **Cerrar** descartan el formulario.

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

- [ ] `gnome-shell --version` es 46, 47 u 48, `groups` incluye `docker`
      (tras relogin) y `127.0.0.1:18765` estaba libre antes del start
- [ ] Existen `config/tunnels.yaml` y `config/ssh/` (gitignored), con un
      túnel y un `remote` reales, permisos `700`/`600`, **clave privada**
      y `known_hosts` con el destino (no basta copiar solo el `.example`)
- [ ] El servidor remoto tiene Python 3 y tu usuario/clave autorizados,
      y hay ruta de red (o `ProxyJump` / túnel padre ya conectado)
- [ ] `./daemon.sh start` termina con «Daemon iniciado» y
      `./daemon.sh status` (o `curl -sS` a `/api/health`, con
      `X-Tui-Sshuttle-Token` si hay token) devuelve `"ok": true`
- [ ] `tui-sshutle@local` está habilitada y, tras cerrar sesión en
      Wayland, el icono aparece en la barra
- [ ] Preferencias: URL `http://127.0.0.1:18765`, token alineado con el
      daemon (ambos vacíos, o el mismo valor) y **Ruta del proyecto**
      apuntando al clone (hace falta para Start/Stop)
- [ ] El popup muestra **Online**, puedes buscar un túnel, conectarlo
      hasta **Connected**, ver el **Log** y desconectarlo
- [ ] **Edit** → **Guardar** actualiza ese túnel en `tunnels.yaml`
- [ ] **Edit** puede elegir auth SSH (`key` / `password` / `key+password`)
      y guardar o borrar una contraseña (el campo nunca muestra el secreto);
      al guardar pregunta plano vs vault
- [ ] Si usás vault: **DAEMON** muestra bloqueado/desbloqueado, **Desbloquear**
      pide la maestra (no se guarda) y **Bloquear** llama a `/api/vault/lock`

## Autenticación SSH

El daemon corre **sin TTY**. El default sigue siendo **clave SSH**
(`auth_mode: key`): la sonda usa `-o BatchMode=yes` y no pide
contraseña ni confirma huellas de host.

También se puede autenticar con **contraseña** (`password`) o
**clave y luego contraseña** (`key_password`), editable desde el panel
GNOME o la TUI. El almacén de esa contraseña es **opcionalmente cifrado**:

| `password_storage` | Dónde | Notas |
|--------------------|-------|-------|
| `plain` (default) | `config/ssh/passwords/<id>` modo `600` | Sin maestra; válido y suficiente |
| `vault` | `config/ssh/passwords.vault` (AES-256-GCM + scrypt) | Cada arranque del daemon hay que desbloquear con la maestra en GNOME o TUI. **No** se guarda la maestra |

`password_storage` va en `tunnels.yaml` (clave de primer nivel, no es
secreto). **Nunca** pongas la contraseña SSH ni la maestra en el YAML.
El snapshot solo expone `has_password` (bool o `null` si el vault está
bloqueado), `auth_mode` y el bloque `vault`. En modo vault el daemon
entrega la contraseña a SSH vía ASKPASS y un archivo **temporal en
tmpfs** (no en el bind mount); en plano sigue el archivo `600`.

Esto **no** estaba en el daemon publicado hasta ahora: hace falta
**rebuild de la imagen**, **reinstalar la extensión** y cerrar sesión
en Wayland.

### Dónde van las claves

El contenedor monta `config/ssh/` en `/root/.ssh` **en solo lectura**.
Al arrancar, `entrypoint.sh` las copia a `/tmp/ssh_copy`, pone dueño
`root` y permisos `700`/`600` (SSH rechaza el mount crudo si el UID no
es el de root), reescribe los `Include config.d/` a rutas absolutas y
deja un `known_hosts` escribible (el mount `:ro` no permite añadir
huellas nuevas sobre el archivo del host).

`./copy-ssh-config.sh` es el camino recomendado: copia tu `~/.ssh` al
proyecto (claves, `config`, `config.d/`, `known_hosts`), resuelve
symlinks y aplica esos permisos. `config/ssh/` está en `.gitignore`.

Un `IdentityFile ~/.ssh/id_ed25519` en el config se resuelve, dentro del
contenedor, a `/root/.ssh/id_ed25519`, o sea el archivo
`config/ssh/id_ed25519` en el host. El nombre y la ruta tienen que
existir ahí.

El formato de `config` y `config.d/` es el de OpenSSH (`Host`,
`HostName`, `User`, `Port`, `IdentityFile`, `ProxyJump`,
`Include config.d/*`). Mira `config/ssh.example/` (son placeholders).

### `known_hosts`

Sin la huella del servidor, con `BatchMode=yes` la sonda falla
(`Unreachable`) porque no puede preguntar «Are you sure you want to
continue connecting». Opciones:

- Usar `./copy-ssh-config.sh` si tu `~/.ssh/known_hosts` ya tiene ese host
  (también los hops de un `ProxyJump`)
- Añadir la huella a `config/ssh/known_hosts`, por ejemplo:

  ```bash
  ssh-keyscan -H bastion.example.com >> config/ssh/known_hosts
  chmod 600 config/ssh/known_hosts
  ```

  (`bastion.example.com` es un placeholder; usa tu host)
- O, en el `Host` de tu config SSH, `StrictHostKeyChecking accept-new`
  para aceptar huellas **nuevas** sin preguntar (sigue fallando si la
  huella cambió). Es menos estricto que fijar `known_hosts` a mano

### Contraseñas

`auth_mode` (no es secreto) va en `tunnels.yaml`:

| Valor | Comportamiento |
|-------|----------------|
| `key` (default) | Solo clave; BatchMode=yes como siempre |
| `password` | ASKPASS; sin BatchMode; no desactiva pubkey si hay ProxyJump en los args |
| `key_password` | Clave primero, luego contraseña |

En **plano**, el archivo canónico es `config/ssh/passwords/<tunnel_id>`.
Compatibilidad: si no hay archivo para el `id`, se busca uno cuyo nombre
coincida con el **alias SSH** de `remote` (la parte después de `@`, o el
string entero). En **vault**, el mapa usa esos mismos ids; si el vault
está bloqueado el connect con `password` / `key_password` falla al
instante con «vault bloqueado» (sin TTY ni ASKPASS vacío).

Desde **Edit** del panel: selector de modo, campo enmascarado (vacío = no
cambiar), elección plano vs vault con advertencia de la maestra, texto
«Hay una contraseña guardada» / «Sin contraseña» / «Vault bloqueado», y
**Borrar contraseña**. En **DAEMON**: indicador Vault y botones
Desbloquear / Bloquear. La TUI hace lo mismo contra el almacén **en
proceso** (no pasa por la API HTTP).

Migración plano→vault (no borra los en claro por defecto):
`POST /api/vault/migrate` o `python -m src.migrate_passwords`.

`depends_on` no cambia: el hijo omite la sonda si el padre está
`connected`, pero hereda el env de contraseña si le corresponde.
ProxyJump suele ir por clave; el wrapper no pone `PubkeyAuthentication=no`
si hay `-J` / `ProxyJump` en los args.

Si `auth_mode` es `password` y no hay secreto, el connect falla con un
error claro (sin filtrar el secreto). Si el storage es vault y está
bloqueado, el error es **vault bloqueado**.

## Requisitos del servidor remoto

Para que un túnel `sshuttle` (o la sonda previa) llegue a **Connected**
hace falta todo esto, además de la clave:

- Ruta de red desde tu máquina al `HostName` (o al primer salto). El
  manual no puede resolver un bastion inalcanzable, un VPN previa o un
  firewall
- `sshd` en el remoto, una cuenta y tu **clave pública** en
  `authorized_keys`
- **Python 3** instalado en el remoto. Lo usan tanto `ansible ping`
  (`ansible_python_interpreter: auto_silent`) como el helper que
  sshuttle copia al servidor. Si no hay intérprete, verás
  **Unreachable** o **Error** en el Log. No hace falta instalar
  sshuttle en el remoto
- Las subredes de `networks` deben ser las que quieres enrutar, no el
  propio host SSH (salvo que lo hayas pensado así)

### Saltos y túneles padre

Hay dos mecanismos distintos:

- **`ProxyJump`** (u otro salto) se configura en `config/ssh/config`, no
  en `tunnels.yaml`. La clave y el `known_hosts` tienen que cubrir
  **todos** los hops
- **`depends_on`** en `tunnels.yaml` declara un túnel padre (por
  ejemplo uno que ya abre la ruta a otra red). La API rechaza el connect
  del hijo si el padre no está `connected`. Cuando el padre está arriba,
  el hijo omite la sonda ansible (`skip_probe`) y lanza sshuttle
  directo

### Squid, DNS y el socket de Docker

En túneles `reverse` o `both` con `squid: true`, el daemon crea o
arranca el contenedor Squid en el **host** (imagen `ubuntu/squid` por
defecto) antes del `ssh -R`. Por eso `docker-compose.yaml` monta
`/var/run/docker.sock`. Un túnel solo `sshuttle` no usa Squid, pero el
socket igual va montado.

El campo opcional `squid.dns` en `tunnels.yaml` se pasa como DNS del
contenedor Squid. Si lo dejas vacío, Docker usa su default.

### Privilegio del contenedor

`tui_sshutle_daemon` corre con `network_mode: host` y `privileged: true`
para que sshuttle instale reglas de iptables y rutas en el host. El
usuario del host no ejecuta `sudo` para eso, pero Docker tiene que
permitir contenedores privilegiados. Es un riesgo aceptado del diseño
(ver [security.md](security.md)): úsalo solo en una máquina de
confianza.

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
- Indicador **Vault** (`Almacén: plano` / `Vault: bloqueado` /
  `desbloqueado` / `no creado`). **Desbloquear** pide la maestra
  enmascarada (y confirmación si hay que crear el vault); **Bloquear**
  llama a `POST /api/vault/lock`. La extensión no guarda la maestra.
  El polling del menú abierto refresca este estado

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
**+ Añadir red**), puertos local/remoto y Squid (en `reverse`/`both`),
`depends_on`, modo de auth SSH y contraseña enmascarada. El `id` no se
cambia. El campo de contraseña **nunca** se rellena con el secreto (la
API no lo da).

**Guardar** hace `PUT /api/tunnels/{id}` (y `PUT …/password` si el campo
tiene texto) y reescribe `config/tunnels.yaml` (con `.bak`). Al haber
contraseña nueva pregunta plano vs vault (advertencia si vault: cada
arranque del daemon pide la maestra; la extensión no la guarda). Vacío
no borra la contraseña. **Borrar contraseña** llama a `DELETE`.
**Cancelar**, **Cerrar** o cerrar el popup ocultan el formulario y
restauran el ancho.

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
| Badge rojo / «Daemon offline» | `./daemon.sh status` (envía el token si está configurado) o `curl -sS` a `/api/health` con `X-Tui-Sshuttle-Token` si hay token. Si está parado: **Start** o `./daemon.sh start` |
| Start no levanta el contenedor | Preferencias → **Ruta del proyecto**, o deja que auto-detecte. Mira la línea de estado bajo las acciones |
| HTTP 401 / token inválido | El daemon tiene token y la extensión no (o no coinciden). Pon el mismo valor en ambos, o deja los dos vacíos. Si solo la extensión tiene token y el daemon no, la API lo ignora y funciona |
| Unreachable / probe falla | Clave, usuario, `known_hosts` (en modo `key` BatchMode no pregunta), Python 3 en el remoto, o red/salto. Si usas contraseña: `auth_mode` + almacén plano o vault desbloqueado. Revisa el Log y `./daemon.sh logs` |
| Connect dice «vault bloqueado» | `password_storage: vault` y el daemon no tiene la maestra en memoria. **Desbloquear** en DAEMON (o en la TUI). Rebuild de imagen si el endpoint no existe |
| Start no puede usar iptables | El contenedor necesita `privileged` y `network_mode: host`. El usuario debe estar en `docker` (relogin) |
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
├── apiClient.js          # Soup → GET/POST/PUT/DELETE (timeout 5 s)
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
