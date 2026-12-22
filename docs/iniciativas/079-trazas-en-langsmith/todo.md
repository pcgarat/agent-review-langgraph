Última modificación: 2026-12-22 | Creado: 2026-12-21

# Tareas — Trazas de la review en LangSmith (079)

> Lista de la [spec](spec.md) y el [plan](plan.md). Marcar `[x]` en el commit que
> cierra cada tarea.

## Bloque A — el contrato

- [x] **LS1** `langsmith>=0.14.7` como dependencia directa.
- [x] **LS2** `redact_text` a `adapters/text_utils.py`, sin cambio de comportamiento.
- [x] **LS3** Diales `langsmith_enabled`, `langsmith_project`, `langsmith_endpoint`,
      `langsmith_payloads` y `langsmith_project_url`; secreto `LANGSMITH_API_KEY`
      (también en `encrypted_regex`); `_FEATURES["langsmith"]` e
      `INTEGRATION_SWITCHES["langsmith_enabled"]`.
- [x] **LS4** Prueba de la clave en `scripts/credenciales.py`, con una escritura
      vacía (la clave es de solo escritura), contra las dos APIs regionales.

**Checkpoint A.** `langsmith_enabled = true` sin clave responde `400`; `make status`
enseña la prueba; `make ci` verde.

## Bloque B — el núcleo

- [x] **LS5** `agent_review/tracing.py`: caché de clientes, anonimizador, filtros de
      entradas y salidas, `job_context` y `flush`.
- [x] **LS6** `job_context` alrededor de `process_request` en `_consume`, con
      metadatos y etiquetas; `flush` con tope al terminar el job y al apagarse.
- [x] **LS7** Tests del núcleo: dial apagado (también con `LANGSMITH_TRACING=true`),
      endpoint inalcanzable y `429`, árbol de nodos, anidamiento del fan-out, pausa y
      reanudación en el mismo hilo.

**Checkpoint B.** Una review del motor `llm` deja su traza de nodos en un cliente
falso. Criterios 2, 4 y 5 en tests.

## Bloque C — las fronteras

- [x] **LS8** `TracedLlm` en `ModelRegistry._build`, con `usage_metadata`,
      `ls_provider`, `ls_model_name` y `LlmError` relanzado.
- [x] **LS9** *Run* `tool` en `_serve_one` de `tool_loop.py` (`tracing.boundary_run`).
- [x] **LS10** *Run* por llamada en `HttpClaudeRunner.run`, con su duración.
- [x] **LS11** Tests: `usage`, `LlmError`, *fingerprint* de las grabaciones, ningún
      secreto en un *run*, modo `metadatos` con `usage_metadata`.

**Checkpoint C.** Criterios 3 y 7 en tests. `make ci` verde.

## Bloque D — la ficha

- [x] **LS12** «Abrir en LangSmith» en la ficha, con la URL compuesta desde el dial
      `langsmith_project_url`; sin URL, no aparece.

**Checkpoint D.** Criterio 9 en tests.

## Bloque E — en vivo y documentos

- [x] **LS13** Persona: organización de LangSmith en la región UE, plan Developer
      sin método de pago, clave «Tracing Only» en `make env-edit` (después de LS3),
      diales publicados y `langsmith_project_url` tras la primera traza.
- [ ] **LS14** Review real del PR 107: tamaño y número de *runs* anotados en la
      spec; criterios 1 y 2 comprobados en LangSmith; el enlace de la ficha abre el
      hilo.
- [x] **LS15** ADR-0075 y documentos vivos al día (tabla del plan).
- [x] **LS17** Defectos de la revisión de la rama: `langsmith_endpoint` solo acepta
      la API de LangSmith; los patrones de la redacción no tapan `desk-…`; el token
      de twg sustituido entra en los secretos; la ficha enlaza al hilo degradado si
      no hubo pasada completa; `api` y `sandbox-runner` sin la clave.
- [ ] **LS16** Cierre: spec `implementada`, índice, `arquitectura.md` §6 y panel.

**Checkpoint E.** Criterios 1–11 de la spec. `make ci` y `make docs-check` en verde.

## Fuera de la iniciativa, anotado

- El interior del CLI de Claude en LangSmith (*plugin* y salida del runner).
- *Spans* del `fix-worker` y del `sandbox-runner` colgados de la traza de la review.
- Tokens del motor `claude`: el runner no reporta `usage`.
- *Datasets* y *experiments* del gold set en LangSmith.
