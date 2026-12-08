Última modificación: 2026-12-08 | Creado: 2026-12-07

# Todo: el orquestador de la skill

[Spec](spec.md) · [Plan](plan.md)

Depende del bloque 1 de la [059](../archivo/059-capas-del-prompt/todo.md): el
ensamblador y el manifiesto.

## Bloque 1: el filtro, sin modelo

- [x] **OR1** `roster(depth, admitted, comments, learnings)` puro: ilegible es `full`; `lite` deja `correctness` y `security` si la puerta lo admitió; `focused` suma `adversarial` si tiene modelo; `full` filtra la propuesta, recupera `correctness`, y quita `learnings` y `previous_comments` cuando no tocan
- [x] **OR2** `arch` no sale de este filtro: en `full` sigue entrando por la puerta

Checkpoint: `pytest` de `roster` en verde, sin grafo y sin modelo.

## Bloque 2: datos que el filtro necesita

- [x] **OR3** `learnings_match`: lista `docs/solutions/` en `head` con el lector del runner y casa por el nombre del fichero cambiado. Sin runner o sin directorio, no hay coincidencia. Tope de 20
- [x] **OR4** `VcsPort.review_comments`: GitHub lo lee; Bitbucket devuelve `None`. Vacío y `None` dejan fuera `previous_comments`

Checkpoint: los dos se prueban sin llamar a un modelo.

## Bloque 3: el grafo, apagado

- [x] **OR5** Dial `llm_model_orchestrator`, vacío por defecto. Un documento de antes lo carga vacío, sin migración
- [x] **OR6** Nodos `depth`, `intent`, `learnings_match` y `select` entre `scope` y `dispatch`, solo en el grafo `llm`. Con el dial vacío no llaman al modelo y `dispatch` usa `admitted_personas`
- [x] **OR7** Estado: `review_depth`, `review_intent`, `skill_roster`. La política no los lee

Checkpoint: con el dial vacío, una review no hace llamadas nuevas y el roster es el de la puerta. Los tests del grafo `claude` no cambian.

## Bloque 4: las llamadas

- [x] **OR8** Cada paso usa `assemble_prompt` con los extractos de la spec. Una respuesta ilegible cae a la reserva de ese paso y el resumen lo dice
- [x] **OR9** Parche del peer en `select-and-route.md`: el tramo que pide el peer de `adversarial` pasa a «corre la persona local», comprobado por el manifiesto. No se extraen `Stage 3c` ni `Stage 3d`
- [x] **OR10** `review_intent` rellena el `Intent:` de la capa de contexto de cada persona

Checkpoint: el ensamblado de `select` no pide un peer. Con un `depth` ilegible el roster es el de `full`.

## Bloque 5: el verificador

- [x] **OR11** El sistema del verificador gana `<protected-subject-policy>`. Su contrato y su parser no cambian
- [x] **OR12** `requires_verification` viaja en el estado y entra en los candidatos aunque la severidad quede fuera del umbral. `verifier_max_findings` sigue cortando y el resumen nombra los que dejó fuera
- [x] **OR13** Un `refuted` con `protected_subject` y sin cita `file:line` pasa a `unproven`, después de `_adjudicate`

Checkpoint: `Finding` y `contracts/` no ganan campos. `pytest` del verificador en verde.

## Bloque 6: cierre

- [x] **OR14** El resumen dice la profundidad, su motivo y los revisores con el suyo
- [x] **OR15** ADR nuevo (el siguiente al de la 059): dial compartido, reserva y la puerta manda sobre `select`
- [x] **OR16** `CONTEXT.md` (un dial de modelo para varios roles), `docs/arquitectura.md` §3–4 y §6, `docs/operacion.md` §2 y §5 (`review_comments`), índice y spec `implementada`

Checkpoint: `make ci` y `make docs-check` en verde.
