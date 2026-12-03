Última modificación: 2026-12-03 | Creado: 2026-12-03

# Plan: el motor de la review se elige desde el panel

## Overview

Cinco bloques en orden: el motor pasa a ser un dial y se fija en el hilo; el worker
monta los dos motores y elige por job; la API del panel publica qué motores hay y con
cuál corrió cada review; la SPA lo pinta; y la documentación se cierra. Cada bloque
deja `make test` en verde por sí solo y no cambia el comportamiento de un despliegue
que no toque el dial. Spec: [spec.md](spec.md).

## Decisiones de implementación

- **Dial.** `Settings.review_engine` pasa a
  `Annotated[Literal["llm", "claude"], Dial("Motor", …)]`. El validador
  `_normalize_review_engine` se queda (mayúsculas y espacios del entorno). `"Motor"`
  entra la primera en `SECTIONS` de `panel_config.py` y de `frontend/src/pages/config/catalog.ts`.
- **Motor fijado en la foto (D2).** `pinned_snapshot` añade `engine` a la foto. Si el
  hilo existe, `engine` sale del checkpoint **también con `repin=True`**; si no, del
  `ReviewRequest.engine` o, sin él, del documento publicado ya aplicado. Un
  checkpoint anterior a esta iniciativa no trae `engine`: se usa el `REVIEW_ENGINE`
  del entorno del worker, que es el motor con el que corrió.
- **El grafo `claude` escribe su foto.** `_mount_review` deja de devolver
  `dial_snapshot=None` para `claude`: los dos grafos comparten `ReviewState`, que ya
  tiene el canal. Sin esto no hay de dónde leer el motor al reanudar.
- **Motor efectivo.** `prepare_review` devuelve unos `Settings` con `review_engine`
  igual al motor de la foto. `build_runtime` sigue bifurcando por ese campo, sin
  cambios.
- **`ReviewRequest.engine`** (`"" | "llm" | "claude"`, por defecto vacío) en
  `domain/models.py`. Lo rellena solo `ReviewLauncher.launch`, que recibe el motor
  publicado desde el endpoint. `PANEL_PIPELINE_ID` se queda como `panel` y se añade
  `panel-claude`. La clave de cancelación de un job en cola pasa a
  `repo:pr::panel-claude` cuando toca.
- **Worker con los dos motores (D3).** `run_worker` construye `HttpClaudeRunner` y
  `ClaudeArtifactStore` si `claude_runner_url` y `claude_runner_token` no están
  vacíos, sea cual sea `REVIEW_ENGINE`. `_mount_or_requeue` devuelve también el
  motor, y el bucle pasa `claude_runner`/`claude_store` a `process_job` solo si ese
  motor es `claude`. `_cooldown_wait` y el parking ya miran `claude_runner is None`,
  así que un job `llm` no los toca.
- **Fallo visible (D5).** Si el motor del job es `claude` y el worker no tiene
  runner, `queue.dead_letter(request, reason="motor claude no disponible", …)`. No se
  reencola: reintentar no lo arregla.
- **Anuncio (D4, D10).** Un hilo `EngineAnnouncer` en `worker/engines.py`, junto al
  latido, escribe `reviews:worker:engines` (JSON, TTL 180 s) cada 60 s:
  `{"llm": {"available": true}, "claude": {"available": bool, "reason": str}}`. La
  salud del runner es `GET {CLAUDE_RUNNER_URL}/healthz` con timeout corto; los
  motivos son los de la spec §4.2. La lectura vive en el mismo módulo para que la
  use el `web`.
- **Metadatos.** `ReviewMeta` gana `engine: str = ""`. El worker lo guarda al montar
  la review, antes de invocar el grafo. Una meta sin `engine` (vieja o caducada) se
  lee como el `REVIEW_ENGINE` del `web`.
- **API del panel.** `GET /api/config` añade `engines` (el anuncio, o `null` si no
  hay). `POST /config` rechaza con `400` publicar `review_engine=claude` si el
  anuncio no lo da como disponible; `llm` siempre se acepta. La ficha añade `engine`
  y `_claude_availability` recibe el motor de la review en vez de `Settings`. Las
  filas del cuadro de mando y del historial llevan `engine`.
- **SPA.** `DialSpec` gana `disabledOptions?: Record<string, string>` (valor →
  motivo) que `ConfigPage` rellena desde `engines`. `DialControl` pinta esas
  opciones deshabilitadas con el motivo debajo. `ClaudePage` avisa si el motor
  publicado es `llm`. `ReviewPage` usa `engine` en vez de deducirlo de `claude`.
- **ADR.** El siguiente número libre al escribirlo (hoy `0041`: `0040` está en el
  árbol sin commitear). ADR-0028 pasa a «Aceptado (punto 4 sustituido por …)».

## Orden y dependencias

```mermaid
flowchart LR
    A["Bloque A<br/>dial y fijación"] --> B["Bloque B<br/>worker"]
    A --> C["Bloque C<br/>API del panel"]
    B --> C
    C --> D["Bloque D<br/>SPA"]
    D --> E["Bloque E<br/>docs y cierre"]
```

B necesita la foto con `engine` (A). C necesita el anuncio y la meta que escribe el
worker (B). D consume los campos nuevos de C.

## Checkpoints

- **A:** `pinned_snapshot` devuelve el motor del checkpoint aunque el publicado sea
  otro y aunque `repin=True`; un checkpoint sin `engine` da el del entorno. Publicar
  `review_engine` desde `document_for` funciona y `PANEL_CONFIG_LOCK=review_engine`
  lo bloquea. `make test` en verde.
- **B:** con un worker de cola y checkpointer en memoria, un job con el dial en
  `claude` llama al runner falso y otro con `llm` no lo llama, sin reiniciar. Una
  reanudación de un hilo `claude` con el dial en `llm` monta el grafo `claude`. Sin
  runner, un job `claude` acaba en la DLQ con su motivo. El anuncio refleja URL,
  token y `healthz`.
- **C:** `GET /api/config` trae `engines`; `POST /config` con `claude` no disponible
  da `400`. La ficha de una review `claude` trae `engine: "claude"` y `claude` no
  nulo aunque el `web` arranque con `REVIEW_ENGINE=llm`. Lanzar con `claude`
  publicado encola `pipeline_id=panel-claude` y `engine=claude`.
- **D:** `make frontend-check` en verde. El selector del motor aparece en «Motor»,
  con `claude` deshabilitado y su motivo cuando no está.
- **E:** `make ci` en verde y documentos vivos al día. Comprobación en el despliegue
  con el perfil `claude`: cambiar el dial y lanzar una review con cada motor.

## Riesgos

Los de la spec §5. Además:

- **El serde del checkpointer.** `dial_snapshot` es un `dict` de primitivos; añadir
  `engine` no exige tocar la allowlist. Un test de ida y vuelta por el checkpointer
  lo confirma.
- **Despliegue desacompasado.** Un `web` nuevo con un worker viejo publicaría un
  motor que el worker ignora (lo lee del entorno). Como en ADR-0029, `web` y worker
  se despliegan juntos; el ADR lo dice.
- **Tests que fijan `review_engine` en `Settings`.** Los de `tests/test_review_engine.py`,
  `tests/test_claude_graph.py` y `tests/test_web_review_detail.py` cubren el arranque
  por entorno, que sigue valiendo. Los del panel que parchean
  `get_settings().review_engine` pasan a fijar el motor en la meta.
