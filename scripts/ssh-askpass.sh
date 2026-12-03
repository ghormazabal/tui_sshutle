#!/bin/sh
# Lee la contraseña desde el archivo indicado por SSH_ASKPASS_PASSWORD_FILE.
# Nunca escribe el secreto a stdout de logs: SSH consume este stdout.
cat "${SSH_ASKPASS_PASSWORD_FILE:?}"
