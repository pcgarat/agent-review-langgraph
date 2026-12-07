Última modificación: 2026-12-07 | Creado: 2026-12-06

# Cada lente recorre el cambio entero

> **Estado:** implementada
>
> **Implementada:** 2026-12-06. La lente vive en `node_prompts.lens` (migración
> `0015`, [ADR-0055](../../../adr/0055-la-ficha-edita-la-lente.md)), la puerta en
> `agent_review.gate`, las lecturas por hallazgo en `finding_readings` y la ventana
> del corrector en `fix_window`. La comprobación humana del despliegue (LN18) se
> cerró el 2026-12-07 y la iniciativa pasó a `archivo/`.
>
> **Aprobación 2026-12-06.** Las preguntas abiertas se cierran con las propuestas
> de la spec: el markdown de la skill queda en la ayuda del nodo, de solo lectura;
> `previous_comments` no entra con el motor `llm`; los números de fábrica se
> quedan como están. La obligación de cobertura (antes D1), los dos cupos (antes
> D3) y la apertura sin cuerpos (antes D4) se entregaron aquel día al borrador de
> [042](../../042-revision-en-profundidad/spec.md). Aquí queda lo que no dependía
> de ese bucle: lo que antes era el bloque 1.
>
> **Enmienda 2026-12-07.** Lo entregado a 042 aquel día se descartó al reescribir
> su spec. No hay obligación de recorrer el índice, ni dos cupos, ni apertura sin
> cuerpos. El detalle está en las alternativas descartadas de esa spec.

La petición del 2026-12-06: cada revisor que entra mira el cambio completo, y cada
uno lo juzga con una pregunta distinta. Hoy tres cosas bajan el resultado antes de
que el modelo empiece a leer: el lote, el volcado de contexto igual para todas las
personas y una ficha que edita un texto que el modelo no recibe. El lote se queda:
es el tamaño que cabe en el stream. El volcado y la conversación única que iban a
sustituirlo se descartaron al reescribir
[042](../../042-revision-en-profundidad/spec.md) el 2026-12-07. Esta iniciativa
resuelve el resto, que no depende de ese bucle.

Dos textos que esta spec no mezcla:

- **Lente.** El párrafo que dice qué cazar y qué callar. Su fábrica está en
  `reviewer_prompts` y hasta ahora viajaba como prefijo de `instructions`,
  delante del contrato JSON.
- **Persona.** El markdown largo de la skill (o de `src/agent_review/personas/`)
  que la ficha edita desde [044](../044-persona-en-la-ficha/spec.md). No se envía.

## Objetivo

Solo entran al fan-out las personas que tienen superficie en el cambio, y el
resumen dice quién entró y por qué. Quien entra solo publica hallazgos de su
lente, y la lente de fábrica ya no le manda devolver vacío antes de leer. La ficha
de una persona edita su lente, y esa lente es la que recibe el modelo. El
verificador contrasta el hallazgo con lo que el revisor no leyó. El corrector ve,
numerada, la línea que tiene que cambiar.

## No-objetivos

- El motor `claude`. El CLI ya recorre el checkout con la skill. La línea de
  invocación y la guarda de peer externo siguen como en
  [041](../041-instrucciones-por-nodo/spec.md).
- El bucle de [042](../../042-revision-en-profundidad/spec.md): el cuaderno entre
  lotes, `read_diff` y quitar el tope de hallazgos del prompt. Esta iniciativa
  corre sobre el revisor con lotes.
- Partir la persona en `plan` / `read` / `review`. Sigue siendo la parte B de
  [024](../024-contexto-conversacional-del-bucle/spec.md), y solo con número.
- Un investigador compartido. Cada persona que entra hace su pasada.
- Un lector de hilos de review anteriores. Por eso `previous_comments` no entra
  con el motor `llm` (ver la tabla de la puerta).
- Cambiar el anclaje de publicación.
- La ficha del verificador, del corrector y de `cli`. Siguen enseñando su
  documento, que no se envía, como en 044.

## Decisiones

| | Decisión | Por qué |
|---|---|---|
| D1 | La lente dice qué hallazgo emitir y cuál callar. La lente de fábrica pierde las frases que devuelven `{"findings": []}` si el diff «no es de su superficie» y conserva las exclusiones de emisión. Recorrer el cambio entero no es de esta iniciativa: el borrador de 042 que lo exigía se descartó el 2026-12-07. | Esa frase es un filtro que el modelo aplica antes de leer. Quién tiene superficie lo decide la puerta (D2), no el modelo. |
| D2 | La puerta corre en `scope`, sobre el diff ya filtrado (un ignorado no despierta a nadie), y solo decide entre las personas que tienen modelo: no enciende a ninguna. La superficie es un dato del rol (clase, patrón de ruta o churn), no una frase del prompt. `scope` escribe en el estado `admitted_personas` (rol → motivo) y `declined_personas` (las que tenían modelo y no entraron), y `dispatch` solo manda a las admitidas. Las personas sin modelo de rol (la estática) no pasan por la puerta. El perfil del repo puede añadir patrones por rol en `scope.surfaces`, igual que `scope.classes` añade clases: amplía, nunca sustituye. El tope blando por persona (017 B10) se calcula con las admitidas. | Despertar a diecisiete personas en un cambio de documentación paga diecisiete pasadas para que catorce devuelvan vacío. Dejar la decisión al modelo es la salida anticipada que D1 quita. Con el tope calculado sobre las encendidas, quien entra recibe menos presupuesto sin motivo. |
| D5 | En las diecisiete personas, la ficha edita la lente y la lente viaja. **Clave:** `lens`, tope 12 000 caracteres, no vacía. **Montaje:** sistema = `system` + lente + protocolo de herramientas; `instructions` = solo el contrato JSON. «Restaurar valores» deja la lente de fábrica de `reviewer_prompts`. La clave `persona` sale de las diecisiete personas. El markdown de la skill no se envía con el motor `llm` y queda en la ayuda del nodo, de solo lectura. **Migración**, por persona: si `instructions` termina con el contrato de fábrica, lo de delante pasa a `lens` (la lente de fábrica de 0009 se sustituye por la nueva, sin la salida anticipada) e `instructions` se queda con el contrato. Si no termina con él, `lens` toma la fábrica, `instructions` se conserva y la migración lo registra. Una `persona` editada no se convierte en lente, porque nunca se envió: sigue en el historial. **Despliegue:** la imagen anterior rechaza `lens`, como pasó con `persona` en `0011`; su `web` y su `worker` se paran antes de migrar. Hace falta un ADR que sustituya a [ADR-0050](../../../adr/0050-la-ficha-edita-la-persona.md) en las personas: cambian sus decisiones 2, 3 y 4. | Hoy la ficha edita un documento que el worker no envía, y el enfoque que el modelo aplica es otro texto. Editar la persona no cambia la review. Convertir en lente el markdown sembrado por `0011` mandaría desde el primer día hasta 19 000 caracteres (`learnings-researcher.md`) en cada turno de cada persona. La lente va detrás del `system` para que el rol se presente antes de lo que caza. |
| D6 | El verificador sigue con su bucle y su cupo. Además del hallazgo y el hunk, recibe `served` (ruta y rango de las lecturas que sostienen la evidencia) y `unread_cited` (rutas `file:line` de `failure_scenario` y citas que el anclaje quitó de `evidence` por no estar servidas). Los dos salen de una clave de estado nueva, `finding_readings`, por id de hallazgo, que escribe el nodo `reviewer` como `finding_sources`. El merge une las lecturas del grupo. `Finding` no cambia. El hunk se registra como lectura `diff` del verificador: citar sus líneas vale como cita servida. Un `confirmed` con una ruta de `unread_cited` sin leer y con cupo restante no se acepta y el turno sigue. Una ruta de `unread_cited` que no existe en `head` cierra en el acto con `unproven`, y el motivo la nombra. Si el cupo se agota sin leerla, se guarda `unproven` y el motivo nombra la ruta. Un `refuted` se acepta sin esa lectura. El rechazo de un cierre es un gancho de `run_tool_loop`. | Sembrar solo el hunk es sembrar la prueba que eligió quien denuncia. Hoy `_filter_served_evidence` borra las citas no servidas antes de crear el hallazgo, y las lecturas del revisor viven en memoria: ni llegan a `verify` ni sobreviven a un checkpoint. `Finding` tiene un esquema espejo en `contracts/findings-schema.json`, que viene de la skill. Sin el cierre inmediato, una ruta inventada gasta todo el cupo. |
| D7 | El corrector recibe una ventana de `fixer_window_lines` líneas (fábrica 400) alrededor de la línea del hallazgo. Cerca del principio o del final se desplaza en vez de encogerse. Cada línea lleva delante su número absoluto en el fichero, como `number_diff`. Tope de 60 000 caracteres en la ventana; una línea que no cabe se corta y se anuncia. Si el fichero es más largo que la ventana y `outline_text` lo sabe indexar, se añade su índice de símbolos. Un rango propuesto fuera de la ventana es `FixNotProposed`. El intento anterior (rango, motivo, cola de los checks) se conserva. No hay herramientas. | `source[:60000]` entrega el principio del fichero, sin numerar. Un hallazgo por debajo del corte llega sin la línea que hay que cambiar. Sin números absolutos, el modelo contaría desde el principio de la ventana y el parche caería en otra línea. |
| D8 | Esta iniciativa no depende de 024 A ni de 042. Corre sobre el revisor de hoy, con lotes. Lo que antes era su bloque 2 se entregó al borrador de 042 y se descartó al reescribirla el 2026-12-07. | La cadena 023 K3 → 024 LB1 → 024 A → 042 dejaría esperando arreglos que no dependen de ella, como la ventana del corrector. Dos borradores no pueden mandar a la vez sobre la apertura y el cupo. |

D3 y D4 de la versión en borrador se entregaron al borrador de 042 y allí se descartaron el 2026-12-07. No se reutilizan.

### Puerta de entrada (D2)

Clase es la de `scope` (`code`, `config`, `test`, `docs`). Churn es el de `scope.churn`
(líneas añadidas más quitadas) sobre ficheros `code`. Un patrón `**/x` casa también
`x` en la raíz, como `class_matches`. No se usan llaves: cada extensión es un
patrón. `path_matches` no cambia, porque lo comparten las guardas de política.

| Rol | Entra cuando |
|---|---|
| `correctness`, `security`, `arch` | El diff tiene al menos un fichero |
| `testing` | Hay algún fichero `code` o `test` |
| `performance`, `reliability`, `api_contract` | Hay algún fichero `code` o `config` |
| `maintainability` | Churn ≥ 200, o el diff renombra o mueve un fichero `code` |
| `adversarial` | Churn ≥ 50 |
| `project_standards` | El perfil declara `context_docs`, o en `head` existe `CLAUDE.md`, `AGENTS.md` o `CODING_STANDARDS*` en la raíz o en un directorio ancestro de un fichero del diff. Se comprueba con `get_file` en `scope`, con caché por ruta. Si el VCS falla, entra |
| `learnings` | El perfil declara `context_docs.decisions` o `context_docs.extra` |
| `data_migration` | Alguna ruta casa `**/migrations/**`, `**/db/migrate/**`, `**/alembic/**`, `**/flyway/**`, `**/liquibase/**`, `**/*.sql`, `**/schema.rb`, `**/*backfill*` |
| `deployment_verification` | Hay superficie de `data_migration` y alguna línea añadida casa `\bDROP\b`, `\bRENAME\b` o `NOT NULL`, sin distinguir mayúsculas |
| `swift_ios` | Alguna ruta casa `**/*.swift`, `**/*.m`, `**/*.mm`, `**/*.entitlements`, `**/*.xcprivacy`, `**/*.xcdatamodeld/**`, `**/Package.swift`, `**/Package.resolved`, `**/*.storyboard`, `**/*.xib`, `**/*.pbxproj` |
| `julik_frontend_races` | Algún fichero `code` casa `**/*.js`, `**/*.jsx`, `**/*.ts`, `**/*.tsx`, `**/*.vue`, `**/*.svelte` |
| `agent_native` | Alguna ruta casa `**/.claude/**`, `**/.cursor/**`, `**/.agents/**`, `**/skills/**`, `**/AGENTS.md`, `**/CLAUDE.md`, `**/.mcp.json`, `**/*prompt*` |
| `previous_comments` | No entra con el motor `llm` (no hay lector de hilos) |

La tabla sigue el [catálogo de personas de la skill](../../../../image/claude/skills/ce-code-review/references/persona-catalog.md),
que es la fuente de las dieciséis, reducido a lo que se decide sin leer el diff:

- `project_standards` depende de que existan criterios que gobiernen lo cambiado,
  no de que el diff los toque.
- `testing` no entra por un cambio solo de configuración.
- Los umbrales de `maintainability` y `adversarial` son los de la skill.
- `julik_frontend_races` incluye `.js` porque los controladores Stimulus de
  Symfony con importmap son `assets/controllers/*_controller.js`.

Un cambio solo de `docs` despierta a las tres personas siempre activas y a las de
criterios, si el perfil o el repo los tienen. No despierta a tests, rendimiento ni
migraciones.

> **Enmienda 2026-12-06 (al implementar).** `VcsPort` no lista directorios, así
> que `CODING_STANDARDS*` se comprueba con los nombres `CODING_STANDARDS.md`,
> `CODING_STANDARDS` y `CODING_STANDARDS.txt`. Un `get_file` que falla con un
> error permanente cuenta como «no existe» (es lo que devuelve un 404); uno
> transitorio hace entrar a la persona. `declined_personas` no estaba en el
> borrador: sin ella, el panel, que lee el estado, no puede listar quién tenía
> modelo y no entró.

> **Enmienda 2026-12-07 (revisión del código).**
>
> - **D2.** La sonda de criterios mira la raíz y los ocho directorios ancestro más
>   someros (`STANDARDS_MAX_DIRS`), con los cinco nombres de cada directorio en
>   paralelo. Sin tope, un repo sin criterios costaba un `get_file` por nombre y
>   directorio en cada review. Un criterio más hondo no hace entrar a la persona.
>   El «no existe» es un error tipado (`errors.NotFound`): GitHub lo da con un 404
>   y `twg` cuando su error JSON declara `statusCode: 404`. Sin eso, en Bitbucket
>   todo fallo era transitorio y la persona entraba siempre.
> - **D6.** Una cita se resuelve como en el anclaje: `build.py:41` es la única ruta
>   con ese nombre en el diff, en lo leído o en CONTEXT. Un nombre sin `/` que no se
>   resuelve se descarta, porque no se distingue de un `host:puerto`. Una ruta que
>   ahora no se pudo leer (VCS caído, 5xx) no cierra el hallazgo: el lector lo
>   distingue de «no existe» (`ReadUnavailable`). Lo servido en CONTEXT cuenta
>   solo para los hallazgos del lote que lo tuvo delante.
> - **D7.** El tope de 60 000 caracteres es de la ventana entera. Si no cabe, se
>   cortan solo las líneas más largas, a la longitud justa. Un rango que toca una
>   línea mostrada cortada es `FixNotProposed`: el parche borraría lo que el modelo
>   no vio.

## Diseño o contrato

```mermaid
flowchart TD
  scope[scope: diff, puerta, admitted_personas y declined_personas]
  dispatch[dispatch: solo las admitidas]
  review[reviewer: sistema con la lente, lotes de hoy]
  merge[merge: une finding_readings del grupo]
  verify[verify: hunk, served y unread_cited]
  fix[fix: ventana numerada y outline]
  scope --> dispatch
  dispatch --> review
  review --> merge
  merge --> verify
  verify -->|después de policy y hitl| fix
```

El mensaje de cada llamada de una persona admitida:

1. Sistema: el `system` publicado, la lente publicada y, si la persona usa el
   bucle de lectura, el protocolo de herramientas que concatena el código.
2. Prompt: el contrato JSON (`instructions`) y el payload de hoy (diff numerado
   y, si cabe, `CONTEXT`). El cuaderno que 042 añade a partir del segundo lote
   no es de esta spec.

Cobertura: se mantiene `ReviewCoverage.combine`. Una persona que no entró no marca
ficheros. El resumen publicado y el Log del panel enseñan, con `admitted_personas`,
una línea por persona condicional que entró, con su motivo, y, con
`declined_personas`, la lista de las que tenían modelo y no entraron. «Sin
hallazgos» y «no entró» no se leen igual.

Estado nuevo del grafo:

| Clave | Escribe | Lee | Qué guarda |
|---|---|---|---|
| `admitted_personas` | `scope` | `dispatch`, resumen, panel | Rol → motivo de entrada |
| `declined_personas` | `scope` | resumen, panel | Roles con modelo que no entraron |
| `finding_readings` | `reviewer`, `merge` | `verify` | Id de hallazgo → `served` y `unread_cited`. El merge une las del grupo |

El verificador añade al JSON que ya envía `llm_verifier` las listas `served` y
`unread_cited`, vacías si no hay nada que contrastar.

El corrector sustituye `CONTENIDO DEL FICHERO` por `VENTANA` (líneas `start–end`
y el texto, cada línea con su número) y, si el fichero no cupo y se puede indexar,
`OUTLINE`. La fábrica de `FIXER_SYSTEM` deja de decir «el contenido completo del
fichero».

Dial que esta iniciativa añade:

| Dial | Fábrica | Qué acota |
|---|---|---|
| `fixer_window_lines` | `400` | Líneas de la ventana del corrector |

Los diales de los dos cupos no se crearon: el borrador de 042 que los definía se descartó el 2026-12-07.

## Riesgos

- **La puerta deja fuera un defecto de una superficie mal descrita.** Un fallo
  de seguridad en un `.vue` lo sigue viendo `security`, que entra siempre. El
  riesgo está en las personas con patrón de ruta. Se corrige en la tabla de D2 o,
  sin sacar versión, con `scope.surfaces` en el perfil.
- **Con la configuración de fábrica la puerta no filtra a nadie.** Los bindings
  de fábrica solo dan modelo a `correctness`, `fixer` y `verifier`. El ahorro
  aparece cuando el operador enciende personas.
- **Mandar la lente desde el sistema cambia el fingerprint.** Las grabaciones
  hechas con la lente en `instructions` no se reproducen.
- **ADR-0050 queda sustituido en las personas.** Editar la lente pasa a cambiar
  la llamada. Una `persona` editada no viaja: queda en el historial y el operador
  tiene que llevar a la lente lo que quiera conservar.
- **Un worker viejo durante el despliegue.** La migración de D5 quita la lente de
  `instructions`. Si la imagen anterior siguiera en marcha, revisaría sin lente.
  Por eso se para antes, como con `0011`.
- **`confirmed` que baja a `unproven` esconde un verificador sin cupo.** El
  motivo tiene que nombrar la ruta no leída, para que la tarjeta no lo lea como
  «el hallazgo era flojo».
- **Sin una obligación de recorrer el cambio entero, la lente sin salida
  anticipada puede devolver vacío igual.** El borrador de 042 que la exigía se
  descartó el 2026-12-07. Quitar la frase no obliga a leer. Lo que cambia es que
  la puerta ya no deja entrar a quien no tiene superficie, así que el vacío de
  quien entra es una respuesta, no un filtro de entrada.

## Criterios de hecho

- Con `correctness`, `security`, `testing` y `swift_ios` encendidas y un diff
  con código y sin Swift, `admitted_personas` contiene las tres primeras con su
  motivo y no `swift_ios`. Una persona sin modelo no aparece nunca.
- `migrations/Version20241201.php`, `assets/controllers/hello_controller.js`,
  `.claude/settings.json` y `schema.sql`, en la raíz o en un subdirectorio,
  despiertan a `data_migration`, `julik_frontend_races`, `agent_native` y
  `data_migration`. Un `package-lock.json` ignorado no despierta a nadie. Un
  patrón de `scope.surfaces` despierta a su rol.
- El tope blando por persona se calcula con las admitidas.
- El resumen publicado lista las personas condicionales que entraron, con su
  motivo, y las que no entraron.
- El sistema que llega al modelo es `system`, lente publicada y protocolo, en ese
  orden, e `instructions` ya no contiene la lente. Publicar otra lente cambia el
  sistema. «Restaurar valores» deja la lente de fábrica, sin la salida anticipada.
- Tras la migración, una persona con `instructions` de fábrica tiene la lente
  nueva en `lens` y solo el contrato en `instructions`. Una con `instructions`
  editadas que terminan en el contrato conserva su prefijo como lente.
- Un hallazgo cuyo `failure_scenario` cita un fichero que el revisor no sirvió
  no queda `confirmed` si el verificador no leyó esa ruta y aún tenía cupo. Con
  el cupo agotado se guarda `unproven` y el motivo nombra la ruta. Si la ruta no
  existe en `head`, cierra con `unproven` sin gastar más turnos. Un `refuted` se
  guarda aunque esa ruta no se haya leído. Citar una línea del hunk vale como
  cita servida.
- Un fichero de más de 60 000 caracteres con el hallazgo en la última línea
  llega al corrector con esa línea dentro de `VENTANA`, con su número absoluto.
  Un rango propuesto fuera de la ventana es `FixNotProposed`.

Documentación:

- `make ci` y `make docs-check` en verde.
- Un ADR nuevo para D5. ADR-0050 pasa a `Sustituido por` en lo que toca a las
  personas, y 044 recibe una enmienda con fecha. Las dos sustituyen el aviso del
  2026-12-06 que ya llevan.
- `CONTEXT.md` define lente, puerta de entrada y persona admitida, y corrige la
  entrada de `node_prompts`.
- `docs/arquitectura.md` §3–4 describe `admitted_personas`, `declined_personas`,
  `finding_readings`, la ventana del corrector y la semilla del verificador.
- `docs/operacion.md` §2 lista `fixer_window_lines` y la clave `lens`.
- `docs/desarrollo.md` §3: añadir una persona exige declarar su superficie.
- El escritorio ofrece `fixer_window_lines`. La ficha de una persona se llama
  «Lente» y la ayuda deja de decir que el modelo no recibe lo que se edita.
- `src/agent_review/personas/fixer.md` y `verifier.md` describen lo que reciben.
  `arch.md` sale de la fábrica de la ficha y la excepción de
  `.agents/rules/documentacion.md` §1 se ajusta.
- 042 quedó enmendada al aprobar esta spec. El 2026-12-07 esa enmienda se
  sustituyó: ver la nota de estado de 042.

## Preguntas abiertas

Ninguna. Se cerraron al aprobar (ver la nota del estado).
