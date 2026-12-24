---
title: "Guía: comparar corridas"
order: 150
kind: guia
summary: Poner una corrida frente a otra y leer el veredicto de cada caso.
---

Comparar dos corridas te dice, caso a caso, si una es mejor, peor o no se puede decir. Es la forma de saber si un cambio ha mejorado la review.

## Para qué sirve

- Antes y después de cambiar una guía, un prompt o el código.
- Para ver si una candidata mide mejor que la grabación versionada.
- Para comparar una medida en vivo con el replay de referencia.

## Antes de empezar

- Cualquier rol vale. No gasta.
- Necesitas dos corridas con los mismos casos y la misma configuración. Si una tiene casos que la otra no, esas filas no se comparan.

## Paso 1. Abre la corrida nueva

Abre en la lista la corrida que quieres juzgar: la de después del cambio. Ver la [pantalla corrida](pantalla-corrida).

## Paso 2. Elige la de referencia

Al pie de la ficha, en **Comparar con…**, despliega el selector. Cada opción dice nombre, conclusión, modo y fecha. Elige la de antes del cambio, normalmente el último Replay con conclusión `base`.

## Paso 3. Lee la tabla

| Columna | Qué mirar |
|---|---|
| Recall | El de la corrida que tienes abierta |
| Recall de la otra | El de la referencia |
| Veredicto | `mejora`, `empeora` o `no concluyente`, de la abierta frente a la otra |

El veredicto sigue la regla de [dominancia](glosario#dominancia): solo es `mejora` si nada empeora (recall, precisión, cobertura y falsos P0/P1) y algo mejora.

> [!TIP]
> Mismo recall y veredicto `mejora` es posible: quiere decir que bajaron los falsos positivos graves o subió la precisión. Mismo recall y `empeora`, lo contrario.

## Paso 4. Saca la conclusión

- Todo `mejora` o igual, ningún `empeora`: el cambio ayuda.
- Algún `empeora`: abre ese caso en las dos corridas y mira qué causa cambió.
- Mucho `no concluyente`: el cambio mueve unas cosas a costa de otras. Mira las compuertas y las causas de cada fila.

## Qué hacer si…

- **Sale «una de las dos celdas no tiene medida».** Ese caso es inválido en una de las dos corridas. No hay veredicto: una medida que falta no se convierte en «no concluyente».
- **Sale «la otra corrida no tiene esta celda».** La otra no midió ese caso, o lo midió con otra configuración (por ejemplo, `fabrica` frente a `publicada`).
- **Comparas dos medidas en vivo y el veredicto cambia cada vez.** Es la variación del modelo. Compara replays para un juicio estable.

## Para profundizar

«Comparar con…» llama a `GET /api/eval-runs/{id}/compare/{otra}`, que empareja las celdas por caso y configuración y aplica `harness.compare()` a sus informes (`eval_jobs.compare_runs()`). Es lo mismo que `make eval EVAL_COMPARE=<fichero>` en la consola, pero contra una corrida guardada. `compare()` no mira las compuertas: una corrida puede `mejorar` y seguir sin pasar la guardia.

## Ver también

- [Glosario: veredicto](glosario#veredicto)
- [Glosario: dominancia](glosario#dominancia)
- [Pantalla: corrida](pantalla-corrida)
- [Guía: correr el banco](guia-correr-el-banco)
