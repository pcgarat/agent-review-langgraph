---
title: "Pantalla: medición"
order: 20
kind: pantalla
panel: eval
summary: Qué hay en la ficha de una medición, de arriba abajo.
---

La ficha dice qué nota sacó la review, en qué falló y por qué. Si no sabes por dónde empezar, lee [cómo leer el resultado](primera-medicion#como-leer-el-resultado), que lo explica con un ejemplo.

## Arriba: qué es esta medición

- **El nombre**: cómo se midió y con qué casos.
- **La etiqueta de color**: el resultado.
- **Las etiquetas grises**: cómo se midió, desde dónde y qué parte del grafo.
- **La línea gris**: fecha, identificador, commit y versión del código. Dos mediciones con la misma versión midieron el mismo programa.
- **El aviso verde o naranja**: si hay errores graves y en qué casos.

Si sale una etiqueta naranja «con la provisional gr-…», se midió con una grabación que aún no es oficial. Sirve para decidir si te la quedas, no como punto de partida.

## Mejorar con Claude

Lanza a Claude a buscar una mejora a partir de esta medición. Cuesta dinero, pide confirmación y solo puede hacerlo un operador. Si mejora, abre una propuesta de cambio en GitHub. De fábrica la revisa una persona; si alguien ha dado [más permiso](pantalla-analista#que-se-aplique-solo), puede aplicarse sola, y el diálogo lo avisa antes de lanzar. Está explicado en [la pantalla del analista](pantalla-analista). No sale si la medición aún no ha terminado.

## La tabla de casos

| Columna | Qué te dice |
|---|---|
| **Qué se midió** | El grafo entero o un solo revisor. Solo se pueden comparar filas que midieron lo mismo |
| **Fallos encontrados** | De los que había, cuántos vio, **antes** de filtrar |
| **Repetidos** | Comentarios que vuelven a señalar un fallo ya encontrado. No son falsas alarmas. «—» en mediciones antiguas, que no los contaban |
| **Veredicto** | Si es mejor o peor que la referencia. En una medición normal está vacía: usa «Comparar con…». Si la referencia se contó [con otro criterio](saber-si-mejora#criterios-distintos), lo dice al lado |
| **Errores graves** | Lo que no se puede dejar pasar en ese caso |
| **Qué falló y por qué** | Cada fallo perdido o trampa en la que cayó, y en qué paso. Es la columna que te dice [qué pieza tocar](mejorar-el-grafo) |
| **Ficha** | Solo en reviews completas: abre la review de ese caso |

## Por revisor

Reparte los resultados entre los revisores, sumando todos los casos. Los botones de encima cambian el momento en que se cuenta: antes de filtrar, tras la política o lo que se publicaría.

El verificador y el orquestador solo tienen llamadas y tokens, porque no buscan fallos: juzgan y eligen.

Aquí, **Repetidos** son los que cada revisor repite de sí mismo. Si dos revisores señalan el mismo fallo, no es un repetido de ninguno, así que la columna suma menos que la de la tabla de casos.

> [!WARNING]
> Mira la columna **Fiabilidad** antes que los porcentajes. Con pocos datos, un 0 % o un 100 % no quieren decir nada.

No sale en mediciones antiguas. En «Entero o por grupos» y en reviews completas solo tiene datos de «Antes de filtrar».

## Comparar con…

Elige otra medición y sale una tabla con las dos, caso a caso. Abre siempre la **nueva** y elige la **antigua**: el veredicto dice si la que tienes abierta es mejor. Si las dos se contaron [con criterios distintos](saber-si-mejora#criterios-distintos), sale «Sin diferencia clara» y el motivo al lado. Qué cuenta como mejora está en el [capítulo 6](saber-si-mejora).
