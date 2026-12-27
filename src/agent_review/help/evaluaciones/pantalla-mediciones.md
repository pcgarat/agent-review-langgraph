---
title: "Pantalla: lista de mediciones"
order: 10
kind: pantalla
panel: evalNav
summary: El menú Evaluaciones, con las mediciones guardadas y la entrada a los casos de referencia.
---

Es la pestaña Evaluaciones del menú de la izquierda, en el Panel de control. Lista las [mediciones](glosario#medicion) guardadas, de la más reciente a la más antigua, y tiene la entrada a la pantalla de los casos de referencia.

## Qué ves

| Elemento | Qué es |
|---|---|
| Botón **Casos de referencia** | Abre la [pantalla Casos de referencia](pantalla-casos-de-referencia): los casos, sus grabaciones y el formulario para medir |
| Botón **Recargar** | Vuelve a pedir la lista. No se actualiza sola: recarga cuando acabe una medida |
| Una línea por medición | Pulsa para abrir su [ficha](pantalla-medicion) en una pestaña |

Cada línea tiene dos renglones. El primero dice qué se hizo y sobre qué casos, separados por un punto, y a la derecha el resultado:

1. **Qué se hizo**: «Repetición», «En vivo», «Reviews completas» o «Comparativa». Ver [modo](glosario#modo). Una medición de Regrabar sale también como «En vivo»: se guardan igual.
2. **El alcance**: con un caso, su nombre; con dos o tres, sus nombres separados por comas; con más, «N casos».
3. **El [resultado](glosario#resultado)**, como etiqueta de color: [Aprobada](glosario#resultado-aprobada) en verde, [Controles fallidos](glosario#resultado-controles-fallidos) en naranja, [No medible](glosario#resultado-no-medible) en rojo, [Diagnóstico](glosario#resultado-diagnostico) en azul y [En curso](glosario#resultado-en-curso) en gris.

El segundo renglón, en gris, dice cuándo se hizo, en tu hora local («24 dic 2026, 2:40»), y con qué [configuración](glosario#configuracion): «Grafo de producción», «De fábrica», «Por grupos» o «Del despliegue»; en una comparativa, «De fábrica y Por grupos».

Por ejemplo, `Repetición · 7 casos` con la etiqueta naranja «Controles fallidos» es una repetición de los siete casos en la que falló algún control, y `En vivo · s-reembolso` es una medida en vivo de un solo caso. Pasa el ratón por el primer renglón para ver el identificador (`ev-…`), la lista completa de casos y el commit, si se conoce.

## Qué puedes hacer

- **Abrir una medición** para leer su resultado. Ver la guía [leer una medición](guia-leer-una-medicion).
- **Ir a los casos de referencia** para medir. Ver la guía [pasar la prueba de regresión](guia-pasar-la-prueba-de-regresion).
- **Recargar** cuando sepas que ha terminado una medida o un «Lanzar reviews completas».

## Mensajes que pueden salir

| Mensaje | Qué quiere decir |
|---|---|
| No hay mediciones. | Aún no se ha medido nada en este despliegue |
| La base no responde | Postgres no contesta: las mediciones viven ahí. Mira el estado del stack |
| El ejemplo no tiene mediciones. | Estás en el modo de ejemplo, sin servidor |

> [!NOTE]
> La lista enseña las cien mediciones más recientes.

## Para profundizar

La lista viene de `GET /api/eval-runs`, que lee la tabla `eval_runs` de Postgres ordenada por fecha de creación y con un tope de cien (`RUN_CAP` en `agent_review/eval_runs.py`); cada medición trae además sus casos (`cases`), sacados de `eval_run_cases`. La línea se arma en `escritorio/src/panels/desk/EvalNav.tsx` con `runTitle()` y `runWhen()` de `runLabel.ts`: qué se hizo sale de la orden y el modo guardados (`eval` y `replay` es Repetición, `eval` y `live` es En vivo, `banco` es Comparativa, `launch` y `muestra` es Reviews completas). El modo lo fija quien guarda la medición: `replay` para Repetición y Comparativa, `live` para En vivo y Regrabar, `muestra` para el lanzamiento (ADR-0071, «Una medición del gold set es una corrida»).

## Ver también

- [Pantalla: medición](pantalla-medicion)
- [Pantalla: casos de referencia](pantalla-casos-de-referencia)
- [Glosario: medición](glosario#medicion)
- [Glosario: resultado](glosario#resultado)
