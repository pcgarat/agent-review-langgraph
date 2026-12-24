---
title: "Guía: diagnosticar una anotación"
order: 160
kind: guia
summary: Del motivo de una anotación fallida a lo que hay que cambiar.
---

Cuando una anotación falla, la columna «Por qué se perdió» dice en qué punto se perdió. Esta guía te dice qué significa cada motivo y dónde mirar después.

## Para qué sirve

Para pasar de «m-pedido tiene 2 de 3 encontrados» a «el revisor no vio `iva-sin-escala`, hay que mirar su guía».

## Antes de empezar

- Cualquier rol vale para leer. Lanzar reviews completas (paso 3) necesita el rol de [operador](glosario#operador) y gasta tokens.

## Paso 1. Localiza la anotación

En la [ficha de la medición](pantalla-medicion), columna «Por qué se perdió», cada entrada es `nombre: motivo`. El nombre es el `id` de la anotación en el caso.

## Paso 2. Lee el motivo

| Motivo | Qué pasó | Dónde mirar |
|---|---|---|
| [Señuelo publicado](glosario#motivo-senuelo-publicado) | Publicó algo que no debía | El texto del hallazgo publicado y la guía: ¿por qué le parece un defecto? |
| [Fuera de su vista](glosario#motivo-fuera-de-su-vista) | El defecto necesita otro fichero y no podía leer otros ficheros | Mide leyendo otros ficheros: [medir parte de los casos](guia-medir-parte-de-los-casos) |
| [Fichero sin revisar](glosario#motivo-fichero-sin-revisar) | El fichero quedó fuera: presupuesto, tamaño o lote fallido | El presupuesto y el tamaño de lote del caso |
| [No entró en la review](glosario#motivo-no-entro) | La persona que tocaba no entró | Los patrones de la puerta de entrada (solo en reviews completas) |
| [No lo eligió el orquestador](glosario#motivo-no-elegido) | El orquestador no eligió a esa persona | El orquestador (solo en reviews completas) |
| [Mal situado](glosario#motivo-mal-situado) | Lo dijo, pero en otro fichero o lejos de la línea | El fichero y la línea del hallazgo publicado |
| [No lo vio](glosario#motivo-no-lo-vio) | Lo tuvo delante y no lo vio | La guía de la persona y lo que publicó en ese lote |

Los motivos se prueban en ese orden (salvo «Señuelo publicado»): el primero que encaja es el que sale. «No lo vio» es lo que queda cuando nada más lo explica.

## Paso 3. Mira lo que publicó

Una medición de Medir guarda el informe, pero no enseña el texto de los hallazgos. Para verlo:

1. En la [pantalla Casos de referencia](pantalla-casos-de-referencia), pulsa **Lanzar reviews completas**. Ver [lanzar reviews completas](guia-lanzar-reviews-completas).
2. Abre la ficha del caso que te interesa.
3. Mira los hallazgos publicados y el recorrido de cada nodo.

> [!NOTE]
> Las reviews completas usan la configuración del despliegue, no la de fábrica: pueden publicar cosas distintas que la medida. Sirven para entender, no para el número.

## Paso 4. Cambia y vuelve a medir

Haz el cambio (guía, prompt, configuración o código), lanza una Repetición o una medida En vivo y [compara](guia-comparar-mediciones) con la medición de antes.

> [!WARNING]
> Si el cambio toca lo que se pregunta al modelo, la grabación queda desactualizada y la repetición saldrá no medible. Tendrás que [regrabar](guia-regrabar-un-caso) para medirlo.

## Qué hacer si…

- **Un señuelo no sale en «Por qué se perdió» pero falla el control «Señuelo publicado».** Su tooltip dice «se publicó un P0/P1 falso sin anotar»: no es un señuelo, sino un falso positivo grave que nadie anotó. Mira el caso en unas reviews completas.
- **El motivo es «Mal situado» y el texto es correcto.** El cotejo de hallazgos no se afloja: el hallazgo debe ir en su fichero y cerca de su línea. Es un problema de dónde sitúa el revisor el hallazgo, no del cotejo.

## Para profundizar

El motivo lo asigna `eval_runs._cause()` (en el código, la causa): `invisible` si la dificultad es `local`, `cruce` o `ajeno` (mismo fichero, otro fichero del cambio o fuera del cambio) sin lectura de otros ficheros; `lote` si el fichero está entre los omitidos; `puerta` si la persona de la anotación (`subset`) fue declinada; `roster` si no está en el reparto del orquestador; `ancla` si un hallazgo no casado contiene un fragmento `match` pero en otro fichero o a más de cinco líneas. `puerta` y `roster` solo pueden salir en un lanzamiento: la medida de fábrica no tiene puerta ni orquestador. Una anotación que el grafo sí encontró (`merged`) y no llega a publicarse la asigna `eval_runs.attribute()` al nodo que la perdió: `verificador` si su hallazgo salió refutado y la política lo tiró, `politica` si lo tiró la política por otro motivo y `cupo` si quedó fuera del cupo del comentario. El detalle dice el nodo y el hallazgo (`verify: correctness-…`). Solo salen en «Medir»: un lanzamiento y la comparativa no traen esos puntos de medida.

Desde la consola, `uv run --extra dev python scripts/eval.py report --case tests/eval/gold/<caso>` imprime el informe en JSON, con `matched`, `missing` y `unmatched`. El cotejo de hallazgos está explicado en ADR-0025, «El matcher del gold set mide el defecto, no la redacción».

## Ver también

- [Glosario: motivo](glosario#motivo)
- [Glosario: cotejo de hallazgos](glosario#cotejo-de-hallazgos)
- [Guía: lanzar reviews completas](guia-lanzar-reviews-completas)
- [Guía: leer una medición](guia-leer-una-medicion)
