# Seguridad y datos sensibles

Este repositorio está pensado para ser **público**. Todo lo que se suba a git
debe ser genérico y reproducible por cualquier usuario.

## Qué NO debe versionarse

| Elemento | Motivo | Protección |
|----------|--------|------------|
| `config/tunnels.yaml` | Hosts, subredes y alias reales del operador | `.gitignore` |
| `config/tunnels.yaml.bak` | Copia de seguridad del YAML anterior | `.gitignore` |
| `config/ssh/` | Claves privadas, `known_hosts`, config SSH real | `.gitignore` |
| Tokens / contraseñas | Autenticación de la API u otros servicios | Variables de entorno, nunca en git |
| Rutas absolutas personales | `/home/USUARIO/...` | Preferencias locales de la extensión |

Usar siempre las plantillas:

- `config/tunnels.yaml.example` → copiar a `config/tunnels.yaml`
- `config/ssh.example/` → referencia; poblar con `./copy-ssh-config.sh`

## Comprobar antes de un push

```bash
# ¿Algo sensible rastreado por error?
git status
git check-ignore -v config/tunnels.yaml config/ssh

# Buscar patrones típicos en lo que se va a publicar
git diff --cached
```

Si `tunnels.yaml` o `config/ssh/` aparecen como “nuevos archivos” en `git status`,
**no los añadas**. Revisa `.gitignore`.

## API local

La API del daemon escucha por defecto en `127.0.0.1:18765` (solo loopback).
En un equipo compartido se recomienda:

```bash
export TUI_SSHUTLE_API_TOKEN='un-secreto-largo'
./daemon.sh restart
```

Y el mismo valor en Preferencias de la extensión GNOME → Token.

La edición de túneles desde la extensión (`PUT /api/tunnels/{id}`) escribe
`config/tunnels.yaml` (gitignored). No subas ese archivo al remoto.

## Privilegio del contenedor

El contenedor corre con `privileged: true` y `network_mode: host` porque
sshuttle modifica iptables/routing del host. Eso es un riesgo aceptado del
diseño: solo ejecútalo en máquinas de confianza y mantén la imagen/repo
actualizados.

## Extensión GNOME: `project-path`

La clave GSettings `project-path` debe apuntar a la copia local del repo
(donde está `daemon.sh`). **No** hardcodees tu ruta de usuario en el código
versionado; configúrala en Preferencias tras instalar.
