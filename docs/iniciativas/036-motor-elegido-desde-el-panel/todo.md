Última modificación: 2026-12-04 | Creado: 2026-12-03

# Todo: el motor y el modelo de la review se eligen desde el panel

## Bloque A — diales y foto

- [x] **ME1** `review_engine` como `Dial` de la sección «Motor» (`Literal["llm", "claude"]`); `"Motor"` en `SECTIONS`
- [x] **ME22** Diales `llm_model_<rol>` (uno por `models_config.ROLES`; `""`, `"off"` o modelo) y `claude_model` (valor inicial de `CLAUDE_UPSTREAM`/`CLAUDE_GATEWAY_MODEL`, valores `CLAUDE_MODELS`)
- [x] **ME2** `ReviewRequest.engine` (vacío por defecto; `models` se retiró en ME13) en `domain/models.py`
- [x] **ME3** `pinned_snapshot` fija `engine` y `models`: checkpoint (también con `repin`), si no el motor de la petición, si no lo publicado; checkpoint viejo → entorno
- [x] **ME23** `resolve_bindings` y `ModelRegistry.with_bindings` (revalida 009 V2, al menos una persona, comparte caché de puertos)
- [x] **ME4** `prepare_review` devuelve `Settings` con el motor de la foto; test de ida y vuelta por el checkpointer

Checkpoint: la foto conserva motor y modelos del hilo aunque cambie lo publicado; `PANEL_CONFIG_LOCK=review_engine,claude_model` bloquea.

## Bloque B — runner

- [x] **ME24** `RunBody.model` (`422` fuera de `CLAUDE_MODELS`); jaula, entorno del hijo y comprobación tras caída salen de ese modelo
- [x] **ME25** `GET /session?model=` responde por ese destino
- [x] **ME26** Fuera `backend.json`: `backend_path`, `read_choice`, `write_choice`, `current_backend`, `GET`/`POST /api/claude/backend`; el `web` borra el fichero al arrancar

Checkpoint: `POST /run` con un modelo del clúster monta la jaula del gateway sin fichero; sin `model`, manda el entorno.

## Bloque C — worker

- [x] **ME5** `run_worker` monta siempre runner y almacén de artefactos; `claude_engine` exige `CLAUDE_RUNNER_URL` y `CLAUDE_RUNNER_TOKEN` en el worker sin mirar `REVIEW_ENGINE`
- [x] **ME6** `_mount_or_requeue` devuelve motor y modelo del CLI; el grafo `claude` escribe su `dial_snapshot`; el bucle pasa el runner solo a los jobs `claude`
- [x] **ME27** `_review_runtime` monta el grafo `llm` con el registro de la review (`with_bindings`); un `ModelsConfigError` al montar va a la DLQ sin reintento
- [x] **ME28** `HttpClaudeRunner.run` y `blocker` reciben `model`; `dispatch_job` aparca por el blocker de ese modelo; el barrido suelta `session` y `gateway` por separado
- [x] **ME7** Job `claude` con el runner caído o un modelo no disponible → DLQ con motivo, sin reencolar
- [x] **ME8** `ReviewMeta.engine` y `ReviewMeta.models`; el worker los guarda al montar la review
- [x] **ME9** `agent_review/engines.py`: `EngineAnnouncer` (`healthz`, sesión y gateway cada 60 s; modelos y `bindings` de `llm`) escribe `reviews:worker:engines` con TTL; `read_engines` y `check_choice` para el `web`

Checkpoint: dos jobs seguidos con los diales cambiados entre medias usan cada uno su motor y sus modelos sin reiniciar; una reanudación conserva los suyos.

## Bloque D — API del panel

- [x] **ME10** `GET /api/config` trae `engines`; `POST /config` pasa por `check_choice` y rechaza con `400` y `field`
- [x] **ME11** La ficha trae `engine` y `models` (checkpoint, luego meta, luego entorno); `_claude_availability` usa ese motor y no `Settings`
- [x] **ME12** Cuadro de mando e historial llevan `engine` y `models` por fila (de la meta); la bandeja no cambia, ya usa `pause_kind`
- [x] **ME13** El lanzamiento lee el motor publicado y encola `pipeline_id` `panel` o `panel-claude` con `engine` (los modelos se leen al montar: enmienda de D9); la clave de cancelación en cola lo respeta

Checkpoint: con el `web` en `REVIEW_ENGINE=llm`, la ficha de una review `claude` se pinta como `claude` y dice su modelo.

## Bloque E — SPA

- [x] **ME14** `catalog.ts`: sección «Motor» y sus siete diales; `optionStates` y opciones dinámicas en `DialControl`, calculadas en `ConfigPage` desde `engines`; solo se ven los modelos del motor elegido
- [x] **ME15** `ReviewPage` usa `engine` y pinta el modelo de cada paso (o del CLI en el título); etiqueta de motor y modelos en el cuadro de mando y el historial
- [x] **ME16** `ClaudePage` sin selector de destino (`ClaudeBackendForm`, `useClaudeBackend` fuera); avisa cuando la sesión no se está usando

Checkpoint: `make frontend-check` en verde.

## Bloque F — docs y cierre

- [x] **ME17** ADR-0042 «Motor y modelo se eligen por review» (sustituye ADR-0028 §4 y la consecuencia de ADR-0037 sobre `/claude`); ADR-0028 y ADR-0037 marcados; índice de ADR
- [x] **ME18** `CONTEXT.md` (**Motor**, **Modelo**), `docs/operacion.md` §2 (`REVIEW_ENGINE`, `CLAUDE_UPSTREAM`, `CLAUDE_GATEWAY_MODEL`), §3 (`CLAUDE_RUNNER_*` obligatorios en el worker) y §5 (`engine`, `models`, `engines`, `400` de `/config`, `model` en `POST /run`, `/api/claude/backend` retirado, `pipeline_id` del lanzamiento)
- [x] **ME19** `docs/arquitectura.md` §3–5 (`reviews:worker:engines`, `ReviewMeta`, `dial_snapshot.engine`/`models`, `backend.json` retirado) y `docs/desarrollo.md` §3 (un rol nuevo aparece en el panel) y §4 (invariante: una review conserva su motor y sus modelos)
- [x] **ME20** Spec a `implementada`; índice de iniciativas y `docs/arquitectura.md` §6
- [ ] **ME21** *(humana)* Con `make up`: cambiar los diales, lanzar una review con cada motor y con modelos distintos por nodo, y comprobar la ficha de cada una

Checkpoint: `make ci` en verde.

## Bloque G — correcciones de la revisión

- [x] **ME29** Olvidar un hilo `llm` cuyo modelo fijado ya no está en `config/models.yaml` monta con el registro base y no va a la DLQ
- [x] **ME30** Olvidar no necesita el CLI: con el runner caído o sin `CLAUDE_RUNNER_URL`, el borrado de un hilo `claude` no va a la DLQ ni se aparca
- [x] **ME31** El artefacto de Claude lleva el modelo del CLI en la clave (`<sha>@<modelo>.json`): otro modelo en el mismo commit vuelve a llamar al CLI; olvidar borra los de todos los modelos
- [x] **ME32** Test de que el modelo de la review llega a `runner.run`
- [x] **ME33** Un fallo del VCS al leer el título no borra el título ya guardado en la meta

Checkpoint: `make ci` en verde.
