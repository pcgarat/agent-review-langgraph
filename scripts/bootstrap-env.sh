#!/usr/bin/env bash
# bootstrap-env.sh - Comprueba que esta maquina puede arrancar `reviews`.
#
# Desde la iniciativa 035 el entorno NO se rellena a mano: `secrets/dev.env` esta
# versionado y cifrado, y `make env` lo materializa en `.env`. Este script solo
# comprueba que estan las piezas: docker, uv, sops, age y tu llave privada.
# Nunca imprime el valor de un secreto.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly SCRIPT_DIR
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
readonly REPO_ROOT
readonly TWG_IN_BIN="${REPO_ROOT}/bin/twg"
readonly KEY_FILE="${SOPS_AGE_KEY_FILE:-${HOME}/.config/sops/age/reviews.key}"

MISSING=0

ok()   { printf '  [ok]        %s\n' "$1"; }
warn() { printf '  [aviso]     %s\n' "$1"; }
miss() { printf '  [falta]     %s\n' "$1"; }

has_cmd() { command -v "$1" >/dev/null 2>&1; }

printf '\n== bootstrap-env: dependencias del arranque local ==\n\n'

printf -- '-- contenedores --\n'
if has_cmd docker; then ok "docker"; else miss "docker"; MISSING=$((MISSING + 1)); fi
if has_cmd docker && docker compose version >/dev/null 2>&1; then
  ok "docker compose (plugin)"
elif has_cmd docker-compose; then
  ok "docker-compose (binario)"
else
  miss "docker compose / docker-compose"
  MISSING=$((MISSING + 1))
fi

printf -- '\n-- python --\n'
if has_cmd uv; then ok "uv"; else miss "uv"; MISSING=$((MISSING + 1)); fi

printf -- '\n-- secretos (sops + age) --\n'
if has_cmd sops; then ok "sops ($(sops --version 2>/dev/null | head -n 1))"; else
  miss "sops"; MISSING=$((MISSING + 1))
fi
if has_cmd age; then ok "age ($(age --version 2>/dev/null))"; else
  miss "age"; MISSING=$((MISSING + 1))
fi
if [ -f "$KEY_FILE" ]; then
  ok "llave de age en ${KEY_FILE}"
  case "$KEY_FILE" in
    "${SOPS_AGE_KEY_FILE:-}") [ -n "${SOPS_AGE_KEY_FILE:-}" ] && ok "SOPS_AGE_KEY_FILE exportado" ;;
    *) warn "SOPS_AGE_KEY_FILE no exportado; sops usara ${KEY_FILE} por defecto" ;;
  esac
else
  miss "llave de age en ${KEY_FILE}"
  printf '              generala con: age-keygen -o %s && chmod 600 %s\n' "$KEY_FILE" "$KEY_FILE"
  printf '              y exporta:    export SOPS_AGE_KEY_FILE=%s\n' "$KEY_FILE"
fi

printf -- '\n-- adaptador de Bitbucket --\n'
if has_cmd twg; then
  ok "twg en el PATH ($(command -v twg))"
elif [ -x "${HOME}/.local/bin/twg" ]; then
  ok "twg en \${HOME}/.local/bin/twg"
else
  warn "twg no encontrado en el PATH ni en \${HOME}/.local/bin/twg"
fi
if [ -x "$TWG_IN_BIN" ]; then
  ok "bin/twg presente (el contenedor lo usara como adaptador)"
else
  warn "bin/twg no existe: el contenedor arrancara sin twg y no podra leer el diff"
  printf '              dejalo con: cp ~/.local/bin/twg %s\n' "bin/twg"
fi

printf -- '\n-- resumen --\n'
if [ "$MISSING" -gt 0 ]; then
  miss "${MISSING} dependencia(s) obligatoria(s) sin resolver"
  exit 1
fi
ok "listo: 'make env' materializa .env y 'make up' levanta el stack"
