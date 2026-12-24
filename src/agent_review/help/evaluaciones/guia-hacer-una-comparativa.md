---
title: "Guía: hacer una comparativa"
order: 180
kind: guia
summary: Medir la configuración de fábrica y la de por grupos a la vez sobre las grabaciones y leer su veredicto.
---

La [comparativa](glosario#modo-comparativa) mide cada caso con dos [configuraciones](glosario#configuracion), la [de fábrica](glosario#configuracion-de-fabrica) y la [de por grupos](glosario#configuracion-por-grupos), y las compara. No gasta: usa grabaciones.

## Para qué sirve

Para saber si partir el cambio en grupos de ficheros relacionados (Por grupos) encuentra más, menos o lo mismo que revisarlo entero (De fábrica).

## Antes de empezar

- Hace falta el rol de [operador](glosario#operador).
- No gasta.
- Por grupos necesita su propia grabación en cada caso (`recorded-auto.json`). Sin ella, su fila sale «sin grabación» y no hay comparación.

## Paso 1. Elige Comparativa

En la [pantalla Casos de referencia](pantalla-casos-de-referencia), formulario «Medir», elige **Comparativa**. Las casillas desaparecen: la comparativa usa siempre las dos configuraciones tal cual. Marca casos si no quieres todos.

## Paso 2. Pulsa Medir

No sale diálogo de gasto. Espera a que termine y pulsa «Abrir la medición».

## Paso 3. Lee la tabla

Hay dos filas por caso:

| Configuración | Veredicto |
|---|---|
| De fábrica | Referencia: es la fila contra la que se compara, no se compara consigo misma |
| Por grupos | Mejora, Empeora o Sin diferencia clara frente a la fila De fábrica del mismo caso |

Si Por grupos no tiene grabación, su fila sale no medible «sin grabación» y sin veredicto.

## Paso 4. Lee el resultado

| Resultado | Qué quiere decir |
|---|---|
| Mejora | Algún caso mejora con Por grupos y ninguno empeora |
| Empeora | Al menos un caso empeora con Por grupos |
| Sin diferencia clara | Hay comparaciones, pero ninguna mejora ni empeora clara |
| Aprobada | No hubo nada que comparar y ningún control falló |
| Controles fallidos | No hubo nada que comparar y falló algún control |
| No medible | Alguna fila no se pudo medir (sin contar «sin grabación») |

> [!NOTE]
> Si Por grupos no arma grupos en un caso pequeño, revisa el cambio igual que la de fábrica: el resultado es «sin partir».

## Qué hacer si…

- **Todas las filas Por grupos salen «sin grabación».** Hoy los casos no traen `recorded-auto.json`. La comparativa desde el escritorio no graba: esa grabación se hace desde la consola.
- **«salió con 1».** Falló algún control en alguna fila. En la comparativa no hace falta marcar «Fallar si falla un control» para eso.

## Para profundizar

Es `make eval-banco` (en el código, la comparativa es el `banco`). `run_eval()` llama a `_banco()`, que mide cada caso con `banco.factory_config()` y `banco.auto_config()` (`tests/eval/banco.py`), y `banco.judge()` pone el veredicto de `harness.compare()` a `auto` frente a la de fábrica. El resultado sale de `eval_runs.conclude()` con orden `banco`. La configuración que se guarda en la medición es un documento `banco` con las dos (ADR-0071, «Una medición del gold set es una corrida»).

## Ver también

- [Glosario: comparativa](glosario#modo-comparativa)
- [Glosario: por grupos](glosario#configuracion-por-grupos)
- [Glosario: regla de mejora](glosario#regla-de-mejora)
- [Guía: comparar mediciones](guia-comparar-mediciones)
