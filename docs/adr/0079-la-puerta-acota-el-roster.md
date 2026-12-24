# ADR-0079 — La puerta acota el roster del orquestador

- **Estado:** Aceptado
- **Fecha:** 2026-12-24

## Contexto

[ADR-0068](0068-orquestador-en-el-grafo-llm.md) se titula «la puerta manda sobre
select», pero su cuerpo y el código dejaban que `select` despachara una persona
que la puerta había declinado. En la review del PR 107, `project_standards` corrió
así: la puerta la declinó porque no había ficheros de criterios en `head`, y
`select` la propuso. Gastó 302.629 tokens (el 9,2 % de la review) y no devolvió
ningún hallazgo. Como `llm_peers` contaba las admitidas por la puerta y no las que
corrían, el tope por persona se calculó con 10 aunque corrieron 11.

La puerta decide sin modelo, con reglas que se pueden ampliar desde el perfil
(`scope.surfaces`). `select` decide con un modelo y no sabía por qué se había
declinado cada persona.

## Decisión

Con orquestador, el roster sale de dentro de la puerta
([077](../iniciativas/archivo/077-puerta-y-orquestador/spec.md)):

- `roster()` se queda con lo que propone `select` y está en `admitted_personas`.
  `correctness` entra siempre. Lo propuesto fuera de la puerta no se despacha:
  queda en `roster_rejected` con «propuesta por select, declinada por la puerta:
  <motivo>».
- `previous_comments` y `learnings` no pasan por esa intersección. Su condición
  es un dato que la puerta no ve (comentarios ajenos del PR, coincidencias en
  `docs/solutions/`) y que `roster()` ya exige.
- En `focused`, `adversarial` entra solo si la puerta la admitió, igual que
  `security`.
- La puerta devuelve el motivo de cada declinada (`declined_reasons`) y `select`
  lo lee en su prompt, junto con el presupuesto.
- `llm_peers` cuenta las personas con modelo que se despachan. Lo rehace el nodo
  que escribe `skill_roster`.

## Consecuencias

- Una persona que la puerta declina no corre con orquestador, aunque `select` la
  pida. Si la puerta se queda corta, el remedio es un patrón en el perfil, no el
  modelo.
- El gasto de la review depende menos de lo que proponga el modelo.
- Cuando `select` deja fuera a una admitida, el tope por persona baja y cada
  persona tiene menos margen antes del salvamento.
- La ficha enseña las personas rechazadas y el motivo de cada declinada.
- `declined_personas` sigue siendo una lista: los hilos de antes, la traza y
  `eval_score` no cambian. Un hilo sin `declined_reasons` da «sin motivo».

## Alternativas descartadas

- **Que mande `select` y solo se corrija el título de ADR-0068.** Depende de que
  el modelo no proponga lo que no puede rendir, y el gasto es menos predecible.
- **Que la puerta admita `previous_comments` y `learnings`.** `scope` tendría que
  leer los comentarios y `docs/solutions/`, y cambiarían las reglas de la puerta.
- **Intersección pura, sin excepciones.** `previous_comments` no volvería a
  correr con el motor `llm`.
