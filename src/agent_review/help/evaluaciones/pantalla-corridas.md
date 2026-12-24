---
title: "Pantalla: lista de corridas"
order: 10
kind: pantalla
panel: evalNav
summary: El menú Evaluaciones, con las corridas guardadas y la entrada al gold set.
---

Es la pestaña Evaluaciones del menú de la izquierda, en el Panel de control. Lista las [corridas](glosario#corrida) guardadas, de la más reciente a la más antigua, y tiene la entrada a la pantalla del gold set.

## Qué ves

| Elemento | Qué es |
|---|---|
| Botón **Gold set** | Abre la [pantalla Gold set](pantalla-gold-set): los casos, sus grabaciones y el formulario para medir |
| Botón **Recargar** | Vuelve a pedir la lista. No se actualiza sola: recarga cuando acabe una medida |
| Una línea por corrida | Pulsa para abrir su [ficha](pantalla-corrida) en una pestaña |

Cada línea dice tres cosas, separadas por puntos:

1. **La conclusión** ([base](glosario#conclusion-base), [compuertas](glosario#conclusion-compuertas), [invalida](glosario#conclusion-invalida), [muestra](glosario#conclusion-muestra)…). Si la corrida aún no ha terminado, sale el tipo de orden: `eval`, `banco` o `launch`.
2. **El modo**: `replay`, `live` o `muestra`. Ver [modo](glosario#modo).
3. **El commit**, en siete caracteres, si se conoce. Las del escritorio no suelen traerlo.

Por ejemplo, `compuertas · replay` es un replay en el que saltó alguna compuerta, y `muestra · muestra` es un «Lanzar como reviews».

## Qué puedes hacer

- **Abrir una corrida** para leer su resultado. Ver la guía [leer una corrida](guia-leer-una-corrida).
- **Ir al gold set** para medir. Ver la guía [pasar la guardia](guia-pasar-la-guardia).
- **Recargar** cuando sepas que ha terminado una medida o un «Lanzar como reviews».

## Mensajes que pueden salir

| Mensaje | Qué quiere decir |
|---|---|
| No hay corridas. | Aún no se ha medido nada en este despliegue |
| La base no responde | Postgres no contesta: las corridas viven ahí. Mira el estado del stack |
| El ejemplo no tiene corridas. | Estás en el modo de ejemplo, sin servidor |

> [!NOTE]
> La lista enseña las cien corridas más recientes. La fecha de cada una se ve al elegirla en «Comparar con…», dentro de la ficha de otra corrida.

## Para profundizar

La lista viene de `GET /api/eval-runs`, que lee la tabla `eval_runs` de Postgres ordenada por fecha de creación y con un tope de cien (`RUN_CAP` en `agent_review/eval_runs.py`). La línea se arma en `escritorio/src/panels/desk/EvalNav.tsx` como `conclusión || orden · modo · commit`. El modo de una corrida lo fija quien la guarda: `replay` para Replay y Banco, `live` para En vivo y Regrabar, `muestra` para el lanzamiento (ADR-0071, «Una medición del gold set es una corrida»).

## Ver también

- [Pantalla: corrida](pantalla-corrida)
- [Pantalla: gold set](pantalla-gold-set)
- [Glosario: corrida](glosario#corrida)
- [Glosario: conclusión](glosario#conclusion)
