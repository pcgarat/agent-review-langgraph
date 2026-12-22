Última modificación: 2026-12-22 | Creado: 2026-12-21

# Plan — Trazas de la review en LangSmith (079)

> Plan de la [spec](spec.md), aprobada el 2026-12-21. Dieciséis tareas en cinco
> bloques. Las tareas están en el [todo](todo.md).

## Overview

La review ya corre dentro de un único punto del worker: `_consume` llama a
`process_request`, que hace todos los `graph.invoke` del job (primera pasada,
reanudación de una pausa, reanudación de un fix). Basta con envolver esa llamada en
un `tracing_context` construido con los diales del job para que LangGraph emita los
nodos. El resto es instrumentar lo que LangGraph no ve: el modelo, las lecturas del
bucle de herramientas y la llamada al `claude-runner`.

El orden va de dentro afuera. Primero el contrato (dependencia, diales, secreto y su
prueba), que no cambia nada visible. Después el núcleo (`tracing.py` y el
`tracing_context` del worker), que ya da el árbol de nodos. Después las fronteras
(modelo, herramientas, runner), la ficha y, al final, la medición con el PR 107 y los
documentos. Con el dial apagado, cada bloque se puede desplegar sin efecto.

## Decisiones de implementación

1. **Un solo punto de activación.** `tracing.job_context(dial_snapshot, request)` es
   un *context manager* que devuelve `tracing_context(enabled=False)` si el dial está
   apagado o falta la clave, y si no, el contexto con cliente, proyecto, metadatos y
   etiquetas. El worker lo abre alrededor de `process_request` en `_consume`. Ningún
   otro sitio del worker lee los diales de LangSmith.
2. **Un `Client` por par (endpoint, clave), en caché del proceso.** Se crea con
   `anonymizer`, `hide_inputs` y `hide_outputs` de `tracing.py` y con
   `auto_batch_tracing` por defecto (decisión 6 de la spec). Si cambia el par, se
   crea otro y el anterior se cierra con `flush` y tope.
3. **El filtro de estado decide por la ruta de la clave.** Va dentro del
   anonimizador, que es la única función que el SDK llama cuando hay uno (spec,
   enmienda a la decisión 7). Un texto bajo una clave grande del estado (`diff`,
   `contents`, `docs`, `solutions`, `change_map`), el `repr` de un `Send` y
   cualquier texto de más de 256 KiB salen como `<n bytes sha256:…>`. El prompt y la
   respuesta del modelo (`messages[i].content` y `choices[i].message.content`)
   pasan enteros en modo `completo`, con la redacción. En modo `metadatos` el cliente lleva `hide_inputs=True` y
   `hide_outputs=True`; `usage_metadata` viaja en los metadatos y se conserva.
4. **El anonimizador sale de `secrets_for`.** Los valores que tapa son los secretos
   que el proceso declara en su contrato (ADR-0022), los mismos que hoy tapa
   `redact_text`, más patrones de credenciales (`ghp_`, `github_pat_`, `sk-`,
   `xox[bp]-`, cabeceras `Authorization`). `redact_text` pasa a
   `adapters/text_utils.py` y `claude_cli.py` lo importa de ahí.
5. **`TracedLlm` envuelve siempre.** `ModelRegistry._build` devuelve
   `TracedLlm(OpenAiCompatibleLlm(...))` siempre. Fuera de contexto, `@traceable` no
   emite nada y cuesta una consulta a un `contextvar`. Así no hay un segundo camino
   de construcción que mantener.
6. **El gold set se traza como una review más,** con la etiqueta `goldset` y el
   caso en los metadatos. Es donde se miden los falsos positivos, que son el
   objetivo de la iniciativa. No se crean *datasets* ni *experiments* (no-objetivo).
   Una corrida de N casos son N trazas: cabe en el cupo.
7. **El enlace de la ficha sale de un dial.** La clave es de solo escritura
   (spec, decisión 3) y no puede pedir los UUID a la API. `review_detail.py` compone
   la URL del hilo con el dial `langsmith_project_url` y el `thread_id` de la
   review. Con el dial de LangSmith apagado o la URL vacía, no hay enlace. El
   formato del sufijo del hilo se comprueba en la interfaz con la primera traza. La URL va a un `href`: publicar una que no sea `http(s)` con host responde
   `400` (`panel_config`), y la ficha descarta su consulta y su fragmento.
8. **Los tests no salen a la red.** Un cliente falso que acumula los *runs* en
   memoria (o `Client` con un `session` falso) fija el árbol. El test de
   «inalcanzable» usa un endpoint `http://127.0.0.1:9` con tope de `flush` corto.

9. **Una sola puerta para las fronteras** (LS8–LS10). `tracing.boundary_run` abre
   el *run* de lo que LangGraph no ve y `finish` deja salidas y tokens. Ni lanza
   por la traza ni toca el error de la llamada. Sustituye a los `@traceable` de
   las fronteras: el *run* de una lectura se llama como su herramienta, que solo
   se conoce dentro de `_serve_one`, y así `langsmith` solo se importa en
   `tracing.py` (spec, enmienda a la decisión 1).

## Orden y dependencias

**Bloque A — el contrato (sin efecto visible).**

- **LS1.** `langsmith>=0.14.7` como dependencia directa en `pyproject.toml`.
- **LS2.** `redact_text` a `adapters/text_utils.py`; `claude_cli.py` lo reexporta o
  importa. Sin cambio de comportamiento.
- **LS3.** Diales `langsmith_enabled`, `langsmith_project`, `langsmith_endpoint`,
  `langsmith_payloads` y `langsmith_project_url` en `Settings`, en una sección propia
  «Trazas» (backend, Despliegue → Trazas del escritorio y migración `0025`, que los
  siembra: «Operación» es la de la semilla `0004`). Secreto
  `LANGSMITH_API_KEY` con `Secret(origin="tercero", required_in=frozenset({"worker"}),
  feature="langsmith")`. `_FEATURES["langsmith"]` e
  `INTEGRATION_SWITCHES["langsmith_enabled"]`. `LANGSMITH_API_KEY` en el
  `encrypted_regex` de `.sops.yaml` y `make env-reencrypt`. Valores en la migración
  de diales si el registro lo exige.
- **LS4.** Prueba en `scripts/credenciales.py`: un lote vacío en `POST /runs/batch`
  con la clave (es de solo escritura) contra las dos APIs regionales; `422` es
  aceptada y no crea nada. Dice en qué región vale; no puede leer el dial, que vive
  en la base.

**Checkpoint A.** Publicar `langsmith_enabled = true` sin clave responde `400`.
`make status` enseña la prueba de LangSmith. `make ci` verde.

**Bloque B — el núcleo (depende de A).**

- **LS5.** `agent_review/tracing.py`: caché de clientes, anonimizador, filtros de
  entradas y salidas, `job_context` y `flush(timeout)`.
- **LS6.** Worker: `job_context` alrededor de `process_request` en `_consume`, con
  metadatos (`review_key`, `repo`, `pr_id`, `head_sha`, motor, modelos por rol,
  versión de la política) y etiquetas (motor, `degradada`, `goldset`). `flush` con
  tope en el `finally` del job y al apagarse.
- **LS7.** Tests del núcleo: dial apagado no emite, ni con `LANGSMITH_TRACING=true`
  en el entorno; endpoint inalcanzable y respuesta `429` no tumban la review; el
  árbol de una pasada lleva los nodos; el fan-out por `Send` cuelga cada `reviewer`
  de su traza (R3); pausa y reanudación comparten `thread_id`.

**Checkpoint B.** Con el dial encendido contra un cliente falso, una review del
motor `llm` deja una traza con sus nodos. Criterios 2, 4 y 5 de la spec cubiertos
por tests.

**Bloque C — las fronteras (depende de B).**

- **LS8.** `TracedLlm` en `models_registry.py`: *run* `llm` con `system` y `prompt`,
  `usage_metadata` traducido de `LlmReply`, `ls_provider` y `ls_model_name`, error
  con `LlmError` relanzado tal cual.
- **LS9.** *Run* `tool` en `_serve_one` de `tool_loop.py` (`tracing.boundary_run`,
  decisión 9), con la herramienta, la ruta y los bytes servidos.
- **LS10.** *Run* por llamada en `HttpClaudeRunner.run` (`claude_client.py`), con la
  duración y el resultado, sin tokens.
- **LS11.** Tests: traducción del `usage`, `LlmError` relanzado, grabaciones del gold
  set intactas (el *fingerprint* no cambia), ningún secreto del contrato en un *run*
  (criterio 7), modo `metadatos` conserva `usage_metadata`.

**Checkpoint C.** Criterios 3 y 7 cubiertos. `make ci` verde.

**Bloque D — la ficha (depende de B; en paralelo con C).**

- **LS12.** Dial `langsmith_project_url`, la URL del hilo compuesta en
  `review_detail.py` y el enlace «Abrir en LangSmith» en `ReviewCard.tsx`, solo si
  hay URL. Test del backend y del componente.

**Checkpoint D.** Criterio 9 cubierto en tests.

**Bloque E — en vivo y documentos (depende de todo lo anterior).**

- **LS13.** Persona: crear la organización de LangSmith en la región UE, plan
  Developer, **sin método de pago**; generar la clave «Tracing Only», guardarla con
  `make env-edit` cuando LS3 la haya añadido a `encrypted_regex`, publicar los
  diales y, tras la primera traza, `langsmith_project_url`. Sin precios de
  modelos: `nan.builders` es tarifa plana (spec, decisión 4).
- **LS14.** Review real del PR 107 con el dial encendido: anotar en la spec el
  tamaño y el número de *runs* de la traza (criterio 8), comprobar los criterios 1 y
  2 en LangSmith y que el enlace de la ficha abre el hilo.
- **LS15.** ADR-0075 «Trazas por contexto, sin puerto propio» y documentos vivos
  (tabla de abajo).
- **LS16.** Cierre: spec `implementada`, índice, `arquitectura.md` §6 y panel.

**Checkpoint E.** Criterios 1–11 de la spec. `make ci` y `make docs-check` en verde.

## Qué se toca fuera del código

| Fichero | Cambio |
|---|---|
| `docs/operacion.md` §2 | Los cuatro diales de LangSmith |
| `docs/operacion.md` §3 | `LANGSMITH_API_KEY`: contrato, prueba, rotación; organización sin método de pago |
| `docs/arquitectura.md` §2 | `tracing.py` y las fronteras que importan `langsmith` |
| `docs/arquitectura.md` §7 | D14 acotada: queda el interior del CLI y el `fix-worker` |
| `docs/desarrollo.md` §2 | Zona de tests de trazas |
| `docs/desarrollo.md` §3 | Cómo trazar una frontera nueva (`tracing.boundary_run` y el filtro de claves) |
| `docs/desarrollo.md` §4 | Invariante: la traza nunca tumba una review |
| `docs/adr/0075-…` | Trazas por contexto, sin puerto propio; alternativas: Langfuse, `TracingPort` |
| `CONTEXT.md` | «Hilo de LangSmith», junto a **Hilo** |
| `docs/edu/09-…` §4.5 | Se activa por dial y contexto, no por entorno |
| `docs/edu/12-…` | Fuera Langfuse y `TRACING_ENABLED`; el árbol que se ve en LangSmith |

## Riesgos

| Riesgo | Mitigación |
|---|---|
| El filtro por clave deja pasar un campo grande con otro nombre. | LS14 mide la traza real; un *run* de más de 1 MB en el test de LS7 falla con el nombre de la clave. |
| El hilo de envío del SDK hace frágiles los tests. | Cliente falso síncrono en tests (decisión 8); el único test con red falsa es el de «inalcanzable», con tope corto. |
| `TracedLlm` cambia algo que las grabaciones del gold set miran. | LS11 compara el *fingerprint* con y sin decorador. |
| `langsmith_project_url` apunta a otro proyecto que `langsmith_project`. | La ficha enlaza mal, sin más daño. `operacion.md` §2 los describe juntos. |
| El cupo de 5.000 trazas se gasta en corridas del gold set. | Etiqueta `goldset` para medirlo; si pasa, el dial de muestreo de la Q3 o excluir el gold set. |
