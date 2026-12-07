# Instala y carga en el host el perfil AppArmor de `claude-runner` sin sudo
# (iniciativa 051, ADR-0057). La construye y la lanza
# scripts/apparmor-claude-runner.sh solo cuando el perfil falta o cambió.
#
# Una sola versión: `apparmor_parser` compila contra lo que el kernel declara en
# /sys/kernel/security/apparmor/features, no contra la distribución del host.
FROM ubuntu:24.04
RUN apt-get update \
 && apt-get install -y --no-install-recommends apparmor \
 && rm -rf /var/lib/apt/lists/*
