Última modificación: 2026-12-23 | Creado: 2026-12-12

# La puerta y el orquestador dicen lo mismo

> **Estado:** borrador

## Objetivo

Que, con orquestador, la puerta de entrada tenga la última palabra sobre qué
personas revisan, y que `select` decida dentro de ella con lo que la puerta ya sabe
y con lo que cuesta.

En la review del [PR 107](https://github.com/pcgarat/agent-review-langgraph/pull/107)
(`196f918`):

- `scope` declinó `project_standards`: no hay `CLAUDE.md`, `AGENTS.md` ni
  `CODING_STANDARDS*` en `head`, y la puerta lo pregunta al VCS.
- `select` la propuso y `roster()` (`orchestrator.py:100`) la aceptó. Con
  `proposed`, la lista de admitidas solo manda en `security` (`lite` y `focused`) y
  en `arch`.
- La persona gastó 302.629 tokens (9,2 % de la review), sufrió 6 cortes de stream
  y devolvió 0 hallazgos. Su nota lo explica: sin criterios citables no hay
  hallazgos de estándares.
- El tope blando por persona es `2 × total / N`, con `N = llm_peers`, que `scope`
  fija con las admitidas por la puerta (`build.py:1246`). Corrieron 11 personas y
  `N` valía 10.

El código hace lo que dice el cuerpo de
[ADR-0068](../../adr/0068-orquestador-en-el-grafo-llm.md) («`select` propone y
`roster` decide») y `CONTEXT.md` («Persona admitida»: con orquestador, el `Send`
sale del roster). El título del ADR dice lo contrario: «la puerta manda sobre
select». Una de las dos cosas está mal escrita.

## No-objetivos

- Que la ficha pinte «No se ejecutó» para una persona que corrió. Es un bug del
  recorrido y lo arregla la [075](../archivo/075-recorrido-que-cuenta/spec.md).
- Qué hallazgos emite una persona. Es la
  [070](../archivo/070-admision-sin-adivinar/spec.md).
- El presupuesto del verificador. Es la [073](../archivo/073-verificador-que-lee/spec.md).
- Cambiar las reglas de la puerta (`agent_review.gate`).

## Decisiones

1. **Manda la puerta.** *(Decidido el 2026-12-12: opción A.)* `roster()` se queda
   con la intersección de lo que propone `select` y `admitted_personas`, más
   `correctness`, que entra siempre. Una propuesta fuera de la puerta no se despacha:
   queda en un canal nuevo, `roster_rejected` (rol → «propuesta por select,
   declinada por la puerta: <motivo>»), y el log de `select` la enseña. Si la puerta
   se queda corta, se amplía con patrones del perfil (`scope.surfaces`), que es
   determinista. Descartada la opción B (que mande `select` y solo se corrija el
   título de ADR-0068): depende de que el modelo no proponga lo que no puede rendir,
   y su gasto es menos predecible.
2. **`select` sabe por qué se declinó cada persona.** `_select_note`
   (`build.py:1028`) añade las declinadas con su motivo («sin ficheros de criterios
   en `head`») y el presupuesto: total, personas admitidas y tope por persona. Hoy solo lista las admitidas y las coincidencias de
   learnings.
3. **`N` cuenta las que corren.** `llm_peers` se recalcula con el roster que se
   despacha, no con las admitidas por la puerta. Con la decisión 1 coinciden casi
   siempre; difieren cuando `select` deja fuera a una admitida.
4. **ADR.** Al aprobarse, un ADR nuevo fija que la puerta acota el roster.
   ADR-0068 no se reescribe: recibe un matiz con fecha que enlaza al nuevo.
5. **`depth` no se toca aquí.** *(Decidido el 2026-12-12.)* El dato ya queda en el
   estado (`review_depth`, `review_depth_reason`). Se revisa con las próximas reviews
   reales grandes: si con `size_band large` sale siempre `full`, la banda se calcula
   en código en una iniciativa propia y se ahorra la llamada.

## Diseño o contrato

- `roster(depth, admitted, *, proposed, …)` filtra `proposed` contra `admitted`
  antes del filtro de modelo y devuelve también los rechazados. `select` escribe
  `roster_rejected`. La [075](../archivo/075-recorrido-que-cuenta/spec.md) le da salida en
  el log de `select`.
- `_select_note` gana dos bloques, «Declinadas por la puerta» y «Presupuesto».
- `select` (o `dispatch`) actualiza `review_context.llm_peers` con el número de
  `Send` a personas con modelo.

El texto de `select` cambia, así que cambia la huella del *replay*
([ADR-0017](../../adr/0017-replay-determinista-con-fingerprint.md)) en todas las
grabaciones con orquestador.

## Riesgos

- **Se puede perder una persona útil.** Si la puerta declina por patrones algo que
  el diff sí toca, `select` ya no lo rescata. Se mide con el gold set antes de dar
  la iniciativa por hecha, y el remedio es un patrón en el perfil.
- **La decisión 3 baja el tope por persona.** Con más personas, cada una tiene
  menos margen antes del salvamento. Puede subir el número de turnos finales
  forzados.
- **Regrabar.** Las grabaciones con orquestador cambian de huella.

## Criterios de hecho

- Con `project_standards` declinada y propuesta por `select`, el `Send` no sale y
  `roster_rejected` lleva su motivo.
- `correctness` entra aunque `select` la omita y la puerta no la haya admitido.
- El prompt de `select` contiene las declinadas con su motivo y el bloque de
  presupuesto.
- `llm_peers` es igual al número de personas con modelo despachadas.
- `CONTEXT.md` («Persona admitida», «Tope blando por persona»), el ADR nuevo y el
  matiz de ADR-0068 dicen lo mismo que el código.
- `make eval RECORD=1` regrabado y `make ci` en verde.

## Preguntas abiertas

Ninguna. La 1 (quién manda) y la de `depth` se decidieron el 2026-12-12: decisiones
1 y 5.
