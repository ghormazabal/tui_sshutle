#!/usr/bin/env bash
# copy-ssh-config.sh
# Copia tu configuración SSH local a config/ssh/ resolviendo symlinks.
# Ejecuta esto una vez antes del primer ./run.sh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="$SCRIPT_DIR/config/ssh"

if [ ! -d "$HOME/.ssh" ]; then
    echo "No se encontró ~/.ssh"
    exit 1
fi

echo "Copiando ~/.ssh → $DEST (resolviendo symlinks)..."
mkdir -p "$DEST/config.d"

# Copiar archivos de primer nivel resolviendo symlinks (-L)
find "$HOME/.ssh" -maxdepth 1 \( -type f -o -type l \) \
    | while read -r f; do
        cp -L "$f" "$DEST/" 2>/dev/null || true
    done

# Copiar config.d resolviendo symlinks
if [ -d "$HOME/.ssh/config.d" ]; then
    find "$HOME/.ssh/config.d" -maxdepth 1 \( -type f -o -type l \) \
        | while read -r f; do
            cp -L "$f" "$DEST/config.d/" 2>/dev/null || true
        done
fi

chmod 700 "$DEST"
find "$DEST" -type d -exec chmod 700 {} \;
find "$DEST" -type f -exec chmod 600 {} \;

echo "Listo. Revisa $DEST antes de ejecutar ./run.sh"
echo "NOTA: config/ssh/ está en .gitignore — tus claves no se subirán al repositorio."
