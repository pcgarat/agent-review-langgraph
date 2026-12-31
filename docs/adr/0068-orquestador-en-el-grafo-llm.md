# ADR-0068 — Un dial enciende el orquestador y la puerta manda sobre select

- **Estado:** Aceptado
- **Fecha:** 2026-12-08. Matiz el 2026-12-24: con orquestador, la puerta acota el roster ([ADR-0079](0079-la-puerta-acota-el-roster.md)). Matiz el 2026-12-24: la guía de cada paso es un documento de fábrica del repo y se publica en `node_prompts` ([ADR-0080](0080-guias-del-orquestador-en-el-repo.md)). Matiz el 2026-12-31: un cambio grande, con una migración o que no se puede contar es `full` sin llamar al modelo ([ADR-0096](0096-la-profundidad-tiene-un-suelo-en-codigo.md)).

## Contexto

El grafo `llm` iba de la puerta de entrada al fan-out. La skill `ce-code-review`
antes decide la profundidad, escribe la intención y elige revisores. Hacerlo
con un dial de modelo por paso obligaba a configurar tres modelos para encender
la espina, y dejar que `select` despachara sin filtro admitía roles inventados
o sin modelo.

La hoja por capas ya existe ([ADR-0065](0065-la-hoja-por-capas.md)). El
verificador ya adjudica. No hace falta otro validador ni un nodo de informe.

## Decisión

Un solo dial, `llm_model_orchestrator`, sirve a `depth`, `intent` y `select`.
Vacío u `off`, esos nodos no llaman al modelo y `dispatch` usa la puerta de
entrada. La migración `0020` solo escribe la clave vacía si faltaba.

Con modelo, `select` propone y `roster` decide. *Matiz (2026-12-24):* desde el
[ADR-0079](0079-la-puerta-acota-el-roster.md), lo que `select` propone fuera de la
puerta no se despacha, salvo `correctness`, `previous_comments` y `learnings`. Se queda con roles que existen
y tienen modelo, recupera `correctness` si falta, quita `learnings` sin
coincidencia en `docs/solutions/` y quita `previous_comments` si el VCS no sabe
los comentarios o dice que no hay. `arch` no sale de ese filtro: en `full`
sigue entrando por la puerta. En `lite` y `focused`, `security` entra si la
puerta lo admitió. Un `depth` ilegible cuenta como `full`.

El peer externo no se despacha. Los tramos de la skill que lo piden se
sustituyen por «corre la persona local», y el manifiesto lo comprueba al
arrancar. El verificador gana la política de temas protegidos; su contrato no
cambia. Un `refuted` de un tema protegido sin cita `file:line` queda
`unproven`.

## Consecuencias

- Cada review del motor `llm` recorre `depth`, `intent`, `learnings_match` y
  `select` aunque el dial esté vacío. Sin modelo no hay llamada ni lectura nueva,
  y el roster es el de la puerta.
- `lite` y `focused` no llaman a `intent` ni a `select`. El resumen dice la
  profundidad, su motivo y los revisores.
- GitHub lee el inline y el cuerpo de cada review. Bitbucket responde que no
  se sabe, y entonces `previous_comments` no entra. El texto ajeno, no el que
  publicó este agente, lo ve solo esa persona (matiz 2026-12-08).
- `learnings` entra si el nombre casa como token entero y el cuerpo se pudo
  leer. Ese texto lo ve solo esa persona (matiz 2026-12-08).
- Un `refuted` protegido necesita `path:line` con texto citado. Una coordenada
  sola queda `unproven` (matiz 2026-12-08).
- El sistema del verificador cambia. Las grabaciones de esa llamada hay que
  regrabarlas; el replay de antes no casa.
- La política no lee `review_depth`, `review_intent` ni `skill_roster`.

## Alternativas descartadas

- **Un dial por paso.** Tres modelos que configurar para encender la espina.
- **Dejar que `select` despache lo que nombre.** Un rol inventado o sin modelo
  entraría en el fan-out.
- **Un nodo `validate` además del verificador.** Dos juicios, con vocabularios
  distintos, sobre la misma pregunta.
- **Meter `requires_verification` en `Finding`.** El contrato versionado y su
  esquema espejo cambiarían por un dato que solo usa el nodo.
