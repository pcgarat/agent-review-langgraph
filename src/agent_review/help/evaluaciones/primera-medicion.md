---
title: 2. Tu primera medición
order: 110
kind: guia
summary: Lanza una medición gratis y aprende a leerla en cinco minutos.
---

En este capítulo lanzas una medición que no cuesta nada y no puede estropear nada. Si no tienes el rol de operador, sáltate los pasos y abre cualquier medición de la lista: el resto del capítulo te sirve igual.

## Lanzarla

1. En el Panel de control, abre la pestaña **Evaluaciones** del menú izquierdo. Ahí están las mediciones guardadas.
2. Pulsa **Casos de prueba**. Se abre una tabla con los siete casos y, debajo, el formulario **Medir**.
3. Deja el formulario como viene: **Con grabación** y **Grafo entero**, sin marcar ningún caso.
4. Pulsa **Medir**. No pide confirmación porque es gratis.
5. Cuando ponga «Terminada», pulsa **Abrir la medición**.

> [!TIP]
> Esta medición es también tu **punto de partida**. Antes de cambiar nada en el grafo, haz siempre una: es contra la que vas a comparar.

## Cómo leer el resultado

Ve de arriba abajo. No empieces por la tabla.

### 1. La etiqueta de color

| Dice | Significa | Qué haces |
|---|---|---|
| **Aprobada** | Se midió todo y no hay errores graves | Guárdala como referencia |
| **Con errores graves** | Se midió todo, pero hay algo que no se puede dejar pasar | Mira en qué casos |
| **No se pudo medir** | Algún caso se quedó sin nota. No es un cero: no se sabe | Ve a [Problemas frecuentes](problemas-frecuentes#un-caso-sale-no-se-pudo-medir) |

Hoy lo normal es «Con errores graves». No significa que hayas roto nada: es el estado real de la review, y lo que toca mejorar.

### 2. La tabla de casos

Cada fila es un caso. Estas son cuatro filas de la medición del 27 de diciembre de 2026:

| Caso | Fallos encontrados | Repetidos | Errores graves | Qué falló y por qué |
|---|---|---|---|---|
| `s-reembolso` | 1 de 1 · 100 % | 0 | — | — |
| `m-pedido` | 3 de 3 · 100 % | 9 | Falsa alarma grave | etiqueta-en-centimos: Cayó en la trampa, franquicia-solo-local: Cayó en la trampa |
| `l-despensa` | 3 de 4 · 75 % | 3 | Falsa alarma grave | cerrojo-inexistente: No lo vio, rango-sin-guardia: Cayó en la trampa |
| `l-nomina` | 7 de 7 · 100 % | 8 | Falsa alarma grave | un fallo con «No cupo en lo publicado» y tres trampas |

Se leen así:

- **`s-reembolso`** está perfecto.
- **`m-pedido`** encontró todos los fallos, incluido el del IVA. Pero también se quejó de la etiqueta en céntimos, que era una trampa. Encuentra bien y comenta de más. Los 9 repetidos vuelven a señalar esos mismos tres fallos: son verdad, pero sobran.
- **`l-despensa`** hace las dos cosas mal: se le escapa un fallo y cae en una trampa.
- **`l-nomina`** los encuentra todos, pero uno se quedó fuera del comentario por falta de sitio, y además cae en tres trampas. Aquí no hay que buscar mejor, sino quitar lo que sobra. En `l-despensa` sí falta buscar: son problemas distintos y se arreglan en sitios distintos.

> [!NOTE]
> «Fallos encontrados» cuenta lo que vio el grafo **antes de filtrar**. Por eso `l-nomina` tiene 7 de 7 aunque solo se publicarían 6: el séptimo se encontró y luego no cupo.

La última columna es la más útil: dice el nombre del fallo o la trampa y **en qué paso se torció**. Pasa el ratón por encima de cada motivo para ver qué significa. En el [capítulo 4](mejorar-el-grafo) usarás esa columna para decidir qué cambiar.

### 3. La tabla «Por revisor»

Suma todos los casos y los reparte por revisor. Sirve para responder a tres preguntas:

- **¿Quién aporta?** Mira «Encontrados».
- **¿Quién mete ruido?** Mira «Trampas» y «Precisión». Si lo que hace es repetirse, lo dice «Repetidos».
- **¿Quién gasta?** Mira «Tokens», que es lo que se paga: trozos de texto que lee y escribe el modelo.

Fíjate antes en la columna **Fiabilidad**. Con «Pocos datos» o «Sin datos», los casos casi no tienen fallos de la especialidad de ese revisor, y su porcentaje no significa nada. Hoy solo **Corrección** tiene datos suficientes: le tocan 21 de los 24 fallos.

Los botones de arriba cambian **en qué momento se cuenta**: antes de filtrar, tras la política o lo que se publicaría. Si un número baja al pasar de uno a otro, lo perdió ese filtro, no el revisor.

## Lo que ya sabes hacer

Con esto puedes abrir cualquier medición y decir en una frase qué le pasa a la review: «encuentra casi todo, pero cae en trampas en cinco de los siete casos». Esa frase es el punto de partida del siguiente capítulo.
