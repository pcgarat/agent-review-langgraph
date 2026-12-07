Última modificación: 2026-12-07 | Creado: 2026-12-03

# Plan: el motor y el modelo de la review se eligen desde el panel

## Overview

Seis bloques en orden: motor y modelos pasan a ser diales y se fijan en el hilo; el
runner recibe el modelo en cada llamada y deja de leer `backend.json`; el worker
monta los dos motores, resuelve los modelos de cada review y lo anuncia; la API del
panel valida contra ese anuncio y dice con qué corrió cada review; la SPA lo pinta;
y la documentación se cierra. Cada bloque deja `make test` en verde por sí solo y no
cambia el comportamiento de un despliegue que no toque los diales. Spec:
[spec.md](spec.md).

## Decisiones de implementación

### Diales (D1, D11, D12, D14)

- `Settings.review_engine` pasa a
  `Annotated[Literal["llm", "claude"], Dial("Motor", …)]`. El validador
  `_normalize_review_engine` se queda (mayúsculas y espacios del entorno). `"Motor"`
  entra la primera en `SECTIONS` de `panel_config.py` y de
  `frontend/src/pages/config/catalog.ts`.
- Cinco diales `llm_model_<rol>` (`correctness`, `security`, `arch`, `verifier`,
  `fixer`), `Annotated[str, Dial("Motor", …)] = ""`. Valores: `""` (el del YAML),
  `"off"` (sin modelo) o el nombre de un modelo del registro. `panel_config` solo
  comprueba que es texto: no conoce el registro. El nombre de cada dial sale de
  `models_config.ROLES`, y un test lo amarra para que un rol nuevo no se quede sin
  dial.
- `claude_model`, `Annotated[str, Dial("Motor", …)]`. Un `model_validator` de
  `Settings` le da el valor inicial: `claude` con `CLAUDE_UPSTREAM=anthropic` y
  `CLAUDE_GATEWAY_MODEL` con `gateway`. Valores: `claude_backend.PANEL_CHOICES`
  (pasa a `settings.py` como `CLAUDE_MODELS` para que `Settings` lo valide sin
  importar `claude_backend`).

### Foto (D2, D6)

- `pinned_snapshot` añade `engine` y `models` a la foto: `{"revision", "overrides",
  "engine", "models"}`. `models` es rol → modelo ya resuelto (`None` = sin modelo);
  con `claude`, `{"cli": <claude_model>}`.
- Con hilo, `engine` y `models` salen del checkpoint **también con `repin=True`**
  (D2). Sin hilo, de `ReviewRequest.engine`/`models` o, sin ellos, de lo publicado
  ya aplicado. Un checkpoint sin `engine` da el `REVIEW_ENGINE` del entorno del
  worker; sin `models`, se resuelven otra vez desde lo publicado (es lo que hacía la
  review antes de 036: `bindings` del YAML).
- `prepare_review` devuelve unos `Settings` con `review_engine` igual al de la foto.
  `build_runtime` sigue bifurcando por ese campo.
- El grafo `claude` escribe su foto: `_review_runtime` deja de devolver
  `dial_snapshot=None` para `claude`. Los dos grafos comparten `ReviewState`, que ya
  tiene el canal.

### Modelos de `llm` por review (D12, D13)

- `models_config.resolve_bindings(yaml_bindings, dials) -> dict[str, str | None]`:
  `""` deja el del YAML, `"off"` da `None`, otro valor lo sustituye.
- `ModelRegistry.with_bindings(bindings)` devuelve un registro con los mismos
  proveedores y modelos y otros `bindings`, construido otra vez con `ModelsConfig`
  para que el validador de 009 V2 y el de modelo declarado corran igual que al
  arrancar. Comparte la caché de puertos: dos reviews con el mismo modelo usan la
  misma instancia. Un `ModelsConfigError` al montar es un fallo permanente (D5): DLQ
  con el motivo, sin reintento.
- «Al menos una persona encendida» se comprueba en `resolve_bindings` con el mismo
  error.
- `_review_runtime` pasa a `build_runtime` el registro de la review. Reviewers,
  verificador y fixer ya piden `port_for(rol)` a ese registro.

### Runner (D15)

- `RunBody.model: str | None`, validado contra `CLAUDE_MODELS` (`422` si no).
  `_upstream`, `_session_blocker` y `_reject_session_if_invalid` reciben el backend
  resuelto con `resolve_backend(model, settings)`, no `current_backend`.
- `GET /session?model=`: mismo valor y mismo defecto. Sin `model`, el destino de
  `CLAUDE_UPSTREAM`.
- `claude_backend.py` pierde `backend_path`, `read_choice`, `write_choice` y
  `current_backend`. El `web` borra `backend.json` al arrancar (D17) y pierde
  `GET`/`POST /api/claude/backend`.

### Worker (D3–D5, D10)

- `run_worker` construye siempre `HttpClaudeRunner` y `ClaudeArtifactStore`. La
  condición `claude_engine` de `settings._FEATURES` exige `CLAUDE_RUNNER_URL` y
  `CLAUDE_RUNNER_TOKEN` en el worker sin mirar `review_engine`.
- `_mount_or_requeue` devuelve también motor y modelo del CLI. El bucle pasa runner
  y almacén a `dispatch_job` solo en los jobs `claude`. `HttpClaudeRunner.run` y
  `blocker` reciben `model`; `dispatch_job` aparca por el blocker de **ese** modelo.
- El barrido suelta lo aparcado por motivo: `session` cuando `GET /session?model=claude`
  responde activo; `gateway` cuando lo hace con un modelo del clúster.
- Fallo visible (D5): motor `claude` con el runner no disponible en el anuncio, o un
  modelo que no está, va a la DLQ con motivo y sin reencolar.
- Anuncio: `agent_review/engines.py` (lo importan worker y `web`). `EngineAnnouncer`,
  un hilo junto al latido, escribe `reviews:worker:engines` (JSON, TTL 180 s) cada
  60 s:

  ```json
  {"llm": {"available": true, "reason": "",
           "models": ["deepseek-v4-flash", "gemma4", "…"],
           "bindings": {"correctness": "deepseek-v4-flash-revisor", "security": null, "…": "…"}},
   "claude": {"available": true, "reason": "",
              "models": {"claude": {"available": true, "warning": "sin sesión de Claude"},
                         "deepseek-v4-flash": {"available": false, "reason": "gateway sin respuesta"}}}}
  ```

  `GET /healthz` del runner decide `claude.available`; `GET /session?model=` decide
  cada modelo. El lector `read_engines` y la validación `check_choice(effective,
  engines)` viven en el mismo módulo para que el `web` las use.

### Metadatos y panel (D6, D9, D16)

- `ReviewMeta` gana `engine: str = ""` y `models: dict[str, str | None] = {}`. El
  worker los guarda al montar la review, antes de invocar el grafo.
- `ReviewRequest` gana `engine` y `models` (vacíos por defecto). Los rellena solo
  `ReviewLauncher.launch`, que recibe lo publicado desde el endpoint.
  `PANEL_PIPELINE_ID` se queda como `panel` y se añade `panel-claude`; la clave de
  cancelación de un job en cola lo respeta.
- `GET /api/config` añade `engines` (el anuncio, o `null`). `POST /config` pasa el
  documento por `check_choice` y responde `400` con `field` si el motor o un modelo
  no está disponible, o si el verificador coincide con una persona encendida.
- La ficha añade `engine` y `models` (checkpoint, luego meta, luego entorno para el
  motor) y `_claude_availability` recibe el motor de la review en vez de `Settings`.
  Las filas del cuadro de mando y del historial llevan `engine` y `models`.

### SPA

- `catalog.ts`: sección «Motor» con los siete diales. `DialControl` gana
  `optionStates?: Record<string, {disabled: boolean; note: string}>` y
  `options` dinámicas para los modelos, calculadas en `ConfigPage` desde `engines`.
  No van en `DialSpec`: el catálogo es estático y esto cambia con el worker.
- `ConfigPage` muestra los diales de modelo del motor elegido en el borrador.
- `ReviewPage` usa `engine`; con `llm` pinta el modelo junto a cada paso que lo usa
  (`reviewer` por rol, `verify`, `fix`); con `claude`, en el título. Cuadro de mando
  e historial, etiqueta con motor y modelos.
- `ClaudePage` pierde `ClaudeBackendForm` y `useClaudeBackend`, y avisa si el motor
  publicado no es `claude` o el modelo no es `claude`.

### ADR

`0042`, «Motor y modelo se eligen por review»: sustituye ADR-0028 §4 y la
consecuencia de ADR-0037 sobre `/claude`. ADR-0028 y ADR-0037 se marcan.

## Orden y dependencias

```mermaid
flowchart LR
    A["Bloque A<br/>diales y foto"] --> B["Bloque B<br/>runner"]
    A --> C["Bloque C<br/>worker"]
    B --> C
    C --> D["Bloque D<br/>API del panel"]
    D --> E["Bloque E<br/>SPA"]
    E --> F["Bloque F<br/>docs y cierre"]
```

B es independiente del grafo, pero C le manda `model` a `POST /run`. D necesita el
anuncio y la meta que escribe el worker (C). E consume los campos nuevos de D.

## Checkpoints

- **A:** `pinned_snapshot` devuelve motor y modelos del checkpoint aunque lo
  publicado sea otro y aunque `repin=True`; un checkpoint sin `engine` da el del
  entorno. `resolve_bindings` y `with_bindings` rechazan el verificador repetido y
  la review sin personas. `PANEL_CONFIG_LOCK=review_engine,claude_model` bloquea.
  `make test` en verde.
- **B:** `POST /run` con `model=deepseek-v4-flash` monta la jaula del gateway sin
  `backend.json`; sin `model`, el entorno. `GET /session?model=` responde por ese
  destino. `make test` en verde.
- **C:** con cola y checkpointer en memoria, dos jobs seguidos con los diales
  cambiados entre medias usan cada uno su motor y sus modelos sin reiniciar; una
  reanudación conserva los suyos; un job `claude` con el runner caído acaba en la
  DLQ con su motivo. El anuncio refleja `healthz`, la sesión y el gateway.
- **D:** `GET /api/config` trae `engines`; `POST /config` con un modelo no anunciado
  o un verificador repetido da `400` con `field`. La ficha de una review `claude`
  trae `engine: "claude"` y su modelo aunque el `web` arranque con
  `REVIEW_ENGINE=llm`. Lanzar con `claude` publicado encola `panel-claude`.
- **E:** `make frontend-check` en verde. «Motor» muestra los modelos del motor
  elegido, con lo no disponible deshabilitado y su motivo.
- **F:** `make ci` en verde y documentos vivos al día.

## Riesgos

Los de la spec §5. Además:

- **El serde del checkpointer.** `dial_snapshot` sigue siendo un `dict` de
  primitivos (`models` es `dict[str, str | None]`); no exige tocar la allowlist. Un
  test de ida y vuelta por el checkpointer lo confirma.
- **Despliegue desacompasado.** Un `web` nuevo con un worker viejo publicaría diales
  que el worker ignora. Como en ADR-0029, `web` y worker se despliegan juntos; el
  ADR lo dice.
- **Runner viejo con worker nuevo.** Un `model` desconocido en `RunBody` lo ignora
  pydantic y el runner usaría su entorno. Se despliegan juntos con `make up`.
- **Sondeo del registro con modelos que no tienen `binding`.** `probe()` solo mira
  los bindeados; un modelo elegido en el panel que el proveedor no lista se descubre
  en la primera llamada. El anuncio no lo sondea: costaría una llamada por modelo.
- **Tests que fijan `review_engine` en `Settings`.** Los de arranque por entorno
  siguen valiendo. Los del panel que parchean `get_settings().review_engine` pasan a
  fijar el motor en la meta. Los de `backend.json` se retiran con él.
