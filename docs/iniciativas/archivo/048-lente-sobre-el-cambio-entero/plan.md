Última modificación: 2026-12-07 | Creado: 2026-12-06

# Plan: cada lente recorre el cambio entero

## Overview

Cuatro cortes independientes sobre el revisor de hoy, con lotes: la lente que
viaja (D1 y D5), la puerta de entrada (D2), la semilla del verificador (D6) y la
ventana del corrector (D7). Ninguno espera a 024 A ni a 042. El orden va de lo que
cambia el documento publicado (lente y migración) a lo que solo cambia el grafo.

## Decisiones de implementación

- **Lente.** `reviewer_prompts` guarda la lente nueva, sin las frases de salida
  anticipada. `node_prompts` gana `MAX_LENS_CHARS = 12_000`; un rol de persona
  tiene `system`, `lens` e `instructions`, y rechaza `persona`. El verificador,
  el corrector y `cli` conservan `persona`. `role_body` rellena una lente que
  falte con la de fábrica, como hoy hace con `persona`.
- **Montaje.** `LlmReviewer` recibe `lens` y arma su sistema como
  `system + "\n\n" + lens`. El bucle sigue concatenando el protocolo detrás, así
  que el orden es el de D5 sin tocar `run_tool_loop`.
- **Migración `0015`.** Una función pura, `lens_document`, convierte cada
  persona con la misma regla que `complete_node_prompts` aplica a un documento
  viejo (por ejemplo, uno restaurado del historial): una sola función,
  `upgrade_persona_body`, en `node_prompts`. Reconoce la lente de fábrica de
  0009 leyéndola del `NODE_PROMPTS_SEED` congelado. La migración también deja
  `fixer_window_lines` en el documento.
- **`arch.md`.** Sale de `src/agent_review/personas/`. `persona_texts` ya no lo
  devuelve y `0011` sigue funcionando porque recorre lo que hay.
- **Puerta.** Un módulo puro, `agent_review/gate.py`, con la tabla de D2 como
  datos (`SURFACES`) y una función `admit(diff, coverage, roles, ...)` que
  devuelve `(admitted, declined)`. Los patrones usan `class_matches` de
  `scope`. La comprobación de `CLAUDE.md` y compañía la hace `scope` con un
  `probe` inyectado, que en el grafo es `vcs.get_file` con caché. El perfil
  amplía con `scope.surfaces` (rol → globs), validado en `profile.py`.
- **Tope blando.** `ReviewContext` gana `llm_peers`, el número de personas con
  modelo admitidas. `LlmReviewer` recibe `budget_total` y, si `llm_peers > 0`,
  usa `2 × total / llm_peers`. Sin dato (un hilo de antes), sigue el tope del
  montaje.
- **Lecturas por hallazgo.** `FindingReadings` (dominio) con `served` y
  `unread_cited`. `LlmReviewer` las calcula en `_to_finding` antes de filtrar la
  evidencia y las devuelve en `ReviewerResult.finding_readings`. Una cita en la
  línea añadida o de contexto del hunk del propio hallazgo no entra en
  `unread_cited`: el verificador la recibe en el hunk. Lo que el revisor tenía
  en `CONTEXT` cuenta como leído. El merge une las del grupo bajo el id del
  representante.
- **Verificador.** `VerifierPort.verify` acepta `readings`. `run_tool_loop` gana
  `accept_final(data, result) -> str | None`: un texto rechaza el cierre y se
  añade al mensaje; solo se consulta si no es el turno final forzado. Antes del
  bucle, `LlmVerifier` pide cada ruta de `unread_cited` al lector; si no existe,
  devuelve `unproven` sin llamar. El hunk viaja como `diff_ranges` en
  `VerificationResult`, y `_adjudicate` acepta una cita que caiga en esos
  rangos.
- **Corrector.** `LlmFixer` recibe `window_lines` y arma la ventana con una
  función pura, `fix_window`, que devuelve el rango y el texto numerado.
  `OUTLINE` sale de `outline_text` si el fichero no cabe entero.
- **Resumen y panel.** `_render_summary` añade un bloque «Personas» cuando hay
  puerta. `notes_from_values` añade las mismas líneas al Log del panel. No hace
  falta tocar la SPA.
- **Escritorio.** La ficha de persona edita `lens` con la etiqueta «Lente». La
  ayuda pinta el markdown de la skill (o nada, en `arch`) en solo lectura y deja
  de decir que el modelo no recibe lo que se edita. `fixer_window_lines` entra en
  el catálogo, en la sección de parches.

## Orden y dependencias

```mermaid
flowchart LR
  L[Lente y migración] --> E[Escritorio]
  G[Puerta] --> S[Resumen y panel]
  V[Verificador] --> D[Docs y ADR]
  F[Corrector] --> D
  E --> D
  S --> D
```

1. Lente: `reviewer_prompts`, `node_prompts`, `LlmReviewer`, worker, migración.
2. Puerta: `gate.py`, `scope`, `dispatch`, tope blando, perfil.
3. Verificador: `FindingReadings`, revisor, merge, bucle, verificador.
4. Corrector: ventana, dial, worker.
5. Resumen y Log del panel.
6. Escritorio.
7. Documentación y ADR.

## Checkpoints

- Tras 1: `pytest tests/test_node_prompts.py tests/test_migrations.py` en verde y
  una persona monta `system + lente` con `instructions` sin lente.
- Tras 2–4: `pytest` entero en verde.
- Tras 6: `npm test` del escritorio en verde.
- Final: `make ci` y `make docs-check` en verde.

## Riesgos

- **Muchos tests leen la clave `persona` de las personas.** Se cambian con el
  contrato, no se esquivan.
- **Dobles de `VerifierPort` sin el parámetro `readings`.** El nodo solo lo pasa
  cuando hay lecturas que mandar; un doble antiguo sigue funcionando en los
  casos que no las tienen.
- **Un hilo en curso al desplegar.** `admitted_personas` no existe en su estado:
  `dispatch` manda a todos, como antes, y el resumen no pinta el bloque.
