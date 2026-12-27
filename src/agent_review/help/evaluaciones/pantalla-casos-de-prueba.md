---
title: "Pantalla: casos de prueba"
order: 30
kind: pantalla
panel: goldset
summary: Los casos con los que se examina a la review y el formulario para medir.
---

Arriba están los casos; abajo, el formulario para medir, que solo ve quien tiene el rol de operador. Si es tu primera medición, sigue el [capítulo 2](primera-medicion).

## La tabla de casos

| Columna | Qué te dice |
|---|---|
| **Caso** | El nombre del caso |
| **Tamaño** | S, M o L. Los grandes cuestan más y son más difíciles |
| **Fallos y trampas** | Cuántos errores tiene que encontrar y cuántas cosas no debe señalar |
| **Grabaciones oficiales** | Las respuestas guardadas en el repositorio, con las que se mide gratis |
| **Grabaciones provisionales** | Las hechas desde el escritorio, pendientes de decidir. Pulsa una para abrirla |

Los nombres de las grabaciones dicen para qué sirven:

| Grabación | Se usa al medir |
|---|---|
| `recorded_grafo.json` | El grafo entero. Es la importante |
| `recorded.json` | Un solo revisor |
| `recorded_completa.json` | Las variantes gratis y el examen de un paso, desde la consola |
| `recorded_referencia.json` | Nada de esta pantalla. La usa una comprobación interna del código |

En verde, la grabación corresponde al caso. En naranja, el caso cambió después y hay que renovarla. Si lo que cambió es una guía, aquí no se nota: lo verás al medir, porque el caso saldrá «No se pudo medir».

## El formulario Medir

**1. Cómo medir**

| Opción | Úsala para… | ¿Se paga? |
|---|---|---|
| **Con grabación** | Casi todo: tener un punto de partida, comparar, comprobar que nada se rompe | No |
| **Con el modelo real** | Ver qué contesta hoy el modelo | Sí |
| **Grabar de nuevo** | Renovar una grabación, solo [cuando toca](operativa-normal#cuando-grabar) | Sí |
| **Entero o por grupos** | Saber si a un revisor le va mejor recibir el cambio de una vez o en grupos de ficheros. Hoy los casos no tienen esa grabación, así que no da resultado | No |

**2. Qué se mide.** Deja **Grafo entero** salvo que quieras estudiar solo al revisor de Corrección. Con **Un solo revisor** salen dos casillas más: que pueda leer otros ficheros y que pase por el verificador.

**3. Grabación.** «Las oficiales», salvo que quieras probar una provisional.

**4. Qué casos.** Marca en la tabla los que quieras. Sin marcar ninguno, van todos.

La casilla **Terminar con error si hay errores graves** no cambia la nota: es para procesos automáticos.

> [!WARNING]
> «Medir» usa los valores de fábrica. Un ajuste publicado en Configuración no cambia el resultado: mira [cómo probar un cambio](probar-un-cambio).

## Medir o lanzar reviews completas

**Medir** pone nota. **Lanzar reviews completas** pasa los siete casos por la configuración publicada y te deja leer qué hizo cada paso; siempre se paga y no hace caso de lo que hayas elegido en el formulario. Está en el [capítulo 9](ver-una-review-por-dentro). El botón «Lanzar los casos de prueba», de la pestaña Lanzar, hace lo mismo.

## Subir la rama

El botón **Subir la rama**, encima de la tabla, manda al remoto los commits que aún no están allí, por ejemplo los de hacer oficial una grabación. Antes te enseña cuáles son y pide confirmación. Está explicado en el [capítulo 7](aplicar-el-cambio#subir-la-rama).

## Antes de gastar

Si lo que pides se paga, sale una estimación con el número **mínimo** de llamadas al modelo. Puede acabar siendo bastante más. Nada se gasta hasta que pulsas **Gastar y lanzar**, y después no se puede cancelar.
