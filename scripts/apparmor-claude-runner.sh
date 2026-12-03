#!/usr/bin/env bash
# apparmor-claude-runner.sh - Instala y carga el perfil AppArmor de `claude-runner`.
#
# El servicio Compose arranca con `apparmor=agent-review-claude-runner` (ADR-0040).
# En un host con AppArmor, Docker no arranca el contenedor si el perfil no está
# cargado. Sin AppArmor (macOS, Fedora con SELinux), Docker ignora la opción y este
# script no hace nada.
#
#   scripts/apparmor-claude-runner.sh           instala si falta o cambió (pide sudo)
#   scripts/apparmor-claude-runner.sh --check   solo comprueba; sale 1 si falta
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly NAME="agent-review-claude-runner"
readonly SRC="${SCRIPT_DIR}/../config/apparmor/${NAME}"
readonly DEST="/etc/apparmor.d/${NAME}"
readonly LOADED_DIR="/sys/kernel/security/apparmor/policy/profiles"

check_only=false
[ "${1:-}" = "--check" ] && check_only=true

if [ "$(cat /sys/module/apparmor/parameters/enabled 2>/dev/null || echo N)" != "Y" ]; then
  echo "apparmor: el host no tiene AppArmor; Docker ignora el perfil, no hay nada que instalar"
  exit 0
fi

installed=false
cmp -s "$SRC" "$DEST" && installed=true
# Sin root no se puede leer la lista de perfiles, pero sí el directorio de la
# política: cada perfil cargado aparece como `<nombre>.<n>`.
loaded=false
ls "$LOADED_DIR" 2>/dev/null | grep -qE "^${NAME}\.[0-9]+$" && loaded=true

if $installed && $loaded; then
  echo "apparmor: perfil ${NAME} instalado y cargado"
  exit 0
fi

if $check_only; then
  $installed || echo "apparmor: ${DEST} falta o no coincide con config/apparmor/${NAME}"
  $loaded || echo "apparmor: el perfil ${NAME} no está cargado"
  echo "apparmor: arréglalo con 'make apparmor' (pide sudo)"
  exit 1
fi

echo "apparmor: instalando ${DEST} y cargándolo (necesita sudo)"
sudo install -m 644 "$SRC" "$DEST"
sudo apparmor_parser -r "$DEST"
echo "apparmor: perfil ${NAME} cargado"
