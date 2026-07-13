# Interfaz TUI (Textual)

## Arranque

```bash
./copy-ssh-config.sh   # si aún no copiaste SSH
./run.sh               # build + docker compose run --rm
```

Requisitos: Docker, TTY, `config/tunnels.yaml` y `config/ssh/`.

No uses `./run.sh` mientras el daemon (`tui_sshutle_daemon`) esté activo con
los mismos túneles.

## Pantallas

| Pantalla | Archivo | Función |
|----------|---------|---------|
| Splash | `splash_screen.py` | Bienvenida / build info |
| Menú | `main_menu_screen.py` | Navegación |
| Conectar | `connect_screen.py` | Lista + toggle (`TunnelService`) |
| Activas | `active_screen.py` | Sparklines de tráfico |
| Config | `config_screen.py` | CRUD YAML |
| Edición | `tunnel_edit_screen.py` | Formulario add/edit |
| Log | `log_screen.py` | Salida del proceso |

## Atajos (conectar)

| Tecla | Acción |
|-------|--------|
| Enter | Conectar / desconectar (toggle) |
| A | Conectar visibles (respeta `depends_on`) |
| X | Desconectar todos |
| L | Ver log |
| Esc | Volver |
| `/` o campo de búsqueda | Filtrar lista |

Los estados visuales (`probing`, `slow`, `unreachable`, …) reflejan
`TunnelManager` y son los mismos que expone la API al panel GNOME.

## Configuración desde la TUI

Menú → Configuración: alta/edición/borrado de túneles. Los cambios se
guardan en `config/tunnels.yaml` (se crea `.bak` antes de sobrescribir).
Ese archivo **no** se versiona; ver [security.md](security.md).
