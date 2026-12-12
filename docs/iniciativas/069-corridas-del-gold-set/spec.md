Última modificación: 2026-12-12 | Creado: 2026-12-12

# Corridas del gold set

> **Estado:** implementada
>
> **Implementada:** 2026-12-12. La corrida vive en `eval_runs.py`, la puntuación
> en `eval_score.py` y el panel en Evaluaciones. ADR-0071 está aceptado.

## Objetivo

Guardar cada medición del gold set como una corrida que se pueda abrir en el
escritorio: la configuración y el código con los que corrió, el informe del
matcher por caso, la causa de cada etiqueta y una conclusión calculada. La
ficha de la review sigue siendo donde se mira el grafo y la salida de cada
nodo.

Quien cambia el grafo tiene que poder responder tres preguntas distintas, y
ver las tres en el mismo sitio:

1. ¿La fábrica grabada sigue en pie? (`make eval`)
2. ¿Otra configuración grabada es mejor que esa fábrica? (`make eval-banco`)
3. ¿Qué ha hecho el grafo publicado ahora, en vivo? (el lanzamiento del
   escritorio)

Hoy la 1 y la 2 salen por la consola y no se guardan. La 3 abre fichas y no
se puntúa. Un hilo terminado se poda; una corrida no.

## No-objetivos

- No se cambia el matcher, `compare()` ni las compuertas de la
  [067](../archivo/067-banco-del-gold-set/spec.md).
- No se regraba `recorded.json` ni se editan guías o diales desde el panel.
  Una muestra no mueve la fábrica.
- No se puntúan los hallazgos que salen de `policy`. El informe sigue siendo
  el de `merged`, como `harness.evaluate`.
- No se copia el razonamiento en streaming ni el prompt. El hash de la guía
  ya dice si el prompt cambió; el texto largo sigue en el hilo mientras viva.
- No entra el motor `claude`.
- No se mete `make eval` en `make ci`.
- No se hornea un SHA en la imagen. La identidad del código es el hash de
  los fuentes que ejecutó el proceso.

## Decisiones

| ID | Decisión | Por qué |
|---|---|---|
| D1 | La unidad que se guarda es la **corrida**, no la ficha y no la salida estándar. Una corrida es un modo (`replay` o `muestra`), un origen (`cli` o `escritorio`), un comando (`eval`, `banco` o `launch`) y una o varias celdas caso × configuración. | Una ficha es un caso sin oráculo. Un recall en la consola no tiene foto ni se puede reabrir. |
| D2 | Las tres preguntas siguen siendo tres comandos. Los tres escriben el mismo registro. El matcher no entra en el grafo: lo aplica quien ya tiene el estado, después. | Juntarlas en un botón mezclaría un replay determinista con una muestra en vivo. Meter las etiquetas en un nodo las pondría en el prompt que se mide. |
| D3 | El registro vive en Postgres (`eval_runs`, `eval_run_cases`). `web` y el worker ya lo comparten. `./var` no sirve: el worker lo monta solo lectura y `web` no lo monta. | Un fichero único lo pisarían los casos que terminan a la vez. Redis se poda con las reviews y un flush se llevaría el histórico. |
| D4 | `make eval` y `make eval-banco` intentan guardar si hay `DATABASE_URL` y responde. Si no, imprimen el informe como hasta ahora y el código de salida no cambia. Los tests que llaman al harness no abren corrida. | La guardia no puede depender de que el panel esté levantado. El histórico del escritorio sí. |
| D5 | El lanzamiento del escritorio abre siempre una corrida `muestra`. No hay un segundo botón. Puntuar no vuelve a llamar al modelo: el grafo ya corrió. La respuesta de `POST /api/goldset/launch` añade `run_id`. Cada job lleva `eval_run_id`. | El hueco de hoy es que ese clic no se puntúa. Un botón «solo mirar» dejaría el mismo hueco. [ADR-0064](../../adr/0064-goldset-en-el-escritorio.md) se enmienda en esa consecuencia, no se sustituye: el caso sigue siendo una review del motor `llm`, sin VCS del despliegue y con techo `report`. El ADR nuevo es el 0071 y se escribe al implementar. |
| D6 | El worker cierra la celda cuando el hilo termina o el job cae en la DLQ. No puntúa una pausa. La celda de la DLQ no tiene informe: es medida inválida, no recall cero. La corrida se cierra, en la misma transacción, cuando no queda ninguna celda abierta. | El techo `report` no debería pausar; si pausa, un informe a medias mentiría. Dos casos que acaban juntos no pueden cerrar la corrida dos veces. |
| D7 | La foto es el documento de configuración de la [067](../archivo/067-banco-del-gold-set/spec.md), el hash de la guía, `graph_shape`, el primer tramo de `dial_snapshot` y el hash del código. El commit de git se guarda solo si el proceso ve un repositorio; si no, va vacío. | La forma del grafo no distingue dos `reviewer.py`. La imagen del worker no trae `.git`. El hash lo calcula el proceso que midió, así que un árbol sucio y una imagen vieja no comparten foto. |
| D8 | El hash del código es el SHA-256 de `src/agent_review/**/*.py`, en orden de ruta, con la ruta como prefijo de cada fichero. | Un cambio en el grafo, en el matcher o en la política cambia la foto. Un cambio solo del escritorio, no. |
| D9 | Cada celda guarda el `Report` que ya serializa el harness, el veredicto de `compare()` cuando hay dos informes, las compuertas, `grupos` o `mismo camino`, y la atribución de cada etiqueta. El `review_key` va en la celda de una muestra. El recorrido guardado es el de la ficha con la salida de cada nodo cortada a 2 000 caracteres. Sin stream de razonamiento. | La ficha se abre con el `review_key` mientras el hilo viva. La corrida tiene que seguir leyéndose cuando el hilo se poda. |
| D10 | La atribución es una causa por etiqueta, la primera que aplica: `invisible`, `lote`, `puerta`, `roster`, `ancla`, `revisor`. Una trampa publicada es `trampa`. No se atribuye a `verify` ni a `policy`. | El informe actual dice qué falta y no quién lo decidió. Guardar la salida entera de cada nodo no es una conclusión. |
| D11 | La conclusión de la corrida es una palabra calculada, no un texto de un modelo. `eval`: `base` si hay informe y ninguna compuerta falla; `compuertas` si falla alguna; `invalida` si no hay informe. `banco`: la fábrica es `base`; cada otra celda trae el veredicto de `compare()` o queda sin él. `launch`: la corrida es siempre `muestra`. Una celda puede decir «respecto a la guardia» con el veredicto de `compare()` contra el informe de la última guardia cerrada y válida de ese caso; si no hay guardia guardada, no hay veredicto. `mejora` en una muestra no regraba ni publica diales. | Un 84 % con un P0 omitido ya pasó. Una muestra variable no puede anunciarse como que la fábrica mejoró. |
| D12 | Se conservan las 100 corridas cerradas más recientes. Una abierta no se borra por el tope. Borrar una corrida no borra los hilos. No usa `checkpoint_retention_days`. | El histórico tiene que sobrevivir a la poda de las reviews y no crecer sin tope. Una corrida a medias no puede desaparecer para cumplir el tope. |
| D13 | El escritorio lista las corridas en un panel aparte de Reviews. Abrir una enseña la matriz. Una celda con `review_key` abre la ficha que ya existe, con las compuertas y la atribución encima. No se dibuja otro grafo. | La ficha ya pinta `graph_shape`, el gasto y la salida. Un segundo grafo se desviaría de ella. |

Enmienda del 2026-12-12, al planificar: un caso sin grabación deja su celda inválida y no arrastra la corrida a `invalida` si otra celda tiene informe. Hoy `l-nomina` no tiene `recorded.json`. Un fingerprint que no casa, o cualquier otra celda sin informe que sí pretendía medir, sí deja la corrida en `invalida`.

Enmienda del 2026-12-12, al revisar: la poda de D12 no borra una corrida abierta. Cancelar, olvidar o descartar el job por generación cierra la celda sin informe. Si `make eval` aborta por fingerprint, persiste lo ya medido, marca esa celda inválida y sale 2.

## Diseño o contrato

```mermaid
flowchart LR
  eval["make eval"] --> store["Postgres eval_runs"]
  banco["make eval-banco"] --> store
  launch["POST /api/goldset/launch"] --> jobs["reviews:jobs"]
  jobs --> worker["worker"]
  worker --> store
  store --> api["GET /api/eval-runs"]
  api --> desk["panel Evaluaciones"]
  desk --> ficha["ficha de la review"]
```

El almacén es un puerto. Los tests usan uno en memoria. Postgres es el de
`web` y el del worker. El CLI lo usa solo si conecta.

`eval_runs`: `id` (`ev-` y ocho hexadecimales), `created_at`, `closed_at`,
`mode`, `origin`, `command`, `status` (`abierta` o `cerrada`), `config`,
`codigo`, `commit`, `guide_hash`, `graph_shape`, `dial_snapshot`,
`conclusion`.

`eval_run_cases`: `run_id`, `case_name`, `config_name`, `review_key`,
`status` (`abierta`, `cerrada`), `report`, `gates`, `verdict`, `invalid`,
`groups`, `path`, `attribution`, `trace`.

La foto de código y la de configuración se congelan al abrir. Una publicación
posterior de diales no reescribe la corrida. En una muestra, `graph_shape` y
el primer tramo de diales se copian del primer hilo que los tenga.

Atribución, en este orden, para una etiqueta `expected` que falta:

1. `invisible`, si `difficulty` es `local`, `cruce` o `ajeno` y la
   configuración no tiene herramientas.
2. `lote`, si el fichero de la etiqueta está en `coverage.skipped`, con el
   motivo (`budget`, `too_large`, `failed`).
3. `puerta`, si la persona del `subset` está en `declined_personas`.
4. `roster`, si el orquestador corrió y esa persona no está en el roster.
5. `ancla`, si algún hallazgo no etiquetado contiene un fragmento de `match`
   de la etiqueta y no casa el fichero o la línea.
6. `revisor`, en cualquier otro caso.

Si el estado no trae puerta ni roster, esos pasos no se inventan y se sigue.
Una etiqueta `must_not_report` que el matcher contó es `trampa`. Una que no
se publicó no genera causa. Un `expected` casado es `acierto` y no entra en
la conclusión.

`GET /api/eval-runs` devuelve la lista, de la más reciente a la más antigua,
sin los informes. `GET /api/eval-runs/{id}` devuelve la corrida con las
celdas. Las dos exigen sesión, la misma que lee una ficha. Un id que no está
es `404`.

## Riesgos

| Riesgo | Qué se hace |
|---|---|
| Leer un `mejora` de una muestra como permiso para cambiar la fábrica | D11. La corrida sigue siendo `muestra`. No hay regrabación ni publicación |
| Tratar la DLQ o un fingerprint roto como recall 0 | D6 y D11. Sin informe la celda es inválida |
| Atribuir un fallo de la fábrica a `verify` o a `policy` | D10. Esas causas no existen. En la fábrica, sin orquestador, cae en `revisor`, `lote`, `ancla` o `invisible` |
| Dos workers cierran la misma corrida | D6. El cierre es una transacción sobre la fila de la corrida |
| La guardia falla porque Postgres no está | D4. No guardar no cambia el código de salida |
| El histórico crece con el razonamiento de cada nodo | D9. Tope de 2 000 caracteres por salida, sin el stream |
| Optimizar la guía contra las cien corridas | Sigue fuera, igual que en la 067. Este registro no escribe `personas/` ni diales |

## Criterios de hecho

- Una corrida de `make eval` con Postgres accesible se lee en
  `GET /api/eval-runs/{id}` con foto, celdas e informe, y la conclusión es
  `base`, `compuertas` o `invalida`.
- El mismo comando sin base de datos imprime el informe y sale como hasta
  ahora.
- `make eval-banco` guarda una corrida con una celda por caso y
  configuración. La fábrica es `base`. Otra celda, si las dos tienen informe,
  trae el veredicto de `compare()`.
- `POST /api/goldset/launch` devuelve `run_id`. Al terminar los hilos, la
  corrida está `cerrada`, la conclusión es `muestra` y cada celda tiene
  `review_key`, informe o `invalid`, y la atribución.
- Un caso en la DLQ no tiene recall. Una etiqueta `ajeno` sin herramientas
  es `invisible`. Una trampa publicada es `trampa`.
- El escritorio lista las corridas y, desde una celda, abre la ficha de esa
  review.
- Pasadas 100 corridas, la más antigua deja de listarse y sus hilos siguen.
- `CONTEXT.md`, `docs/arquitectura.md`, `docs/desarrollo.md` y
  `docs/operacion.md` cuentan la corrida. ADR-0071 está aceptado y ADR-0064
  enmienda la consecuencia del recall.
- `make ci` sigue sin llamar al proveedor y sin exigir Postgres para los
  tests del harness.

## Preguntas abiertas

Ninguna. El flujo quedó cerrado en la conversación del 2026-12-12: corrida
como unidad, tres comandos, matcher fuera del grafo, conclusión calculada y
la ficha como vista del grafo.
