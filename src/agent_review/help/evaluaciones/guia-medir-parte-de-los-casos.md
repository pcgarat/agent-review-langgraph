---
title: "Guía: medir parte de los casos"
order: 190
kind: guia
summary: Medir solo algunos casos, leyendo otros ficheros o con verificador.
---

No siempre hace falta medir todo. Esta guía explica cómo elegir los casos, qué se mide y qué cambian las casillas «Leer otros ficheros» y «Verificador».

## Para qué sirve

- Para repetir rápido la medida de un caso que estás arreglando.
- Para ver si [leer otros ficheros](glosario#leer-otros-ficheros) recupera defectos con el motivo «Fuera de su vista».
- Para probar el [verificador](glosario#verificador) contra los señuelos.

## Antes de empezar

- Hace falta el rol de [operador](glosario#operador).
- La Repetición no gasta. En vivo y Regrabar sí.
- Por defecto se mide el [grafo de producción](glosario#configuracion-grafo), con su grabación `recorded_grafo.json`. Las casillas «Leer otros ficheros» y «Verificador» solo salen con «Qué se mide: De fábrica».
- En Repetición, con «Leer otros ficheros» o «Verificador» hace falta que el caso tenga la grabación con lectura de otros ficheros (`recorded_tools.json`). Si no la tiene, no hay medida: grábala antes con Regrabar y «Leer otros ficheros».

## Paso 1. Marca los casos

En la [pantalla Casos de referencia](pantalla-casos-de-referencia), marca las casillas de la izquierda de la tabla. La línea gris del formulario dice «Casos: …». Sin ninguno marcado, se miden todos.

## Paso 2. Elige el modo

**Repetición** para no gastar; **En vivo** para preguntar al modelo de hoy.

## Paso 3. Elige qué se mide y marca las casillas

En «Qué se mide», **Grafo de producción** mide la review entera y usa la grabación `recorded_grafo.json`; no tiene casillas. **Un revisor** mide solo `correctness` y enseña estas:

| Casilla | Qué cambia |
|---|---|
| Leer otros ficheros | El revisor puede abrir otros ficheros del caso. En Repetición usa `recorded_tools.json` |
| Verificador | Un segundo paso repasa los hallazgos. En Repetición y Regrabar marca también «Leer otros ficheros». En vivo, hasta cinco llamadas más por caso |
| Fallar si falla un control | Solo en Repetición: la medición sale con error si falla un control |

## Paso 4. Mide

Pulsa **Medir**. Si gasta, confirma la estimación. Al terminar, «Abrir la medición»: las etiquetas grises dicen «lee otros ficheros» o «verificador» si estaban marcadas.

## Paso 5. Compara con la medida sin casillas

Usa «Comparar con…» frente a una repetición de fábrica de los mismos casos. Ver [comparar mediciones](guia-comparar-mediciones). Busca si desaparecen los motivos «Fuera de su vista» (leer otros ficheros) o «Señuelo publicado» (verificador).

> [!TIP]
> Una medición con solo algunos casos no sirve como prueba de regresión: la prueba es sobre todos los casos.

## Qué hacer si…

- **«el caso no trae `fixtures/head`: no se puede medir correctness con herramientas».** Ese caso no tiene los ficheros que lee el revisor. Quita «Leer otros ficheros» o elige otro caso.
- **Leyendo otros ficheros en Repetición, todos los casos salen «sin grabación recorded_tools.json».** Hoy los casos no traen esa grabación. Grábala con Regrabar y «Leer otros ficheros», mídela como candidata y hazla oficial.
- **«No hay caso …».** El nombre no existe en los casos de referencia; recarga la pantalla.

## Para profundizar

«Qué se mide» es `CONFIG` de `make eval` (`grafo` por defecto, o `correctness`). Las casillas son sus variables: «Leer otros ficheros» es `TOOLS=1`, «Verificador» es `VERIFIER=1` (que implica `TOOLS=1`) y «Fallar si falla un control» es `STRICT=1`. Los casos marcados son `--case`. La API valida cada nombre contra `tests/eval/gold/` y, leyendo otros ficheros, cambia la grabación a `recorded_tools.json` (`web/eval_api.py`). Leyendo otros ficheros, la medida activa `review_tools_roles=correctness` y lee los ficheros de `fixtures/head` con `fixture_reader_factory()`.

## Ver también

- [Glosario: leer otros ficheros](glosario#leer-otros-ficheros)
- [Glosario: verificador](glosario#verificador)
- [Glosario: fuera de su vista](glosario#motivo-fuera-de-su-vista)
- [Guía: pasar la prueba de regresión](guia-pasar-la-prueba-de-regresion)
