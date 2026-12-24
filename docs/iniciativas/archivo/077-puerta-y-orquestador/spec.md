Última modificación: 2026-12-24 | Creado: 2026-12-12

# La puerta y el orquestador dicen lo mismo

> **Estado:** implementada (2026-12-24)
>
> **Implementada:** 2026-12-24, con el PR #129 y
> [ADR-0079](../../../adr/0079-la-puerta-acota-el-roster.md). El filtro de la puerta
> está en `roster` (`src/agent_review/orchestrator.py`), los motivos de la
> declinada en `src/agent_review/gate.py` y el cuaderno de `select` en
> `src/agent_review/graph/build.py`.

## Objetivo

Que, con orquestador, la puerta de entrada tenga la última palabra sobre qué
personas revisan, y que `select` decida dentro de ella con lo que la puerta ya sabe
y con lo que cuesta.

En la review del [PR 107](https://github.com/pcgarat/agent-review-langgraph/pull/107)
(`196f918`):

- `scope` declinó `project_standards`: no hay `CLAUDE.md`, `AGENTS.md` ni
  `CODING_STANDARDS*` en `head`, y la puerta lo pregunta al VCS.
- `select` la propuso y `roster()` (`orchestrator.py`) la aceptó. Con `proposed`,
  la lista de admitidas solo manda en `security` (`lite` y `focused`) y en `arch`.
- La persona gastó 302.629 tokens (9,2 % de la review), sufrió 6 cortes de stream
  y devolvió 0 hallazgos. Su nota lo explica: sin criterios citables no hay
  hallazgos de estándares.
- El tope blando por persona es `2 × total / N`, con `N = llm_peers`, que `scope`
  fija con las admitidas por la puerta (`len(gate.admitted)` en `build.py`).
  Corrieron 11 personas y `N` valía 10.

El código hace lo que dice el cuerpo de
[ADR-0068](../../../adr/0068-orquestador-en-el-grafo-llm.md) («`select` propone y
`roster` decide») y `CONTEXT.md` («Persona admitida»: con orquestador, el `Send`
sale del roster). El título del ADR dice lo contrario: «la puerta manda sobre
select». Una de las dos cosas está mal escrita.

Revisado contra el código el 2026-12-24. Además de lo anterior:

- En `focused`, `roster()` añade `adversarial` aunque la puerta la haya declinado
  (churn de código < 50).
- La puerta nunca admite `previous_comments` con el motor `llm` («no hay lector
  de hilos»). Con orquestador sí lo hay: `select` lee los comentarios del PR.
  `learnings` solo entra por la puerta si el perfil declara `context_docs`; con
  orquestador, entra por las coincidencias de `docs/solutions/`.
- `GateResult.declined` es una lista de roles sin motivo: hoy no hay qué decirle
  a `select`.

## No-objetivos

- Que la ficha pinte «No se ejecutó» para una persona que corrió. Es un bug del
  recorrido y lo arregló la [075](../075-recorrido-que-cuenta/spec.md).
- Qué hallazgos emite una persona. Es la
  [070](../070-admision-sin-adivinar/spec.md).
- El presupuesto del verificador. Es la [073](../073-verificador-que-lee/spec.md).
- Cambiar las reglas de la puerta (`agent_review.gate`). Que diga por qué declina
  (decisión 2) no cambia a quién admite.
- El reparto por pares del camino por grupos (`assign_budget`): cada par lleva su
  cuota y no lee `llm_peers`.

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
2. **`select` sabe por qué se declinó cada persona.** La puerta devuelve un motivo
   por cada declinada («sin ficheros de criterios en `head`», «churn de 12 líneas
   en código, menos de 50», «ningún fichero casa con sus patrones»). `_select_note`
   (`build.py`) añade las declinadas con su motivo y el presupuesto: total, personas
   admitidas y tope por persona. Hoy solo lista las admitidas, las coincidencias de
   learnings y cuántos comentarios hay.
3. **`N` cuenta las que corren.** `llm_peers` se recalcula con el roster que se
   despacha, no con las admitidas por la puerta. Con la decisión 1 coinciden casi
   siempre; difieren cuando `select` deja fuera a una admitida.
4. **ADR.** Al aprobarse, el ADR-0079 fija que la puerta acota el roster.
   ADR-0068 no se reescribe: recibe un matiz con fecha que enlaza al nuevo.
5. **`depth` no se toca aquí.** *(Decidido el 2026-12-12.)* El dato ya queda en el
   estado (`review_depth`, `review_depth_reason`). Se revisa con las próximas reviews
   reales grandes: si con `size_band large` sale siempre `full`, la banda se calcula
   en código en una iniciativa propia y se ahorra la llamada.
6. **`previous_comments` y `learnings` no pasan por la intersección.**
   *(Decidido el 2026-12-24.)* Con orquestador, su condición es un dato que la
   puerta no ve y que `roster()` ya comprueba: que haya comentarios ajenos o
   coincidencias en `docs/solutions/`. Entran si `select` las propone y ese dato
   existe, como hoy. Descartado que las admita la puerta: movería a `scope` la
   lectura de comentarios y de `docs/solutions/` y cambiaría sus reglas. Descartada
   la intersección pura: `previous_comments` no volvería a correr con `llm`.
7. **En `focused`, la puerta manda también sobre `adversarial`.** *(Decidido el
   2026-12-24.)* Entra solo si la puerta la admitió. `security` ya funciona así.

## Diseño o contrato

- `GateResult` gana `declined_reasons` (rol → motivo). `declined` sigue siendo la
  lista de roles, así que los hilos viejos, la traza y `eval_score` no cambian. El
  estado gana el canal `declined_reasons`, que escribe `scope`.
- `roster(depth, admitted, *, proposed, …)` filtra `proposed` contra `admitted`
  antes del filtro de modelo, salvo `previous_comments` y `learnings` (decisión 6),
  y devuelve también los rechazados. En `focused`, `adversarial` exige estar en
  `admitted` (decisión 7). `select` escribe `roster_rejected`.
- `_select_note` gana dos bloques, «Declinadas por la puerta» (con el motivo) y
  «Presupuesto».
  *Enmienda 2026-12-24:* `previous_comments` y `learnings` no van en «Declinadas por
  la puerta», que dice que no se despachan; van en «Dependen de su dato», porque
  `roster` los despacha si hay dato (decisión 6). Y la sonda de criterios solo da
  por ausente un `NotFound`: cualquier otro fallo es «no se sabe» y la persona
  entra, porque con la puerta vinculante un 403 dejaría fuera `project_standards`.
- El nodo que escribe `skill_roster` (`depth` en `lite` y `focused`, `select` en
  `full`) actualiza `review_context.llm_peers` con el número de roles del roster
  que tienen modelo. `dispatch` es una arista y no escribe estado.
- La traza (`trace.py`, `_prologue_output`) enseña `roster_rejected` en el log de
  `select`, debajo de «Despacha». La 075 no lo hizo: quedó como no-objetivo suyo.
- El comentario de `gate.py` sobre `previous_comments` («no hay lector de hilos»)
  se corrige: sin orquestador no lo hay; con orquestador, lo lee `select`.

El texto de `select` cambia, pero el gold set sin red no pasa por el orquestador:
`tests/eval/harness.py` monta el grafo solo con `correctness` y sin `orchestrator`.
Ninguna grabación de [ADR-0017](../../../adr/0017-replay-determinista-con-fingerprint.md)
cambia de huella.

## Riesgos

- **Se puede perder una persona útil.** Si la puerta declina por patrones algo que
  el diff sí toca, `select` ya no lo rescata. Se mide con una corrida del gold set
  en vivo desde el escritorio, con el orquestador publicado y el motor `llm`, antes
  y después del cambio. El remedio es un patrón en el perfil. El gold set etiqueta
  defectos y no personas: una persona perdida solo se nota si se pierde un
  hallazgo.
- **La decisión 3 baja el tope por persona.** Con más personas, cada una tiene
  menos margen antes del salvamento. Puede subir el número de turnos finales
  forzados.
- **La decisión 7 quita `adversarial` en PR pequeños con `focused`.** Es el ahorro
  buscado; si se pierde algo, se ve en la misma corrida.

## Criterios de hecho

- Con `project_standards` declinada y propuesta por `select`, el `Send` no sale y
  `roster_rejected` lleva su motivo. El log de `select` lo enseña.
- `correctness` entra aunque `select` la omita y la puerta no la haya admitido.
- `previous_comments` entra si `select` la propone y hay comentarios ajenos;
  `learnings`, si la propone y hay coincidencias. En los dos casos, aunque la
  puerta no las haya admitido.
- En `focused`, con churn de código < 50, `adversarial` no se despacha.
- El prompt de `select` contiene las declinadas con su motivo y el bloque de
  presupuesto.
- `llm_peers` es igual al número de personas con modelo despachadas, en `full`,
  `focused` y `lite`.
- Una corrida en vivo del gold set con orquestador, antes y después, no pierde
  recall.
- `CONTEXT.md` («Persona admitida», «Tope blando por persona» y la persona
  rechazada por la puerta), `docs/arquitectura.md` §3–4 (canales nuevos), el
  ADR-0079 y el matiz de ADR-0068 dicen lo mismo que el código.
- `make ci` en verde.

## Preguntas abiertas

Ninguna. Quién manda y `depth` se decidieron el 2026-12-12 (decisiones 1 y 5). Lo
que salió al revisar la spec contra el código se decidió el 2026-12-24
(decisiones 6 y 7).
