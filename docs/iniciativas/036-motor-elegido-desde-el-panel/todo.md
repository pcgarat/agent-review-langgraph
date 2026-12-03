Última modificación: 2026-12-03 | Creado: 2026-12-03

# Todo: el motor de la review se elige desde el panel

## Bloque A — dial y fijación

- [ ] **ME1** `review_engine` como `Dial` de la sección «Motor» (`Literal["llm", "claude"]`); `"Motor"` en `SECTIONS`
- [ ] **ME2** `ReviewRequest.engine` (vacío por defecto) en `domain/models.py`
- [ ] **ME3** `pinned_snapshot` fija `engine`: checkpoint (también con `repin`), si no `request.engine`, si no el publicado; checkpoint viejo → entorno
- [ ] **ME4** `prepare_review` devuelve `Settings` con el motor de la foto; test de ida y vuelta por el checkpointer

Checkpoint: la foto conserva el motor del hilo aunque cambie el publicado; `PANEL_CONFIG_LOCK=review_engine` bloquea.

## Bloque B — worker

- [ ] **ME5** `run_worker` monta siempre runner y almacén de artefactos; `claude_engine` exige `CLAUDE_RUNNER_URL` y `CLAUDE_RUNNER_TOKEN` en el worker sin mirar `REVIEW_ENGINE`
- [ ] **ME6** `_mount_or_requeue` devuelve el motor; el grafo `claude` escribe su `dial_snapshot`; el bucle pasa el runner solo a los jobs `claude`
- [ ] **ME7** Job `claude` con el runner caído → DLQ con motivo «motor claude no disponible», sin reencolar
- [ ] **ME8** `ReviewMeta.engine`; el worker lo guarda al montar la review
- [ ] **ME9** `worker/engines.py`: `EngineAnnouncer` (`GET /healthz` y sesión cada 60 s; `warning` sin sesión) escribe `reviews:worker:engines` con TTL; lector para el `web`

Checkpoint: dos jobs seguidos con el dial cambiado entre medias usan cada uno su motor sin reiniciar; una reanudación conserva el suyo.

## Bloque C — API del panel

- [ ] **ME10** `GET /api/config` trae `engines`; `POST /config` rechaza `claude` no disponible con `400`
- [ ] **ME11** La ficha trae `engine` (checkpoint, luego meta, luego entorno); `_claude_availability` usa ese motor y no `Settings`
- [ ] **ME12** Cuadro de mando e historial llevan `engine` por fila (de la meta); la bandeja no cambia, ya usa `pause_kind`
- [ ] **ME13** El lanzamiento lee el motor publicado y encola `pipeline_id` `panel` o `panel-claude` con `engine`; la clave de cancelación en cola lo respeta

Checkpoint: con el `web` en `REVIEW_ENGINE=llm`, la ficha de una review `claude` se pinta como `claude`.

## Bloque D — SPA

- [ ] **ME14** `catalog.ts`: sección «Motor» y dial `review_engine` con `options`; prop `optionStates` en `DialControl` (deshabilitada o con aviso), calculada en `ConfigPage` desde `engines`
- [ ] **ME15** `ReviewPage` usa `engine`; etiqueta del motor en el cuadro de mando y el historial
- [ ] **ME16** `ClaudePage` avisa de que el destino solo se usa con el motor `claude` cuando el publicado es `llm`

Checkpoint: `make frontend-check` en verde.

## Bloque E — docs y cierre

- [ ] **ME17** ADR nuevo «el motor se elige por review» (sustituye ADR-0028 §4); ADR-0028 marcado; índice de ADR
- [ ] **ME18** `CONTEXT.md` (**Motor**), `docs/operacion.md` §2 (`REVIEW_ENGINE`), §3 (`CLAUDE_RUNNER_*` obligatorios en el worker) y §5 (`engine`, `engines`, `400` de `/config`, `pipeline_id` del lanzamiento)
- [ ] **ME19** `docs/arquitectura.md` §3–5 (`reviews:worker:engines`, `ReviewMeta.engine`, `dial_snapshot.engine`) y `docs/desarrollo.md` §4 (invariante: una review conserva su motor)
- [ ] **ME20** Spec a `implementada`; índice de iniciativas y `docs/arquitectura.md` §6
- [ ] **ME21** *(humana)* Con `make up`: cambiar el dial, lanzar una review con cada motor y comprobar la ficha de las dos

Checkpoint: `make ci` en verde.
