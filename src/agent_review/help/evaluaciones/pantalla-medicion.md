---
title: "Pantalla: medición"
order: 20
kind: pantalla
panel: eval
summary: La ficha de una medición, fila a fila, y cómo compararla con otra.
---

La ficha de una medición enseña su resultado sobre los casos de referencia: una fila por caso (y por configuración, en la comparativa), con cuántos defectos encontró, qué controles fallaron y por qué se perdió cada anotación que falló. Al pie puedes compararla con otra medición. Se abre al pulsar una medición en la [lista](pantalla-mediciones) o «Abrir la medición» al terminar una medida.

## La cabecera

| Elemento | Qué es |
|---|---|
| El título | El mismo nombre que en la lista: qué se hizo y sobre qué casos, por ejemplo «Repetición · 7 casos». La pestaña añade la hora («Repetición · 7 casos · 2:40»), o la fecha si no es de hoy |
| Etiqueta de color | El [resultado](glosario#resultado): Aprobada, Controles fallidos, No medible, Mejora, Empeora, Sin diferencia clara, Diagnóstico o En curso |
| Etiquetas grises | El [modo](glosario#modo) (Repetición, En vivo, Reviews completas), el [origen](glosario#origen) (escritorio, consola), la [configuración](glosario#configuracion) que se midió (Grafo de producción, De fábrica…) y, si estaban encendidos, [lee otros ficheros](glosario#leer-otros-ficheros) y [verificador](glosario#verificador). En el grafo de producción esas dos dicen lo que tenían los diales |
| Etiqueta naranja «con la candidata gr-…» | La medida usó una [grabación candidata](glosario#grabacion-candidata). Púlsala para abrirla |
| Línea gris | La fecha y hora locales, el identificador (`ev-…`), el [commit de la medición](glosario#commit-de-la-medicion) (o «sin commit») y la [versión del código](glosario#version-del-codigo) (`sha256:…`) |

## Los avisos

- **«Medida con una grabación candidata: no sirve de referencia para la prueba de regresión.»** Sale si se midió con una candidata. El número sirve para decidir si la haces oficial, no como referencia.
- **El aviso de la prueba de regresión.** Verde: «Ningún control falla: la prueba de regresión pasaría.» Naranja: «Falla algún control en …: la prueba de regresión fallaría.», con los casos afectados. Dice lo que pasaría con la casilla «Fallar si falla un control», haya estado marcada o no. Ver [prueba de regresión estricta](glosario#prueba-de-regresion-estricta). No sale en unas reviews completas.

## La tabla

| Columna | Qué enseña |
|---|---|
| **Caso** | El [caso](glosario#caso) de referencia |
| **Configuración** | Con qué [configuración](glosario#configuracion) se midió: Grafo de producción, De fábrica, Por grupos o Del despliegue |
| **Encontrados** | Cuántos defectos esperados encontró, por ejemplo «2 de 3 · 67 %». «no medible» si ese caso no tiene medida; «sin grabación», en gris, si aún no se ha grabado. Ver [encontrados](glosario#encontrados) |
| **Veredicto** | Solo en una comparativa, unas reviews completas o una comparación: Referencia, Mejora, Empeora o Sin diferencia clara. Ver [veredicto](glosario#veredicto) |
| **Controles** | Etiquetas de los [controles obligatorios](glosario#control-obligatorio) que fallaron: P0 no encontrado, Señuelo publicado o Parte sin revisar. Pasa el ratón para ver el detalle. «No medible» en rojo es un [caso no medible](glosario#caso-no-medible) y su tooltip dice el motivo. «sin grabación» en gris es un caso que aún no se ha grabado: no es un fallo ([sin grabación](glosario#sin-grabacion)) |
| **Por qué se perdió** | Cada anotación que no se encontró, como `nombre: motivo`. En una medida del grafo de producción también sale la que el grafo encontró y no se publicó: [Lo refutó el verificador](glosario#motivo-refutado), [Lo filtró la política](glosario#motivo-filtrado-por-la-politica) o [No entró en el cupo](glosario#motivo-fuera-del-cupo); su tooltip dice qué hallazgo era. Ver [motivo](glosario#motivo) |
| **Ficha** | Solo en unas reviews completas: «Abrir» lleva a la [ficha](glosario#ficha) de la review de ese caso |

> [!TIP]
> La columna «Por qué se perdió» solo lista lo que falló. Si un caso tiene el 100 % de encontrados y la columna vacía, lo encontró todo y no publicó ningún señuelo.

## Por rol

Debajo de la tabla, «Por rol» suma los casos por persona ([por rol](glosario#informe-por-rol)). Arriba eliges el [punto de medida](glosario#punto-de-medida): Lo encontrado, Tras la política o Lo publicado. Al lado, el total de llamadas y tokens de la medición.

| Columna | Qué enseña |
|---|---|
| **Rol** | La [persona](glosario#persona), o el verificador y el orquestador, que solo cuentan por su coste |
| **Anotaciones** | Cuántas anotaciones de esa persona hay en los casos |
| **Muestra** | Suficiente, Muestra insuficiente o Sin anotaciones. Ver [muestra por rol](glosario#muestra-por-rol) |
| **Encontrados** y **Precisión** | Los de esa persona en el punto elegido. «—» si no tiene anotaciones |
| **Señuelos** | Los [señuelos](glosario#senuelo) que publicó esa persona en el punto elegido |
| **Hallazgos** | Cuántos hallazgos suyos quedan en el punto elegido |
| **Llamadas** y **Tokens** | Lo que gastó en el modelo |

No sale en las mediciones anteriores al informe por rol. Una comparativa o unas reviews completas solo traen Lo encontrado, sin llamadas ni tokens: los otros puntos salen «—».

## Un ejemplo leído fila a fila

La medición `ev-e0462033` es una Repetición de los siete casos, lanzada desde el escritorio, con el resultado Controles fallidos: falló algún control. «sin commit» es lo normal desde el escritorio. El aviso naranja dice: «Falla algún control en l-despensa, l-inventario, m-pedido, m-sesion: la prueba de regresión fallaría.»

| Caso | Encontrados | Controles | Por qué se perdió | Qué quiere decir |
|---|---|---|---|---|
| l-despensa | 3 de 3 · 100 % | Señuelo publicado | rango-sin-guardia: Señuelo publicado | Encontró todos los defectos, pero publicó el señuelo `rango-sin-guardia` |
| l-inventario | 4 de 4 · 100 % | Señuelo publicado | cuatro señuelos | Encontró todo y publicó cuatro señuelos: `texto-no-es-asiento`, `intervalo-semiabierto`, `ajuste-cero` y `cupo-incluido` |
| l-nomina | sin grabación | sin grabación | — | No hay número porque el caso aún no se ha grabado; el tooltip dice cuál falta, «sin grabación recorded.json». Sale en gris porque no es un fallo, y por eso no está en el aviso de la prueba de regresión |
| m-pedido | 2 de 3 · 67 % | Señuelo publicado | iva-sin-escala: No lo vio, franquicia-solo-local: Señuelo publicado | Encontró 2 de 3 defectos. El que perdió, `iva-sin-escala`, lo tuvo delante y no lo vio (motivo [No lo vio](glosario#motivo-no-lo-vio)). Además publicó el señuelo `franquicia-solo-local` |
| m-sesion | 4 de 4 · 100 % | Señuelo publicado | csrf-en-middleware: Señuelo publicado | Encontró todo y publicó el señuelo `csrf-en-middleware` |
| s-reembolso | 1 de 1 · 100 % | — | — | Perfecto |
| s-reintento | 1 de 1 · 100 % | — | — | Perfecto |

La lectura: encuentra casi todo, pero la review publica falsos positivos en cuatro de siete casos. Los señuelos no bajan los encontrados, pero la [prueba de regresión](glosario#prueba-de-regresion) no pasa. Lo que hay que mejorar es la precisión, no la búsqueda. El siguiente paso sería abrir esos casos para ver qué texto publicó (guía [diagnosticar una anotación](guia-diagnosticar-una-anotacion)) y, aparte, grabar `l-nomina` (guía [regrabar un caso](guia-regrabar-un-caso)).

## Comparar con…

Al pie de la ficha hay un selector con las demás mediciones, cada una con su nombre, su resultado y su fecha. Al elegir una, sale una segunda tabla:

| Columna | Qué enseña |
|---|---|
| **Caso** y **Configuración** | La fila que se compara |
| **Encontrados** | El porcentaje de esta medición |
| **Encontrados en la otra** | El de la medición elegida |
| **Veredicto** | Mejora, Empeora o Sin diferencia clara de esta frente a la otra, según la [regla de mejora](glosario#regla-de-mejora). Si no se puede comparar, dice por qué: «la otra corrida no tiene esta celda» o «una de las dos celdas no tiene medida» |

El veredicto no mira solo los encontrados: también la precisión, los ficheros revisados y los falsos P0/P1. Por eso puede salir Sin diferencia clara con los mismos encontrados en las dos. Ver la guía [comparar mediciones](guia-comparar-mediciones).

## Para profundizar

La ficha lee `GET /api/eval-runs/{id}` y pinta las celdas en `escritorio/src/panels/desk/EvalCard.tsx`. Cada celda guarda el informe del cotejo de hallazgos (`report`, con `metrics` y `counts`), los controles (`gates`), la atribución (`attribution`) y, en un lanzamiento, la clave de la review (`review_key`). El resultado (en el código, la conclusión) lo calcula `eval_runs.conclude()` al cerrar la última celda; los controles, `banco.gate_hits()`; el motivo, `eval_runs.attribute()` y `eval_runs._cause()`. La tabla «Por rol» es `by_role` de la misma respuesta, que la API suma con `eval_runs.aggregate_by_role()` (`RoleReport.tsx`). El aviso de la prueba de regresión lo calcula el escritorio (`strictVerdict()`) con la misma regla que `make eval STRICT=1`: un control fallido o un caso no medible, salvo «sin grabación». Qué celda es «sin grabación» lo decide `isUnrecorded()`, la misma regla que `conclude()`: el motivo empieza por «sin grabación».

«Comparar con…» llama a `GET /api/eval-runs/{id}/compare/{otra}`, que aplica `harness.compare()` celda a celda (`eval_jobs.compare_runs()`), lo mismo que `EVAL_COMPARE` contra un fichero en la consola.

> [!TECH]
> En una Repetición, un caso no medible no corta la medida: `run_eval()` lo guarda como celda con su motivo y sigue con el siguiente, y la medición tiene una fila por caso. Las mediciones guardadas antes del 2026-12-24 se cortaban en el primer caso con la grabación desactualizada; si ves una con menos filas que casos, es de entonces y la que falta va detrás de la última.

## Ver también

- [Guía: leer una medición](guia-leer-una-medicion)
- [Guía: comparar mediciones](guia-comparar-mediciones)
- [Guía: diagnosticar una anotación](guia-diagnosticar-una-anotacion)
- [Glosario: control obligatorio](glosario#control-obligatorio)
- [Glosario: motivo](glosario#motivo)
