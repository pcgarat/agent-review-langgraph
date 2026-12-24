---
title: "Guía: leer una corrida"
order: 100
kind: guia
summary: De la conclusión a la causa de cada etiqueta, en cinco pasos.
---

Una corrida tiene mucha información junta. Esta guía te dice en qué orden mirarla para saber, en un par de minutos, si la medida es buena y qué falla.

## Para qué sirve

Para entender el resultado de cualquier medición: la que acabas de lanzar o una antigua de la lista.

## Antes de empezar

- Cualquier rol vale: leer no cambia nada.
- No gasta.
- Ten a mano el [glosario](glosario); cada columna tiene además su tooltip.

## Paso 1. Abre la corrida

En el Panel de control, pestaña Evaluaciones del menú izquierdo, pulsa una línea de la lista. Se abre su ficha en una pestaña. Ver la [pantalla de la lista](pantalla-corridas).

## Paso 2. Mira la conclusión

Es la etiqueta de color junto al nombre:

| Conclusión | Qué hacer |
|---|---|
| `base` | Todo medido y sin compuertas. La corrida vale como referencia |
| `compuertas` | Algo grave falló en algún caso. Sigue al paso 3 |
| `invalida` | Algún caso no se pudo medir. Busca la fila con `invalida` en rojo y lee su tooltip |
| `mejora`, `empeora`, `no concluyente` | Es un banco: mira la columna «Veredicto» |
| `muestra` | Es un «Lanzar como reviews»: sirve para diagnosticar, no para comparar con la base |
| `abierta` | Aún no ha terminado. Vuelve más tarde |

## Paso 3. Mira las etiquetas grises y los avisos

Las etiquetas grises dicen cómo se midió: el [modo](glosario#modo), el [origen](glosario#origen) y si había [herramientas](glosario#herramientas) o [verificador](glosario#verificador). Si hay una etiqueta naranja «con la candidata …», la medida usó una grabación que aún no está en el repositorio: no es la referencia.

El aviso de la [guardia estricta](glosario#guardia-estricta) lista los casos con compuertas. Son los que hay que mirar primero.

## Paso 4. Recorre la tabla

Para cada fila:

1. **Recall**: 1 es que encontró todos los defectos. Un número menor es que se dejó alguno. «inválida» es que no hay medida.
2. **Compuertas**: cada etiqueta naranja es un problema grave. Pasa el ratón para el detalle.
3. **Causas**: cada etiqueta que falló y por qué. `trampa` es un falso positivo publicado; las demás, un defecto perdido.

> [!TIP]
> Un recall alto con compuertas `trampa` quiere decir que la review encuentra bien pero publica de más. Un recall bajo sin compuertas, que es prudente pero se deja cosas.

## Paso 5. Decide el siguiente paso

| Lo que ves | Siguiente paso |
|---|---|
| Causas `revisor` o `ancla` | [Diagnosticar la etiqueta](guia-diagnosticar-una-etiqueta) |
| Causas `invisible` | Medir con herramientas: [medir parte del gold set](guia-medir-parte-del-gold-set) |
| `invalida` por huella | [Regrabar el caso](guia-regrabar-un-caso) |
| `invalida` «sin grabación» | El caso aún no tiene grabación: [regrabar](guia-regrabar-un-caso) si lo quieres medir |
| Quieres saber si es mejor que antes | [Comparar corridas](guia-comparar-corridas) |

## Qué hacer si…

- **La tabla tiene menos filas que casos.** En Replay, un caso con la huella rota corta la medida: los de después no se miden. Mira la última fila.
- **La columna «Veredicto» está vacía.** Es lo normal en un Replay: no hay con qué comparar. Usa «Comparar con…».
- **La columna «Ficha» está vacía.** Solo un «Lanzar como reviews» tiene fichas.

## Para profundizar

La conclusión la calcula `eval_runs.conclude()`: primero mira si falta alguna medida, después el veredicto del banco y después las compuertas. La causa de cada etiqueta sale de `eval_runs._cause()`, que prueba en orden invisible, lote, puerta, roster y ancla, y deja revisor si no encaja ninguna. La ficha está en `escritorio/src/panels/desk/EvalCard.tsx` (ADR-0071, «Una medición del gold set es una corrida»).

## Ver también

- [Pantalla: corrida](pantalla-corrida), con un ejemplo leído fila a fila
- [Glosario: conclusión](glosario#conclusion)
- [Glosario: causa](glosario#causa)
- [Guía: diagnosticar una etiqueta](guia-diagnosticar-una-etiqueta)
