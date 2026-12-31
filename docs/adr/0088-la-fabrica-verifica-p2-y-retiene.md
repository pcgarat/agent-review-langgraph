# ADR-0088 — La fábrica verifica los P2 y retiene lo que no se confirma

- **Estado:** Aceptado
- **Fecha:** 2026-12-31

Cambia los valores de fábrica que fijó el
[ADR-0074](0074-el-gate-deja-en-hold-lo-que-no-se-pudo-verificar.md). El
comportamiento de `hold`, `degrade` y `step` sigue siendo el suyo.

## Contexto

La fábrica exigía veredicto solo a los `P0` y `P1`, y publicaba rebajado lo que el
verificador no confirmaba. El despliegue de este repo publicó `P0`–`P2` con `hold` el
2026-12-21, así que la fábrica, «Restaurar valores» y el gold set usaban otra política.

El *replay* de las grabaciones del grafo (siete casos, 2026-12-31) da 121 hallazgos en
`merged`, 54 falsos:

| Severidad | Hallazgos | Reales, con repetidos | Falsos |
|---|---|---|---|
| P1 | 63 | 53 | 9 |
| P2 | 55 | 11 | 42 |

De los 54 falsos, 39 no los miró el verificador: quedaban fuera del umbral y se
publicaban tal cual.

## Decisión

- `AUTONOMY_POLICY_FACTORY` lleva `require_verified_for: [P0, P1, P2]` y
  `on_unverified: hold`. `degrade_to: step` no cambia.
- El dial de respaldo `verifier_require_verified_for` pasa a `P0,P1,P2`, para que haya
  un solo umbral.
- La migración `0035` lleva los dos cambios a una base que guarde los valores
  sembrados. Mira cada clave por separado; un valor distinto lo eligió una persona y se
  conserva. No enciende un gate que no esté declarado. También sube a 20 el
  `verifier_max_findings` que siga en el 5 sembrado: con `hold`, lo que queda fuera del
  tope no se publica.
- Sin verificador en la review solo se rebajan los `P0` y `P1`, como antes de este ADR. Un
  `P2` se queda como lo puso la persona: nadie puede darle el veredicto que se le pide.
- La semilla de la `0005` y el valor por defecto del motor cuando falta `on_unverified`
  (`degrade`) no cambian.

## Consecuencias

Barrido sobre las grabaciones completas, lo publicado (encontrados / precisión):

| Caso | Antes | Ahora |
|---|---|---|
| `l-despensa` | 1,00 / 0,36 | 1,00 / 1,00 |
| `l-inventario` | 1,00 / 0,22 | 1,00 / 0,80 |
| `l-nomina` | 1,00 / 0,64 | 1,00 / 0,88 |
| `m-pedido` | 1,00 / 0,60 | 1,00 / 1,00 |
| `m-sesion` | 1,00 / 0,44 | 0,75 / 0,60 |
| `s-reembolso` | 1,00 / 1,00 | 1,00 / 1,00 |
| `s-reintento` | 1,00 / 1,00 | 1,00 / 1,00 |

- **Se pierde un defecto, y es un P0.** `token-en-bitacora` (`m-sesion`): el verificador
  lo confirma, su escenario no trae las tres partes, `_adjudicate` lo baja a `unproven` y
  `hold` lo esconde. Lo aborda la
  [096](../iniciativas/archivo/096-un-veredicto-por-sitio/spec.md).
- **Los repetidos gastan el tope.** Con los P2 dentro, `l-inventario` tiene 35
  candidatos y el tope es 20. Con `hold`, lo que queda fuera no se publica. También es
  de la 096.
- **Cinco `recorded_grafo.json` dejan de poder medirse** (`l-despensa`, `l-inventario`,
  `l-nomina`, `m-pedido`, `m-sesion`): el verificador hace llamadas que no están
  grabadas. Hay que regrabarlos.
- Las cifras son de los modelos anteriores al
  [ADR-0085](0085-modelos-por-nodo.md) y de casos sintéticos con trampas puestas a
  propósito: valen para comparar políticas, no como tasa de ruido de un PR real.

## Alternativas descartadas

- **Solo `P0`–`P2`, con `degrade`.** En `l-despensa` y `m-sesion` la precisión no se
  mueve: lo no confirmado se publica igual, un escalón abajo.
- **Solo `hold`, con `P0`–`P1`.** Los P2 falsos siguen saliendo sin que nadie los mire.
- **Incluir los `P3`.** Mejora `l-inventario` y `l-nomina`, pero en esos casos el tope ya
  se queda corto. Se revisa cuando la 096 deje de gastarlo en repetidos.
