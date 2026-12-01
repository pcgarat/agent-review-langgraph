#!/usr/bin/env bash
# sync-twg-credentials.sh - Atajo de DESARROLLO: copia al fichero cifrado del
# entorno la credencial de Bitbucket que `twg` ya tiene en el host (sesion OAuth +
# `bbc-token` de la persona).
#
# NO es el actor de servicio que describe docs/operacion.md (§3): en un despliegue
# real `TWG_BBC_TOKEN` debe ser un API token scoped de un actor de servicio.
#
# Desde la iniciativa 035 el objetivo no es `.env` (efimero: lo reescribe
# `make env`) sino `secrets/<entorno>.env`, que se recifra al terminar. Los valores
# viajan por stdin y nunca por argv ni por stdout.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly SCRIPT_DIR
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
readonly REPO_ROOT
readonly TWG_CONF="${HOME}/.config/twg/auth.conf"
readonly ENV_NAME="${ENV:-dev}"

ok()   { printf '  [ok]    %s\n' "$1"; }
warn() { printf '  [aviso] %s\n' "$1"; }
miss() { printf '  [falta] %s\n' "$1"; }

has_cmd() { command -v "$1" >/dev/null 2>&1; }

printf '\n== sync-twg-credentials: credencial de Bitbucket de twg -> secrets/%s.env ==\n\n' "$ENV_NAME"

if ! has_cmd twg; then
  miss "twg no esta en el PATH"
  exit 1
fi

# El export va a un fichero temporal 600 y se hace `source`: los valores entran
# como variables de entorno, nunca como argumentos de un comando.
TMP_EXPORT="$(mktemp)"
chmod 600 "$TMP_EXPORT"
trap 'rm -f "$TMP_EXPORT"' EXIT
twg env auth --export --no-snapshot > "$TMP_EXPORT"
# shellcheck disable=SC1090
. "$TMP_EXPORT"

# TWG_SITE no lo emite el export; se toma del auth.conf de twg.
site="$(grep -E '^site=' "$TWG_CONF" 2>/dev/null | tail -n 1 | cut -d= -f2- || true)"

if [ -z "${TWG_BBC_TOKEN:-}" ]; then
  warn "twg no tiene TWG_BBC_TOKEN; no toco el fichero cifrado"
  exit 1
fi

# Una clave sin valor en twg no se escribe: vaciaria la que ya esta versionada
# para todo el equipo. Los `if` (y no `[ ] && printf`) dejan el grupo en 0 bajo
# `set -e` + `pipefail` aunque falte la ultima clave.
if [ -z "${TWG_USER:-}" ]; then warn "twg no tiene TWG_USER; se conserva el versionado"; fi
if [ -z "$site" ]; then warn "auth.conf no tiene site=; se conserva TWG_SITE"; fi

cd "$REPO_ROOT"
{
  printf 'TWG_BBC_TOKEN=%s\n' "$TWG_BBC_TOKEN"
  if [ -n "${TWG_USER:-}" ]; then printf 'TWG_USER=%s\n' "$TWG_USER"; fi
  if [ -n "$site" ]; then printf 'TWG_SITE=%s\n' "$site"; fi
} | uv run --extra dev python scripts/env.py set --env "$ENV_NAME"

printf '\nListo. Materializa y recrea los contenedores:\n'
printf '  make env && docker compose up -d --force-recreate api worker\n\n'
