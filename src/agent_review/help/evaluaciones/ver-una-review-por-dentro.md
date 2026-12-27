---
title: 9. Leer una review
order: 160
kind: guia
summary: Lanzar los casos como si fueran cambios reales para leer qué dijo cada paso.
---

Una medición te dice **que** cayó en una trampa, pero no te enseña el comentario que escribió. Para leerlo están las **reviews completas**.

## Qué hacen

Pasan los siete casos por el sistema como si fueran cambios de código reales. Cada uno deja su **ficha**, la misma que tiene cualquier review: el recorrido paso a paso, lo que dijo cada revisor, qué tumbó el verificador y qué se habría publicado. No publican nada ni avisan a nadie.

| | Medir | Lanzar reviews completas |
|---|---|---|
| Para qué | Poner nota y comparar | Entender qué pasó |
| Qué configuración usa | La de fábrica | **La publicada en Configuración** |
| ¿Se paga? | Solo con el modelo real | Siempre |
| Qué casos | Los que marques | Siempre los siete |

## Cuándo merece la pena

- Tienes una trampa o un fallo perdido y no entiendes por qué. Leer el comentario suele aclararlo.
- Has publicado un cambio en Configuración y quieres ver cómo se comporta en casos conocidos, sin esperar a un cambio real.

## Cómo se hace

1. En **Casos de prueba**, pulsa **Lanzar reviews completas**. El modo, las casillas y los casos marcados del formulario no cuentan.
2. Lee la estimación y confirma con **Gastar y lanzar**. El gasto real será bastante mayor que el mínimo que enseña: cuenta una llamada por caso, y hay varios revisores más el verificador.
3. Se abre una pestaña por caso, que se va llenando.
4. En la lista de Evaluaciones, pulsa **Recargar**: hay una medición nueva, «Reviews completas · 7 casos», en estado **En curso** hasta que terminen todas.

## Cómo buscar la causa

Con el nombre de la trampa o del fallo en la mano, abre la ficha de ese caso y sigue el recorrido en orden:

1. **¿Algún revisor lo dijo?** Lee su comentario: suele delatar qué entendió mal.
2. **¿Pasó por el verificador?** Mira si lo confirmó, lo desmintió o ni siquiera le tocó.
3. **¿Qué hizo la política?** Puede haberlo rebajado o descartado.
4. **¿Se publicó?** Si no, es que no cupo.

El primer paso donde la respuesta te sorprenda es la pieza que hay que tocar. Vuelve al [capítulo 4](mejorar-el-grafo) con esa pista.

> [!WARNING]
> No compares la nota de unas reviews completas con la de «Medir» para decidir si algo mejora: usan configuraciones distintas y el modelo responde de nuevo. Por eso su resultado es siempre **Solo diagnóstico**.
