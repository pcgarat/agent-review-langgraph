Última modificación: 2026-12-24 | Creado: 2026-12-24

# La corrida no se equivoca al contar lo que pasó

> **Estado:** implementada (2026-12-24, PR #132)
>
> **Implementada:** 2026-12-24. El control de señuelo con su motivo en `tests/eval/banco.py` y su recuento en `tests/eval/harness.py`; el *replay* que mide todos los casos en `src/agent_review/eval_jobs.py`; el gris y «Fallar si falla un control» en `escritorio/src/panels/desk/EvalCard.tsx` y `GoldsetCard.tsx`; la ayuda en `src/agent_review/help/evaluaciones/`.

## Objetivo

Que la ficha de una corrida y el panel Gold set digan lo mismo que el código que
mide. Al escribir la ayuda de Evaluaciones
([084](../084-ayuda-del-escritorio/spec.md)) salieron cuatro sitios en los que la
pantalla, el texto o el proceso cuentan otra cosa de la que pasa, o la cuentan a
medias. Están anotados como deuda en
[`arquitectura.md` §7](../../../arquitectura.md) (D43–D45) y la ayuda los explica tal
como son hoy. Esta iniciativa los corrige y, al cerrarla, la ayuda y la tabla de
deuda vuelven a decir la verdad sin explicar excepciones.

| # | Hoy | Dónde |
|---|---|---|
| R1 (D43) | Un caso sin grabación sale con recall «inválida» y la etiqueta roja `invalida`, igual que una medida rota. Pero ni la conclusión ni la guardia estricta lo cuentan como inválido, y `CONTEXT.md` reserva «medida inválida» para lo que no se pudo puntuar. En la corrida `ev-e0462033`, `l-nomina` parece un fallo y no lo es. | `EvalCard.tsx` (columnas Recall y Compuertas) frente a `eval_runs.conclude()` y `strictVerdict()` |
| R2 (D44) | Si marcas «Estricta» en Replay y cambias a En vivo, Regrabar o Banco, la casilla se oculta pero la petición sigue llevando `strict: true`. En vivo, el trabajo sale con 1 si salta una compuerta, sin que nadie lo pidiera a la vista. | `GoldsetCard.tsx` (`measure()`) y `eval_jobs._report` |
| R3 (D45) | Un Replay se para en el primer caso con la huella rota o un lote sin revisar: guarda la corrida con ese caso inválido y termina. Los casos de después no se miden y la tabla tiene menos filas que casos. | `eval_jobs.run_eval`, rama `except measure_errors()` |
| R4 | La compuerta `trampa` salta por dos motivos (una trampa etiquetada publicada, o un P0/P1 falso sin etiqueta) y su detalle dice siempre «se publicó una trampa». El tooltip no distingue cuál fue. | `tests/eval/banco.py`, `gate_hits()` |

> **Enmienda (2026-12-24).** La [086](../086-evaluaciones-en-claro/spec.md) va
> antes y cambia los nombres que ve la persona: «corrida» pasa a «medición»,
> «compuerta» a «control obligatorio», «trampa» a «señuelo»… Los textos nuevos de
> esta iniciativa (la etiqueta «sin grabación», los detalles del control de
> señuelo) se escriben con ese vocabulario. Los códigos (`trampa`, `invalida`) no
> cambian.

## No-objetivos

- Cambiar qué cuenta como compuerta, cómo se calcula el recall o la conclusión.
  Se corrige cómo se enseña y cuántos casos se miden, no la regla.
- Que el escritorio grabe el caso que falta. Grabar sigue siendo Regrabar y
  promover ([guía](../../../../src/agent_review/help/evaluaciones/guia-regrabar-un-caso.md)).
- Las dos observaciones de la 084 que no son discrepancias: que la lista enseña
  las cien corridas más recientes (`RUN_CAP`), que ya dice la ayuda, y que la
  estimación de «Lanzar como reviews» no se vuelve a ver tras confirmar.
- Las corridas ya guardadas no se reescriben. Una corrida vieja se tiene que
  seguir leyendo bien con la ficha nueva.

## Decisiones

Aprobadas el 2026-12-24, con P1 y P2 en la opción propuesta.

- **D1 (2026-12-24).** **R1 se arregla en el escritorio.** Una sola función decide si una
  celda es «sin grabación» (el motivo empieza por `sin grabación`, la misma regla
  que `conclude()`) y la usan la tabla y `strictVerdict()`. Esa celda enseña
  «sin grabación» en gris en la columna Recall y una etiqueta gris `sin grabación`
  en Compuertas, con su propio término en el glosario. Así funciona también con las
  corridas viejas, que no traen otro campo.
- **D2 (2026-12-24).** **R2 se arregla en el escritorio.** «Estricta» solo viaja con Replay
  (`strict` solo es `true` si el modo es `report`) y se desmarca al cambiar de
  modo, como ya se hace con la candidata. La API no lo rechaza en los demás modos:
  `make eval STRICT=1` lo admite en vivo y el test de paridad exige que las dos
  puertas acepten lo mismo.
- **D3 (2026-12-24).** **R3: un Replay mide todos los casos.** Un caso inválido entra como celda
  inválida y la medida sigue con el siguiente. Al final, la corrida se guarda una
  vez y el código de salida es 2 si hubo alguno, como hoy. Cambia también la
  consola (`make eval`), porque es el mismo `run_eval`: el CI sigue fallando con 2,
  pero ve todos los casos rotos de una vez (P1).
- **D4 (2026-12-24).** **R4: el detalle dice el motivo.** `gate_hits()` emite el mismo código
  `trampa`, para no romper la guardia ni la columna, con un detalle distinto:
  «se publicó la trampa …» con los ids si el informe los trae, o «se publicó un
  P0/P1 falso sin etiqueta». Si salen los dos, dos compuertas.
  > **Enmienda (2026-12-24).** El informe no trae los ids de los señuelos, solo
  > cuántos: el detalle dice el número («se publicaron 3 señuelos (ver «Por qué
  > se perdió»)», «se publicó un P0/P1 falso sin anotar») y los ids siguen en la
  > columna «Por qué se perdió». El informe gana `counts.fp_p0_p1_unknown`; uno
  > guardado sin esa clave conserva el detalle de entonces, «se publicó una
  > trampa» (ver el [plan](plan.md)).

## Diseño o contrato

- **Escritorio.** `isUnrecorded(cell)` en `EvalCard.tsx` (o junto a
  `strictVerdict()`); la columna Recall y la de Compuertas la consultan antes de
  pintar `inválida`. En `GoldsetCard.tsx`, `setStrict(false)` al cambiar de modo y
  `strict: mode === 'report' && strict` en el cuerpo.
- **Medida.** En `run_eval`, la rama `except measure_errors()` añade la celda
  inválida, marca `code = 2` y continúa; `_persist` se llama una sola vez al final.
  En `record` y `live` no cambia: la excepción se relanza como hoy.
- **Compuerta.** `gate_hits()` separa `fp_labeled` de `fp_p0_p1`. El código sigue
  siendo `trampa`; cambia el detalle.
- **Ayuda.** El glosario gana el término `sin-grabacion`. Se reescriben las líneas
  de la ayuda que hoy explican la excepción: la fila de `l-nomina` en
  `pantalla-corrida`, «La tabla tiene menos filas que casos» en
  `guia-leer-una-corrida`, `medida-invalida`, `compuerta-invalida`,
  `compuerta-trampa` y `guardia-estricta` en el glosario.
- **Deuda.** Al cerrar, se quitan D43, D44 y D45 de `arquitectura.md` §7.

## Riesgos

- **R3 cambia lo que ve el CI.** Hoy, el primer caso roto corta la salida; con D3
  salen todos. El código de salida no cambia. El riesgo es que alguien lea la
  salida esperando una sola línea de «medida invalida».
- **Test de paridad.** La consola y el escritorio tienen que seguir guardando la
  misma corrida con la misma petición. D3 cambia las dos a la vez; D2 solo toca
  el formulario.
- **Corridas viejas.** Una corrida guardada con el corte de R3 sigue teniendo
  menos filas. La ficha no la rellena: es lo que se midió entonces.

## Criterios de hecho

- Un caso sin grabación sale «sin grabación» en gris, no «inválida» en rojo, en
  corridas nuevas y viejas, y su tooltip enlaza su término del glosario.
- «Estricta» no viaja fuera de Replay y se desmarca al cambiar de modo (test del
  formulario).
- Un Replay con un caso de huella rota en medio mide los demás, guarda una corrida
  con todas las filas y sale con 2 (test de `run_eval` y de paridad).
- El detalle de la compuerta `trampa` distingue los dos motivos (test de
  `gate_hits`).
- La ayuda, `CONTEXT.md` y `arquitectura.md` §7 al día; `make ci` en verde.

## Preguntas abiertas

Ninguna. Resueltas el 2026-12-24:

- **P1.** La consola y el escritorio miden todos los casos (D3): una sola regla
  y el test de paridad intacto.
- **P2.** Un caso sin grabación se queda en la tabla, en gris (D1): dice qué
  casos faltan por grabar.
