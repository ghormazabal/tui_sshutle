# Extensión GNOME Shell

UUID: `tui-sshutle@local`  
Compatible: GNOME Shell **46+** (ES modules)

## Qué hace

- Icono en la barra superior
- Badge de color según estado agregado
- Panel con:
  - **Start / Stop daemon** (ejecuta `./daemon.sh` vía `project-path`)
  - Disconnect all / Refresh
  - **Buscador** (nombre, host, id, descripción, tipo)
  - Filtros: Todos / Connected / In progress / Down
  - Lista paginada (**5 túneles por página**)
  - Botón **Log** por túnel + badge Offline/Connected (toggle)
  - Sparklines y extracto de log sanitizado

No ejecuta sshuttle en el host: habla con la API del contenedor daemon.

## Instalación

```bash
./daemon.sh start
./install-gnome-extension.sh
# si hace falta:
gnome-extensions enable tui-sshutle@local
```

Luego, en Preferencias de la extensión:

1. **URL base** — `http://127.0.0.1:18765` (o la que uses)
2. **Token** — si definiste `TUI_SSHUTLE_API_TOKEN`
3. **Ruta del proyecto** — ruta absoluta al clone (carpeta con `daemon.sh`)

En **Wayland** suele hacer falta cerrar sesión tras la primera instalación.
En **Xorg**: Alt+F2 → `r`.

## Reinstalación tras cambios

```bash
./reinstall.sh              # solo extensión
./reinstall.sh --daemon     # solo imagen/contenedor
./reinstall.sh --all        # ambos
```

## Estructura del código

```
gnome-extension/tui-sshutle@local/
├── metadata.json
├── extension.js          # PanelMenu + timers
├── apiClient.js          # Soup → API REST
├── daemonControl.js      # Gio.Subprocess → daemon.sh
├── prefs.js
├── stylesheet.css
├── schemas/…gschema.xml
└── panels/
    ├── HeaderPanel.js    # Start/Stop, disconnect all
    ├── TunnelsPanel.js   # búsqueda, filtros, paginación
    └── TrafficPanel.js   # sparklines + log
```

## Solución de problemas

| Síntoma | Comprobación |
|---------|--------------|
| Badge rojo / daemon offline | `./daemon.sh status` y `curl …/api/health` |
| Start/Stop fallan | Preferencias → **Ruta del proyecto** correcta y `daemon.sh` ejecutable |
| Extensión no aparece | `ls ~/.local/share/gnome-shell/extensions/tui-sshutle@local` + recarga Shell |
| 401 Unauthorized | Alinear token en prefs y `TUI_SSHUTLE_API_TOKEN` |
| Connect no hace nada | `./daemon.sh logs` (probe, SSH, Squid) |
| UI antigua | `./reinstall.sh` y recargar GNOME Shell |
| Conflicto de red | No tengas `./run.sh` (TUI) abierto a la vez |
