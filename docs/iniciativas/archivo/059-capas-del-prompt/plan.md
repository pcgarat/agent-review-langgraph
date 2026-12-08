Última modificación: 2026-12-08 | Creado: 2026-12-07

# Plan: capas del prompt y hoja de persona

## Overview

Cada persona del motor `llm` deja de recibir la lente corta y pasa a recibir
la hoja de la skill, partida en capas con dueño y canal
([spec](spec.md)). El orquestador y las herramientas git no entran: son la
[065](../../065-orquestador-de-la-skill/spec.md) y la
[066](../../066-herramientas-de-lectura-git/spec.md). El verificador, el
corrector y `cli` no cambian de prompt; solo su ficha pierde el documento que
no viajaba.

El primer corte es el ensamblador: una función pura, comprobable contra los
ficheros, que todavía no usa nadie. Las personas no cambian de prompt hasta el
bloque 2. La medida sobre el *gold set* va en la rama, antes de mergear; sin
ella la spec no pasa a `implementada`.

## Decisiones de implementación

- **Una función.** `assemble_prompt(role, call) -> tuple[PromptSection, ...]`
  en un módulo nuevo, `src/agent_review/prompt_assembly.py`. Recibe la guía
  publicada, la raíz de `references/`, si el rol usa herramientas y sus
  `ContextLimits`, y los datos de la llamada (contexto y material). El worker
  concatena por canal: el sistema es guía, normas, contrato y protocolo; el
  usuario es contexto y material, en ese orden. La vista de la ficha llama a
  la misma función con marcadores en lugar del contexto y el material. No hay
  una segunda copia del texto.
- **Manifiesto.** Datos en el mismo módulo, no código suelto: por capa, el
  origen (clave `guide`, fichero, extracto por etiqueta o constante) y la
  lista de parches. `validate_manifest(root)` lo recorre al arrancar el worker
  y `web`. Si falta un fichero, no aparece una etiqueta o un tramo de parche no
  está exactamente una vez, el proceso no arranca.
- **Extractos de la plantilla.** Del bloque de código bajo `## Template` de
  `subagent-template.md` se toman la primera línea («You are a specialist code
  reviewer.») y las etiquetas `<calibration>`, `<output-contract>`,
  `<pr-context>` y `<review-context>`. `<persona>` y `<scope-rules>` se
  rellenan con la guía y con `diff-scope.md`. La 062 usará el mismo extractor
  por encabezado.
- **Ruta de los ficheros.** En la imagen, `references/` entero en
  `/app/ce-code-review/references`, en las dos copias del `Dockerfile`
  (`escritorio-build` y `app`). `persona_files.py` deja de leer
  `/app/ce-personas`. En los tests, la copia del repo
  (`image/claude/skills/ce-code-review/references`). El ensamblador recibe la
  raíz; no la busca por su cuenta.
- **Parches.** Cada uno es un tramo literal y contiguo de
  `subagent-template.md`, de la frase de inicio a la de fin, ambas incluidas.
  El sustituto reemplaza el tramo entero. La tabla de abajo es el contrato; el
  test compara contra el fichero.
- **Cola del contrato.** Va en código, detrás de `<output-contract>`, y solo
  añade. Pide en español `title`, `why_it_matters`, `failure_scenario` y
  `suggested_fix`; los enumerados se quedan como están. `failure_scenario` es
  obligatorio en P0, P1 y P2, con la forma «entrada o estado -> `file:line` ->
  resultado incorrecto». `context_scope` es opcional. `line` es el número que
  lleva delante la línea en el diff; las borradas no llevan número. Como
  máximo `{max_findings}` hallazgos, que el código sustituye como hoy.
- **Contexto.** `<pr-context>` lleva repo, número y enlace del PR.
  `<review-context>` lleva `Run ID` vacío, el rol como `Reviewer name`,
  `Intent` vacío hasta la 065, la lista de ficheros de la review y, en `Diff`,
  el diff numerado del lote. Detrás del bloque, el `CONTEXT` de L1 y el
  cuaderno, como hoy.
- **Mapeo.** Se queda el de `LlmReviewer`, que ya aplica L0, el filtro de
  lecturas y el invariante 007 I1 (un P0–P2 sin `failure_scenario` no es un
  `Finding`). Lo nuevo: lee `residual_risks` y `testing_gaps` de la raíz del
  objeto, como listas de texto con tope, y los deja en el `ReviewerResult`.
  `pre_existing` y `requires_verification` del modelo se ignoran.
- **Ancla 50.** En `_publish_review`, junto a la regla del refutado (011 G10):
  un hallazgo con `confidence` 50 y severidad efectiva distinta de P0 va a
  `summary_only`. Las personas estáticas emiten 75 o 100, así que la regla no
  las toca.
- **Cobertura.** El resumen lista, por persona, sus `residual_risks` y
  `testing_gaps`, con tope de líneas, en la sección de cobertura que ya pinta
  quién entró y por qué.
- **Dial.** Las personas solo tienen `guide` (`MAX_GUIDE_CHARS = 32_000`).
  Publicar `system`, `lens`, `instructions` o `persona` en una persona
  responde 400. El verificador, el corrector y `cli` pierden `persona`:
  publicarla responde 400, y un documento antiguo que la traiga se carga sin
  ella. `role_body` devuelve `guide` en una persona. «Restaurar valores» copia
  el fichero del rol.
- **`arch`.** Su fábrica es `src/agent_review/personas/arch.md`, escrito con
  la forma de un markdown de persona de la skill a partir de la lente de hoy.
  `reviewer_prompts.py` se queda con `PERSONA_ROLES`. Las constantes de
  fábrica que lee una migración anterior se congelan con su número, como ya
  se hizo con `REVIEWER_INSTRUCTIONS_BEFORE_0018`.
- **Migración 19 (`guia_de_cada_persona`).** Siembra `guide` con el fichero
  en cada persona y quita `system`, `lens` e `instructions`. Si alguno no era
  el de fábrica, registra el rol y el campo. Quita `persona` del verificador,
  el corrector y `cli`. El documento anterior queda en el historial. La misma
  función convierte en el cargador un documento antiguo restaurado del
  historial.
- **Vista del ensamblado.** `POST /api/config/node-prompts/{rol}/preview` con
  la guía en borrador devuelve las secciones (nombre, dueño, canal, tamaño y
  texto). No guarda nada; basta con la sesión de lector. La ficha la pide al
  editar, con un retardo, y la pinta de solo lectura bajo el editor de la
  guía.
- **Huella.** El sistema ya entra en el fingerprint de la llamada
  ([ADR-0017](../../../adr/0017-replay-determinista-con-fingerprint.md)). Un test
  lo fija: cambiar un byte de un fichero de `references/` que la persona usa
  cambia la huella. No se añade un hash paralelo.
- **ADR-0065.** Recoge D1, D2, D4, D7 y D9. Sustituye a ADR-0055 y a lo que
  queda vigente de ADR-0050. ADR-0047 sigue: el panel publica el texto; lo que
  cambia es qué capas son del dial. ADR-0033 no se toca.
- **Medida antes de mergear.** En la rama, sobre el *gold set* de la 064
  (`tests/eval/gold`; el del PR #3 ya no está), con la lente corta (main) y con
  la hoja (rama): tamaño
  de cada capa, tokens de prompt, `cached_tokens`, cortes de stream, descartes
  por contrato y por L0, y recall. Los números se escriben en este plan. Si el
  recall baja o los descartes suben, no se mergea. Si hay cortes de stream,
  se baja `llm_batch_max_chars` y se repite la medida (pregunta 4 de la spec).
  No hay dial para que convivan las dos formas.

### Medida del 2026-12-08

Rol `correctness`, modelo de fábrica `deepseek-v4-flash-revisor`
(`deepseek-v4-flash`), sin herramientas. Cinco casos de `tests/eval/gold`.
La lente es la de fábrica de `origin/main` (`58d64dc`): sistema 206, lente 416,
instrucciones 1687; el sistema que sale al modelo mide 624 caracteres. La hoja
es la guía de fábrica de esta rama (5818) ensamblada como la pasa el worker.

`scripts/eval.py` construye el revisor sin ese documento. Esta corrida se lo
pasó, igual que `worker/main.py`. Sin eso, las dos corridas medirían el
sistema corto del harness.

Capas de `correctness`, sin herramientas y con los marcadores de la ficha.
En vivo el sistema mide 40 190 caracteres en los cinco casos, que es la suma
de guía, normas y contrato.

| Capa | Dueño | Canal | Caracteres |
|---|---|---|---|
| guía | dial | system | 5 838 |
| normas | skill | system | 5 506 |
| contrato | código | system | 28 842 |
| protocolo | código | system | 0 |
| contexto | código | user | 284 |
| material | código | user | 0 |

| Caso | Recall hoja | Recall lente | Precisión hoja | Precisión lente | Prompt hoja | Prompt lente | `cached_tokens` hoja |
|---|---|---|---|---|---|---|---|
| `s-reembolso` | 1 | 1 | 1 | 1 | 9 655 | 1 461 | 8 704 |
| `s-reintento` | 1 | 1 | 1 | 1 | 9 367 | 1 175 | 8 704 |
| `m-pedido` | 1 | 0,6667 | 1 | 0,5 | 11 896 | 3 685 | 8 704 |
| `m-sesion` | 1 | 1 | 0,75 | 0,6 | 11 304 | 3 096 | 0 |
| `l-inventario` | 0,75 | 0,75 | 0,75 | 0,6 | 17 265 | 8 923 | 0 |
| **Global (11/12 y 10/12)** | **0,9167** | **0,8333** | **0,8462** | **0,625** | **59 487** | **18 340** | |

Cortes de stream: 0. Descartes por contrato: 0. Descartes por L0: 0. En la
lente, los tres también son 0. El único defecto que la hoja no encuentra es
`transferencia-no-rastreada` (`cruce`), que la lente tampoco encuentra: sin
herramientas el otro fichero no se lee. La hoja sí encuentra `iva-sin-escala`
(`obvio`), que la lente deja pasar. Los dos falsos positivos de la hoja no
están etiquetados (`fp_unknown`); ninguna trampa de `must_not_report` se
publicó.

El recall no baja y los descartes no suben. No hay corte que obligue a bajar
`llm_batch_max_chars`.

La regrabación (CP22) es del mismo día. `scripts/eval.py` pasa la guía de
fábrica, la misma que monta el worker, y cada caso tiene `recorded.json`. El
replay casa. El único defecto que sigue fuera es `transferencia-no-rastreada`.
En `m-sesion` el modelo publicó un fallo real que la etiqueta no tenía:
`motivo` devuelve `clases` cuando el rechazo es la racha. Quedó como
`motivo-colapsa-racha`. No hay `fp_unknown`.

### Parches

Tramos literales del bloque `## Template` de
`references/subagent-template.md`. Comprobado el 2026-12-07: cada tramo
aparece una vez y, con los seis, no queda ninguna mención a `run_dir`, al
artefacto en disco ni al retorno compacto.

| Id | Tramo (de la frase de inicio a la de fin) | Sustituto |
|---|---|---|
| A1 | `You produce up to two outputs depending on whether a run ID was provided:` … `do not attempt any file write.` | Nada |
| A2 | `2. **Compact return (always).**` … `even though the schema marks evidence as required.` | `**Return.** Return the full schema object below in your response, with every field of every finding, including why_it_matters and the evidence array. Include reviewer, residual_risks, and testing_gaps at the top level.` |
| A3 | `- Budget: you have 20 minutes of wall clock` … `so write it before you return.` | Con herramientas: ``- Budget: you have at most {max_turns} turns, {max_calls} tool requests and {calls_per_turn} requests per turn. When the budget runs out, stop inspecting, return the findings you have grounded, and name what you did not reach in `residual_risks`; never guess a finding you did not inspect.`` Sin herramientas: ``- You have no tools. Review only what this message contains, and name what you could not check in `residual_risks`; never guess a finding you did not inspect.`` |
| A4 | `- You are operationally read-only.` … `to gather evidence.` | Con herramientas: `- You are read-only. You only have the tools announced to you.` Sin herramientas: `- You are read-only.` |
| A5 | `- Every finding in the full artifact file MUST` … `applies to the disk artifact only.` | `- Every finding MUST include at least one evidence item grounded in the actual code.` |
| A6 | ``(The `Changed files:` and `Diff:` values above`` … `before reviewing.)` | `(The diff above is the batch under review. Each added or context line carries its number in the new file.)` |

Los valores de A3 salen de los `ContextLimits` del rol. Un volcado de la skill
que cambie un tramo obliga a actualizar esta tabla y el manifiesto en el
mismo cambio que la imagen.

## Orden y dependencias

```mermaid
flowchart LR
  E["1. Ensamblador, manifiesto y parches"] --> R["2. La persona lo usa"]
  R --> F["3. Dial, migración, ficha e imagen"]
  R --> P["4. Ancla 50 y cobertura"]
  F --> D["5. ADR y documentos vivos"]
  P --> D
  D --> M["6. Medida y cierre"]
```

1. Ensamblador, manifiesto, extractos, parches y cola. Sin tocar el grafo ni
   el revisor.
2. `LlmReviewer` usa las secciones y el mapeo lee `residual_risks` y
   `testing_gaps`. La huella cambia aquí.
3. Dial, migración 19, `arch.md`, `Dockerfile`, el endpoint de la vista y la
   ficha del escritorio.
4. La regla del ancla 50 y la cobertura del resumen. Solo dependen del bloque
   2 y pueden ir en paralelo al 3.
5. ADR-0065 y documentos vivos.
6. Medida en la rama. Solo entonces la spec puede pasar a `implementada`.

La 066 y la 065 dependen del bloque 1: la 066 cambia lo que dicen A3 y A4 al
anunciar herramientas nuevas, y la 065 reutiliza el extractor y el manifiesto.

## Checkpoints

- **Tras 1:** `pytest` del ensamblador en verde. El sistema de cada persona
  contiene, en orden, la guía, la calibración, `diff-scope.md`, el contrato
  con el esquema y la cola, y el protocolo si hay herramientas. No contiene
  ningún tramo de parche. Quitar una etiqueta o duplicar un tramo en una copia
  de `references/` hace fallar `validate_manifest`.
- **Tras 2:** `pytest` del revisor en verde. Un hallazgo del esquema de la
  skill con `failure_scenario` llega a `Finding`; uno de P0–P2 sin él se
  descarta. Cambiar un byte de `diff-scope.md` cambia la huella.
- **Tras 3:** `pytest` de migraciones y de la API y `npm test` del escritorio
  en verde. La vista y el worker devuelven las mismas secciones para el mismo
  rol.
- **Tras 4:** un 50 en P2 sale en el resumen y no en línea; un 50 en P0 sale
  en línea.
- **Final, antes de mergear:** la medida escrita en este plan, `make ci` y
  `make docs-check` en verde.

## Riesgos

- **Un volcado de la skill mueve una frase y el worker no arranca.** Es D3.
  El arreglo es actualizar el tramo en este plan y en el manifiesto, en el
  mismo cambio que la imagen.
- **El sistema crece a 40 000–55 000 caracteres.** El lote de 20 000 se midió
  con un sistema de unos 3 000. Si la medida ve cortes, se baja
  `llm_batch_max_chars`. Este plan no recorta normas.
- **El escritorio y el worker de la versión anterior no entienden `guide`.**
  Como en `0011` y `0015`, el `web` y el `worker` viejos tienen que estar
  parados antes de que la imagen nueva aplique la migración 19, y un
  escritorio viejo recibe 400 al publicar.
- **Las lentes afinadas dejan de viajar.** La migración las registra.
  Pasarlas a la guía es a mano.
- **Las grabaciones de personas dejan de reproducirse.** Se regrabaron al
  aceptar la medida (CP22): una grabación a medias no sirve de comparación.
