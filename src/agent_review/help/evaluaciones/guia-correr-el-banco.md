---
title: "Guía: correr el banco"
order: 180
kind: guia
summary: Medir fábrica y auto a la vez sobre las grabaciones y leer su veredicto.
---

El [banco](glosario#modo-banco) mide cada caso con dos [configuraciones](glosario#configuracion), la de [fábrica](glosario#configuracion-fabrica) y [auto](glosario#configuracion-auto), y las compara. No gasta: usa grabaciones.

## Para qué sirve

Para saber si partir el cambio en grupos de ficheros (`auto`) encuentra más, menos o lo mismo que revisarlo entero (`fabrica`).

## Antes de empezar

- Hace falta el rol de [operador](glosario#operador).
- No gasta.
- `auto` necesita su propia grabación en cada caso (`recorded-auto.json`). Sin ella, su fila sale «sin grabación» y no hay comparación.

## Paso 1. Elige Banco

En la [pantalla Gold set](pantalla-gold-set), formulario «Medir», elige **Banco**. Las casillas desaparecen: el banco usa siempre las dos configuraciones tal cual. Marca casos si no quieres todos.

## Paso 2. Pulsa Medir

No sale diálogo de gasto. Espera a que termine y pulsa «Abrir la corrida».

## Paso 3. Lee la tabla

Hay dos filas por caso:

| Configuración | Veredicto |
|---|---|
| `fabrica` | `base`: es la referencia, no se compara consigo misma |
| `auto` | `mejora`, `empeora` o `no concluyente` frente a la fila `fabrica` del mismo caso |

Si `auto` no tiene grabación, su fila sale inválida «sin grabación» y sin veredicto.

## Paso 4. Lee la conclusión

| Conclusión | Qué quiere decir |
|---|---|
| `mejora` | Algún caso mejora con `auto` y ninguno empeora |
| `empeora` | Al menos un caso empeora con `auto` |
| `no concluyente` | Hay comparaciones, pero ninguna mejora ni empeora clara |
| `base` | No hubo nada que comparar |
| `invalida` | Alguna fila no se pudo medir (sin contar «sin grabación») |

> [!NOTE]
> Si `auto` no arma grupos en un caso pequeño, revisa el cambio igual que la fábrica: el resultado es el mismo camino.

## Qué hacer si…

- **Todas las filas `auto` salen «sin grabación».** Hoy los casos no traen `recorded-auto.json`. El banco desde el escritorio no graba: esa grabación se hace desde la consola.
- **«salió con 1».** Saltó alguna compuerta en alguna fila. En el banco no hace falta marcar Estricta para eso.

## Para profundizar

Es `make eval-banco`. `run_eval()` llama a `_banco()`, que mide cada caso con `banco.factory_config()` y `banco.auto_config()` (`tests/eval/banco.py`), y `banco.judge()` pone el veredicto de `harness.compare()` a `auto` frente a la fábrica. La conclusión sale de `eval_runs.conclude()` con orden `banco`. La configuración que se guarda en la corrida es un documento `banco` con las dos (ADR-0071, «Una medición del gold set es una corrida»).

## Ver también

- [Glosario: banco](glosario#modo-banco)
- [Glosario: auto](glosario#configuracion-auto)
- [Glosario: dominancia](glosario#dominancia)
- [Guía: comparar corridas](guia-comparar-corridas)
