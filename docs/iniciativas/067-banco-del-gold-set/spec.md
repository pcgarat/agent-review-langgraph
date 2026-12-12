Última modificación: 2026-12-12 | Creado: 2026-12-11

# Banco del gold set

> **Estado:** implementada
>
> **Implementada:** 2026-12-12. El runner pasa la configuración a `build_graph`.
> `make eval` sigue en verde e imprime la compuerta del P0 en la salida de
> error; `STRICT=1` sale 1. `make eval-banco` escribe «mismo camino» y
> `grupos=0` en los cinco casos de la hoja. `l-nomina`, que entra después,
> sí arma grupos. `make eval-buscar` no llama al proveedor. El documento lleva
> el hash de la guía. La celda de la fábrica es la base; otra, si las dos
> tienen informe, trae el veredicto de `compare()`. Sin informe no hay
> veredicto.

## Objetivo

Poder decir, con el *gold set* que ya existe, si una configuración del motor
`llm` empeora la review. Una configuración es un modo (`entero` o `auto`), un
lote, las herramientas, el verificador o el roster. El mismo matcher puntúa
todas. Una medida inválida no se publica como recall cero.

El replay del 2026-12-11 (`make eval`, solo `correctness`, sin herramientas)
deja el hueco a la vista: 11 aciertos de 13, precisión 1, y el P0
`token-en-bitacora` no sale. `auto` no parte ningún caso (el mayor tiene
12 164 caracteres y el lote es 20 000). Ese replay no es una comparación de
modos.

## No-objetivos

- Cambiar el matcher ni la dominancia de `compare()`
  ([ADR-0025](../../adr/0025-matcher-del-gold-set-mide-el-defecto.md)).
- Calcular el recall en el escritorio. El lanzamiento sigue sin medirlo
  ([ADR-0064](../../adr/0064-goldset-en-el-escritorio.md)).
- Mover la fábrica de `llm_diff_strategy`, del lote o de la guía de
  `correctness`. Publicar `auto` sigue siendo aparte
  ([060](../archivo/060-revision-por-grupos/spec.md)).
- Reescribir la guía contra estos cinco casos. Eso se aprende el examen.
- Meter una búsqueda con proveedor dentro de `make ci`.
- Añadir un caso nuevo al corpus. Si hace falta uno que no quepa en un lote,
  es otra iniciativa.
- Sustituir el *gold set* de la
  [064](../archivo/064-gold-set-sintetico/spec.md).

## Decisiones

| ID | Decisión | Por qué |
|---|---|---|
| D1 | Tres bucles y un medidor. La **guardia** repite la grabación de una configuración y aplica compuertas. El **banco** cruza los casos con varias configuraciones. La **búsqueda** prueba una palanca contra el modelo real, fuera de CI. Los tres llaman a `harness.measure`. | Un recall medio no dice si faltó un P0, si el modo ni siquiera partió, ni si el prompt ya no es el grabado. Juntarlo en un solo comando esconde esas tres preguntas. |
| D2 | Una **configuración de evaluación** es un documento: estrategia, caracteres de lote, herramientas, verificador, roster, id de modelo y hash de la guía. El runner se lo pasa al grafo. `scripts/eval.py` hoy no lo hace: arma un solo `correctness` y `build_graph` no recibe `diff_strategy`. | Sin ese documento, `make eval` solo mide `entero` y cualquier otro modo es incomparable. |
| D3 | Cada configuración tiene su grabación. El fingerprint que no casa aborta: la celda es «medida inválida», no un recall. | [ADR-0017](../../adr/0017-replay-determinista-con-fingerprint.md). En el replay del 2026-12-11, `auto` reescribe la cabecera de los ficheros nuevos y la grabación de `entero` deja de servir en tres casos. |
| D4 | Compuertas, además de `compare()`. Fallan la guardia: una etiqueta `expected` de severidad P0 ausente, una trampa publicada (`fp_labeled` o `fp_p0_p1`), un lote `failed`, o una medida inválida. El recall medio no las tapa. | El 84,6 % de esa corrida convive con el P0 `token-en-bitacora` omitido. |
| D5 | Si la estrategia es `auto` y el estado no trae grupos, la celda dice **mismo camino**. No es una victoria del reparto ni una derrota. | En este corpus `auto` no parte. Anotarlo mal compararía un modo que no ocurrió. |
| D6 | La búsqueda cambia una palanca por intento. Se queda el cambio solo si `compare()` dice mejora y ninguna compuerta falla. El ganador se regraba y a partir de ahí lo vigila la guardia. No edita la guía ni los diales de fábrica. | El corpus tiene cinco casos. Afirmar una mejora pequeña con una sola corrida en vivo tampoco vale: el razonamiento varía con temperatura 0. |
| D7 | No hay `expected_report.json`. La guardia vuelve a medir la grabación de esa configuración. | La [064](../archivo/064-gold-set-sintetico/spec.md) dejó el oráculo en las etiquetas. Congelar el informe acopla la puerta a una redacción. |

## Diseño o contrato

```mermaid
flowchart LR
  cfg["configuración"] --> runner
  runner --> measure["harness.measure"]
  measure --> guardia
  measure --> banco
  measure --> busqueda["búsqueda, fuera de CI"]
  guardia --> compuertas
```

La configuración de fábrica de la guardia es la de hoy: `entero`, lote 20 000,
sin herramientas, sin verificador, solo `correctness`, grabación
`recorded.json`. `make eval` sigue siendo esa guardia. `make ci` no llama al
proveedor.

El banco nombra cada configuración y lee solo su grabación. La matriz es caso
× configuración. Cada celda trae el informe, el veredicto de `compare()` contra
la configuración de fábrica, y `grupos` (un entero, o «mismo camino»). La
fábrica no se compara consigo misma: su veredicto es la base. Una celda sin
informe no tiene veredicto. El hash de la guía es el de la hoja de
`correctness` que monta el runner; si no casa, la celda es medida inválida y
no se abre la grabación.

La búsqueda no tiene objetivo escondido en el código: quien la lanza declara
la palanca y el tope de llamadas. Sin credencial, el comando sale con error y
no inventa una corrida.

## Riesgos

| Riesgo | Qué se hace |
|---|---|
| Optimizar la guía contra las etiquetas | D6 lo deja fuera. La búsqueda no escribe `personas/` ni los diales |
| Tratar un fingerprint roto como recall 0 | D3. La celda es medida inválida y la compuerta falla |
| Declarar que `auto` reparte en este corpus | D5. Con los cinco casos actuales la celda es «mismo camino» |
| Una corrida en vivo irrepetible se toma por mejora | D6 exige `compare()` y las compuertas. Una sola muestra no mueve la fábrica |
| El escritorio empieza a enseñar un recall | Sigue fuera, ADR-0064 |

## Criterios de hecho

- Existe el documento de configuración y el runner se lo pasa a `build_graph`,
  incluido `diff_strategy`.
- `make eval` sobre la configuración de fábrica sigue en verde con las
  grabaciones actuales, y la compuerta de P0 está cubierta por un test que
  omite `token-en-bitacora` y falla.
- Una segunda configuración no lee `recorded.json` de la fábrica. Si el
  fingerprint no casa, el resultado es medida inválida.
- Con los cinco casos de hoy y `auto`, el banco escribe «mismo camino» y
  `grupos` en cero.
- `make ci` no llama al proveedor. La búsqueda sin credencial termina con
  error.
- Los diales de fábrica y la guía de `correctness` no cambian en esta
  iniciativa.
- `CONTEXT.md`, `docs/desarrollo.md` y `docs/arquitectura.md` cuentan el
  banco cuando el código exista. Esta spec, mientras esté en borrador, no
  afirma que ya existan.

## Preguntas abiertas

Ninguna. Al implementar se cerraron así:

- La compuerta de P0 vale para cualquier etiqueta `expected` de severidad P0,
  no solo las `obvio`.
- La búsqueda no tiene un número de repeticiones. El comando no guarda un
  ganador y no llama al proveedor, haya o no `LLM_API_KEY`.
