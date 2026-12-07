Última modificación: 2026-12-07 | Creado: 2026-12-07

# Plan: selector de proveedor en Repositorio

[Spec](spec.md) · [Todo](todo.md)

## Overview

Tres capas. El servidor sabe dos cosas nuevas: qué servicio lee cada dial de
arranque y qué contenedor tiene el entorno desfasado. `web` cruza las dos con
el historial de publicaciones y lo sirve. El escritorio pinta el selector en
Repositorio y el aviso con el botón en el panel de cambios.

## Decisiones de implementación

- `Dial` gana `restart: frozenset[str] = frozenset()`. `panel_config.startup_readers()`
  devuelve `{dial: sorted(servicios)}` solo para los que tienen alguno.
- Reparto inicial: `twg_bin`, `bitbucket_*`, `github_*`, `progress_enabled` y
  `reasoning_stream_enabled` → `worker`; `progress_key` y `log_level` →
  `worker` y `web`. `twg_site`, `twg_user` y `panel_enabled` no los lee ningún
  proceso al arrancar (deuda D34 en `arquitectura.md` §7).
- `stack_launch` extrae `read_compose_config()`, que reutiliza el argv y el
  entorno mínimo del arranque y devuelve el JSON sin registrar el stdout.
- `stack_status.pending` compara, para cada servicio del perfil, el
  `environment` de `compose config` con el `Config.Env` del contenedor
  (`GET /containers/{id}/json`). Devuelve solo nombres. `started_at` sale del
  mismo `inspect`.
- `web/stack.py`: `GET /api/stack/pending` pide `stack-status`, lee el
  historial del almacén desde el arranque más antiguo y compara, por servicio,
  el valor de cada dial de arranque al arrancar con el de hoy. Una función pura (`pending_restarts`) hace el cruce y es la que se
  prueba.
- `stack_file.StackField` gana `section` y `choices`. `describe` añade `value`
  si `secret` es falso. `apply_updates` valida `choices`.
- Escritorio: `StackSection` acepta `section` y filtra los campos. Repositorio
  pinta arriba un `ProviderBlock`: selector (Segmented), token del proveedor
  elegido y Guardar. `selectedProvider` prefiere lo guardado. Un almacén
  pequeño (`restartStore`) guarda la respuesta de `/api/stack/pending`, se
  refresca tras publicar, guardar o reiniciar, y lo leen el panel de cambios
  y el bloque Proveedor.
- `web`: `LaunchService` recibe una función que devuelve el repo esperado en
  cada lanzamiento. `configured_repo` usa el `VCS_PROVIDER` anunciado por el
  worker y, sin anuncio, el de `data/stack.env`. `api`: `_verify_repo(_published(settings), …)`.

## Orden y dependencias

1. Servidor: `Dial.restart` y su test → `startup` en `GET /api/config`.
2. `stack_file` (`section`, `value`, validación) → `GET/POST /api/stack/env`.
3. `stack_launch.read_compose_config` → `stack-status` `GET /stack/pending`.
4. `web` `GET /api/stack/pending` (depende de 1 y 3).
5. Arreglo del repo esperado en `web` y `api` (independiente).
6. Escritorio: tipos y cliente → Repositorio → Arranque filtrado → panel de
   cambios con aviso y botón.
7. Documentación viva.

## Checkpoints

- Tras 1–5: `make test` en verde, con tests nuevos de reparto, de que no salen
  valores y del `400`.
- Tras 6: `npm test` y `npm run build` del escritorio en verde.
- Tras 7: `make ci` en verde.
- Humano: elegir GitHub en un stack real, publicar, reiniciar con el botón y
  ver que el worker anuncia `github`.

## Riesgos

- `compose config` puede tardar o fallar. `stack-status` responde
  `available: false` y el escritorio enseña solo el aviso de antes de publicar.
- Algunas variables las fija Compose distinto en el contenedor (las vacías,
  `${VAR:-}`). Se compara cadena a cadena, y una clave ausente en el contenedor
  cuenta como vacía.
