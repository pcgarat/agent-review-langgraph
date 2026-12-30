# El escritorio es la interfaz. Esta etapa solo deja el `dist`; lo sirve nginx,
# más abajo. La imagen de la aplicación no lleva Node ni un build de interfaz:
# `web` sirve la API.
FROM node:22-slim AS escritorio-build

# La ayuda de cada nodo importa con `?raw` markdown de fuera de `escritorio/`
# (`personaTexts.ts`): se copian con la misma ruta relativa que en el repo.
WORKDIR /repo/escritorio
COPY escritorio/package.json escritorio/package-lock.json ./
RUN npm ci
COPY image/claude/skills/ce-code-review/references /repo/image/claude/skills/ce-code-review/references
COPY src/agent_review/personas /repo/src/agent_review/personas
COPY escritorio/ ./
RUN npm run build && test -f dist/index.html

FROM python:3.12-slim AS app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

# `SANDBOX_RUNNER=true` construye la imagen del runner: ademas de git, necesita el
# CLI de Docker para hablar con su demonio rootless (los contenedores del PR que
# crea NO llevan el socket). La imagen del worker no lo lleva: menos superficie.
ARG SANDBOX_RUNNER=false
RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates \
    && if [ "$SANDBOX_RUNNER" = "true" ]; then \
         apt-get install -y --no-install-recommends docker-cli \
         && docker --version; \
       fi \
    && rm -rf /var/lib/apt/lists/*

# El CLI twg es el adaptador de Bitbucket y Jira. Va siempre en la imagen: el
# proveedor se cambia desde el escritorio sin reconstruir, y un servidor nuevo no
# tiene nada instalado. Se descarga una versión fija de la release pública de
# Atlassian y se comprueba su SHA256 (los publica `SHA256SUMS-v<versión>` en la
# misma URL); si no casa, el build falla. Un `bin/twg` local sustituye a la
# descarga, para probar otra versión. El worker sigue validando `twg --version`
# al arrancar (A2).
ARG TWG_VERSION=1.3.5
ARG TWG_SHA256_AMD64=d66d93220f440f006279c6687274ed4c924835da4ec205cc818bc17f6dd91c08
ARG TWG_SHA256_ARM64=b226f6e52f8137a2a3562c172d3a8b608a72bbb9078af845c3618468ea1170f0
COPY bin/ /opt/twg/
RUN set -eu; \
    if [ ! -x /opt/twg/twg ]; then \
      arch="$(dpkg --print-architecture)"; \
      case "$arch" in \
        amd64) asset=x64; sha="$TWG_SHA256_AMD64" ;; \
        arm64) asset=arm64; sha="$TWG_SHA256_ARM64" ;; \
        *) echo "twg: arquitectura no soportada: $arch" >&2; exit 1 ;; \
      esac; \
      python -c 'import sys, urllib.request; urllib.request.urlretrieve(sys.argv[1], sys.argv[2])' \
        "https://teamwork-graph.atlassian.com/cli/twg-linux-${asset}-v${TWG_VERSION}" /opt/twg/twg; \
      echo "${sha}  /opt/twg/twg" | sha256sum -c -; \
      chmod 0755 /opt/twg/twg; \
    fi; \
    ln -sf /opt/twg/twg /usr/local/bin/twg; \
    twg --version

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
# Casos del gold set. El escritorio los encola y el worker lee el diff y los
# fixtures; sin esta copia, lanzar desde el panel no tiene caso que servir.
COPY tests/eval ./tests/eval
# La ficha restaura el markdown de la skill. El worker no lleva la skill
# entera; solo estos ficheros (ADR-0050).
COPY image/claude/skills/ce-code-review/references/personas /app/ce-personas
# La hoja de cada persona (059, ADR-0065). El arranque comprueba este árbol.
COPY image/claude/skills/ce-code-review/references /app/ce-code-review/references
# El contrato de hallazgo se valida en runtime (`domain/contracts.py`): sin esta
# copia, la primera review dentro del contenedor falla al validar un `Finding`.
COPY contracts ./contracts
RUN pip install --upgrade pip && pip install .

CMD ["python", "-m", "agent_review.worker.main"]

# El paquete apt se llama claude-code; el ejecutable del PATH es `claude`.
# Esta etapa es la imagen de claude-runner y siempre lo instala: un runner sin
# el CLI no revisa. No es la etapa por defecto: el worker publica con otro
# token y no debe llevar el binario (ADR-0028).
FROM app AS claude-runner
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl gnupg \
    && install -d -m 0755 /etc/apt/keyrings \
    && curl -fsSL https://downloads.claude.ai/keys/claude-code.asc \
         -o /etc/apt/keyrings/claude-code.asc \
    && fp="$(gpg --show-keys --with-colons /etc/apt/keyrings/claude-code.asc \
         | awk -F: '$1 == "fpr" { print $10; exit }')" \
    && test "$fp" = "31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE" \
    && printf '%s\n' \
         'deb [signed-by=/etc/apt/keyrings/claude-code.asc] https://downloads.claude.ai/claude-code/apt/stable stable main' \
         > /etc/apt/sources.list.d/claude-code.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends claude-code bubblewrap socat \
    && rm -rf /var/lib/apt/lists/* \
    && command -v claude \
    && command -v bwrap \
    && command -v socat \
    && claude --version
COPY image/claude/skills/ce-code-review /opt/claude-skills/ce-code-review
RUN test -f /opt/claude-skills/ce-code-review/SKILL.md

# La imagen del analista (090): Claude Code con el entorno de desarrollo entero,
# para que corra `make ci` en su clon. Tampoco es la etapa por defecto. El proceso
# es root y guarda los secretos; Claude corre como `claude`, sin sudo. El uid es
# fijo porque la regla de red del sidecar va por él (scripts/analista-egress.sh).
FROM claude-runner AS analista
RUN apt-get update \
    && apt-get install -y --no-install-recommends make procps ripgrep \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --user-group --no-create-home \
         --home-dir /var/analista/claude --shell /bin/bash claude \
    && install -d -m 0755 /var/analista \
    && ! command -v sudo
# Sin descargas: salen de las imágenes oficiales, fijadas por versión y por resumen.
COPY --from=ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f \
    /uv /uvx /usr/local/bin/
COPY --from=node:22.24.0-slim@sha256:c88745c2d38bc82ba20d2bdfdb18423b1d2b8968dbcfc6dbae140044ed14b31e \
    /usr/local/bin/node /usr/local/bin/
COPY --from=node:22.24.0-slim@sha256:c88745c2d38bc82ba20d2bdfdb18423b1d2b8968dbcfc6dbae140044ed14b31e \
    /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
    && uv --version && node --version && npm --version && make --version && git --version
CMD ["python", "-m", "agent_review.analyst.main"]

# El juez del analista (090). Parte de la imagen de la aplicación, sin el CLI de Claude: su
# `tests/eval` es el harness de `main`. El proceso es root y lee los casos apartados; el
# grafo de la rama corre como `juez`, sin red salvo la pasarela. El uid es fijo por la
# misma razón que el de `claude`. Las respuestas de los casos vistos las lee solo root.
FROM app AS juez
RUN useradd --uid 10002 --user-group --no-create-home \
      --home-dir /nonexistent --shell /usr/sbin/nologin juez \
    && chmod 0700 /app/tests/eval/gold
CMD ["python", "-m", "agent_review.analyst.judge_main"]

# Cierra el egress de nan-gateway. No es la etapa por defecto: el servicio la
# pide con target nan-egress. iptables va en la imagen para no instalarlo
# cuando la red ya está cerrada.
FROM alpine:3.20 AS nan-egress
RUN apk add --no-cache iptables
COPY scripts/nan-gateway-egress.sh /usr/local/bin/nan-gateway-egress.sh
RUN chmod 755 /usr/local/bin/nan-gateway-egress.sh
ENTRYPOINT ["/usr/local/bin/nan-gateway-egress.sh"]

# Cierra a Claude la red interna del analista (090). Mismo motivo que la anterior.
FROM alpine:3.20 AS analista-egress
RUN apk add --no-cache iptables
COPY scripts/analista-egress.sh /usr/local/bin/analista-egress.sh
RUN chmod 755 /usr/local/bin/analista-egress.sh
ENTRYPOINT ["/usr/local/bin/analista-egress.sh"]

# Lista contenedores y arranca el perfil `stack`. Lleva el CLI de Compose
# porque el argv es fijo y el socket no entra en `web` (ADR-0055).
FROM app AS stack-status
# En Debian 13 `docker.io` es solo el demonio: el cliente va en `docker-cli`,
# que `--no-install-recommends` dejaba fuera. El build falla si falta.
# `openssh-client` es para el push de la rama (089) y `libnss-wrapper`, para que
# ssh encuentre un usuario con el UID del dueño del repo, que la imagen no conoce.
RUN apt-get update \
    && apt-get install -y --no-install-recommends docker-cli ca-certificates curl \
         openssh-client libnss-wrapper \
    && mkdir -p /usr/libexec/docker/cli-plugins \
    && curl -fsSL https://github.com/docker/compose/releases/download/v2.32.4/docker-compose-linux-x86_64 \
         -o /usr/libexec/docker/cli-plugins/docker-compose \
    && chmod 755 /usr/libexec/docker/cli-plugins/docker-compose \
    && docker --version \
    && docker compose version \
    && ssh -V \
    && ldconfig -p | grep -q libnss_wrapper \
    && rm -rf /var/lib/apt/lists/*

# Sirve el escritorio y reenvía el API a `web`. No es la etapa por defecto.
FROM nginx:1.27-alpine AS escritorio
COPY escritorio/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=escritorio-build /repo/escritorio/dist /usr/share/nginx/html

# `docker build` sin --target construye la ultima etapa. Tiene que ser la de
# la aplicacion, sin el CLI.
FROM app
