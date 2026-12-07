# El panel de la SPA (029, P14) se construye en una etapa con Node y se copia ya
# compilado: la imagen final no lleva Node, ni `node_modules`, ni el codigo de
# `frontend/`. Es la unica etapa que necesita red para `npm ci`.
FROM node:22-slim AS panel

WORKDIR /panel
# Solo el manifiesto y el lock: la capa de dependencias se reutiliza mientras no
# cambien, aunque el codigo de la SPA cambie en cada commit.
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# `npm run build` es `tsc --noEmit && vite build`: sin tipos correctos no hay dist.
RUN npm run build && test -f dist/index.html

# El escritorio (038, 048) se construye aparte del panel. La imagen que lo
# sirve es nginx, más abajo: esta etapa solo deja el `dist`.
FROM node:22-slim AS escritorio-build

# La ayuda de cada nodo importa con `?raw` markdown de fuera de `escritorio/`
# (`personaTexts.ts`): se copian con la misma ruta relativa que en el repo.
WORKDIR /repo/escritorio
COPY escritorio/package.json escritorio/package-lock.json ./
RUN npm ci
COPY image/claude/skills/ce-code-review/references/personas /repo/image/claude/skills/ce-code-review/references/personas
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

# El CLI twg se usa como adaptador de Bitbucket y Jira.
# Se copia el binario desde bin/ si esta presente. Nunca se descarga desde una
# URL no verificada. El worker valida `twg --version` en el arranque (A2): con
# REQUIRE_TWG=true, la imagen falla al construir si falta el binario, de modo que
# el fallo se ve en el build y no en la primera review.
ARG REQUIRE_TWG=false
COPY bin/ /opt/twg/
RUN if [ -x /opt/twg/twg ]; then ln -sf /opt/twg/twg /usr/local/bin/twg; fi \
    && if [ "$REQUIRE_TWG" = "true" ]; then twg --version; fi

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
# La ficha restaura el markdown de la skill. El worker no lleva la skill
# entera; solo estos ficheros (ADR-0050).
COPY image/claude/skills/ce-code-review/references/personas /app/ce-personas
# El build de la SPA va DENTRO del paquete, antes del `pip install`: asi el wheel
# lo incluye y `web.spa.bundled_static()` lo encuentra en site-packages. El resto
# de servicios lleva estos tres ficheros sin usar: no hay un segundo servicio.
COPY --from=panel /panel/dist ./src/agent_review/web/static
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

# Cierra el egress de nan-gateway. No es la etapa por defecto: el servicio la
# pide con target nan-egress. iptables va en la imagen para no instalarlo
# cuando la red ya está cerrada.
FROM alpine:3.20 AS nan-egress
RUN apk add --no-cache iptables
COPY scripts/nan-gateway-egress.sh /usr/local/bin/nan-gateway-egress.sh
RUN chmod 755 /usr/local/bin/nan-gateway-egress.sh
ENTRYPOINT ["/usr/local/bin/nan-gateway-egress.sh"]

# Lista contenedores y arranca el perfil `stack`. Lleva el CLI de Compose
# porque el argv es fijo y el socket no entra en `web` (ADR-0055).
FROM app AS stack-status
# En Debian 13 `docker.io` es solo el demonio: el cliente va en `docker-cli`,
# que `--no-install-recommends` dejaba fuera. El build falla si falta.
RUN apt-get update \
    && apt-get install -y --no-install-recommends docker-cli ca-certificates curl \
    && mkdir -p /usr/libexec/docker/cli-plugins \
    && curl -fsSL https://github.com/docker/compose/releases/download/v2.32.4/docker-compose-linux-x86_64 \
         -o /usr/libexec/docker/cli-plugins/docker-compose \
    && chmod 755 /usr/libexec/docker/cli-plugins/docker-compose \
    && docker --version \
    && docker compose version \
    && rm -rf /var/lib/apt/lists/*

# Sirve el escritorio y reenvía el API a `web`. No es la etapa por defecto.
FROM nginx:1.27-alpine AS escritorio
COPY escritorio/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=escritorio-build /repo/escritorio/dist /usr/share/nginx/html

# `docker build` sin --target construye la ultima etapa. Tiene que ser la de
# la aplicacion, sin el CLI.
FROM app
