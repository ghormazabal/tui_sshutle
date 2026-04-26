# TUI Sshuttle

Terminal UI para gestionar conexiones [sshuttle](https://github.com/sshuttle/sshuttle) desde el host hacia servidores remotos, ejecutándose en un contenedor Docker ligero.

## Características

- **Interfaz TUI** basada en [Textual](https://textual.textualize.io/)
- **Conexiones múltiples simultáneas** — conecta/desconecta túneles de forma independiente
- **Tráfico en tiempo real** — sparkline por conexión (historial de 60 s), leyendo el árbol de procesos completo (`/proc/PID/io`) incluyendo los subprocesos SSH
- **Configuración vía YAML** (`config/tunnels.yaml`) o desde el menú de la propia TUI
- **Contenedor aislado** — sin instalar sshuttle ni dependencias Python en el host
- **SSH transparente** — monta `~/.ssh` y resuelve los `Include` y symlinks del config de SSH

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
│   └── tunnels.yaml          # Definición de túneles (editable)
├── src/
│   ├── main.py               # Entry point
│   ├── core/
│   │   ├── config_manager.py # Carga/guarda tunnels.yaml
│   │   └── tunnel_manager.py # Gestión de procesos sshuttle + monitoreo de tráfico
│   └── ui/
│       └── screens/
│           ├── splash_screen.py
│           ├── main_menu_screen.py
│           ├── connect_screen.py    # Lista de túneles + conectar/desconectar
│           ├── active_screen.py     # Conexiones activas + sparklines de tráfico
│           ├── config_screen.py     # CRUD de túneles
│           ├── tunnel_edit_screen.py
│           └── log_screen.py        # Salida del proceso sshuttle
├── Dockerfile
├── docker-compose.yaml
├── entrypoint.sh             # Copia ~/.ssh, resuelve symlinks, configura known_hosts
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

### Opción A — Editar `config/tunnels.yaml` directamente

```yaml
tunnels:
  - id: mi_tunel
    name: MiTunel
    description: Descripción opcional
    remote: mi-host-ssh      # alias de ~/.ssh/config o user@host
    networks:
      - 10.10.0.0/24
      - 192.168.5.0/24
```

### Opción B — Desde la TUI

Menú principal → **Configuración** → permite añadir, editar y eliminar túneles. Los cambios se guardan en `config/tunnels.yaml` (crea un `.bak` automáticamente antes de sobreescribir).

## Navegación en la TUI

### Pantalla principal de conexiones

| Tecla | Acción |
|-------|--------|
| `↑ / ↓` | Moverse por la lista |
| `Enter` | Conectar / desconectar el túnel seleccionado |
| `/` | Buscar por nombre |
| `Esc` | Volver al menú |

### Conexiones activas (con gráfico de tráfico)

| Tecla | Acción |
|-------|--------|
| `D` | Desconectar el túnel seleccionado |
| `X` | Desconectar todos los túneles |
| `L` | Ver log del proceso sshuttle |
| `Esc` | Volver al menú |

## Volúmenes Docker

| Volumen host | Ruta en contenedor | Notas |
|--------------|--------------------|-------|
| `./config` | `/app/config` | Persistencia de túneles y SSH config |
| `./config/ssh` | `/root/.ssh` | Solo lectura; se copia a `/tmp/ssh_copy/` en el arranque |

> `config/ssh/` está en `.gitignore`. Usa `./copy-ssh-config.sh` para popularlo desde tu `~/.ssh` local.

## Cómo funciona el monitoreo de tráfico

sshuttle delega la encriptación y el I/O de red a un subproceso `ssh`. Para medir el tráfico real, se suma `rchar + wchar` de `/proc/PID/io` del proceso sshuttle **y todos sus descendientes** (árbol completo). El muestreo ocurre cada segundo en un hilo daemon y se mantiene un historial de 60 muestras por túnel, que se muestra como sparkline en la pantalla de conexiones activas.

## Dependencias Python

```
textual>=0.59.0
PyYAML>=6.0.1
sshuttle>=1.1.0
```

Todas se instalan dentro del contenedor. No se instala nada en el host.

## Licencia

MIT
