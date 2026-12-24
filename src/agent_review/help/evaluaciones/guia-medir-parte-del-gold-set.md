---
title: "Guía: medir parte del gold set"
order: 190
kind: guia
summary: Medir solo algunos casos, con herramientas o con verificador.
---

No siempre hace falta medir todo. Esta guía explica cómo elegir los casos y qué cambian las casillas Herramientas y Verificador.

## Para qué sirve

- Para repetir rápido la medida de un caso que estás arreglando.
- Para ver si las [herramientas](glosario#herramientas) recuperan defectos con causa `invisible`.
- Para probar el [verificador](glosario#verificador) contra las trampas.

## Antes de empezar

- Hace falta el rol de [operador](glosario#operador).
- Replay no gasta. En vivo y Regrabar sí.
- En Replay, con Herramientas o Verificador hace falta que el caso tenga la grabación con herramientas (`recorded_tools.json`). Si no la tiene, no hay medida: grábala antes con Regrabar y Herramientas.

## Paso 1. Marca los casos

En la [pantalla Gold set](pantalla-gold-set), marca las casillas de la izquierda de la tabla. La línea gris del formulario dice «Casos: …». Sin ninguno marcado, se miden todos.

## Paso 2. Elige el modo

**Replay** para no gastar; **En vivo** para preguntar al modelo de hoy.

## Paso 3. Marca las casillas

| Casilla | Qué cambia |
|---|---|
| Herramientas | El revisor puede abrir otros ficheros del caso. En Replay usa `recorded_tools.json` |
| Verificador | Un segundo paso repasa los hallazgos. En Replay y Regrabar marca Herramientas también. En vivo, hasta cinco llamadas más por caso |
| Estricta | Solo en Replay: el trabajo sale con error si salta una compuerta |

## Paso 4. Mide

Pulsa **Medir**. Si gasta, confirma la estimación. Al terminar, «Abrir la corrida»: las etiquetas grises dicen «herramientas» o «verificador» si estaban marcadas.

## Paso 5. Compara con la medida sin casillas

Usa «Comparar con…» frente a un replay de fábrica de los mismos casos. Ver [comparar corridas](guia-comparar-corridas). Busca si desaparecen las causas `invisible` (herramientas) o las `trampa` (verificador).

> [!TIP]
> Una corrida con solo algunos casos no sirve como guardia: la guardia es sobre todos los casos.

## Qué hacer si…

- **«el caso no trae `fixtures/head`: no se puede medir correctness con herramientas».** Ese caso no tiene los ficheros que las herramientas leen. Quita Herramientas o elige otro caso.
- **Con Herramientas en Replay, todos los casos salen «sin grabación recorded_tools.json».** Hoy los casos no traen esa grabación. Grábala con Regrabar y Herramientas, mídela como candidata y promuévela.
- **«No hay caso …».** El nombre no existe en el gold set; recarga la pantalla.

## Para profundizar

Las casillas son las variables de `make eval`: Herramientas es `TOOLS=1`, Verificador es `VERIFIER=1` (que implica `TOOLS=1`) y Estricta es `STRICT=1`. Los casos marcados son `--case`. La API valida cada nombre contra `tests/eval/gold/` y, con herramientas, cambia la grabación a `recorded_tools.json` (`web/eval_api.py`). Con herramientas, la medida activa `review_tools_roles=correctness` y lee los ficheros de `fixtures/head` con `fixture_reader_factory()`.

## Ver también

- [Glosario: herramientas](glosario#herramientas)
- [Glosario: verificador](glosario#verificador)
- [Glosario: invisible](glosario#causa-invisible)
- [Guía: pasar la guardia](guia-pasar-la-guardia)
