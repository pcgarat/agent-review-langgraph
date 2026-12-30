---
title: "Pantalla: grabación provisional"
order: 40
kind: pantalla
panel: candidate
summary: Una grabación nueva, pendiente de que decidas si te la quedas.
---

Cuando grabas un caso de nuevo, las respuestas del modelo no sustituyen a las oficiales. Se quedan aquí, como **provisionales**, hasta que alguien decide. Mientras tanto no afectan a nadie.

## Cómo decidir

1. **Mira la etiqueta de estado.** Si dice «caducada», el caso ha cambiado y ya no sirve: graba otra. Si dice «no se puede medir», la grabación no se reproduce con el código de hoy: el motivo dice por qué. Si la ficha avisa de que `web` lleva otro código, haz `make up` y vuelve a abrirla: puede que la grabación esté bien. Si no avisa, graba otra.
2. **Pulsa Medir con esta grabación.** Es gratis y te dice qué nota sacaría.
3. **Compárala** con la última medición de ese caso, con [Comparar con…](saber-si-mejora#comparar-dos-mediciones).
4. **Si te convence, pulsa Hacerla oficial.** Se guarda en su caso con un commit. Está explicado en el [capítulo 7](aplicar-el-cambio#hacerla-oficial). Si el diálogo avisa de que es más antigua que la oficial o de que el servicio que mide lleva otro código, léelo antes de seguir.
5. **Si no, no hagas nada.** Dejarla aquí no molesta.

Si dudas, mira [cuándo hacerla oficial y cuándo no](operativa-normal#cuando-hacer-oficial-una-grabacion-provisional).

## Qué es cada dato

| Dato | Para qué te sirve |
|---|---|
| **Caso** | De qué caso es y qué grabación sustituiría |
| **Modelo** | Qué modelo contestó |
| **Llamadas** | Cuántas preguntas se le hicieron. Si difiere mucho de la oficial, el grafo ha hecho algo distinto: averigua qué |
| **Medición al grabarla** | La nota que sacó en ese momento |
| **Estado** | Si ya es oficial, si ha caducado o si es igual que la que hay |
| **Diferencia con la oficial** | Los textos que cambian, línea a línea: en verde lo nuevo, en rojo lo que desaparece |

> [!NOTE]
> Es normal que los textos cambien: el modelo no contesta dos veces igual. Decide por la nota, no por la diferencia.

> [!TECH]
> El comando y el código la llaman *candidata* (`CANDIDATA=gr-…`). No es lo mismo que un fichero de `tests/eval/candidatas/`, que es una propuesta de cambio para el [examen de un paso](probar-un-cambio#examen-de-un-paso).
