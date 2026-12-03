#!/bin/bash
# entrypoint.sh — Preparación SSH + arranque de la app (TUI o daemon).
#
# El volumen config/ssh se monta en /root/.ssh:ro. SSH exige que los archivos
# de claves/config pertenezcan al usuario que corre ssh y no sean world-readable.
# Por eso copiamos todo a /tmp/ssh_copy (escribible), arreglamos Include/known_hosts
# y exportamos SSH_CONFIG_FILE para sshuttle/ssh/ansible.
#
# Tras la preparación: exec python -m src.main "$@"
#   sin args / tui  → interfaz Textual (requiere TTY)
#   daemon          → API HTTP headless (extensión GNOME)
#
# Copia ~/.ssh con permisos correctos y resuelve symlinks de config.d/
# El mount :ro preserva el uid del host; SSH rechaza archivos si no es el owner.
if [ -d /root/.ssh ]; then
    mkdir -p /tmp/ssh_copy/config.d

    # Copiar archivos directos (no symlinks)
    find /root/.ssh -maxdepth 1 -not -type l -not -name config.d | tail -n +2 | xargs -I{} cp {} /tmp/ssh_copy/ 2>/dev/null || true

    # Desreferenciar symlinks de config.d copiando el archivo destino
    for f in /root/.ssh/config.d/*; do
        [ -e "$f" ] && cp "$(readlink -f "$f")" "/tmp/ssh_copy/config.d/$(basename "$f")" 2>/dev/null || true
    done

    chown -R root:root /tmp/ssh_copy
    find /tmp/ssh_copy -type d -exec chmod 700 {} \;
    find /tmp/ssh_copy -type f -exec chmod 600 {} \;

    # Forzar rutas absolutas en Include
    sed -i 's@Include config.d/@Include /tmp/ssh_copy/config.d/@g'  /tmp/ssh_copy/config 2>/dev/null || true
    sed -i 's@Include ~/.ssh/@Include /tmp/ssh_copy/@g'             /tmp/ssh_copy/config 2>/dev/null || true

    # Redirigir UserKnownHostsFile a rutas escribibles en /tmp
    find /tmp/ssh_copy -type f | xargs sed -i \
        -e 's@UserKnownHostsFile ~/.ssh/@UserKnownHostsFile /tmp/ssh_copy/@g' \
        -e 's@UserKnownHostsFile /root/.ssh/@UserKnownHostsFile /tmp/ssh_copy/@g' \
        -e 's@userknownhostsfile /root/.ssh/@userknownhostsfile /tmp/ssh_copy/@g' \
        2>/dev/null || true

    # Añadir UserKnownHostsFile global al inicio del config para que SSH no
    # intente escribir en /root/.ssh/known_hosts (mount :ro)
    if ! grep -qi 'UserKnownHostsFile' /tmp/ssh_copy/config 2>/dev/null; then
        sed -i '1s@^@UserKnownHostsFile /tmp/ssh_copy/known_hosts\n\n@' /tmp/ssh_copy/config
    fi
    # Crear known_hosts escribible si no existe aún
    touch /tmp/ssh_copy/known_hosts && chmod 600 /tmp/ssh_copy/known_hosts

    # Snapshot de passwords/ al arranque (el find de arriba no copia directorios).
    # Fuente canónica persistente: /app/config/ssh/passwords (bind mount rw).
    # /tmp/ssh_copy es solo la copia de start; archivos nuevos se leen del bind.
    for src in /root/.ssh/passwords /app/config/ssh/passwords; do
        if [ -d "$src" ]; then
            mkdir -p /tmp/ssh_copy/passwords
            cp -a "$src"/. /tmp/ssh_copy/passwords/ 2>/dev/null || true
            chmod 700 /tmp/ssh_copy/passwords
            find /tmp/ssh_copy/passwords -type f -exec chmod 600 {} \;
            break
        fi
    done

    export SSH_CONFIG_FILE=/tmp/ssh_copy/config
fi

# Wrapper ASKPASS: el daemon no tiene TTY. Un Host con password quedaría
# unreachable con BatchMode=yes. Se instala siempre: las contraseñas pueden
# crearse en el bind mount después del start.
mkdir -p /tmp/ssh_wrapper
if [ -f /app/scripts/ssh-askpass.sh ]; then
    cp /app/scripts/ssh-askpass.sh /tmp/ssh_wrapper/askpass
else
    cat > /tmp/ssh_wrapper/askpass << 'EOF'
#!/bin/sh
cat "${SSH_ASKPASS_PASSWORD_FILE:?}"
EOF
fi
if [ -f /app/scripts/ssh-wrapper.sh ]; then
    cp /app/scripts/ssh-wrapper.sh /tmp/ssh_wrapper/ssh
else
    cat > /tmp/ssh_wrapper/ssh << 'EOF'
#!/bin/bash
exec /usr/bin/ssh "$@"
EOF
fi
chmod 700 /tmp/ssh_wrapper/askpass /tmp/ssh_wrapper/ssh
export PATH="/tmp/ssh_wrapper:${PATH}"
export SSH_EXECUTABLE=/tmp/ssh_wrapper/ssh
export ANSIBLE_SSH_EXECUTABLE=/tmp/ssh_wrapper/ssh

exec python -m src.main "$@"
