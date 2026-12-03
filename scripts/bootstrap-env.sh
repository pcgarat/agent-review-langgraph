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
readonly KEY_DEFAULT="${XDG_CONFIG_HOME:-${HOME}/.config}/sops/age/keys.txt"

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
# Mismas rutas y mismo orden que `_rutas_de_llave` de scripts/env.py: sops cae a
# la ruta por defecto aunque SOPS_AGE_KEY_FILE apunte a un fichero que no existe.
if [ -n "${SOPS_AGE_KEY:-}" ] || [ -n "${SOPS_AGE_KEY_CMD:-}" ]; then
  ok "llave de age por variable (SOPS_AGE_KEY / SOPS_AGE_KEY_CMD)"
elif [ -n "${SOPS_AGE_KEY_FILE:-}" ] && [ -f "$SOPS_AGE_KEY_FILE" ]; then
  ok "llave de age en ${SOPS_AGE_KEY_FILE} (SOPS_AGE_KEY_FILE)"
elif [ -f "$KEY_DEFAULT" ]; then
  ok "llave de age en ${KEY_DEFAULT} (ruta por defecto de sops: no hace falta exportar nada)"
else
  miss "llave de age (se busca en ${SOPS_AGE_KEY_FILE:+${SOPS_AGE_KEY_FILE} y }${KEY_DEFAULT})"
  printf '              la ruta por defecto es %s\n' "$KEY_DEFAULT"
  printf '              copiala ahi, o exporta: export SOPS_AGE_KEY_FILE=<ruta>\n'
  MISSING=$((MISSING + 1))
fi

printf -- '\n-- perfil AppArmor de claude-runner (solo con el perfil `claude`) --\n'
# Aviso y no falta: `make claude` y `make panel-claude` lo instalan solos (ADR-0040).
if apparmor_msg="$("${SCRIPT_DIR}/apparmor-claude-runner.sh" --check 2>&1)"; then
  ok "${apparmor_msg#apparmor: }"
else
  warn "perfil agent-review-claude-runner sin instalar o desactualizado"
  printf '              lo instala: make apparmor (pide sudo; make claude lo hace solo)\n'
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
