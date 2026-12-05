Última modificación: 2026-12-05 | Creado: 2026-12-05

# Plan: estado de los contenedores

## Overview

Un proceso interno lee Docker y el escritorio pinta Servidores. El panel no
ve el socket. Los textos no viajan en el API.

## Decisiones de implementación

- `stack_status/report.py` reduce el JSON de Docker. `docker.py` habla con el
  socket. `web/stack.py` hace de proxy y degrada a `available: false`.
- El catálogo de frases es `escritorio/src/config/servers.ts`. Un test lee
  `docker-compose.yml` y exige el mismo conjunto, en el mismo orden.
- La fila reutiliza la rejilla de un parámetro (nombre, estado, explicación).

## Orden y dependencias

Depende de la navegación General / Grafo / Parámetros, donde ya existe la
sección vacía. No depende de un dial nuevo.

## Checkpoints

- El parser y el endpoint, con fakes, sin un demonio.
- La sección en `?ejemplo=1`, sin red.
- Compose: el socket del host solo está en `stack-status`.

## Riesgos

El path del socket es el del demonio que levanta el stack. Si no coincide, la
pantalla lo dice y no bloquea `web` (`depends_on` es `service_started`, y
`/healthz` no mira el socket).
