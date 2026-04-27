# TUI Sshuttle

Terminal UI para gestionar conexiones [sshuttle](https://github.com/sshuttle/sshuttle) y túneles SSH inversos desde el host hacia servidores remotos, ejecutándose en un contenedor Docker ligero.

## Características

- **Interfaz TUI** basada en [Textual](https://textual.textualize.io/)
- **Conexiones múltiples simultáneas** — conecta/desconecta túneles de forma independiente
- **Tres tipos de túnel** por entrada:
  - `sshuttle` — enruta subredes remotas al host local via VPN transparente
  - `reverse` — túnel SSH inverso (`ssh -R`) que da acceso a internet al servidor remoto vía Squid
  - `both` — ambos a la vez, con gráficos de tráfico independientes
- **Tráfico en tiempo real** — sparkline por proceso (historial de 60 s), leyendo el árbol completo de procesos (`/proc/PID/io`)
- **Squid automático** — para túneles `reverse` o `both` con `squid: true`, gestiona el ciclo de vida del contenedor Squid antes de conectar
- **Configuración vía YAML** (`config/tunnels.yaml`) o desde el menú de la propia TUI con búsqueda integrada
- **Contenedor aislado** — sin instalar sshuttle ni dependencias Python en el host
- **SSH transparente** — monta `config/ssh/` y resuelve los `Include` y symlinks del config de SSH

## Requisitos del host

| Requisito | Detalle |
|-----------|---------|
| Docker >= 24 | Con `docker compose` (plugin) |
| Acceso a `~/.ssh` | Claves y configuración SSH del usuario |
| `network_mode: host` | El contenedor necesita modificar el stack de red del host |
| `privileged: true` | sshuttle necesita manipular reglas de iptables |

## Estructura del proyecto

```
tui_sshutle/
├── config/
│   ├── tunnels.yaml          # Definición de túneles (editable, en .gitignore)
│   ├── tunnels.yaml.example  # Plantilla con ejemplos de los tres tipos
│   └── ssh.example/          # Ejemplo de config SSH (sin claves reales)
├── src/
│   ├── main.py               # Entry point
│   ├── core/
│   │   ├── config_manager.py # Carga/guarda tunnels.yaml
│   │   ├── tunnel_manager.py # Gestión de procesos sshuttle/ssh + tráfico
│   │   └── docker_manager.py # Ciclo de vida del contenedor Squid
│   └── ui/
│       └── screens/
│           ├── splash_screen.py
│           ├── main_menu_screen.py
│           ├── connect_screen.py     # Lista de túneles + conectar/desconectar
│           ├── active_screen.py      # Conexiones activas + sparklines de tráfico
│           ├── config_screen.py      # CRUD de túneles con búsqueda
│           ├── tunnel_edit_screen.py # Formulario add/edit (sshuttle / reverse / both)
│           └── log_screen.py         # Salida del proceso
├── Dockerfile
├── docker-compose.yaml
├── entrypoint.sh             # Copia config/ssh/, resuelve symlinks, known_hosts
├── copy-ssh-config.sh        # Copia ~/.ssh → config/ssh/ con symlinks resueltos
├── requirements.txt
└── run.sh                    # Build + run en una sola línea
```

## Primera ejecución

**1. Copia tu configuración SSH al proyecto** (se resuelven symlinks automáticamente):

```bash
./copy-ssh-config.sh
```

Esto copia `~/.ssh` → `config/ssh/` con todos los symlinks resueltos. La carpeta está en `.gitignore` — tus claves nunca se subirán al repositorio.

Puedes revisar `config/ssh.example/` como referencia del formato esperado.

**2. Copia el ejemplo de túneles y ajústalo**:

```bash
cp config/tunnels.yaml.example config/tunnels.yaml
```

**3. Lanza la TUI**:

```bash
./run.sh
```

Esto construye la imagen (si no existe o hay cambios) y lanza la TUI.

## Configurar túneles

### Tipos de túnel

| Tipo | Descripción | Proceso lanzado |
|------|-------------|-----------------|
| `sshuttle` | Enruta subredes remotas al host via VPN transparente | `sshuttle` |
| `reverse` | Proxy inverso: da internet al servidor remoto vía Squid | `ssh -N -R port:localhost:port` |
| `both` | Ambos simultáneamente, con sparklines independientes | `sshuttle` + `ssh -R` |

### Opción A — Editar `config/tunnels.yaml` directamente

```yaml
squid:
  name: squid
  image: ubuntu/squid
  port: 3128
  dns: ""                  # DNS opcional para el contenedor Squid

tunnels:
  # Tipo sshuttle
  - id: mi-servidor
    type: sshuttle
    name: MI-SERVIDOR
    description: Servidor de producción
    remote: bastion          # alias de config/ssh/config o user@host
    networks:
      - 10.10.0.0/24
      - 192.168.5.0/24

  # Tipo reverse (proxy inverso via Squid)
  - id: mi-servidor-proxy
    type: reverse
    name: MI-SRV-PRX
    remote: bastion
    local_port: 3128
    remote_port: 3128
    squid: true              # gestiona el contenedor Squid automáticamente

  # Tipo both (sshuttle + reverse en paralelo)
  - id: mi-servidor-completo
    type: both
    name: MI-SRV-ALL
    remote: bastion
    networks:
      - 10.10.0.0/24
    local_port: 3128
    remote_port: 3128
    squid: true
```

### Opción B — Desde la TUI

Menú principal → **Configuración** → permite añadir, editar y eliminar túneles. El formulario muestra dos secciones independientes (sshuttle y reverse), activables con switches. Los cambios se guardan en `config/tunnels.yaml` (crea un `.bak` automáticamente antes de sobrescribir).

## Navegación en la TUI

### Pantalla principal de conexiones

| Tecla | Acción |
|-------|--------|
| `↑ / ↓` | Moverse por la lista |
| `Enter` | Conectar / desconectar el túnel seleccionado |
| `/` | Buscar por nombre |
| `Esc` | Volver al menú |

### Conexiones activas (con gráficos de tráfico)

| Tecla | Acción |
|-------|--------|
| `D` | Desconectar el túnel seleccionado |
| `X` | Desconectar todos los túneles |
| `L` | Ver log del proceso |
| `Esc` | Volver al menú |

Los túneles de tipo `both` muestran **dos filas** con sparklines independientes: azul para sshuttle y naranja para el proxy inverso.

### Configuración de túneles

| Tecla | Acción |
|-------|--------|
| `↑ / ↓` | Moverse por la lista |
| `/` | Filtrar por nombre |
| `N` | Nuevo túnel |
| `E` / `Enter` | Editar túnel seleccionado |
| `Delete` | Eliminar túnel seleccionado |
| `Esc` | Volver al menú |

## Volúmenes Docker

| Volumen host | Ruta en contenedor | Notas |
|--------------|--------------------|-------|
| `./config` | `/app/config` | Persistencia de túneles y SSH config |
| `./config/ssh` | `/root/.ssh` | Solo lectura; se copia a `/tmp/ssh_copy/` en el arranque |
| `/var/run/docker.sock` | `/var/run/docker.sock` | Permite gestionar el contenedor Squid desde dentro |

> `config/ssh/` está en `.gitignore`. Usa `./copy-ssh-config.sh` para popularlo desde tu `~/.ssh` local.

## Cómo funciona el monitoreo de tráfico

sshuttle delega la encriptación y el I/O de red a un subproceso `ssh`. Para medir el tráfico real, se suma `rchar + wchar` de `/proc/PID/io` del proceso raíz **y todos sus descendientes** (árbol completo). El muestreo ocurre cada segundo en un hilo daemon y se mantiene un historial de 60 muestras por proceso, mostrado como sparkline en la pantalla de conexiones activas.

Para túneles `both`, cada proceso (sshuttle y `ssh -R`) tiene su propia deque de historial y su propio sparkline independiente.

## Verificación de alcanzabilidad antes de conectar

Antes de lanzar sshuttle o ssh -R, la TUI ejecuta un **ansible ping** contra el host remoto para validar que es alcanzable. Esto evita que un túnel quede en estado "conectando" cuando la VPN o la red no están disponibles.

### Estados del ciclo de conexión

| Estado | Badge | Descripción |
|--------|-------|-------------|
| `verificando...` | `⋮ verificando...` cian | Probe ansible en curso |
| `⚡ LENTO` | fondo amarillo | Probe exitoso pero > 10 s — conecta igual con aviso |
| `✗ INACCESIBLE` | fondo rojo | Probe fallido — no se intenta conexión |
| `conectando...` | amarillo | Probe OK — sshuttle/ssh arrancando |
| `conectado` | verde | Túnel activo |
| `error` | rojo | Proceso caído |

### Flujo

```
Enter  →  [verificando]  →  ansible ping  →  ¿resultado?
                                               ├─ OK < 10 s  →  [conectando]  →  [conectado]
                                               ├─ OK ≥ 10 s  →  [⚡ LENTO]  →  [conectando]  →  [conectado]
                                               └─ Fallo       →  [✗ INACCESIBLE]  (Enter reintenta)
```

**Notificaciones toast automáticas** al detectar transiciones:
- `INACCESIBLE` → alerta roja con sugerencia de verificar VPN/red
- `LENTO` → warning con la latencia medida
- Caída estando conectado → "conexión perdida"

Requiere `ansible-core` instalado en el contenedor (incluido en `requirements.txt`).

## Detección de caídas de túnel

Cuando la VPN o la conexión de red cae, SSH puede quedar colgado indefinidamente sin emitir output ni terminar, impidiendo detectar el estado real del túnel.

La TUI resuelve esto mediante dos mecanismos combinados:

**1. SSH keepalive obligatorio** — sshuttle siempre arranca SSH con:
```
-o ServerAliveInterval=10 -o ServerAliveCountMax=3
```
Después de ~30 s sin respuesta del servidor, SSH termina por sí mismo, lo que a su vez termina el proceso sshuttle.

**2. Watchdog en el hilo de tráfico** — cada segundo se llama `proc.poll()` sobre cada túnel activo. En cuanto el proceso termina, el estado se actualiza a `error` o `disconnected` inmediatamente, sin esperar output.

**3. Marcadores de desconexión en stdout** — si sshuttle emite señales como `c : disconnected`, `connection reset by peer` o `broken pipe` antes de morir, también se capturan y el estado se actualiza al instante.

El tiempo máximo de detección de caída es de aproximadamente **30 segundos** tras perder la conectividad.

## Gestión de Squid

Para túneles de tipo `reverse` o `both` con `squid: true`, la TUI:

1. Verifica si el contenedor Squid está corriendo antes de conectar
2. Si no existe, lo crea automáticamente con la imagen y parámetros de la sección `squid:` del YAML
3. Si está parado, lo inicia
4. Si ya está corriendo, no hace nada

Requiere que `/var/run/docker.sock` esté montado (ver `docker-compose.yaml`).

## Dependencias Python

```
textual>=0.59.0
PyYAML>=6.0.1
sshuttle>=1.1.0
docker>=7.0.0
ansible-core>=2.15
```

Todas se instalan dentro del contenedor. No se instala nada en el host.

## Licencia

MIT
