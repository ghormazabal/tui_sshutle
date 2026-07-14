# Extensión GNOME Shell

UUID: `tui-sshutle@local`  
Compatible: GNOME Shell **46+** (ES modules)

## Qué hace

Panel emergente desde la barra superior que controla el **daemon** Docker
(no ejecuta sshuttle en el host). Habla con `http://127.0.0.1:18765`.

### Layout

```
┌─ Edit (izq., opcional ~340px) ─┬─ Columna principal ─────────────┐
│ EDIT · NOMBRE                  │ TUI Sshuttle / daemon status    │
│ campos + networks verticales   │ Start / Stop                    │
│ Guardar / Cancelar / Cerrar    │ Lista + búsqueda + paginación  │
│                                │ DETAIL / LOG                    │
└────────────────────────────────┴─────────────────────────────────┘
```

- **Edit** abre un panel **a la izquierda** (no alarga el menú hacia abajo).
- Al **Guardar**, **Cancelar**, **Cerrar** o cerrar el menú del top bar,
  el panel lateral se oculta y el ancho vuelve al normal.

### Controles

| Zona | Acciones |
|------|----------|
| Daemon | ▶ Start / ■ Stop (ejecutan `./daemon.sh`) |
| Túneles | Disconnect all, Refresh |
| Lista | Buscador, filtros, 5 por página, Ant/Sig |
| Por fila | **Edit**, **Log**, badge Offline/Connected (toggle) |
| Edit | name, description, remote, type, networks (1 CIDR/fila), puertos, Squid, depends_on |
| Log | Sparklines + últimas líneas sanitizadas |

## Instalación

```bash
./daemon.sh start
./install-gnome-extension.sh
# si hace falta:
gnome-extensions enable tui-sshutle@local
```

### Preferencias

| Clave | Uso |
|-------|-----|
| URL base | Default `http://127.0.0.1:18765` |
| Token | Si usas `TUI_SSHUTLE_API_TOKEN` |
| Ruta del proyecto | Carpeta del clone (donde está `daemon.sh`) |
| Refresco / Ancho | Polling y ancho de la columna principal |

Si **Ruta del proyecto** está vacía, la extensión **auto-detecta** rutas
típicas bajo `$HOME` (`Github/tui_sshutle`, `Projects/…`, etc.) y la guarda
en GSettings la primera vez que funciona.

En **Wayland**: cerrar sesión tras instalar/actualizar.  
En **Xorg**: Alt+F2 → `r`.

## Reinstalación tras cambios

```bash
./reinstall.sh              # solo extensión
./reinstall.sh --daemon     # solo imagen/contenedor
./reinstall.sh --all        # ambos
```

## Start / Stop desde el panel

`daemonControl.js`:

1. Resuelve `project-path` (preferencia o auto-detect).
2. Lanza `/bin/bash daemon.sh <cmd>` con **cwd** = repo y **PATH** enriquecido
   (`/usr/bin`…), porque GNOME Shell suele tener un PATH mínimo.
3. Tras `start`/`restart`, hace polling de `GET /api/health` hasta ~45 s.
4. Si falla, el mensaje de error se mantiene visible unos segundos (el refresh
   periódico ya no lo tapa de inmediato con «conexión rehusada»).

`daemon.sh start` también espera a que `/api/health` responda antes de salir 0.

## Edición de túneles (Edit)

1. Clic en **Edit** en una fila.
2. Panel izquierdo con el formulario.
3. **Networks**: lista **vertical** (una CIDR por fila), botones **×** y
   **+ Añadir red**.
4. **Guardar** → `PUT /api/tunnels/{id}` → reescribe `config/tunnels.yaml`
   (con `.bak`) y restaura el UID/GID del directorio `config/` para que el
   IDE del host pueda seguir editando el archivo.
5. El `id` del túnel **no** se puede cambiar desde la UI.

## Estructura del código

```
gnome-extension/tui-sshutle@local/
├── metadata.json
├── extension.js          # layout horizontal edit|main, timers, Start/Stop
├── apiClient.js          # Soup → GET/POST/PUT
├── daemonControl.js      # resolve path, spawn daemon.sh, waitForApi
├── prefs.js
├── stylesheet.css
├── schemas/…gschema.xml
└── panels/
    ├── HeaderPanel.js
    ├── TunnelsPanel.js   # búsqueda, filtros, paginación, Edit/Log
    ├── EditPanel.js      # formulario lateral
    └── TrafficPanel.js   # sparklines + log
```

## Solución de problemas

| Síntoma | Comprobación |
|---------|--------------|
| Badge rojo / daemon offline | `./daemon.sh status` y `curl …/api/health` |
| Start no levanta el contenedor | Preferencias → **Ruta del proyecto**; o deja que auto-detecte `~/Github/tui_sshutle`. Mira el mensaje bajo las acciones (ya no se borra al instante). |
| Conexión rehusada | Contenedor parado: ▶ Start o `./daemon.sh start` |
| Extensión no aparece | `ls ~/.local/share/gnome-shell/extensions/tui-sshutle@local` + recarga Shell |
| 401 Unauthorized | Alinear token en prefs y `TUI_SSHUTLE_API_TOKEN` |
| Connect no hace nada | `./daemon.sh logs` (probe, SSH, Squid) |
| No puedo editar `tunnels.yaml` en el IDE | Quedó root: `docker run --rm -v "$PWD/config:/config" alpine chown $(id -u):$(id -g) /config/tunnels.yaml` (al guardar vía API/TUI ya se corrige solo) |
| UI antigua | `./reinstall.sh` y recargar GNOME Shell |
| Conflicto de red | No tengas `./run.sh` (TUI) abierto a la vez |
