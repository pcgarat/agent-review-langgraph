# ADR-0074 — El gate deja en `hold` lo que no se pudo verificar leyendo

- **Estado:** Aceptado
- **Fecha:** 2026-12-12

## Contexto

El gate de severidad ([ADR-0024](0024-gate-de-severidad-en-la-politica.md)) tiene
dos salidas para un hallazgo del umbral sin veredicto positivo: degradarlo a
`degrade_to` (por defecto `P3`) o nada, porque `on_unverified` solo admitía
`degrade`. En la review del [PR 107](https://github.com/pcgarat/agent-review-langgraph/pull/107)
esa política dejó salir 65 hallazgos, de los que 6 eran reales y 28 falsos. Nueve
de los diez `P1` eran falsos y salieron igualmente: un P1 sin verificar baja a P3
y se publica, y un P2 sin verificar sale tal cual si el umbral no lo nombra.

El verificador no filtró por dos motivos, los dos ajenos al gate: gastaba del
contador de las personas, que estaba agotado, y las rutas abreviadas de
`unread_cited` cerraban el hallazgo sin llamar al modelo
([073](../iniciativas/archivo/073-verificador-que-lee/spec.md)). Arreglado eso, el gate
necesita una tercera salida para lo que el verificador leyó y no pudo confirmar:
publicarlo es lo que ensució el PR.

## Decisión

- `severity_gate.on_unverified` acepta `hold` además de `degrade`. `degrade`
  sigue siendo el valor por defecto: un despliegue que no toque el YAML no cambia.
- Con `hold`, un hallazgo del umbral que acaba `unproven` **después de leer** no
  se publica: `PublicationMode.DROP` con `matched_rule="gate:hold"`. Sigue en
  `merged` (la métrica lo cuenta) y no entra en `fix_dispatch`.
- Un `unproven` que **no pudo leer** —presupuesto agotado, fallo del modelo o
  ausencia de verificador en la review— se publica degradado en cualquier caso.
  Esconder un `P0` porque el verificador no pudo trabajar sería peor que
  publicarlo un escalón abajo. El motor reconoce los motivos por constantes de
  dominio (`could_not_read`), nunca por la prosa del modelo.
- `severity_gate.degrade_to` acepta `step` además de `P0`…`P3`. Con `step` (el
  valor de fábrica) la severidad baja **un** escalón: P0 → P1, P1 → P2, P2 → P3,
  P3 se queda. Un P1 sin verificar no debe publicarse junto a lo más leve. Un
  `degrade_to` fijo (`P3`) sigue saltando a esa severidad.
- El valor de fábrica del dial `autonomy_policy` pasa a ser la semilla con
  `degrade_to: step` (`AUTONOMY_POLICY_FACTORY`). La semilla de la migración
  `0005` no se reescribe: es historia. Un despliegue con la política ya publicada
  conserva la suya hasta que alguien la edite.
- El umbral se amplía a `P2` en el despliegue de este repo, no en la fábrica. Las
  claves nuevas no cambian el significado de `require_verified_for` ni de
  `on_refuted`.

## Consecuencias

- Con `hold`, un defecto real que el verificador no consigue probar no se
  publica. Es el coste aceptado: el comentario del 107 era mayoritariamente falso
  y el verificador no leyó ninguno de los seis reales, así que no hay evidencia de
  qué haría con ellos. Se mide con el caso de precisión de la 070.
- `hold` con `verifier_max_findings` corto (5 de fábrica) esconde todo lo que pase
  del quinto además del umbral. El recuento del comentario ([071](../iniciativas/archivo/071-comentario-con-cupo/spec.md))
  lo dice como «sin verificar»; este repo sube el tope a 20.
  *(Matiz del 2026-12-24: la cabecera cuenta esas decisiones `gate:hold`
  como «1 retenido» o «N retenidos». Las líneas de «Presupuesto» siguen
  diciendo «sin verificar», porque ahí el verificador no pudo leer y el
  hallazgo sí se publica.
  [081](../iniciativas/archivo/081-mismo-hecho-un-solo-bloque/spec.md).)*
- `step` cambia lo publicado a quien restaure valores: un P1 sin verificar sale
  como P2, no como P3.
- El recuento del comentario debe contar `gate:hold` aparte de lo publicado. La
  071 lo hace en su recuento; hasta entonces, la fila sigue en `merged` y el
  resumen avisa de los que no se pudieron verificar por presupuesto.
- `on_unverified` sigue sin `possibles`: no está implementado y ahora falla al
  arrancar con un mensaje que nombra `degrade` y `hold`.

## Alternativas descartadas

- **No publicar nunca un `unproven` del umbral (equivalente a `hold` fijo).** Un
  P0 sin verificar por un fallo del proveedor desaparecería del PR sin que nadie
  lo supiera. La decisión distingue «leyó y no lo sostiene» de «no pudo leer».
- **Publicar un `unproven` con la severidad original.** Es lo de hoy: es lo que
  ensució el PR 107. El escalón al menos lo saca de la cola de críticos.
- **Un umbral distinto para el verificador y para la publicación.** Ya son el
  mismo (`require_verified_for`) y sigue siéndolo: separarlos daría dos números
  que mantener y dos formas de desalinearse.
