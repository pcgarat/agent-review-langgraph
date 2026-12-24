---
title: "Pantalla: corrida"
order: 20
kind: pantalla
panel: eval
summary: La ficha de una corrida, fila a fila, y cómo compararla con otra.
---

La ficha de una corrida enseña el resultado de una medición del gold set: una fila por caso (y por configuración, en el banco), con su recall, sus compuertas y la causa de cada etiqueta que falló. Al pie puedes compararla con otra corrida. Se abre al pulsar una corrida en la [lista](pantalla-corridas) o «Abrir la corrida» al terminar una medida.

## La cabecera

| Elemento | Qué es |
|---|---|
| El nombre, `ev-…` | El identificador de la corrida |
| Etiqueta de color | La [conclusión](glosario#conclusion): `base`, `compuertas`, `invalida`, `mejora`, `empeora`, `no concluyente`, `muestra` o `abierta` |
| Etiquetas grises | El [modo](glosario#modo) (`replay`, `live`, `muestra`), el [origen](glosario#origen) (`escritorio`, `cli`) y, si se marcaron, [herramientas](glosario#herramientas) y [verificador](glosario#verificador) |
| Etiqueta naranja «con la candidata gr-…» | La medida usó una [grabación candidata](glosario#grabacion-candidata). Púlsala para abrirla |
| Línea gris | El [commit](glosario#commit-de-la-corrida) (o «sin commit») y el [código](glosario#codigo-de-la-corrida) (`sha256:…`) |

## Los avisos

- **«Medida con una grabación candidata: no es la base de la guardia.»** Sale si se midió con una candidata. El número sirve para decidir si la promueves, no como referencia.
- **El aviso de la guardia estricta.** Verde: «Ninguna compuerta salta: la guardia estricta pasa.» Naranja: «Salta alguna compuerta en …: la guardia estricta fallaría.», con los casos afectados. Dice lo que pasaría con la casilla «Estricta», haya estado marcada o no. Ver [guardia estricta](glosario#guardia-estricta). No sale en un «Lanzar como reviews».

## La tabla

| Columna | Qué enseña |
|---|---|
| **Caso** | El [caso](glosario#caso) del gold set |
| **Configuración** | Con qué [configuración](glosario#configuracion) se midió: `fabrica`, `auto` o `publicada` |
| **Recall** | La parte de los defectos esperados que se encontró, de 0 a 1. «inválida» si ese caso no tiene medida. Ver [recall](glosario#recall) |
| **Veredicto** | Solo en banco, lanzamiento o comparación: `base`, `mejora`, `empeora`, `no concluyente`. Ver [veredicto](glosario#veredicto) |
| **Compuertas** | Etiquetas de las [compuertas](glosario#compuerta) que saltaron. Pasa el ratón para ver el detalle. `invalida` en rojo es una [medida inválida](glosario#medida-invalida) y su tooltip dice el motivo |
| **Causas** | Cada etiqueta que no fue acierto, como `nombre: causa`. Ver [causa](glosario#causa) |
| **Ficha** | Solo en un «Lanzar como reviews»: «Abrir» lleva a la [ficha](glosario#ficha) de la review de ese caso |

> [!TIP]
> La columna «Causas» solo lista lo que falló. Si un caso tiene recall 1 y la columna vacía, acertó todo y no publicó ninguna trampa.

## Un ejemplo leído fila a fila

La corrida `ev-e0462033` dice `compuertas`, `replay` y `escritorio`: un Replay lanzado desde el escritorio en el que saltó alguna compuerta. «sin commit» es lo normal desde el escritorio. El aviso naranja dice: «Salta alguna compuerta en l-despensa, l-inventario, m-pedido, m-sesion: la guardia estricta fallaría.»

| Caso | Recall | Compuertas | Causas | Qué quiere decir |
|---|---|---|---|---|
| l-despensa | 1 | trampa | rango-sin-guardia: trampa | Encontró todos los defectos, pero publicó la trampa `rango-sin-guardia` |
| l-inventario | 1 | trampa | cuatro trampas | Encontró todo y publicó cuatro trampas: `texto-no-es-asiento`, `intervalo-semiabierto`, `ajuste-cero` y `cupo-incluido` |
| l-nomina | inválida | invalida | — | No hay número. Su tooltip dice «sin grabación recorded.json»: el caso aún no se ha grabado. No es un fallo y por eso no está en el aviso de la guardia |
| m-pedido | 0.6667 | trampa | iva-sin-escala: revisor, franquicia-solo-local: trampa | Encontró 2 de 3 defectos. El que perdió, `iva-sin-escala`, lo tuvo delante y no lo vio (causa [revisor](glosario#causa-revisor)). Además publicó la trampa `franquicia-solo-local` |
| m-sesion | 1 | trampa | csrf-en-middleware: trampa | Encontró todo y publicó la trampa `csrf-en-middleware` |
| s-reembolso | 1 | — | — | Perfecto |
| s-reintento | 1 | — | — | Perfecto |

La lectura: el recall es casi perfecto, pero la review publica falsos positivos en cuatro de siete casos. Las trampas no bajan el recall, pero la [guardia](glosario#guardia) no pasa. Lo que hay que mejorar es la precisión, no la búsqueda. El siguiente paso sería abrir esos casos para ver qué texto publicó (guía [diagnosticar una etiqueta](guia-diagnosticar-una-etiqueta)) y, aparte, grabar `l-nomina` (guía [regrabar un caso](guia-regrabar-un-caso)).

## Comparar con…

Al pie de la ficha hay un selector con las demás corridas, cada una con su nombre, conclusión, modo y fecha. Al elegir una, sale una segunda tabla:

| Columna | Qué enseña |
|---|---|
| **Caso** y **Configuración** | La fila que se compara |
| **Recall** | El de esta corrida |
| **Recall de la otra** | El de la corrida elegida |
| **Veredicto** | `mejora`, `empeora` o `no concluyente` de esta frente a la otra, según la [dominancia](glosario#dominancia). Si no se puede comparar, dice por qué: «la otra corrida no tiene esta celda» o «una de las dos celdas no tiene medida» |

El veredicto no mira solo el recall: también la precisión, la cobertura y los falsos P0/P1. Por eso puede salir `no concluyente` con el mismo recall en las dos. Ver la guía [comparar corridas](guia-comparar-corridas).

## Para profundizar

La ficha lee `GET /api/eval-runs/{id}` y pinta las celdas en `escritorio/src/panels/desk/EvalCard.tsx`. Cada celda guarda el informe del matcher (`report`, con `metrics` y `counts`), las compuertas (`gates`), la atribución (`attribution`) y, en un lanzamiento, la clave de la review (`review_key`). La conclusión la calcula `eval_runs.conclude()` al cerrar la última celda; las compuertas, `banco.gate_hits()`; la causa, `eval_runs._cause()`. El aviso de la guardia lo calcula el escritorio (`strictVerdict()`) con la misma regla que `make eval STRICT=1`: una compuerta o una medida inválida, salvo «sin grabación».

«Comparar con…» llama a `GET /api/eval-runs/{id}/compare/{otra}`, que aplica `harness.compare()` celda a celda (`eval_jobs.compare_runs()`), lo mismo que `EVAL_COMPARE` contra un fichero en la consola.

> [!TECH]
> En Replay, un caso cuya huella no casa corta la medida: se guarda la corrida con los casos medidos hasta ahí y ese caso como inválido, y los siguientes no aparecen. Si ves una corrida con menos filas que casos, mira la última.

## Ver también

- [Guía: leer una corrida](guia-leer-una-corrida)
- [Guía: comparar corridas](guia-comparar-corridas)
- [Guía: diagnosticar una etiqueta](guia-diagnosticar-una-etiqueta)
- [Glosario: compuerta](glosario#compuerta)
- [Glosario: causa](glosario#causa)
