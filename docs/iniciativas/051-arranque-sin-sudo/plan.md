Última modificación: 2026-12-07 | Creado: 2026-12-07

# Plan: arrancar sin sudo

## Overview

Tres cortes independientes: el perfil AppArmor se carga desde un contenedor,
`data/` y `var/` vienen con el repo y `web` crea `data/stack.env` si falta, y
`make permisos` devuelve al usuario lo que es de root. Después, el ADR que
sustituye el punto 3 de ADR-0040 y los documentos vivos.

## Decisiones de implementación

- La imagen de D3 (`image/apparmor/Dockerfile`) la construye el propio
  `scripts/apparmor-claude-runner.sh`, con `docker build -q`, solo cuando tiene
  que instalar. Docker la guarda en caché, así que solo la primera vez baja
  `ubuntu:24.04` y el paquete. Así `make apparmor` funciona solo y el paso
  AppArmor de `make up` sigue antes de las imágenes. La spec decía «en el paso
  de imágenes de `make up`»; la enmienda queda anotada en D3.
- Antes de lanzar el contenedor, el script mira `docker info` y, si el demonio
  es rootless, para con las órdenes de sudo. Si el contenedor falla por otra
  razón (Docker remoto, parser incompatible), da las mismas órdenes.
- La orden del contenedor es fija y va en el script: compila con
  `apparmor_parser -Q -K`, instala con `install -m 644` y carga con
  `apparmor_parser -r -K`. El `/etc/apparmor.d` del host se monta en el mismo
  sitio, así los `include` resuelven contra las abstracciones del host, como
  con `sudo`.
- `web` crea `stack.env` en el `lifespan`, antes de leer nada, con
  `stack_file.ensure_file` y `chown` al dueño de la carpeta. Si no puede
  escribir, registra el error y sigue: el panel arranca y Arranque lo dirá.
- `make permisos` es un subcomando de `scripts/up.py`: un contenedor
  `redis:7-alpine` con `find … -user 0 … -exec chown` sobre `var/` y `data/`,
  con `data/postgres` fuera (`-prune`).
- `make up` mira el dueño de `data/` y `var/` antes de escribir en ellas. Si son
  de root, para y propone `make permisos`.

## Orden y dependencias

1. Imagen y script de AppArmor (SS1–SS3). No depende de nada.
2. `data/` y `var/` en el repo, montaje de carpeta y `web` que crea el fichero
   (SS4–SS6).
3. `make permisos` y la comprobación de `make up` (SS7–SS8).
4. ADR, estado de ADR-0040 y documentos vivos (SS9–SS10).
5. Prueba en este host (SS11) y prueba humana (SS12).

## Checkpoints

- Tras 1: `make test T=tests/test_apparmor.py` y la prueba con una copia del
  perfil con otro nombre, como en la comprobación previa de la spec.
- Tras 2: `make test T=tests/test_compose.py` y `tests/test_stack_file.py`.
- Tras 3: `make test T=tests/test_up.py`.
- Tras 4: `make docs-check` y `make ci`.

## Riesgos

- La prueba real escribe en `/etc/apparmor.d/` del host. Se prueba primero con
  una copia con otro nombre y se borra al terminar, como en la comprobación
  previa.
- Cambiar el montaje de `web` de fichero a carpeta recrea el contenedor en el
  siguiente `make up`. No hay estado en él que se pierda.
