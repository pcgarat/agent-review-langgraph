---
title: "Guía: leer una medición"
order: 100
kind: guia
summary: Del resultado al motivo de cada anotación, en cinco pasos.
---

Una medición tiene mucha información junta. Esta guía te dice en qué orden mirarla para saber, en un par de minutos, si la medida es buena y qué falla.

## Para qué sirve

Para entender el resultado de cualquier medición: la que acabas de lanzar o una antigua de la lista.

## Antes de empezar

- Cualquier rol vale: leer no cambia nada.
- No gasta.
- Ten a mano el [glosario](glosario); cada columna tiene además su tooltip.

## Paso 1. Abre la medición

En el Panel de control, pestaña Evaluaciones del menú izquierdo, pulsa una línea de la lista. Se abre su ficha en una pestaña. Ver la [pantalla de la lista](pantalla-mediciones).

## Paso 2. Mira el resultado

Es la etiqueta de color junto al nombre:

| Resultado | Qué hacer |
|---|---|
| Aprobada | Todo medido y ningún control fallido. La medición vale como referencia |
| Controles fallidos | Algo grave falló en algún caso. Sigue al paso 3 |
| No medible | Algún caso no se pudo medir. Busca la fila con «No medible» en rojo y lee su tooltip |
| Mejora, Empeora, Sin diferencia clara | Es una comparativa: mira la columna «Veredicto» |
| Diagnóstico | Son unas reviews completas: sirven para diagnosticar, no para comparar con la referencia |
| En curso | Aún no ha terminado. Vuelve más tarde |

## Paso 3. Mira las etiquetas grises y los avisos

Las etiquetas grises dicen cómo se midió: el [modo](glosario#modo), el [origen](glosario#origen) y si se dejó [leer otros ficheros](glosario#leer-otros-ficheros) o había [verificador](glosario#verificador). Si hay una etiqueta naranja «con la candidata …», la medida usó una grabación que aún no está en el repositorio: no es la referencia.

El aviso de la [prueba de regresión](glosario#prueba-de-regresion-estricta) lista los casos con controles fallidos. Son los que hay que mirar primero.

## Paso 4. Recorre la tabla

Para cada fila:

1. **Encontrados**: «3 de 3 · 100 %» es que encontró todos los defectos. Menos es que se dejó alguno. «no medible» es que no hay medida. «sin grabación», en gris, es que el caso aún no se ha grabado: no es un fallo.
2. **Controles**: cada etiqueta naranja es un problema grave. Pasa el ratón para el detalle.
3. **Por qué se perdió**: cada anotación que falló y por qué. «Señuelo publicado» es un falso positivo publicado; los demás motivos, un defecto perdido.

> [!TIP]
> Muchos encontrados con el control «Señuelo publicado» quiere decir que la review encuentra bien pero publica de más. Pocos encontrados sin controles fallidos, que es prudente pero se deja cosas.

## Paso 5. Decide el siguiente paso

| Lo que ves | Siguiente paso |
|---|---|
| Motivos «No lo vio» o «Mal situado» | [Diagnosticar la anotación](guia-diagnosticar-una-anotacion) |
| Motivos «Fuera de su vista» | Medir leyendo otros ficheros: [medir parte de los casos](guia-medir-parte-de-los-casos) |
| No medible por la huella | [Regrabar el caso](guia-regrabar-un-caso) |
| «sin grabación» en gris | El caso aún no tiene grabación: [regrabar](guia-regrabar-un-caso) si lo quieres medir |
| Quieres saber si es mejor que antes | [Comparar mediciones](guia-comparar-mediciones) |

## Qué hacer si…

- **La tabla tiene menos filas que casos.** Es una medición guardada antes del 2026-12-24: entonces, un caso con la grabación desactualizada cortaba la Repetición y los de después no se medían. Mira la última fila. Las mediciones de ahora tienen una fila por caso.
- **La columna «Veredicto» está vacía.** Es lo normal en una Repetición: no hay con qué comparar. Usa «Comparar con…».
- **La columna «Ficha» está vacía.** Solo unas reviews completas tienen fichas.

## Para profundizar

El resultado lo calcula `eval_runs.conclude()`: primero mira si falta alguna medida, después el veredicto de la comparativa y después los controles. El motivo de cada anotación sale de `eval_runs._cause()`, que prueba en orden `invisible`, `lote`, `puerta`, `roster` y `ancla`, y deja `revisor` si no encaja ninguno. Si el grafo la encontró y no se publicó, el motivo es el nodo que la perdió: `verificador`, `politica` o `cupo`. La ficha está en `escritorio/src/panels/desk/EvalCard.tsx` (ADR-0071, «Una medición del gold set es una corrida»).

## Ver también

- [Pantalla: medición](pantalla-medicion), con un ejemplo leído fila a fila
- [Glosario: resultado](glosario#resultado)
- [Glosario: motivo](glosario#motivo)
- [Guía: diagnosticar una anotación](guia-diagnosticar-una-anotacion)
