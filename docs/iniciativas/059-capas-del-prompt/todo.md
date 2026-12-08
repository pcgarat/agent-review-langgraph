Última modificación: 2026-12-08 | Creado: 2026-12-07

# Todo: capas del prompt y hoja de persona

[Spec](spec.md) · [Plan](plan.md)

## Bloque 1: el texto

- [x] **CP1** `assemble_prompt` en `prompt_assembly.py` devuelve las seis capas (`PromptSection`), en orden, con dueño y canal
- [x] **CP2** Extractos de `subagent-template.md`: la primera línea y `<calibration>`, `<output-contract>`, `<pr-context>` y `<review-context>`; `<persona>` y `<scope-rules>` se rellenan con la guía y `diff-scope.md`
- [x] **CP3** Manifiesto y `validate_manifest(root)`: un fichero o una etiqueta que falte, o un tramo que no aparezca exactamente una vez, impide arrancar el worker y `web`
- [x] **CP4** Parches A1–A6 con los tramos y sustitutos del plan; A3 y A4 según el rol tenga herramientas o no, con sus `ContextLimits`
- [x] **CP5** Cola del contrato: español en los cuatro campos, `failure_scenario` en P0–P2, `context_scope` opcional, numeración del diff y `{max_findings}`
- [x] **CP6** Capa de contexto: repo, número y enlace del PR, `Run ID` vacío, rol, `Intent` vacío, lista de ficheros y el diff numerado del lote en `Diff`

Checkpoint: `pytest` del ensamblador en verde. Ningún tramo de parche sobrevive en el texto. Una copia de `references/` sin una etiqueta o con un tramo duplicado hace fallar `validate_manifest`.

## Bloque 2: la persona lo usa

- [x] **CP7** `LlmReviewer` concatena las secciones por canal; el verificador, el corrector y `cli` no cambian de prompt
- [x] **CP8** El mapeo de `LlmReviewer` lee `residual_risks` y `testing_gaps` de la raíz, con tope, y los deja en el `ReviewerResult`; `pre_existing` y `requires_verification` del modelo se ignoran
- [x] **CP9** Test de huella: cambiar un byte de un fichero de `references/` que la persona usa cambia el fingerprint de la llamada

Checkpoint: `pytest` del revisor en verde. Un hallazgo del esquema de la skill con `failure_scenario` llega a `Finding`; uno de P0–P2 sin él se descarta.

## Bloque 3: dial, ficha e imagen

- [x] **CP10** `node_prompts`: una persona solo acepta `guide` (32 000). `system`, `lens`, `instructions` o `persona` en una persona, o `persona` en verificador, corrector y `cli`, responden 400. «Restaurar valores» copia el fichero
- [x] **CP11** `src/agent_review/personas/arch.md` a partir de la lente de hoy; `reviewer_prompts.py` se queda con `PERSONA_ROLES` y las constantes que leen migraciones anteriores se congelan
- [x] **CP12** Migración 19 `guia_de_cada_persona`: siembra `guide`, quita los campos viejos, registra los editados y quita `persona` de verificador, corrector y `cli`. El cargador convierte con la misma función un documento restaurado del historial
- [x] **CP13** `Dockerfile`: `references/` entero en `/app/ce-code-review/references` en `escritorio-build` y `app`; `persona_files.py` lee de ahí
- [x] **CP14** `POST /api/config/node-prompts/{rol}/preview`: secciones de la guía en borrador, sin guardar nada, con sesión de lector
- [x] **CP15** Escritorio: la ficha de una persona edita la guía y pinta la vista del ensamblado; en verificador, corrector y `cli`, el documento pasa a la ayuda de solo lectura

Checkpoint: `pytest` de migraciones y de la API y `npm test` del escritorio en verde. La vista y el worker devuelven las mismas secciones para el mismo rol.

## Bloque 4: resumen

- [x] **CP16** En `_publish_review`, un hallazgo de ancla 50 con severidad efectiva distinta de P0 va al resumen, no en línea
- [x] **CP17** El resumen lista por persona sus `residual_risks` y `testing_gaps`, con tope de líneas, en la cobertura

Checkpoint: un 50 en P2 sale en el resumen y no en línea; un 50 en P0 sale en línea.

## Bloque 5: decisiones y documentos

- [x] **CP18** ADR-0063. Sustituye a ADR-0055 y al resto vigente de ADR-0050; ADR-0047 y ADR-0033 siguen
- [x] **CP19** `CONTEXT.md` (capa del prompt, guía, normas comunes, contrato de salida, extracto, parche con ancla, vista del ensamblado; rol sin `persona`)
- [x] **CP20** `docs/arquitectura.md` (ensamblado y dial), `docs/operacion.md` §1 (imagen), §2 (`node_prompts`) y §5 (endpoint de la vista), y `docs/desarrollo.md` §3 (cómo añadir una persona) y §4 (invariante «lo que la ficha edita, viaja»)

Checkpoint: `make ci` y `make docs-check` en verde.

## Bloque 6: medida y cierre

- [x] **CP21** *(humana)* Medida en la rama, sobre el *gold set* de la 064 (`tests/eval/gold`), contra la lente corta: tamaño por capa, tokens, `cached_tokens`, cortes de stream, descartes por contrato y por L0, y recall. Los números van al plan. Si el recall baja o los descartes suben, no se mergea. Si hay cortes, se baja `llm_batch_max_chars` y se repite. Hecha el 2026-12-08: recall 0,9167 frente a 0,8333, sin cortes y sin descartes por contrato ni por L0
- [x] **CP22** *(humana)* Regrabar las grabaciones de personas con la hoja, después de CP21. Hecha el 2026-12-08: `make eval` pasa la guía de fábrica y los cinco casos tienen `recorded.json`. El replay casa. En `m-sesion`, `motivo` colapsa la racha en `clases`; queda etiquetado como `motivo-colapsa-racha`
- [x] **CP23** Spec `implementada`, índice y `docs/arquitectura.md` §6 al día, después de CP21

Checkpoint: medida escrita en el plan, `make ci` en verde.
