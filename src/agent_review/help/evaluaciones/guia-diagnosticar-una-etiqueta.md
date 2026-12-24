---
title: "Guía: diagnosticar una etiqueta"
order: 160
kind: guia
summary: De la causa de una etiqueta fallida a lo que hay que cambiar.
---

Cuando una etiqueta falla, la columna «Causas» dice en qué punto se perdió. Esta guía te dice qué significa cada causa y dónde mirar después.

## Para qué sirve

Para pasar de «m-pedido tiene recall 0.6667» a «el revisor no vio `iva-sin-escala`, hay que mirar su guía».

## Antes de empezar

- Cualquier rol vale para leer. Lanzar como reviews (paso 3) necesita el rol de [operador](glosario#operador) y gasta tokens.

## Paso 1. Localiza la etiqueta

En la [ficha de la corrida](pantalla-corrida), columna «Causas», cada entrada es `nombre: causa`. El nombre es el `id` de la etiqueta en el caso.

## Paso 2. Lee la causa

| Causa | Qué pasó | Dónde mirar |
|---|---|---|
| [trampa](glosario#causa-trampa) | Publicó algo que no debía | El texto del hallazgo publicado y la guía: ¿por qué le parece un defecto? |
| [invisible](glosario#causa-invisible) | El defecto necesita otro fichero y no había herramientas | Mide con Herramientas: [medir parte del gold set](guia-medir-parte-del-gold-set) |
| [lote](glosario#causa-lote) | El fichero quedó fuera: presupuesto, tamaño o lote fallido | El presupuesto y el tamaño de lote del caso |
| [puerta](glosario#causa-puerta) | La persona que tocaba no entró | Los patrones de la puerta de entrada (solo en lanzamientos) |
| [roster](glosario#causa-roster) | El orquestador no eligió a esa persona | El orquestador (solo en lanzamientos) |
| [ancla](glosario#causa-ancla) | Lo dijo, pero en otro fichero o lejos de la línea | El fichero y la línea del hallazgo publicado |
| [revisor](glosario#causa-revisor) | Lo tuvo delante y no lo vio | La guía de la persona y lo que publicó en ese lote |

Las causas se prueban en ese orden (salvo trampa): la primera que encaja es la que sale. `revisor` es lo que queda cuando nada más lo explica.

## Paso 3. Mira lo que publicó

Una corrida de Medir guarda el informe, pero no enseña el texto de los hallazgos. Para verlo:

1. En la [pantalla Gold set](pantalla-gold-set), pulsa **Lanzar como reviews**. Ver [lanzar como reviews](guia-lanzar-como-reviews).
2. Abre la ficha del caso que te interesa.
3. Mira los hallazgos publicados y el recorrido de cada nodo.

> [!NOTE]
> El lanzamiento usa la configuración publicada del despliegue, no la de fábrica: puede publicar cosas distintas que la medida. Sirve para entender, no para el número.

## Paso 4. Cambia y vuelve a medir

Haz el cambio (guía, prompt, configuración o código), lanza un Replay o una medida En vivo y [compara](guia-comparar-corridas) con la corrida de antes.

> [!WARNING]
> Si el cambio toca lo que se pregunta al modelo, la grabación deja de casar y el replay saldrá inválido. Tendrás que [regrabar](guia-regrabar-un-caso) para medirlo.

## Qué hacer si…

- **Una trampa no sale en «Causas» pero la compuerta `trampa` salta.** Fue un falso P0/P1 sin etiqueta. Mira el caso en un lanzamiento.
- **La causa es `ancla` y el texto es correcto.** El matcher no se afloja: el hallazgo debe ir en su fichero y cerca de su línea. Es un problema de dónde ancla el revisor, no del matcher.

## Para profundizar

La causa la asigna `eval_runs._cause()`: `invisible` si la dificultad es `local`, `cruce` o `ajeno` sin herramientas; `lote` si el fichero está entre los omitidos; `puerta` si la persona de la etiqueta (`subset`) fue declinada; `roster` si no está en el reparto del orquestador; `ancla` si un hallazgo no casado contiene un fragmento `match` pero en otro fichero o a más de cinco líneas. `puerta` y `roster` solo pueden salir en un lanzamiento: la medida de fábrica no tiene puerta ni orquestador.

Desde la consola, `uv run --extra dev python scripts/eval.py report --case tests/eval/gold/<caso>` imprime el informe en JSON, con `matched`, `missing` y `unmatched`. El matcher está explicado en ADR-0025, «El matcher del gold set mide el defecto, no la redacción».

## Ver también

- [Glosario: causa](glosario#causa)
- [Glosario: matcher](glosario#matcher)
- [Guía: lanzar como reviews](guia-lanzar-como-reviews)
- [Guía: leer una corrida](guia-leer-una-corrida)
