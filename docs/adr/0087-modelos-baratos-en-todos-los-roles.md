# ADR-0087 — Modelos baratos en todos los roles

- **Estado:** Aceptado
- **Fecha:** 2026-12-31

Sustituye a [ADR-0085](0085-modelos-por-nodo.md). Recoge el reparto entero.

## Contexto

El ADR-0085 subió a `qwen4-max` siete personas y a `glm5.4` el verificador, sin
medirlo. Medido después sobre el grafo del gold set (siete casos, una pasada por columna):

| | Baratos, antes | Baratos, este ADR | Caros |
|---|---|---|---|
| Defectos encontrados, de 24 | 23 | 21 | 23 |
| Falsos | 54 | 37 | 34 |
| … de ellos, P0 o P1 | 9 | 3 | 15 |
| Repetidos | 41 | 27 | 69 |
| Créditos de NaN | 13 | 8 | 126 |

- «Baratos, antes» son las grabaciones oficiales anteriores, de antes del ADR-0085.
- «Baratos, este ADR» son las oficiales de ahora, con el reparto de abajo.
- «Caros» es el reparto del ADR-0085, con `data_migration` y `julik_frontend_races` también
  en `qwen4-max`. Esas grabaciones no son oficiales.

El reparto caro cuesta entre diez y dieciséis veces más y da más falsos graves, que son los
que más molestan. Que encuentre más no está demostrado: iguala la primera pasada barata y
saca dos defectos a la segunda. Los tres que faltan en esa segunda son de un solo lote de
`l-nomina`, en el que `correctness` respondió sin hallazgos y que en la primera pasada sí los
dio. Con una pasada por columna, esa diferencia no se puede atribuir al modelo.

## Decisión

| Rol | Modelo |
|---|---|
| Todas las personas | `deepseek-v4-flash` |
| `verifier` | `glm5.3-flash` |
| `orchestrator` | `glm5.3-flash`, como en el ADR-0085 |
| `fixer` | `off` |
| `seams` | vacío |

- El verificador sigue siendo de otra familia que las personas: es la parte del ADR-0085
  que se conserva.
- La migración `0034` baja los diales que guardan el modelo que puso la `0033`, con las
  mismas salvaguardas: no toca un rol vacío, en `off` o con otro modelo, ni deja al
  verificador con el modelo de una persona. Una base no distingue un `qwen4-max` de la
  `0033` de uno elegido a propósito: los dos bajan, y volver atrás es elegirlo otra vez
  en Nodos.
- `qwen4-max` y `glm5.4` siguen declarados en el registro, para poder examinarlos.
- Un modelo más caro entra en un rol cuando una medida enseña qué gana ahí.

## Consecuencias

- **El verificador se eligió midiendo.** Sobre el PR 107, con las personas baratas y los
  mismos 34 hallazgos para los dos, dos pasadas cada uno, sin pasar las lecturas de la
  persona. Las personas encontraron 5 de los 6 defectos reales de la
  [074](../iniciativas/archivo/074-defectos-del-pr-107/spec.md):

  | | `glm5.3-flash` | `glm5.4` |
  |---|---|---|
  | Defectos reales que confirma el modelo, de 5 | 4 y 4 | 1 y 2 |
  | Defectos reales que siguen confirmados tras `_adjudicate` | 2 y 2 | 1 y 0 |
  | Defectos reales que refuta | 0 y 0 | 1 y 0 |
  | Créditos por pasada | 5 | 33 y 25 |

- La mitad de lo que el modelo confirma se pierde después, en `_adjudicate`, por la forma
  de la respuesta. No depende del modelo y no se arregla pagando otro.
- **`correctness` varía de una pasada a otra** y un lote sin respuesta pierde varios
  defectos a la vez. Se midieron las alternativas; ver «Alternativas para `correctness`».
- El gold set deja poco margen para ver lo que un modelo mejor encuentra de más. Lo que
  diga de un modelo caro es sobre el ruido y el coste, no sobre un PR complejo.

## Alternativas para `correctness`

Añadido el 2026-12-31. `correctness` en vivo, sin verificador. En el gold set, las demás
personas salen de la grabación. Media y, entre corchetes, la peor y la mejor medida.

| Gold set, 7 casos | Medidas | Defectos de la review, de 24 | Sitios falsos de `correctness` | Créditos |
|---|---|---|---|---|
| `deepseek-v4-flash`, una pasada | 6 | 22,5 [21-24] | 11,8 [9-14] | 0,8 |
| `deepseek-v4-flash`, dos unidas | 15 parejas de esas 6 | 23,3 [22-24] | 14,9 [12-18] | 1,6 |
| `deepseek-v4-flash-revisor`, una pasada | 4 | 23,2 [22-24] | 6,5 [4-10] | 4,7 |
| `glm5.3-flash`, una pasada | 4 | 23,5 [23-24] | 4,2 [3-5] | 1,3 |

| PR 107, solo `correctness` | Medidas | De los 6 defectos conocidos | Hallazgos | Créditos | Tiempo |
|---|---|---|---|---|---|
| `deepseek-v4-flash` | 4 | 1 en una medida, 0 en tres | 7 a 10 | 3,5 a 5 | 2,5 a 3,3 min |
| `glm5.3-flash` | 3 | 1 en una medida, 0 en dos | 2 a 4 | 2,8 a 3 | 9 a 11 min |
| `deepseek-v4-flash-revisor` | 0 de 3 | sin dato | sin dato | más de 8 | más de 13 min |

Las tres medidas de `deepseek-v4-flash-revisor` en el PR 107 se cortaron por el tope de
gasto de la prueba, así que sus cifras son un mínimo.

- Las diferencias en defectos son de un defecto o menos y los rangos se solapan.
- Los modelos que razonan dan menos falsos. En un PR grande tardan varias veces más.
- En el PR 107, las cuatro pasadas del barato juntas encuentran uno de los seis defectos:
  repetir la misma persona no recupera lo que ven las demás.
- `glm5.3-flash` es el modelo del verificador, y una persona no debe compartirlo.

## Alternativas descartadas

- **Mantener el ADR-0085.** Por la tabla de arriba.
- **Dejar `qwen4-max` solo en `correctness`.** No hay una medida que lo separe de las
  demás personas.
- **Volver al verificador anterior, `deepseek-v4-flash-revisor`.** Es el mismo modelo que
  las personas y repite sus errores.
