Última modificación: 2026-12-07 | Creado: 2026-12-07

# Todo: selector de proveedor en Repositorio

[Spec](spec.md) · [Plan](plan.md)

## Bloque S: servidor

Checkpoint: `make test` en verde con los tests nuevos.

- [x] **S1** `Dial.restart` con el reparto de lectores; `startup` en `GET /api/config`; test de que cada servicio declarado se puede reiniciar o es `web`
- [x] **S2** `stack_file`: `section`, `choices` y `value` de lo no secreto; `400` con un `VCS_PROVIDER` desconocido
- [x] **S3** `stack_launch.read_compose_config` y `stack-status` `GET /stack/pending` (arranque y nombres de variables desfasadas)
- [x] **S4** `web` `GET /api/stack/pending`: cruce con el historial de `panel_config`
- [x] **S5** Repo esperado: `web` lo calcula en cada lanzamiento con `VCS_PROVIDER` de `data/stack.env`; `api` usa lo publicado

## Bloque E: escritorio

Checkpoint: `npm test` y `npm run build` en verde.

- [x] **E1** Repositorio: bloque Proveedor con el selector, el token y Guardar; los diales siguen al proveedor guardado
- [x] **E2** Arranque deja de listar `VCS_PROVIDER`, `GITHUB_TOKEN` y `TWG_BBC_TOKEN`
- [x] **E3** Panel de cambios: aviso antes de publicar, aviso de lo pendiente y botón Reiniciar (recrear y luego reiniciar)

## Bloque D: documentación

- [x] **D1** `operacion.md` §1, §2 y §5; `arquitectura.md` §7 (D34); `desarrollo.md`; `CONTEXT.md` si hace falta

## Bloque H: humano

- [x] **H1** En un stack real: elegir GitHub, guardar, publicar la identidad, pulsar Reiniciar y ver `github` anunciado
