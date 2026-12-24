---
title: "Guía: comparar mediciones"
order: 150
kind: guia
summary: Poner una medición frente a otra y leer el veredicto de cada caso.
---

Comparar dos mediciones te dice, caso a caso, si una es mejor, peor o no se puede decir. Es la forma de saber si un cambio ha mejorado la review.

## Para qué sirve

- Antes y después de cambiar una guía, un prompt o el código.
- Para ver si una candidata mide mejor que la grabación oficial.
- Para comparar una medida en vivo con la repetición de referencia.

## Antes de empezar

- Cualquier rol vale. No gasta.
- Necesitas dos mediciones con los mismos casos y la misma configuración. Si una tiene casos que la otra no, esas filas no se comparan.

## Paso 1. Abre la medición nueva

Abre en la lista la medición que quieres juzgar: la de después del cambio. Ver la [pantalla medición](pantalla-medicion).

## Paso 2. Elige la de referencia

Al pie de la ficha, en **Comparar con…**, despliega el selector. Cada opción dice el nombre, el resultado y la fecha. Elige la de antes del cambio, normalmente la última Repetición con resultado Aprobada.

## Paso 3. Lee la tabla

| Columna | Qué mirar |
|---|---|
| Encontrados | El porcentaje de la medición que tienes abierta |
| Encontrados en la otra | El de la referencia |
| Veredicto | Mejora, Empeora o Sin diferencia clara, de la abierta frente a la otra |

El veredicto sigue la [regla de mejora](glosario#regla-de-mejora): solo es Mejora si nada empeora (encontrados, precisión, ficheros revisados y falsos P0/P1) y algo mejora.

> [!TIP]
> Los mismos encontrados y el veredicto Mejora es posible: quiere decir que bajaron los falsos positivos graves o subió la precisión. Los mismos encontrados y Empeora, lo contrario.

## Paso 4. Saca la conclusión

- Todo Mejora o igual, ningún Empeora: el cambio ayuda.
- Algún Empeora: abre ese caso en las dos mediciones y mira qué motivo cambió.
- Mucho Sin diferencia clara: el cambio mueve unas cosas a costa de otras. Mira los controles y los motivos de cada fila.

## Qué hacer si…

- **Sale «una de las dos celdas no tiene medida».** Ese caso es no medible en una de las dos mediciones. No hay veredicto: una medida que falta no se convierte en Sin diferencia clara.
- **Sale «la otra corrida no tiene esta celda».** La otra no midió ese caso, o lo midió con otra configuración (por ejemplo, De fábrica frente a Del despliegue).
- **Comparas dos medidas en vivo y el veredicto cambia cada vez.** Es la variación del modelo. Compara repeticiones para un juicio estable.

## Para profundizar

«Comparar con…» llama a `GET /api/eval-runs/{id}/compare/{otra}`, que empareja las celdas por caso y configuración y aplica `harness.compare()` a sus informes (`eval_jobs.compare_runs()`). Es lo mismo que `make eval EVAL_COMPARE=<fichero>` en la consola, pero contra una medición guardada. `compare()` no mira los controles: una medición puede mejorar y seguir sin pasar la prueba de regresión.

## Ver también

- [Glosario: veredicto](glosario#veredicto)
- [Glosario: regla de mejora](glosario#regla-de-mejora)
- [Pantalla: medición](pantalla-medicion)
- [Guía: hacer una comparativa](guia-hacer-una-comparativa)
