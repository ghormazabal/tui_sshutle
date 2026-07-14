# Documentación — TUI Sshuttle

Índice de la documentación del proyecto. El [README raíz](../README.md) cubre
el arranque rápido; aquí está el detalle operativo y de diseño.

| Documento | Contenido |
|-----------|-----------|
| [architecture.md](architecture.md) | Componentes, modos TUI/daemon, flujo de procesos |
| [configuration.md](configuration.md) | `tunnels.yaml`, SSH, variables de entorno, GSettings |
| [tui.md](tui.md) | Interfaz Textual: pantallas y atajos |
| [daemon.md](daemon.md) | Contenedor headless, `daemon.sh`, ciclo de vida |
| [api.md](api.md) | Contrato REST de la API local |
| [gnome-extension.md](gnome-extension.md) | Extensión de barra: instalación, UI, reinstalación |
| [security.md](security.md) | Qué no publicar en un repo público |

## Dos formas de uso

```
┌─────────────────────┐     ┌──────────────────────────────────────┐
│  ./run.sh           │     │  ./daemon.sh start                   │
│  (TUI + TTY)        │     │  + ./install-gnome-extension.sh      │
│                     │     │  (API + panel GNOME)                 │
└─────────────────────┘     └──────────────────────────────────────┘
         │                                    │
         └────────── TunnelService ───────────┘
                      │
              TunnelManager / Squid
```

**No** ejecutes TUI y daemon a la vez sobre los mismos túneles: ambos
gestionarían procesos e iptables por separado.

## Flujo recomendado en escritorio GNOME

1. `./copy-ssh-config.sh` y `cp config/tunnels.yaml.example config/tunnels.yaml`
2. Editar `config/tunnels.yaml` con tus hosts (archivo gitignored)
3. `./daemon.sh start`
4. `./install-gnome-extension.sh` (o `./reinstall.sh` tras cambios)
5. Preferencias de la extensión: **Ruta del proyecto** (o deja que auto-detecte)
6. Recargar GNOME Shell (Wayland: cerrar sesión; Xorg: Alt+F2 → `r`)

Desde la extensión puedes **Start/Stop** del daemon, conectar túneles y
**editar** definiciones (panel izquierdo → Guardar escribe `tunnels.yaml`).
