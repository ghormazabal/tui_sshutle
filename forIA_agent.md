# forIA_agent.md — Despliegue de TUI Sshuttle en el equipo local

Este archivo es una **runbook para un agente de IA** (Cursor, Claude Code u otro). No es un tutorial para humanos. Leelo completo antes de ejecutar el primer comando. Seguí los pasos en orden. No improvises comandos, rutas, puertos, nombres de contenedor ni preferencias que no aparezcan aquí o en el código del repo.

## 0. Encabezado

- **Propósito:** instalar y dejar usable TUI Sshuttle (daemon Docker + API local, y si aplica la extensión GNOME Shell) en **un solo equipo**: el de la persona que te lo pidió.
- **Dirigido a:** un bot o agente de IA que opera con shell en esa máquina, no a un operador humano leyendo por encima.
- **Ámbito:** únicamente ese equipo local. No despliegues en servidores de terceros, no abras puertos públicos, no subas secretos, no toques el remoto salvo para `ssh-keyscan` (con confirmación de huella), una prueba de `python3` y, si el usuario lo pide, dejar su clave pública. No gestiones flotas ni CI.
- **Repo:** `https://github.com/ghormazabal/tui_sshutle.git`
- **Rama de referencia:** `main`
- **Commit mínimo de referencia:** `396b1ba6171f2885216c55ed07a55572d974a6db` (`feat: almacén de contraseñas SSH opcionalmente cifrado (vault)`). Este documento asume ese árbol o un descendiente. Tras clonar o hacer pull, verificá:

```bash
git merge-base --is-ancestor 396b1ba6171f2885216c55ed07a55572d974a6db HEAD
```

  Código de salida `0` = el árbol incluye el vault opcional. Si falla, no sigas con pasos de vault; actualizá `main` o checkout de ese commit (solo si el working tree está limpio y el usuario lo confirma).
- **Detalle humano (no lo sustituyas por esta guía):**
  - [docs/gnome-extension.md](docs/gnome-extension.md) — manual de cero al primer túnel, autenticación SSH, requisitos del remoto, extensión y desinstalación
  - [docs/api.md](docs/api.md) — contrato de la API
  - [docs/configuration.md](docs/configuration.md) — `tunnels.yaml`, `password_storage`, variables de entorno, GSettings
  - También: [docs/daemon.md](docs/daemon.md), [README.md](README.md)
- **Textos del software:** mensajes de la API, scripts y UI están en español. Compará contra las cadenas literales de esta guía (`token inválido o ausente`, `vault bloqueado`, `Daemon iniciado. API:…`).

### Convenciones

- Placeholders entre ángulos: `<PROJECT_DIR>`, `<TUNNEL_ID>`, `<USER>`, `<HOST>`, `<CIDR>`, `<PROBE_IP>`. No los sustituyas por hosts o IPs inventados.
- `API` = `http://127.0.0.1:18765` salvo que el usuario pida otro `TUI_SSHUTLE_API_HOST` / `TUI_SSHUTLE_API_PORT` y lo dejes coherente en compose, `.env` y preferencias.
- Confirmación = respuesta afirmativa explícita del usuario (`sí`, `ok`, `confirmado`). Si duda o dice que no, no ejecutes ese paso y reportalo.
- No actives `set -x` ni logues líneas de shell que interpolen secretos (token, contraseñas, maestra).
- El plugin de Compose es `docker compose` (con espacio), no `docker-compose`. Los scripts del repo usan esa forma.

---

## 1. Reglas duras (inviolables)

1. **Nunca** imprimas, vuelques a logs, pegues en el chat ni commitees: contraseñas SSH, la contraseña maestra del vault, el token de API, llaves privadas, el contenido de `config/tunnels.yaml`, ni nada bajo `config/ssh/` (incluidos `passwords/`, `passwords.vault`, `known_hosts` con datos reales, `config`, `IdentityFile`). No uses `cat`, `less`, `head` ni `git diff` sobre esos archivos. No muestres cuerpos JSON de `/password`, `/api/vault/unlock` ni `/api/vault/rekey`.
2. **Nunca** hagas `git push`, `git push --force`, ni cambies el remoto upstream (`origin`). No crees PRs ni publiques ramas. Este repo es **público**: un push de secretos es un incidente.
3. **Nunca** reescribas historial (`git rebase -i`, `filter-branch`, `reset --hard` de commits ya existentes) salvo que el usuario lo pida por escrito, y aun así no sobre `origin`.
4. **Pedí confirmación y esperá el sí** antes de:
   - usar `sudo`;
   - agregar al usuario al grupo `docker` (`usermod -aG docker`);
   - detener o reiniciar un daemon o contenedor existente si hay túneles en estado `connected`, `connecting`, `probing` o `slow`, o si el usuario dice que hay un túnel en uso;
   - borrar contraseñas en claro (`--delete-plaintext`, `delete_plaintext: true`, `DELETE /api/tunnels/<id>/password`);
   - sobrescribir una config ya existente (`config/tunnels.yaml`, `config/ssh/`, `.env`).
5. **No inventes hosts, IPs, CIDR, usuarios SSH, alias ni nombres de cliente.** Si falta un dato, pregunta. Los valores de `config/tunnels.yaml.example` y `config/ssh.example/` son plantillas, no destinos reales.
6. **No instales ni toques la extensión en una sesión GNOME que no sea la del usuario que lo pidió.** No reinicies GNOME Shell a la fuerza. En Wayland **no** cierres la sesión por tu cuenta: pedile al usuario que cierre sesión y vuelva a entrar.
7. **No ejecutes TUI (`./run.sh`, contenedor `tui_sshutle`) y daemon (`tui_sshutle_daemon`) a la vez** sobre el mismo `config/`. `./daemon.sh start` aborta si existe el contenedor `tui_sshutle`.
8. **No migres ni borres** archivos de `config/ssh/passwords/` reales “por limpieza”. La migración plano→vault es opt-in y por defecto **no** borra el plano.
9. El contenedor va con `privileged: true` y `network_mode: host`: **modifica iptables y el enrutamiento del host**. Informá esto al usuario antes del primer `./daemon.sh start`. No hace falta que ejecute `sudo iptables` a mano.
10. Si el árbol local tiene cambios sin commitear, no hagas `git reset --hard`, no descartes WIP y no hagas pull que mezcle a ciegas: informá y preguntá.

---

## 2. Datos que debés pedirle al usuario **antes** de empezar

No arranques el clon ni copies configs hasta tener, o haber preguntado y recibido, lo siguiente. Anotá las respuestas en tu estado interno; **no** las escribas en archivos del repo que no sean los de config local gitignored, y no las repitas de más en el chat (sobre todo secretos).

1. **Directorio de instalación** `<PROJECT_DIR>` (ruta absoluta donde quedará el clone, p.ej. `$HOME/src/tui_sshutle`). Si no elige, proponé uno bajo `$HOME` y confirmá. Evitá pisar un clone ya usado sin preguntar.
2. **Modo de uso:**
   - daemon + extensión GNOME (recomendado en escritorio GNOME 46–48);
   - solo TUI (`./run.sh`);
   - o ambos, en momentos distintos, nunca simultáneos.
3. **Si quiere extensión:** versión de GNOME Shell (si no la sabe, la vas a detectar). La extensión declara solo `"46"`, `"47"` y `"48"` en `gnome-extension/tui-sshutle@local/metadata.json`.
4. **Túneles**, uno por uno:
   - `name` (etiqueta);
   - `id` (estable, solo `[A-Za-z0-9._-]`, sin `/` ni `..`; si no da id, podés proponer el `slugify` del nombre: minúsculas y no alfanuméricos → `-`);
   - `type`: `sshuttle` | `reverse` | `both`;
   - `remote`: alias de SSH config o `<USER>@<HOST>` (el usuario lo dicta);
   - para `sshuttle`/`both`: lista de `<CIDR>` en `networks`;
   - para `reverse`/`both`: `local_port` / `remote_port` (habitual 3128) y si `squid: true`;
   - `depends_on`: id del túnel padre, si hay que conectar otro primero;
   - salto (`ProxyJump` / bastion): pedí alias y Hop. Eso va en `config/ssh/config`, no lo inventes.
5. **Autenticación SSH por túnel** (`auth_mode` en el YAML, no es un secreto):
   - `key` (default): clave ya existente (¿copiar `~/.ssh` con `./copy-ssh-config.sh`?) o generar un par nuevo (`ssh-keygen -t ed25519`) y que el usuario instale la pública en el remoto;
   - `password`: solo contraseña SSH;
   - `key_password`: clave y después contraseña.
6. **Almacén de contraseñas** si algún túnel no es solo `key`:
   - `plain` (default): archivos `0600` en `config/ssh/passwords/<id>`;
   - `vault`: un archivo cifrado `config/ssh/passwords.vault` (AES-256-GCM + scrypt).
   - **Advertencia obligatoria si elige vault:** cada vez que arranque el daemon habrá que ingresar la contraseña maestra en la extensión GNOME (sección DAEMON → Desbloquear) o en la TUI (menú Vault SSH). La extensión y la TUI **no** guardan la maestra. Cambiar a vault **no** migra ni borra los archivos en claro; la migración es un paso aparte y sin `--delete-plaintext` salvo que lo pida explícitamente.
7. **Token de API** (`TUI_SSHUTLE_API_TOKEN`): ¿lo quiere? Si sí, generá uno largo (p.ej. `openssl rand -hex 32`) y dejalo solo en `.env` (modo `0600`) y en la preferencia **Token** de la extensión. No lo imprimas. Si no lo quiere, el token queda vacío y la API es abierta en loopback.
8. **IP o host de prueba** `<PROBE_IP>`: una dirección que solo sea alcanzable (o que deba enrutar) cuando el túnel esté `connected` (típicamente dentro de un `<CIDR>` declarado). La tiene que dar el usuario. Sin ese dato, la prueba de ruta queda pendiente y lo reportás.
9. **¿Ya hay una instalación** (contenedor `tui_sshutle_daemon`, clone previo, extensión habilitada)?

---

## 3. Detección del entorno

Ejecutá estos comandos en el host del usuario (no dentro de un contenedor). Anotá salidas relevantes **sin** secretos. Para cada fallo, aplicá la acción indicada; no sigas al despliegue si un prerrequisito del modo elegido sigue roto.

| Qué | Comando exacto | Resultado esperado | Si falla |
|-----|----------------|--------------------|----------|
| Distro | `cat /etc/os-release` | `ID` y `VERSION_ID`. El manual asume Ubuntu/GNOME; otras distros sirven si Docker y (si aplica) GNOME 46–48 están bien | Informá la distro. No instales paquetes con nombres de Ubuntu (`libglib2.0-bin`) en Fedora/Arch sin adaptar el paquete que provee `glib-compile-schemas`. Pedí confirmación antes de `sudo` |
| Arquitectura | `uname -m` | p.ej. `x86_64` o `aarch64` | Si no hay imagen o build falla, reportá la arch; no inventes flags |
| GNOME Shell | `gnome-shell --version` | `GNOME Shell 46.x`, `47.x` o `48.x` | Si el comando no existe y quería extensión: solo TUI. Si la versión es otra (45, 49, …): la extensión **puede no cargar** (`metadata.json` solo lista 46–48). Avisá y ofrecé solo TUI o seguir bajo su responsabilidad |
| Tipo de sesión | `printf '%s\n' "${XDG_SESSION_TYPE:-desconocido}"` | `wayland` (habitual en Ubuntu 24.04) o `x11` | Si es `wayland`, al final **pedile** cerrar sesión (no lo fuerces). Si es `x11`, basta Alt+F2 → `r` → Enter, y que lo haga el usuario |
| Docker | `docker --version` | Docker Engine (el README pide >= 24) y el usuario puede hablar con el demonio | Si no está: explicá que hace falta Docker Engine + plugin Compose. Pedí confirmación antes de instalar con `sudo`. No uses recetas de terceros no pedidas. Tras instalar, revalidá |
| Permiso Docker | `docker info >/dev/null && echo 'docker ok'` | Sale `docker ok` **sin** `sudo` y sin error de socket | Si pide permiso o `permission denied` en `/var/run/docker.sock`: el usuario no está en el grupo `docker` o no relogueó. Ver fila siguiente |
| Grupo `docker` | `groups` y `id -nG` | Aparece `docker` | Si no está: **confirmá**, luego `sudo usermod -aG docker "$USER"`. Después el usuario debe **cerrar sesión y volver a entrar** (o, en la misma shell, `newgrp docker`, insuficiente para GNOME). Sin relogin, `./daemon.sh start` falla aunque `/etc/group` ya lo liste. Verificá de nuevo `docker info` |
| Compose v2 | `docker compose version` | Plugin `Docker Compose version v2…` (espacio, no guion) | Si solo existe `docker-compose` o falla: instalá el plugin Compose v2 (con confirmación). Los scripts (`daemon.sh`, `run.sh`) llaman `docker compose` |
| Puerto 18765 | `ss -ltn \| grep -E ':18765\b' \|\| echo 'puerto 18765 libre'` | `puerto 18765 libre` o un `LISTEN` en `127.0.0.1:18765` | Si está ocupado: `docker ps --format '{{.Names}} {{.Ports}} {{.Status}}'` y `ss -ltnp \| grep 18765` (sin matar nada). Si el dueño es `tui_sshutle_daemon`, hay instalación previa: no lo reinicies ni lo pares si hay túneles activos sin confirmación. Si es **otro** proceso, no lo mates; preguntá. No cambies el puerto salvo que el usuario lo pida (`TUI_SSHUTLE_API_PORT` + `api-base-url`) |
| `glib-compile-schemas` | `command -v glib-compile-schemas` | Ruta al binario (solo necesario si vas a instalar la extensión) | En Ubuntu/Debian, con confirmación: `sudo apt-get install -y libglib2.0-bin`. En otras distros, el paquete que provea ese comando. Sin esto, `./install-gnome-extension.sh` no deja un schema usable |
| `gnome-extensions` | `command -v gnome-extensions` | Ruta al binario (modo extensión) | Suele venir con GNOME. Si falta, no intentes habilitar por CLI; usá Extension Manager / Tweaks cuando exista, o reportá |
| git | `git --version` | git 2.x+ | Instalá `git` con confirmación |
| curl | `curl --version \| head -n 1` | curl presente | Instalá `curl` con confirmación |
| openssl (token) | `command -v openssl` | Presente si vas a generar token | Si falta, usá otro generador de bytes aleatorios en el host, o pedí el token al usuario. No dejes un token débil tipo `1234` |
| Red para el build | `ping -c 1 -W 3 1.1.1.1 >/dev/null && echo 'red ok'` (o el chequeo de salida a Internet que el usuario acepte) | El primer `./daemon.sh start` hace `docker compose build` y necesita bajar `python:3.11-slim-bookworm` | Sin red, el build falla. No inventes un mirror. Informá y esperá |
| Contenedores previos | `docker ps -a --filter name='tui_sshutle' --format '{{.Names}} {{.Status}}'` | Vacío, o `tui_sshutle_daemon` / `tui_sshutle` con su estado | Si `tui_sshutle` (TUI) está Up: no arranques el daemon hasta parar la TUI (confirmación). Si el daemon está Up: leé la sección 4.5 y 4.7 antes de recrearlo |

Chequeo extra recomendado (no bloquea): `python3 --version` en el **host** no es requisito (Python 3.11 va en la imagen). En el **remoto**, más adelante: `python3 --version` por SSH.

---


## 4. Pasos de despliegue

Trabajá siempre con cwd = `<PROJECT_DIR>` una vez exista el clone. Definí helpers en la shell del agente **sin** activar `set -x`:

```bash
API="${API:-http://127.0.0.1:18765}"
# Cargá .env si existe, sin imprimirlo:
#   set -a && [ -f .env ] && . ./.env && set +a
api() {
  # uso: api GET /api/health
  #      api POST /api/tunnels/<id>/connect
  #      api PUT /api/vault/storage -d '{"password_storage":"plain"}'
  local method="$1" path="$2"; shift 2
  local args=(-sS -X "$method" -H "Content-Type: application/json")
  if [ -n "${TUI_SSHUTLE_API_TOKEN:-}" ]; then
    args+=(-H "X-Tui-Sshuttle-Token: ${TUI_SSHUTLE_API_TOKEN}")
  fi
  curl "${args[@]}" "${API}${path}" "$@"
}
```

El header real es `X-Tui-Sshuttle-Token`. También se acepta `?token=` (no lo pongas en logs ni en historial visible).

### 4.1. Clonar o actualizar el repo

**Si `<PROJECT_DIR>` no existe:**

```bash
git clone https://github.com/ghormazabal/tui_sshutle.git "<PROJECT_DIR>"
cd "<PROJECT_DIR>"
git merge-base --is-ancestor 396b1ba6171f2885216c55ed07a55572d974a6db HEAD
```

- **Esperado:** el clone termina, `cd` funciona, `merge-base` sale `0`.
- **Check:** `test -x daemon.sh && test -x install-gnome-extension.sh && test -f config/tunnels.yaml.example && test -d gnome-extension/tui-sshutle@local && echo ok`

**Si `<PROJECT_DIR>` ya es un clone:**

```bash
cd "<PROJECT_DIR>"
git status -sb
git remote -v
```

- Si hay cambios locales, **no** hagas pull ni checkout destructivo. Informá y preguntá.
- Si está limpio y `origin` apunta a `ghormazabal/tui_sshutle`: pedí confirmación y entonces `git pull --ff-only origin main`. Volvé a correr el `merge-base` de arriba.
- **No** hagas `git push`. **No** cambies `origin`.

### 4.2. Preparar `tunnels.yaml` desde el example

```bash
ls -l config/tunnels.yaml.example
```

**Si `config/tunnels.yaml` no existe:**

```bash
cp config/tunnels.yaml.example config/tunnels.yaml
chmod 600 config/tunnels.yaml
```

**Si ya existe:** no lo sobrescribas. Pedí confirmación. Opciones: dejarlo, o copiar el example a un archivo nuevo y fusionar a mano con los datos **que dio el usuario**.

Editá `config/tunnels.yaml` con **solo** los túneles dictados por el usuario. Campos reales (ver [docs/configuration.md](docs/configuration.md) y el example):

- Nivel superior: `squid:` (si hay reverse) y `password_storage: plain` o `password_storage: vault` (default real si la clave falta: `plain`).
- Cada túnel: `id`, `type`, `name`, `description` (opcional), `remote`, `networks` (lista YAML de CIDR), `local_port` / `remote_port` / `squid` si aplica, `depends_on` si aplica, `auth_mode` (`key` | `password` | `key_password`).
- **Nunca** pongas la contraseña SSH ni la maestra en el YAML.

- **Esperado:** el YAML es válido.
- **Check (sin imprimir el archivo):**

```bash
python3 -c "import yaml,pathlib,sys; p=pathlib.Path('config/tunnels.yaml'); d=yaml.safe_load(p.read_text()); assert isinstance(d,dict) and isinstance(d.get('tunnels'),list) and d['tunnels']; s=str(d.get('password_storage') or 'plain'); assert s in ('plain','vault'); print('yaml ok tunnels='+str(len(d['tunnels']))+' storage='+s)"
```

Si no hay `PyYAML` en el host, no instales a ciegas: la validación fuerte ocurre al arrancar el daemon. No hagas `cat` del YAML en el reporte.

### 4.3. Llaves, `config/ssh` y permisos

El contenedor monta `./config/ssh` en `/root/.ssh:ro`. Un `IdentityFile ~/.ssh/<clave>` se resuelve **dentro** del contenedor a `config/ssh/<clave>` en el host. Tiene que existir ahí. Detalle: [docs/gnome-extension.md](docs/gnome-extension.md#dónde-van-las-claves).

**Caso A — el usuario ya tiene claves en `~/.ssh` y acepta copiarlas al proyecto:**

Pedí confirmación (vas a copiar claves privadas al árbol local, que está en `.gitignore`).

```bash
./copy-ssh-config.sh
```

- **Esperado:** `Listo. Revisa …/config/ssh antes de ejecutar ./run.sh` y el aviso de que `config/ssh/` está en `.gitignore`.
- **Check (no listes nombres de claves ni leas privadas):**

```bash
test -d config/ssh && test "$(stat -c %a config/ssh)" = 700 && echo 'ssh dir 700'
find config/ssh -type f ! -perm 600 -printf 'perm-inseguro %p\n'
# La línea de find debe quedar vacía. No imprimas el contenido de los archivos.
test -e config/ssh/known_hosts || echo 'FALTA known_hosts — paso 4.4'
```

Si `copy-ssh-config.sh` sale con `No se encontró ~/.ssh`, no inventes claves: pasá a caso B o preguntá.

**Caso B — generar un par nuevo** (solo si el usuario lo pidió):

```bash
mkdir -p config/ssh
chmod 700 config/ssh
ssh-keygen -t ed25519 -f config/ssh/id_ed25519
```

Pedí si quiere frase de paso. No fuerces `-N ""` sin su OK. Mostrá **solo** la pública (`config/ssh/id_ed25519.pub`) para que el usuario la instale en el remoto. No imprimas la privada. Hasta que la pública no esté autorizada en el servidor, el probe va a fallar.

Creá o completá `config/ssh/config` con los `Host` que el usuario dictó (User, HostName, Port, IdentityFile, ProxyJump). Formato OpenSSH; plantilla de forma (no copies esos hosts de ejemplo como reales): `config/ssh.example/config`. `chmod 600` de archivos, `chmod 700` de directorios.

**Caso C — `config/ssh/` ya existe:** no ejecutes `copy-ssh-config.sh` encima sin confirmación.

### 4.4. `known_hosts` (huella confirmada por el usuario)

En `auth_mode: key` el daemon usa `-o BatchMode=yes`. Sin la huella, la sonda ansible falla como **Unreachable** y no puede preguntar «Are you sure…». Ver [docs/gnome-extension.md](docs/gnome-extension.md#known_hosts).

Para **cada** `<HOST>` (y cada hop de `ProxyJump`) que el usuario haya dado:

```bash
ssh-keyscan -H "<HOST>" 2>/dev/null | ssh-keygen -lf -
```

- **Esperado:** una o más líneas con tipo de clave y huella (SHA256/MD5).
- Mostrá **solo esas huellas** al usuario y pedí confirmación explícita de que coinciden con las del servidor (las que él verifique por un canal que él elija).
- **Si no confirma, no agregues nada.** No aceptes huellas “porque sí”.

Si confirma:

```bash
ssh-keyscan -H "<HOST>" >> config/ssh/known_hosts
chmod 600 config/ssh/known_hosts
```

- **Check:** `test -s config/ssh/known_hosts && test "$(stat -c %a config/ssh/known_hosts)" = 600 && echo 'known_hosts ok'`
- No imprimas el archivo. Si el usuario ya trajo `known_hosts` vía `./copy-ssh-config.sh` y confirma que incluye esos hosts, no hace falta keyscan.

Prueba de Python 3 en el remoto (después de huella y clave; BatchMode). No imprimas banners raros con datos internos:

```bash
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -F config/ssh/config "<ALIAS_O_USER_HOST>" 'python3 --version'
```

- **Esperado:** `Python 3.x`.
- **Si falla:** no sigas a “conectar el túnel” como si el remoto estuviera listo. Ver tabla de troubleshooting (Python ausente, clave, red, huella).

### 4.5. `.env` y token de API

Compose sustituye `${TUI_SSHUTLE_API_TOKEN:-}` desde el `.env` de la raíz al levantar `tui_sshutle_daemon`. El archivo `.env` está en `.gitignore`.

**Si el usuario no quiere token:** no crees un token. Podés omitir `.env` o dejar `TUI_SSHUTLE_API_TOKEN=` vacío.

**Si quiere token y `.env` no existe:**

```bash
# Generá el valor en memoria; no hagas echo del token.
# Escribí el archivo y dejalo 0600:
umask 077
# (escribí TUI_SSHUTLE_API_TOKEN=<valor> en .env sin listarlo en pantalla)
chmod 600 .env
```

**Si `.env` ya existe:** no lo sobrescribas sin confirmación.

Carga para el resto de la sesión del agente (sin imprimir):

```bash
set -a && [ -f .env ] && . ./.env && set +a
```

- **Check:** `test ! -f .env || test "$(stat -c %a .env)" = 600` y `grep -q '^TUI_SSHUTLE_API_TOKEN=' .env` si debía existir. No hagas `cat .env` ni `printenv | grep TOKEN`.

**Inconsistencia a tener en cuenta:** `./daemon.sh start` y `./daemon.sh status` hacen `curl` a `/api/health` **sin** el header `X-Tui-Sshuttle-Token`. Si el token está definido en el contenedor, `/api/health` también exige token (igual que el resto de la API; ver `src/api/server.py` `_check_auth`) y esos scripts pueden decir que la API no responde aunque el contenedor esté Up. En ese caso verificá vos con `api GET /api/health`. No “arregles” el script en un commit ni hagas push.

### 4.6. Informar privilegios y arrancar el daemon

Antes del primer start, recordá: contenedor `tui_sshutle_daemon`, `privileged: true`, `network_mode: host`, imagen `tui_sshutle:latest`, API en `127.0.0.1:18765`, perfil compose `daemon`.

Si ya hay un `tui_sshutle_daemon` Up, andá a 4.7 (health) y a la prueba; no hagas restart si hay túneles activos sin confirmación. El primer start **construye** la imagen (puede tardar varios minutos y necesita Internet).

```bash
./daemon.sh start
```

- **Esperado (sin token, o si el bug del curl no pega):** `Daemon iniciado. API: http://127.0.0.1:18765/api/health`
- Si sale `Aviso: el contenedor interactivo 'tui_sshutle' está en ejecución`: cerrá la TUI (confirmación) y reintentá.
- Si sale `Contenedor arrancado pero la API aún no responde`: no asumas que falló el daemon. Seguí 4.7 con y sin token. Revisá `./daemon.sh logs` **sin** filtrar secretos hacia el chat; buscá traceback o bind errors y citá solo lo necesario.
- **Check contenedor:** `docker ps --filter name='^tui_sshutle_daemon$' --format '{{.Names}} {{.Status}}'` → nombre exacto `tui_sshutle_daemon` y estado Up.

### 4.7. `GET /api/health`

```bash
api GET /api/health
```

- **Esperado:** HTTP 200 y JSON con `"ok": true`, `"service": "tui_sshutle"`, `"mode": "daemon"`, más `"version"` y `"build_date"`.
- **Check:**

```bash
api GET /api/health | python3 -c 'import sys,json; d=json.load(sys.stdin); assert d.get("ok") is True and d.get("service")=="tui_sshutle" and d.get("mode")=="daemon"; print("health ok")'
```

- Si HTTP 401 y `{"ok": false, "error": "token inválido o ausente"}`: el token del request no coincide con `TUI_SSHUTLE_API_TOKEN` del contenedor, o no lo enviaste. Corregí `.env` / header / preferencia; si cambiaste el token del contenedor hace falta recrear el daemon (**confirmá** si hay túneles activos): `./daemon.sh restart`.
- También: `./daemon.sh status` (puede fallar el ping si hay token; el `docker compose … ps` igual sirve).

### 4.8. Instalar la extensión GNOME (solo si el usuario la quiere)

Requisito: GNOME 46–48 y `glib-compile-schemas`.

```bash
./install-gnome-extension.sh
```

El script copia a `~/.local/share/gnome-shell/extensions/tui-sshutle@local`, corre `glib-compile-schemas` en ese `schemas/` e intenta `gnome-extensions enable tui-sshutle@local`.

- **Esperado:** `Extensión instalada en: …/tui-sshutle@local`, `Esquemas compilados en …/schemas`. Puede decir `Extensión habilitada.` o que no se pudo habilitar automáticamente (en Wayland es frecuente **antes** del relogin).
- **Check:**

```bash
UUID=tui-sshutle@local
DEST="$HOME/.local/share/gnome-shell/extensions/${UUID}"
test -f "$DEST/metadata.json" && test -f "$DEST/schemas/gschemas.compiled" && echo 'extension files ok'
gnome-extensions list 2>/dev/null | grep -x "$UUID" || echo 'UUID aún no listada (típicamente falta relogin Wayland)'
```

UUID exacto: `tui-sshutle@local`. No instales en otra cuenta ni con `sudo`.

### 4.9. Preferencias de la extensión

Esquema: `org.gnome.shell.extensions.tui-sshutle`.  
Claves reales y defaults ([docs/configuration.md](docs/configuration.md), `prefs.js`, el gschema):

| Clave GSettings | Etiqueta en Preferencias | Default | Valor a dejar |
|-----------------|--------------------------|---------|---------------|
| `api-base-url` | **URL base** (grupo «Daemon API») | `http://127.0.0.1:18765` | La URL real de la API |
| `api-token` | **Token** | vacío | El mismo valor que `TUI_SSHUTLE_API_TOKEN`, o vacío si no hay token |
| `project-path` | **Ruta del proyecto** | vacío | Ruta absoluta de `<PROJECT_DIR>` (carpeta que contiene `daemon.sh`) |
| `refresh-seconds` | **Refresco (s)** (grupo «Panel») | `3` | Dejá 3 salvo que pida otro (1–60) |
| `panel-width` | **Ancho (px)** | `520` | Opcional (360–900) |

Sin `project-path` válido, los botones Start/Stop del popup no pueden lanzar `./daemon.sh`. Hay auto-detección **solo** si `daemon.sh` está en una de estas rutas: `$HOME/Github/tui_sshutle`, `$HOME/github/tui_sshutle`, `$HOME/Projects/tui_sshutle`, `$HOME/projects/tui_sshutle`, `$HOME/proyectos/tui_sshutle`, `$HOME/src/tui_sshutle`, `$HOME/code/tui_sshutle`. Si el clone está en otro lado, **tenés que setear** `project-path`.

Desde CLI (el schema es de usuario; usá `--schemadir`):

```bash
SCHEMA_DIR="$HOME/.local/share/gnome-shell/extensions/tui-sshutle@local/schemas"
GSET=(gsettings --schemadir "$SCHEMA_DIR")
"${GSET[@]}" set org.gnome.shell.extensions.tui-sshutle api-base-url 'http://127.0.0.1:18765'
"${GSET[@]}" set org.gnome.shell.extensions.tui-sshutle project-path "<PROJECT_DIR>"
# Token: asigná desde la variable de entorno, sin echo:
if [ -n "${TUI_SSHUTLE_API_TOKEN:-}" ]; then
  "${GSET[@]}" set org.gnome.shell.extensions.tui-sshutle api-token "$TUI_SSHUTLE_API_TOKEN"
else
  "${GSET[@]}" set org.gnome.shell.extensions.tui-sshutle api-token ''
fi
```

- **Check (nunca hagas `get api-token`):**

```bash
"${GSET[@]}" get org.gnome.shell.extensions.tui-sshutle api-base-url
"${GSET[@]}" get org.gnome.shell.extensions.tui-sshutle project-path
```

Debe verse la URL y `<PROJECT_DIR>`. El usuario también puede abrir Preferencias de **TUI Sshuttle** y completar **URL base**, **Token** y **Ruta del proyecto**.

### 4.10. Contraseñas SSH (plano o vault) y unlock

Solo si hay `auth_mode` `password` o `key_password`. Preferí la UI para no dejar el secreto en el historial de shell:

- **GNOME:** panel Edit del túnel: elegir auth, almacén **plano** vs **vault** (si elige vault debe verse la advertencia de la maestra en cada arranque), campo «Contraseña SSH» (vacío = no cambiar). Si vault está bloqueado, primero DAEMON → **Desbloquear**.
- **TUI:** `./run.sh` **solo si el daemon está parado**. Menú Configuración para guardar la contraseña (pregunta plano vs vault con la advertencia). Menú **Vault SSH** para desbloquear/bloquear.

Si usás la API, no dejes el secreto en argv visible: leé de un archivo temporal `0600` y borralo después. Cuerpos reales ([docs/api.md](docs/api.md)):

```text
PUT /api/settings          {"password_storage":"plain"}  o "vault"
PUT /api/vault/storage     igual
POST /api/vault/unlock     {"master":"<MAESTRA>"}
                           si el archivo aún no existe: {"master":"<MAESTRA>","confirm":"<MAESTRA>"}
                           (también se acepta "master_confirm")
POST /api/vault/lock
PUT /api/tunnels/<TUNNEL_ID>/password   {"password":"<SECRETO>","auth_mode":"password"}
```

- Crear vault exige `master` y `confirm` iguales; maestra vacía es error. Maestra incorrecta → 403, el vault sigue bloqueado.
- Si `storage=vault` y está bloqueado, `PUT`/`DELETE` password responden **423** y el mensaje incluye `vault bloqueado`.
- Connect en ese estado marca el túnel con error `vault bloqueado` (sin esperar SSH).
- `POST /api/vault/migrate` con `{"delete_plaintext": false}` (default) importa el plano al vault **sin borrar**. No envíes `true` ni corras `python -m src.migrate_passwords --delete-plaintext` sin confirmación explícita, y nunca como “limpieza” sobre archivos que no sean de prueba.

**Check (sin secretos):**

```bash
api GET /api/vault/status
```

JSON esperado (claves): `ok`, `locked`, `exists`, `unlocked`, `storage`, `entry_count` (entero, **sin** ids). En modo `plain`, `locked` puede ser `false` aunque el archivo del vault exista. En modo `vault`, si `unlocked` no es true, no intentes guardar contraseñas ni conectar esos túneles.

```bash
api GET /api/tunnels/<TUNNEL_ID>
```

Debe incluir `auth_mode` y `has_password` (`true`/`false`, o `null` si el vault está bloqueado). Nunca vendrá la contraseña.

### 4.11. Cerrar sesión en Wayland (lo hace el usuario)

Si `XDG_SESSION_TYPE=wayland` e instalaste o reinstalaste la extensión:

1. Decile con claridad que **tiene que cerrar sesión en GNOME y volver a entrar** para que Shell cargue el JS y los schemas. Sin eso, el icono puede no aparecer o seguir una copia vieja.
2. **No** ejecutes `gnome-session-quit`, `loginctl terminate-session`, `killall -HUP gnome-shell` ni reinicies el equipo por tu cuenta.
3. Si es `x11`, pedile Alt+F2 → `r` → Enter (solo Xorg). Tampoco lo dispares vos.

Tras el relogin (cuando el usuario te avise):

```bash
gnome-extensions list --enabled | grep -x tui-sshutle@local && echo 'extension enabled'
api GET /api/health | python3 -c 'import sys,json; d=json.load(sys.stdin); assert d.get("ok") is True; print("health still ok")'
```

Si el UUID no aparece como enabled: `gnome-extensions enable tui-sshutle@local` y, si sigue ausente, tabla de troubleshooting.

### 4.12. Solo TUI (si no quiere GNOME)

No instales la extensión. Con el daemon **parado**:

```bash
./run.sh
```

- **Esperado:** arranca el contenedor efímero `tui_sshutle` (también `privileged` + `network_mode: host`) y la interfaz Textual.
- El almacén vault en la TUI vive **en ese proceso**; hay que desbloquearlo ahí. No combines con `tui_sshutle_daemon`.

---

## 5. Prueba de conexión por la API

Usá los endpoints reales. El `POST` de connect **no espera** a `connected`: responde al instante y el cliente hace polling. En el código actual (`src/api/server.py`) el status HTTP es **200** si se pudo *iniciar* (`ok: true`) y **400** si se rechaza (`ok: false`, p.ej. ya conectado, falta el padre, id inexistente). La docstring de la API menciona 202; no lo exijas: mirá `ok` y después el `status` del túnel.

Orden: si el túnel tiene `depends_on`, conectá primero el padre y esperá `connected`.

```bash
api GET /api/tunnels
api GET /api/status
```

- **Esperado:** `ok: true`. En `/api/tunnels` hay lista `tunnels` (orden: más usados primero; si nadie conectó, por `name`). Cada ítem trae `id`, `status`, `auth_mode`, `has_password`, `vault_locked`, etc. `/api/status` trae `counts`, `squid`, `password_storage` y `vault`. **No** deben aparecer secretos.

Para un `<TUNNEL_ID>` que el usuario quiera probar:

```bash
api POST /api/tunnels/<TUNNEL_ID>/connect
```

- **Esperado al iniciar:** `{"ok": true, "message": "…", "id": "<TUNNEL_ID>"}` (el texto del message puede variar).
- **Rechazo inmediato (400):** leé `message`. Ejemplos reales: túnel no encontrado, ya en estado ocupado, `Requiere que '<padre>' esté conectado primero`.
- Si el modo es vault bloqueado y el auth lleva contraseña, el arranque marca error `vault bloqueado`: desbloqueá y reintentá.

**Polling (cada 2–3 s, hasta ~60 s; no es un tight loop infinito):**

```bash
api GET /api/tunnels/<TUNNEL_ID>
```

Estados que vas a ver en `tunnel.status` (y en el ítem de `GET /api/tunnels`):

| `status` | Significado | Qué hacer |
|----------|-------------|-----------|
| `probing` | Sonda ansible ping en curso | Seguí esperando |
| `connecting` | Sonda OK o skip_probe; sshuttle/ssh arrancando | Seguí esperando |
| `slow` | El ping tardó, pero igual intenta conectar | Seguí esperando; no lo tomes como fallo |
| `connected` | **Éxito de arranque** | Pasá al criterio de ruta |
| `unreachable` | Sonda falló | Fallo. Log: `api GET /api/tunnels/<TUNNEL_ID>/log`. Troubleshooting |
| `error` | Proceso cayó o rechazo (incl. `vault bloqueado`) | Fallo. Revisá log y mensaje |
| `disconnected` | No está caído ni conectado | Si aparece justo después de connect, esperá un ciclo más; si queda, fallo |

Criterio de éxito (los dos, si el usuario dio `<PROBE_IP>`):

1. `status === "connected"` (para `type: both`, también puede interesar `reverse_status`).
2. Ruta funcionando: desde el **host**, un probe que el usuario haya definido, p.ej. `ping -c 3 -W 3 <PROBE_IP>` o `ip route get <PROBE_IP>`. Debe coincidir con un CIDR del túnel. **No inventes** `<PROBE_IP>`. Si no te dio ninguno, declará el punto 1 como éxito parcial y dejá el 2 pendiente.

Para ver por qué falló, sin volcar de más:

```bash
api GET /api/tunnels/<TUNNEL_ID>/log
```

No dejes el túnel conectado “de prueba” si el usuario no quiere: `api POST /api/tunnels/<TUNNEL_ID>/disconnect` (y confirmá antes si es un túnel de trabajo). `POST /api/tunnels/disconnect-all` corta todos.

---

## 6. Troubleshooting

| Síntoma | Causa probable | Acción |
|---------|----------------|--------|
| `Unreachable` / sonda falla, log con `Host key verification failed` o similar | Falta la huella en `config/ssh/known_hosts`. En `auth_mode: key` hay `BatchMode=yes` y no hay TTY para confirmar | Paso 4.4: `ssh-keyscan`, **confirmá la huella con el usuario**, `chmod 600`. No deshabilites `StrictHostKeyChecking` a lo loco salvo que el usuario lo pida con conocimiento |
| `Unreachable`, Permission denied (publickey) | Clave no copiada a `config/ssh/`, `IdentityFile` apunta a `~/.ssh/…` y ese archivo no está en `config/ssh/`, o la pública no está en el remoto | Verificá existencia del IdentityFile en `config/ssh/` (sin leer la privada). Pedí al usuario que instale la pública. `./copy-ssh-config.sh` solo con confirmación |
| `Unreachable` / sshuttle falla, mención a `python` o intérprete en el remoto | El remoto no tiene **Python 3** (lo usan ansible ping y sshuttle) | `ssh -o BatchMode=yes -F config/ssh/config <destino> 'python3 --version'`. El usuario debe instalar Python 3 **en el servidor**. No lo instales vos en máquinas que no te autorizó |
| HTTP **401** `token inválido o ausente` | `TUI_SSHUTLE_API_TOKEN` está set en el contenedor y el request no lleva el mismo valor (header `X-Tui-Sshuttle-Token` o `?token=`) | Igualá `.env`, entorno del daemon y preferencia **Token**. Recreá el contenedor si cambió el env (confirmá si hay túneles). No imprimas el token |
| `./daemon.sh start` dice que la API no responde, pero `docker ps` muestra `tui_sshutle_daemon` Up | El script hace curl a `/api/health` **sin** token; si hay token, health también está protegido | Verificá con `api GET /api/health`. Si 200, el daemon está bien. No lo reinicies en vano |
| HTTP **423** y mensaje `vault bloqueado` | `password_storage: vault` y el proceso no tiene la maestra en memoria (arranque, lock, o TUI distinta del daemon) | `POST /api/vault/unlock` o botón **Desbloquear** en DAEMON / menú Vault SSH. Advertí otra vez que la maestra no se persiste. No intentes “guardar la maestra en un archivo” |
| Unlock 403 | Maestra incorrecta | El vault sigue bloqueado. Pedí de nuevo la maestra; no pruebes a ciegas en bucle |
| Unlock 400 al crear vault | Falta `confirm` / `master_confirm` o no coincide, o maestra vacía | Reenviá master+confirm iguales |
| Puerto 18765 ocupado / start no levanta la API | Otro proceso o un daemon previo; o la TUI (`tui_sshutle`) está en marcha | `ss -ltnp`, `docker ps -a`. No mates procesos ajenos. Si es el daemon propio, usalo o pedí confirmación para `./daemon.sh stop` / `restart` (nunca con túneles activos sin sí). Si es la TUI, el start aborta: cerrala primero |
| Extensión que no aparece en la barra | Wayland sin relogin; UUID no enabled; GNOME ≠ 46–48; schemas sin compilar; extensión instalada en otro usuario | Pedí relogin Wayland (o Alt+F2 `r` en Xorg). `gnome-extensions list` / `enable tui-sshutle@local`. Check de `gschemas.compiled`. Confirmá `gnome-shell --version`. No instales system-wide con sudo |
| Badge rojo / «Daemon offline» en el popup | Daemon parado, URL o token mal, o Shell con prefs viejas | `./daemon.sh status` y `api GET /api/health`. Preferencias: **URL base** y **Token** alineados. Start desde el popup requiere **Ruta del proyecto** correcta |
| Start/Stop de la extensión no hace nada / error de `daemon.sh` | `project-path` vacío y el clone no está en las rutas auto-detectadas | Seteá **Ruta del proyecto** al `<PROJECT_DIR>` absoluto (paso 4.9) |
| `docker: permission denied` o start falla aunque el grupo figure | Falta relogin tras `usermod -aG docker` | Pedí cerrar sesión. `docker info` sin sudo debe funcionar |
| `glib-compile-schemas: command not found` | Falta el paquete (Ubuntu: `libglib2.0-bin`) | Confirmá e instalá. Reejecutá `./install-gnome-extension.sh` o `./reinstall.sh` |
| Primer start eterno o build error al pull | Sin Internet o no puede bajar `python:3.11-slim-bookworm` | Revisá red/DNS/proxy del host. No inventes registries. Los logs de build no deberían pegarse enteros si son enormes; citá el error final |
| Túnel `error` nada más conectar, log de password / ASKPASS | `auth_mode` con contraseña y no hay secreto, o vault bloqueado | `has_password` en el snapshot; desbloqueá vault; guardá la contraseña por UI o `PUT …/password` |
| Hijo no conecta: “Requiere que … esté conectado primero” | `depends_on` y el padre no está `connected` | Conectá el padre, esperá `connected`, después el hijo |
| TUI y daemon a la vez, comportamientos raros | Ambos gestionarían procesos/iptables; vault en memoria no se comparte | Dejá uno solo. `./daemon.sh start` ya se niega si existe `tui_sshutle` |
| `config/tunnels.yaml` quedó de root y el usuario no puede editarlo | El proceso en el contenedor corre como root; `save_config` intenta chown al UID del dir `config/`, a veces no alcanza | Con confirmación, el ajuste documentado en [docs/configuration.md](docs/configuration.md): `docker run --rm -v "$PWD/config:/config" alpine chown "$(id -u):$(id -g)" /config/tunnels.yaml /config/tunnels.yaml.bak` — no toqués `config/ssh/` |
| Prefs / dconf viejas tras reinstalar | Las keys de GSettings viven fuera del directorio de la extensión | Revisá 4.9. Desinstalación completa: `dconf reset` (sección 7), solo si el usuario quiere borrar prefs |

Más contexto: sección de troubleshooting en [docs/gnome-extension.md](docs/gnome-extension.md).

---

## 7. Actualización y desinstalación

### Actualización

1. `cd "<PROJECT_DIR>" && git status -sb`. Si hay cambios locales, no sigas a ciegas.
2. Con confirmación y árbol limpio: `git pull --ff-only origin main`. **No pushees.**
3. Verificá de nuevo el ancestro `396b1ba` si necesitás vault.
4. Si hay túneles activos, **confirmá** antes de reconstruir/reiniciar el daemon.
5. Aplicá cambios:

```bash
./reinstall.sh --all
```

Equivale a rebuild+restart del daemon (`./daemon.sh build` + `./daemon.sh restart`) y a reinstalar la extensión (copia a `~/.local/share/gnome-shell/extensions/tui-sshutle@local`, `glib-compile-schemas`, `gnome-extensions enable`). Solo extensión: `./reinstall.sh` o `./reinstall.sh --extension`. Solo imagen/API: `./reinstall.sh --daemon`.

6. En Wayland, **pedile** de nuevo cerrar sesión. En Xorg, Alt+F2 → `r`.
7. `api GET /api/health` y, si aplica, `gnome-extensions list --enabled`.

### Desinstalación

Con confirmación. **No borres** `config/tunnels.yaml` ni `config/ssh/` (son datos del usuario) salvo que él pida explícitamente borrar secretos locales.

```bash
gnome-extensions disable tui-sshutle@local
gnome-extensions uninstall tui-sshutle@local
./daemon.sh stop
```

`./daemon.sh stop` detiene y elimina el contenedor `tui_sshutle_daemon` (no borra la imagen `tui_sshutle:latest` por sí solo).

Si el directorio de la extensión quedara atrás:

```bash
rm -rf ~/.local/share/gnome-shell/extensions/tui-sshutle@local
```

En Wayland, pedile cerrar sesión para descargar el JS.

Preferencias en dconf (solo si quiere borrarlas):

```bash
dconf reset -f /org/gnome/shell/extensions/tui-sshutle/
```

Imagen Docker (opcional, confirmación): `docker image rm tui_sshutle:latest`.

No ejecutes `git clean -fdx` sobre el clone (borraría config local y `.env`).

---

## 8. Reporte final que debés entregarle al usuario

Al terminar (o al parar por un bloqueo), escribí un reporte corto en su idioma, **sin secretos, sin pegar YAML, sin huellas de más, sin tokens**. Incluí:

1. **Qué quedó instalado y dónde**
   - Ruta absoluta del clone `<PROJECT_DIR>`
   - Commit / rama (`git rev-parse --short HEAD`, `git status -sb` sin filtrar archivos de config)
   - Contenedor: `tui_sshutle_daemon` Up o parado; API `http://127.0.0.1:18765` (o la que haya)
   - Si hay token: decí “sí, guardado en `.env` (0600) y en la preferencia Token”, **nunca el valor**
   - Extensión: instalada o no; ruta `~/.local/share/gnome-shell/extensions/tui-sshutle@local`; enabled o pendiente de relogin; valores no secretos de prefs (URL, `project-path`)
   - `password_storage`: `plain` o `vault` (y si el vault quedó desbloqueado *en este momento*; recordá que al reiniciar el daemon vuelve a bloquearse)
   - Cuántos túneles se configuraron (ids si el usuario ya los conoce; no listes IPs ni `remote` si no hace falta)
2. **Verificaciones que corriste** y su resultado: health, (si aplica) un `<TUNNEL_ID>` en `connected`, ping/`ip route` a `<PROBE_IP>` o “pendiente”
3. **Qué falta que haga el usuario** (lista de acciones suyas, no tuyas), por ejemplo:
   - Cerrar sesión Wayland y volver a entrar (si aún no lo hizo)
   - Relogin por el grupo `docker`
   - Instalar su clave pública en el/los servidores
   - Confirmar huellas que hayan quedado pendientes
   - Instalar Python 3 en el remoto
   - Desbloquear el vault **en cada arranque del daemon** (si eligió vault)
   - Dar un `<PROBE_IP>` para terminar la prueba de ruta
   - Completar Preferencias si no se pudieron escribir
4. **Decisiones que no tomaste** por falta de confirmación (sudo, stop de túneles, borrar plano, sobrescribir config)
5. **Inconsistencias o límites** que hayas visto (p.ej. `daemon.sh` health sin token) y cómo los sorteaste

Si algo no se pudo instalar, decilo al inicio del reporte y no finjas éxito.

---

## Apéndice: inventario de nombres reales (no los cambies)

| Cosa | Valor literal |
|------|----------------|
| Repo | `https://github.com/ghormazabal/tui_sshutle.git` |
| Commit mínimo (vault) | `396b1ba6171f2885216c55ed07a55572d974a6db` |
| Scripts | `./daemon.sh` start / stop / restart / status / logs / build, `./run.sh`, `./install-gnome-extension.sh`, `./reinstall.sh` (`--extension`, `--daemon`, `--all`), `./copy-ssh-config.sh` |
| Contenedores | `tui_sshutle_daemon` (profile `daemon`), `tui_sshutle` (TUI) |
| Imagen | `tui_sshutle:latest` (Dockerfile: `python:3.11-slim-bookworm`) |
| API default | `http://127.0.0.1:18765` |
| Health | `GET /api/health` |
| Snapshot | `GET /api/tunnels`, `GET /api/status` |
| Connect | `POST /api/tunnels/{id}/connect` (async; HTTP 200/400) |
| Disconnect | `POST /api/tunnels/{id}/disconnect`, `POST /api/tunnels/disconnect-all` |
| Password | `PUT`/`POST`/`DELETE /api/tunnels/{id}/password` |
| Vault | `GET /api/vault/status`, `POST /api/vault/unlock` / `lock` / `rekey` / `migrate`, `PUT /api/settings` o `PUT /api/vault/storage` |
| Header token | `X-Tui-Sshuttle-Token` / env `TUI_SSHUTLE_API_TOKEN` |
| UUID extensión | `tui-sshutle@local` |
| Schema | `org.gnome.shell.extensions.tui-sshutle` (path `/org/gnome/shell/extensions/tui-sshutle/`) |
| Prefs | `api-base-url`, `api-token`, `project-path`, `refresh-seconds`, `panel-width` |
| YAML | `config/tunnels.yaml` (desde `config/tunnels.yaml.example`), `password_storage: plain` o `vault` |
| SSH local | `config/ssh/` (gitignored; example en `config/ssh.example/`) |
| Secretos plano / vault | `config/ssh/passwords/<id>`, `config/ssh/passwords.vault` |
| Migración CLI | `python -m src.migrate_passwords` (flag explícito `--delete-plaintext`) |
