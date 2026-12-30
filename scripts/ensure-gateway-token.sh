#!/bin/sh
# Crea la clave interna de una pasarela si su volumen aún no la tiene.
# No es la clave del clúster. Reiniciar no lo rota: hay que borrar el volumen.
set -eu
# Sin la variable, la del nan-gateway. La del analista usa otra ruta (090).
file=${GATEWAY_TOKEN_FILE:-/run/gateway/token}
mkdir -p "$(dirname "$file")"
if [ -s "$file" ]; then
  exit 0
fi
token=$(head -c 32 /dev/urandom | base64 | tr -d '\n')
# Lo leen root en el que llama y en la pasarela. El hijo del CLI no es root.
umask 077
printf 'sk-%s\n' "$token" > "$file"
chmod 600 "$file"
