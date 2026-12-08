Última modificación: 2026-12-08 | Creado: 2026-12-07

# Plan: el orquestador de la skill

## Overview

Con `llm_model_orchestrator` configurado, el grafo `llm` decide profundidad,
intención y revisores antes del despacho ([spec](spec.md)). Vacío u `off`, no
hay ninguna llamada nueva y el roster es el de la puerta de entrada.

Depende del bloque 1 de la [059](../archivo/059-capas-del-prompt/plan.md): los tres
pasos y la norma del verificador salen del mismo ensamblador y del mismo
manifiesto. No depende de la 066.

El grafo `claude` no se toca.

## Decisiones de implementación

- **Un dial.** `llm_model_orchestrator` en `settings.py`, sección «Modelos»,
  default vacío. Vacío y `off` son lo mismo. La `0020` solo hace `setdefault`
  de `""`: un valor ya publicado no se pisa, y un documento de antes queda sin
  llamada. Un test lo fija.
- **Los pasos no están en `node_prompts`.** Su guía es de solo lectura. La
  ficha de la 059 los enseña en la vista del ensamblado, sin editor.
- **El filtro es una función pura.** `roster(depth, admitted, *, comments,
  learnings) -> (roles, reasons)`. No llama a un modelo. Reglas, en este
  orden: un `depth` ilegible es `full`; `lite` deja `correctness` y, si la
  puerta lo admitió, `security` (D13: la puerta lo admite siempre que haya un
  fichero); `focused` deja `correctness`, `security` si fue admitido, y
  `adversarial` si tiene modelo; `full` parte de lo que propuso `select`, tira
  lo que no existe o no tiene modelo, añade `correctness` si falta, quita
  `learnings` sin coincidencia y quita `previous_comments` si los comentarios
  no se saben o no hay. `arch` no sale del catálogo: sigue entrando por la
  puerta, en `full`.
- **Nodos.** En el grafo `llm`, entre `scope` y `dispatch`: `depth`, `intent`,
  `learnings_match` y `select`. `learnings_match` no llama a un modelo. Con el
  dial vacío los cuatro devuelven el estado de reserva y `dispatch` lee
  `admitted_personas` como hoy. Los tests que miran los nodos del grafo `llm`
  se actualizan; los del grafo `claude` no cambian.
- **Llamadas.** Cada paso usa `assemble_prompt` con los extractos de la tabla
  de la spec. El contrato es JSON del código. Una respuesta ilegible usa la
  reserva de ese paso (`full`, intención vacía, puerta de entrada) y el
  resumen dice que el paso no se leyó.
- **Parche del peer.** Un tramo literal de `select-and-route.md`, el que manda
  el peer de `adversarial`, se sustituye por «corre la persona local». El
  manifiesto de la 059 lo comprueba al arrancar. `Stage 3c` y `Stage 3d` no se
  extraen.
- **`learnings_match`.** Sin modelo. Con el lector del runner, lista
  `docs/solutions/` en `head` y se queda con los ficheros cuyo título contiene
  el nombre de un fichero cambiado como token entero. Tope de 20 coincidencias.
  Lee el cuerpo: sin lectura, esa coincidencia no cuenta. El texto va en
  `ReviewContext.solutions` y lo ve solo `learnings`. Sin runner o sin
  directorio, no hay coincidencia. El resultado viaja en el mensaje de
  `select`.
- **Comentarios previos.** `VcsPort.review_comments(repo, pr) -> list | None`.
  `None` es «no se sabe». El adaptador de GitHub lo implementa con el inline y
  el cuerpo de cada review. El de Bitbucket devuelve `None`. Los que llevan el
  pie de este agente no cuentan. El resto va en `ReviewContext.review_comments`
  y lo ve solo `previous_comments`. Vacío y `None` dejan fuera el rol; solo el
  vacío se puede decir como «no hay».
- **Intención.** `review_intent` del estado rellena el `Intent:` de la capa de
  contexto de la 059. En reserva queda vacío, que es lo que la 059 ya pone.
- **Verificador.** Su sistema gana el extracto `<protected-subject-policy>`
  como norma común. El parser no cambia. `requires_verification` viaja en el
  estado, al lado de `finding_readings`, y `_verification_candidates` lo admite
  aunque la severidad quede fuera del umbral. `verifier_max_findings` sigue
  cortando; los que el tope deja fuera se nombran en el resumen.
- **D15.** Después de `_adjudicate`, si el veredicto es `refuted`, el hallazgo
  tiene `protected_subject` y ninguna evidencia empieza por `path:line` con
  texto citado, el veredicto pasa a `unproven`. Una coordenada servida, sin
  esa cita, no basta: `_adjudicate` la deja pasar. `_adjudicate` no ve el
  hallazgo, así que la comprobación no entra ahí.
- **Resumen.** `publish` añade la profundidad, su motivo y los revisores con
  el motivo del roster. La política no lee esos campos.
- **ADR.** [ADR-0068](../../adr/0068-orquestador-en-el-grafo-llm.md): el 0067 lo ocupó el de los revisores en línea. Recoge el dial
  compartido, la reserva y que la puerta sigue mandando sobre `select`.

## Orden y dependencias

```mermaid
flowchart LR
  F["1. roster(), puro"] --> G["3. Nodos, con el dial vacío"]
  L["2. learnings_match y review_comments"] --> G
  G --> C["4. Llamadas al modelo"]
  C --> V["5. Verificador, D14 y D15"]
  C --> R["6. Resumen, ADR y docs"]
  V --> R
```

El bloque 1 y el 2 no se esperan. Nada de esto se enciende hasta que el dial
tiene modelo: con él vacío, el grafo nuevo se comporta como el de hoy.

## Checkpoints

- Tras 1: `pytest` de `roster` en verde, sin modelo y sin grafo. Cubre `lite`
  con `security`, un `depth` ilegible, `learnings` sin coincidencia y
  `previous_comments` sin datos.
- Tras 3: con el dial vacío, una review no llama a `depth`, `intent` ni
  `select`, y el roster es el de la puerta.
- Tras 5: un `refuted` de un tema protegido sin cita `file:line` queda
  `unproven`. `Finding` no gana campos.
- Final: `make ci` y `make docs-check` en verde.

## Riesgos

- **`lite` deja fuera a casi todas las personas.** La puerta admite `security`
  siempre que haya un fichero, así que `lite` despacha `correctness` y
  `security`, no solo `correctness`. El resumen tiene que decirlo.
- **Un `select` verboso.** El filtro tira lo que no existe. Si se relaja, el
  catálogo deja de mandar.
- **Las grabaciones del verificador cambian.** El extracto entra en su
  sistema. Se regraban al mergear, no antes.
- **La 060 no espera a este plan para los pares.** *(Enmienda 2026-12-08.)*
  Sin orquestador, código y configuración quedan en `full` y los tramos de
  tests y de documentación en `lite` por clase. El orquestador hace falta
  cuando un tramo de código baja de `full`. `roster` sigue siendo función de
  una profundidad y la 060 lo llama una vez por tramo.
