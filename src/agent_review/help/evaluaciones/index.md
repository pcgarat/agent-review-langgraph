---
title: Evaluaciones
order: 0
kind: indice
summary: Manual para medir la review automática y mejorarla con datos, desde cero.
---

Nuestra review automática lee los cambios de código y deja comentarios. Esta sección sirve para saber **si lo hace bien** y para **mejorarla sin ir a ciegas**.

Funciona como un examen. Le damos unos cambios de código que ya tienen las respuestas escritas, miramos qué contesta y le ponemos nota. Si después cambias algo, repites el examen y ves si la nota sube o baja.

> [!TIP]
> No hace falta saber programar ni conocer el proyecto para leer este manual. Cada palabra propia se explica la primera vez que sale.

## Léelo en este orden

| Capítulo | Qué sabrás hacer al terminar |
|---|---|
| [1. Cómo funcionan](como-funcionan) | Explicar qué se mide y qué significa la nota |
| [2. Tu primera medición](primera-medicion) | Lanzar una medición gratis y entender el resultado |
| [3. La operativa normal](operativa-normal) | Hacer una vuelta completa, y saber cuándo grabar y cuándo no |
| [4. Qué pieza tocar](mejorar-el-grafo) | Pasar de «falla esto» a «hay que cambiar esta pieza» |
| [5. Probar un cambio](probar-un-cambio) | Elegir la prueba más barata que responde a tu duda, y lanzarla |
| [6. Saber si mejora](saber-si-mejora) | No dejarte engañar por una mejora que no lo es |
| [7. Aplicar el cambio](aplicar-el-cambio) | Llevarlo a las reviews de verdad y dejar las evaluaciones al día |
| [8. Crear un caso](crear-un-caso) | Ampliar el examen cuando no puede responder a tu duda |
| [9. Leer una review](ver-una-review-por-dentro) | Leer qué escribió la review en un caso y qué hizo cada paso |
| [10. Problemas](problemas-frecuentes) | Saber qué hacer con cada mensaje raro |

Con los dos primeros ya puedes leer cualquier medición. El 3 es el guion para mejorar el grafo, y del 4 al 8 está cada paso explicado a fondo.

## Si vienes con una pregunta concreta

| Quiero… | Ve a |
|---|---|
| Saber qué hago primero y en qué orden | [Una vuelta completa](operativa-normal#una-vuelta-completa) |
| Saber si tengo que grabar | [Cuándo grabar](operativa-normal#cuando-grabar) |
| Entender una medición que tengo delante | [Cómo leer el resultado](primera-medicion#como-leer-el-resultado) |
| Que la review encuentre más fallos | [Si se le escapan fallos](mejorar-el-grafo#si-se-le-escapan-fallos) |
| Que comente menos tonterías | [Si comenta de más](mejorar-el-grafo#si-comenta-de-mas) |
| Que lo intente Claude por mí | [Pantalla: analista](pantalla-analista) |
| Que gaste menos | [Si gasta demasiado](mejorar-el-grafo#si-gasta-demasiado) |
| Saber si un cambio ha empeorado algo | [Comparar dos mediciones](saber-si-mejora#comparar-dos-mediciones) |
| Saber qué significa una palabra | [Glosario](glosario) |

## Qué cuesta dinero y qué no

La review pregunta a un modelo de inteligencia artificial, y cada pregunta se paga. Por eso guardamos las respuestas y las reutilizamos siempre que se puede.

| Acción | ¿Se paga? |
|---|---|
| Medir **Con grabación** | No |
| Medir **Entero o por grupos** | No |
| Leer y comparar mediciones | No |
| Medir **Con el modelo real** | Sí |
| **Grabar de nuevo** | Sí |
| **Lanzar reviews completas** | Sí |
| **Mejorar con Claude** | Sí, con un tope |

El escritorio siempre pide confirmación antes de gastar. Los comandos de consola del [capítulo 5](probar-un-cambio) que gastan avisan, pero **no** esperan a que confirmes.

## Quién puede hacer qué

Cualquiera puede leer mediciones, casos y grabaciones. Para medir, grabar, lanzar reviews, lanzar o cancelar al analista, hacer oficial una grabación o subir la rama hace falta el rol de **operador**; el tuyo sale abajo a la derecha, en la barra de estado. Los capítulos 3, 5, 7 y 8 usan además la consola y el repositorio: si no trabajas con ellos, pide ayuda a alguien del equipo.
