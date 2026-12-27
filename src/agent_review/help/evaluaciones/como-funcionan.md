---
title: 1. Cómo funcionan
order: 100
kind: guia
summary: Qué problema resuelven, qué es un caso de prueba y de dónde sale la nota.
---

## El problema

Cuando alguien propone un cambio de código, nuestro sistema lo lee y deja comentarios del tipo «aquí hay un fallo». No lo hace una sola pieza, sino una cadena de pasos a la que llamamos **grafo**:

| Paso | Qué hace |
|---|---|
| 1. **Orquestador** | Lee el cambio y decide qué revisores hacen falta |
| 2. **Revisores** | Leen el código. Cada uno busca una clase de problema: errores de lógica (Corrección), seguridad, rendimiento… |
| 3. **Verificador** | Intenta desmentir lo que han dicho los revisores, empezando por lo más grave |
| 4. **Política** | Aplica reglas fijas: qué se publica, qué se rebaja de gravedad y qué se descarta |
| 5. **Publicación** | Elige lo más importante, porque el comentario tiene un tamaño máximo |

Los tres primeros preguntan a un modelo de inteligencia artificial. Cómo se comportan depende de cosas que puedes cambiar: las instrucciones que reciben (su **guía**), el modelo que usan y unos cuantos ajustes, como cuántos comentarios se verifican.

Y ahí está la dificultad: **¿cómo sabes si un cambio mejora la review?** Mirar un par de casos no basta. Puede haber salido bien por suerte, o haber arreglado una cosa y estropeado otra que no has mirado.

## La idea: un examen con las respuestas escritas

Tenemos siete cambios de código inventados, los **casos de prueba**. En cada uno, una persona dejó apuntado qué debería decir una buena review:

- **Fallos**: errores de verdad que la review tiene que encontrar.
- **Trampas**: cosas que parecen un error y no lo son. Ahí la review tiene que callarse.

Un ejemplo del caso `m-pedido`, que calcula el precio de un pedido:

| | El código | Qué debe hacer la review |
|---|---|---|
| **Fallo** | Calcula el IVA multiplicando por 21, sin dividir entre 100. Por 100 € cobraría 2.100 € de IVA | Avisar |
| **Trampa** | Una etiqueta enseña el precio en céntimos en lugar de euros. Es raro, pero el propio código explica que es a propósito | No decir nada |

Medir es pasar los casos por el grafo y comparar lo que dice con lo apuntado.

> [!NOTE]
> Las trampas importan tanto como los fallos. Una review que avisa de todo «encuentra» todos los fallos, pero nadie la leería.

## La nota son dos preguntas

| Pregunta | En pantalla | Baja cuando… |
|---|---|---|
| De los fallos que había, ¿cuántos encontró? | **Fallos encontrados** | Se le escapan fallos |
| De lo que dijo, ¿cuánto era verdad? | **Precisión** | Comenta cosas que no son un problema |

Hay que mirar siempre las dos. Mejorar una a costa de la otra es muy fácil y no sirve de nada.

Además hay **errores graves** que ninguna media compensa:

- No encontrar un fallo **P0**, los más graves. La gravedad va de P0 (lo más grave) a P3 (un detalle).
- Dar una **falsa alarma grave**: caer en una trampa, o marcar como P0 o P1 algo que no es un problema.
- Dejar **una parte del cambio sin revisar**.

Basta uno en un solo caso para que la medición salga «Con errores graves».

### Cómo se decide que un fallo está «encontrado»

Se comprueba de forma automática, sin otro modelo que opine. El comentario tiene que señalar el mismo fichero, estar a cinco líneas o menos y nombrar el problema. Si acierta con el problema pero lo señala en otro sitio, no cuenta.

Cada fallo cuenta una sola vez. Si varios comentarios señalan el mismo, uno es el acierto y los demás son **repetidos**: ni suman ni son falsas alarmas.

## Por qué casi todo es gratis: las grabaciones

Preguntar al modelo cuesta dinero, y además no contesta dos veces igual. Por eso la primera vez se guardan sus respuestas en una **grabación**. Después, medir es volver a pasar el caso por el grafo usando esas respuestas guardadas: es gratis, tarda segundos y da siempre el mismo resultado.

La consecuencia es importante: una grabación contiene respuestas a unas preguntas concretas. **Si cambias las instrucciones de un revisor, la pregunta es otra y la respuesta guardada ya no sirve.** La grabación ha *caducado* y hay que volver a preguntar al modelo.

> [!WARNING]
> Cambiar **el modelo** de un paso es distinto: la pregunta es la misma, así que la grabación no caduca y nadie avisa. Pero las respuestas guardadas son del modelo anterior, y la nota saldrá idéntica. Para saber qué hace el modelo nuevo hay que preguntarle.

De ahí sale la regla que más vas a usar para **probar** cambios:

| Si cambias… | La prueba… |
|---|---|
| Algo que solo **elige o filtra** respuestas que ya existen: quitar un revisor, verificar menos, publicar menos | Es gratis, con las [variantes](probar-un-cambio#variantes-gratis) |
| Algo que **cambia la pregunta**: la guía, el modelo, cómo se reparte el código | Hay que pagarla |

## Lo que «Medir» mide de verdad

«Medir» usa siempre los **valores de fábrica**: las guías y los ajustes que vienen con el código. **No usa lo que hayas publicado en Configuración.**

> [!WARNING]
> Si publicas un ajuste en Configuración y pulsas «Medir», la nota no cambia. No quiere decir que el ajuste no sirva: es que no se ha medido. En el [capítulo 5](probar-un-cambio) está cómo probarlo.

Se hace así para que todas las mediciones sean comparables entre sí, aunque alguien esté cambiando la configuración. Lo único que usa la configuración publicada es «Lanzar reviews completas», que se explica en el [capítulo 9](ver-una-review-por-dentro).

## Cómo estamos hoy

Para que te hagas una idea, esta es la medición con grabación del 27 de diciembre de 2026:

- De **24** fallos encuentra **23**. Busca bien.
- Para eso hace **121** comentarios. De ellos, **54** son falsas alarmas y **41** repiten un fallo ya encontrado. Cae en **13** trampas, en algunas más de una vez.
- Tras los filtros quedan 105 comentarios y 22 fallos encontrados, con 42 falsas alarmas y 40 repetidos.

Lo que hay que mejorar no es que busque más, sino que **hable menos**: que se invente menos y que se repita menos. Ese tipo de conclusión es para lo que sirven las evaluaciones.

> [!TECH]
> En el código, los casos son el *gold set* (`tests/eval/gold/`) y sus respuestas están en `labels.yaml`. «Fallos encontrados» es el *recall*. Medir con grabación es un *replay* (`make eval`). Son casos inventados: no copian código de ningún cliente.
