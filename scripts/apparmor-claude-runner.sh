#!/usr/bin/env bash
# apparmor-claude-runner.sh - Instala y carga el perfil AppArmor de `claude-runner`.
#
# El servicio Compose arranca con `apparmor=agent-review-claude-runner` (ADR-0040).
# En un host con AppArmor, Docker no arranca el contenedor si el perfil no está
# cargado. Sin AppArmor (macOS, Fedora con SELinux), Docker ignora la opción y este
# script no hace nada.
#
# La comprobación va desde el host, sin privilegios. Si falta algo, el perfil se
# instala y se carga desde un contenedor de un solo uso con `MAC_ADMIN`, sin sudo
# (iniciativa 051, ADR-0057). Con Docker rootless no se puede: el script dice qué
# ejecutar y sale con 1.
#
#   scripts/apparmor-claude-runner.sh           instala si falta o cambió
#   scripts/apparmor-claude-runner.sh --check   solo comprueba; sale 1 si falta
#
# Las variables APPARMOR_* existen para los tests; fuera de ellos no se tocan.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
readonly NAME="agent-review-claude-runner"
readonly SRC="${REPO_ROOT}/config/apparmor/${NAME}"
readonly IMAGE_DIR="${REPO_ROOT}/image/apparmor"
readonly IMAGE="agent-review-apparmor:local"
readonly ENABLED="${APPARMOR_ENABLED_FILE:-/sys/module/apparmor/parameters/enabled}"
readonly ETC="${APPARMOR_ETC:-/etc/apparmor.d}"
readonly SECURITYFS="${APPARMOR_SECURITYFS:-/sys/kernel/security}"
readonly DEST="${ETC}/${NAME}"
readonly LOADED_DIR="${SECURITYFS}/apparmor/policy/profiles"

check_only=false
[ "${1:-}" = "--check" ] && check_only=true

if [ "$(cat "$ENABLED" 2>/dev/null || echo N)" != "Y" ]; then
  echo "apparmor: el host no tiene AppArmor; Docker ignora el perfil, no hay nada que instalar"
  exit 0
fi

installed=false
loaded=false
estado() {
  installed=false
  loaded=false
  cmp -s "$SRC" "$DEST" && installed=true
  # Sin root no se puede leer la lista de perfiles, pero sí el directorio de la
  # política: cada perfil cargado aparece como `<nombre>.<n>`. Sin `-q`: grep
  # saldría en la primera coincidencia, `ls` recibiría SIGPIPE y, con
  # `pipefail`, el perfil cargado parecería no estarlo.
  ls "$LOADED_DIR" 2>/dev/null | grep -E "^${NAME}\.[0-9]+$" >/dev/null && loaded=true
  return 0
}

# Lo mismo que hace el contenedor, para quien no puede usarlo (rootless, Docker
# remoto). Es lo único de este script que menciona sudo.
a_mano() {
  echo "apparmor: ejecuta en el host:" >&2
  echo "  sudo install -m 644 config/apparmor/${NAME} ${DEST}" >&2
  echo "  sudo apparmor_parser -r ${DEST}" >&2
}

estado
if $installed && $loaded; then
  echo "apparmor: perfil ${NAME} instalado y cargado"
  exit 0
fi

if $check_only; then
  $installed || echo "apparmor: ${DEST} falta o no coincide con config/apparmor/${NAME}"
  $loaded || echo "apparmor: el perfil ${NAME} no está cargado"
  echo "apparmor: arréglalo con 'make apparmor'"
  exit 1
fi

# Docker rootless no tiene `CAP_MAC_ADMIN` en el host: no puede cargar un perfil.
if docker info --format '{{json .SecurityOptions}}' 2>/dev/null | grep rootless >/dev/null; then
  echo "apparmor: Docker rootless no puede cargar un perfil en el kernel" >&2
  a_mano
  exit 1
fi

echo "apparmor: preparando la imagen ${IMAGE} (la primera vez baja ubuntu:24.04)"
if ! docker build -q -t "$IMAGE" "$IMAGE_DIR" >/dev/null; then
  echo "apparmor: no se pudo construir ${IMAGE}" >&2
  a_mano
  exit 1
fi

# Orden fija (051 D2): compila sin cargar y, solo si compila, instala y carga. Un
# perfil que no compila deja /etc/apparmor.d como estaba. El /etc/apparmor.d del
# host va en el mismo sitio: los `include` resuelven contra el host, como con sudo.
echo "apparmor: instalando ${DEST} y cargándolo desde un contenedor"
if ! docker run --rm \
  --network none \
  --cap-drop ALL --cap-add MAC_ADMIN \
  --security-opt apparmor=unconfined \
  --security-opt no-new-privileges \
  -v "${SECURITYFS}:/sys/kernel/security" \
  -v "${ETC}:/etc/apparmor.d" \
  -v "${SRC}:/perfil/${NAME}:ro" \
  "$IMAGE" \
  sh -euc 'apparmor_parser -Q -K "/perfil/$1"
install -m 644 "/perfil/$1" "/etc/apparmor.d/$1"
apparmor_parser -r -K "/etc/apparmor.d/$1"' sh "$NAME"; then
  echo "apparmor: el contenedor no pudo instalar o cargar el perfil" >&2
  a_mano
  exit 1
fi

estado
if ! $installed || ! $loaded; then
  echo "apparmor: el contenedor terminó, pero el perfil no aparece instalado y cargado" >&2
  a_mano
  exit 1
fi
echo "apparmor: perfil ${NAME} cargado"
