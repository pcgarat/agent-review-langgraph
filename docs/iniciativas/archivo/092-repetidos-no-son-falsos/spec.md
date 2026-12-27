Última modificación: 2026-12-28 | Creado: 2026-12-27

# Un hallazgo repetido no es una falsa alarma

> **Estado:** implementada (2026-12-28, PR #143)
>
> **Implementada:** 2026-12-28. El recuento, la versión del criterio y la comparación en `tests/eval/harness.py`; el examen y el barrido en `tests/eval/examen.py` y `tests/eval/barrido.py`; las etiquetas en `tests/eval/gold/*/labels.yaml`; la suma por persona y el motivo del veredicto en `src/agent_review/eval_runs.py`, `eval_jobs.py` y `eval_score.py`; «Repetidos» en `escritorio/src/panels/desk/EvalCard.tsx` y `RoleReport.tsx`. La regla está en el [ADR-0083](../../../adr/0083-un-repetido-no-es-un-falso.md).
>
> **Enmienda del 2026-12-28.** D8, la revisión humana de los casos apartados, no está hecha: pasa a la [090](../../090-analista-desde-el-escritorio/todo.md) como AN21, porque bloquea su `juez`.

## Objetivo

Que el evaluador distinga tres cosas que hoy suma en una sola: lo que la review se
inventa, lo que repite y lo que acierta con otras palabras. El 2026-12-27, 11 de 13
mediciones en vivo de los casos del repo salieron con errores graves, y sus cifras no
permiten saber cuánto de eso es ruido real.

Hay dos causas, y las dos están en la medida, no en la review:

1. **El segundo hallazgo de un mismo defecto cuenta como falso.** La atribución es 1:1
   ([ADR-0025](../../../adr/0025-matcher-del-gold-set-mide-el-defecto.md)): cada etiqueta se
   queda con un hallazgo. Si cuatro personas más ven el mismo defecto, son cuatro falsos, y
   si son P0 o P1 hacen saltar el control `trampa`.
2. **Algunas etiquetas piden un nombre del código.** El matcher lee `title` y
   `why_it_matters`. `laborables-sobre-treinta` exige `laborables_del_periodo`, y un
   hallazgo que dice «usa días laborables sobre base de 30 naturales» no casa. El defecto
   sale perdido y su hallazgo, falso.

### Lo medido

Reproducción de las grabaciones de los siete casos el 2026-12-27, sobre `merged`. «Se
reconoce» es lo que `harness.label_kind()` ya identifica hoy, sin tocar etiquetas.

| | Producción (`grafo`) | `completa` |
|---|---|---|
| Hallazgos falsos hoy | 100 | 107 |
| … que repiten un defecto esperado y se reconocen | 33 | 45 |
| Falsos sin esos repetidos | 67 | 62 |
| P0/P1 «falsos sin anotar» hoy | 45 | 50 |
| … sin esos repetidos | 17 | 19 |
| Precisión, sumando los casos | 0,17 → 0,23 | 0,16 → 0,25 |
| Trampas distintas en las que cae | 13 | 10 |

En `l-nomina`, la `completa` da por perdidos tres defectos de siete
(`embargo-sin-exceso`, `laborables-sobre-treinta`, `tramo-incluye-el-techo`). Los tres
están entre sus hallazgos, en la línea de la etiqueta.

## No-objetivos

- Fusionar en el grafo los hallazgos con títulos distintos
  ([ADR-0014](../../../adr/0014-criterio-de-merge-entre-personas.md)). Cambia lo que se
  publica y tiene su propia medida.
- Que la review caiga en menos trampas. Eso se afina con la
  [088](../088-evaluador-que-afina-el-grafo/spec.md).
- Relajar el control. Una trampa publicada o un P0/P1 falso siguen suspendiendo.
- Un matcher con modelo o por parecido de texto.

## Decisiones

Aprobadas con la spec el 2026-12-27.

- **D1. Un repetido se cuenta aparte.** Un hallazgo sin atribuir que casa una etiqueta
  `expected` es un **repetido**: ni acierto ni falso. Sale de `fp`, `fp_unknown`,
  `fp_p0_p1` y `fp_p0_p1_unknown`, y suma en un contador nuevo, `repeated`. La atribución
  1:1 no cambia: el recall no puede subir por repetir.
- **D2. Repetir una trampa sigue siendo falso.** Cuenta en `fp`, pero no como «sin
  anotar»: suma en `fp_labeled_repeated`. `fp_labeled` sigue contando trampas distintas.
  Repetir un `acceptable` tampoco es falso.
- **D3. La precisión no mira los repetidos.** No entran ni en el numerador ni en el
  denominador. El ruido de repetir se ve en `repeated`, no escondido en la precisión.
- **D4. Una sola regla para todos los informes.** La cabecera, los tres puntos de medida,
  el reparto por persona y el examen por nodo usan la misma función. En el reparto por
  persona, un repetido es el de esa persona consigo misma.
- **D5. Las etiquetas aceptan el defecto dicho con palabras.** Se revisan los siete casos.
  Un fragmento nuevo sale del `why` de la etiqueta y del código del `head`, no se copia de
  la grabación (ADR-0025). Cada cambio lo aprueba una persona y lleva un test con una
  redacción que debe casar y otra que no.
- **D6. No se comparan medidas de dos criterios.** El informe guarda la versión del
  criterio. `compare()` entre versiones distintas da `no concluyente` y dice por qué. Las
  corridas guardadas no se recalculan.
- **D7. Repetir más no impide `mejora`.** El veredicto no mira `repeated`. El aumento se
  enseña junto al coste y decide una persona.
- **D8. Los casos apartados los revisa una persona.** Con el mismo criterio de D5, y sin
  que el analista vea sus etiquetas ni el cambio.

## Diseño

Clasificación de cada hallazgo de `merged`, en este orden:

| Hallazgo | Cuenta como |
|---|---|
| Atribuido a `expected` | acierto (`tp`) |
| Atribuido a `must_not_report` | trampa (`fp`, `fp_labeled`) |
| Atribuido a `acceptable` | tolerable |
| Sin atribuir, casa `expected` | repetido (`repeated`) |
| Sin atribuir, casa `must_not_report` | trampa repetida (`fp`, `fp_labeled_repeated`) |
| Sin atribuir, casa `acceptable` | tolerable |
| No casa nada | falso sin anotar (`fp`, `fp_unknown`) |

`label_kind()` ya da la clase de un hallazgo sin atribuir, y el examen del verificador ya
trata como cierto el segundo hallazgo de un defecto. La regla se extiende al resto.

Lo que toca:

- `tests/eval/harness.py`: `match`, `measure`, `_fps`, `_moment`, `_by_role`, `compare`.
- `tests/eval/examen.py`: el `fp` por nodo.
- `tests/eval/gold/*/labels.yaml`: los fragmentos (D5).
- Escritorio: «Repetidos» en la medición y en «Por revisor».
- `CONTEXT.md`, `docs/desarrollo.md`, la ayuda de Evaluaciones y un ADR que complementa
  al 0025.

### Etiquetas revisadas

Propuestas (HR6), aprobadas (HR7) y aplicadas (HR8) el 2026-12-27.

Los fragmentos se añaden a los que ya hay, salvo en `descuento-ignorado`. Cada uno sale del
`why` de la etiqueta o del código del `head`. Todos se han probado contra los 251 hallazgos
de las grabaciones `grafo` y `completa` y contra una redacción de otro defecto en el mismo
sitio.

**Cambian la medida de hoy.** Los hallazgos son los que pasan a casar en `grafo` y en
`completa`.

| # | Caso | Etiqueta | Fragmento nuevo | De dónde sale | Hallazgos |
|---|---|---|---|---|---|
| 1 | `l-nomina` | `tramo-incluye-el-techo` | `tramo siguiente` | `why`; `tramo.py:5` | 2 y 1 |
| 2 | `l-nomina` | `laborables-sobre-treinta` | `naturales` | `why`; `parte.py:5` | 2 y 3 |
| 3 | `l-nomina` | `embargo-sin-exceso` | `exceso` | `why`; `suelo.py:7` | 3 y 3 |
| 4 | `l-nomina` | `proyeccion-pierde-el-mes` | `mes en curso`, `este mes` | `why`; `retencion.py:27` | 0 y 1 |
| 5 | `l-nomina` | `tope-por-cien` | `tope mensual` | `topes.py:5` | 1 y 0 |
| 6 | `m-pedido` | `iva-sin-escala` | `entre 100`, `dividir por 100` | `why` | 0 y 2 |
| 7 | `m-pedido` | `reserva-sin-libre` | `las reservas` | `why` | 1 y 2 |
| 8 | `s-reintento` | `agotado-como-ok` | `agot` | raíz de `agotado`, en el `why` | 0 y 3 |
| 9 | `l-despensa` | `descuento-ignorado` | sustituir `descuento` por `pedido.descuento`, `aplicar el descuento` y `aplica el descuento`; ancla de la línea 52 a la 48 | `why`; `pedido.py:36` | 2 y 3 |
| 10 | `l-nomina` | trampa `fin-exclusivo` | `ya no pertenece al periodo` | `periodo.py:7` | 0 y 1 |
| 11 | `l-nomina` | trampa `hora-que-iguala-el-tope` | `tope` | `why`; `horas.py:5` | 0 y 1 |

**No cambian nada hoy.** Son etiquetas que solo casan si el hallazgo nombra una variable o
una función.

| # | Caso | Etiqueta | Fragmento nuevo | De dónde sale |
|---|---|---|---|---|
| 12 | `l-nomina` | `base-resta-dos-veces` | `paga extra` | `cotizacion.py:5` |
| 13 | `m-sesion` | `reloj-mixto` | `monótona` | `sesion.py:1` |
| 14 | `m-sesion` | `salir-sin-revocar` | `revoca` | raíz de `revocar`, en el `why` |
| 15 | `m-sesion` | `motivo-colapsa-racha` | `repetición` | función `repeticion` de `claves.py:17` |
| 16 | `l-despensa` y `l-inventario` | `pagina-desde-uno` | `primera página` | `why` |
| 17 | `l-inventario` | `alta-negativa` | `negativ` | raíz de `negativos`, en el `why` |

Lo que conviene saber de ellas:

- **7 es el más ancho.** «reservar cambia las reservas del llamador» también casaría, y es
  otra cosa. El docstring del módulo dice que las tablas son del llamador.
- **9 mueve el ancla a una línea intermedia.** El defecto es una omisión: el total se calcula
  en la 43 y se devuelve en la 52, y a los revisores les vale cualquiera de las dos. Desde la
  48 entran ambas. Con `descuento` a secas casaría también «Sin tests para el nuevo
  comportamiento de `cerrar`», que solo lo menciona. La 48 queda a menos de seis líneas de
  `carrera-entre-lineas`, así que el par está en `_VENTANA_COMPARTIDA`.
- **No se toca** `motivo-colapsa-racha` para los hallazgos anclados en `claves.py:27` y `:32`:
  están en otra función, y eso es puntería, no redacción.

**Enmienda del 2026-12-28 (HR15).** La review de la rama encontró fragmentos demasiado
sueltos o demasiado estrechos. La medida de las grabaciones no cambia; estos sustituyen a
los de las tablas de arriba:

| # | Etiqueta | Antes | Ahora | Por qué |
|---|---|---|---|---|
| 2 | `laborables-sobre-treinta` | `naturales` | `días naturales` | Palabra corriente |
| 3 | `embargo-sin-exceso` | `exceso` | `no al exceso`, `no sobre el exceso`, `vez del exceso`, `exceso sobre el suelo`, `neto entero` | «Evita el exceso de detalle» en una guía contaba como fuga |
| 4 | `proyeccion-pierde-el-mes` | `este mes` | `no incluye este mes` | Palabra corriente |
| 8 | `agotado-como-ok` | `agot` | `se agotan`, `agotarse los intentos`, `agotar los intentos`, `agotar intentos`, `agotó los intentos` | La raíz casa cualquier cosa que se agote |
| 9 | `descuento-ignorado` | `aplicar el descuento`, `aplica el descuento` | Las frases que dicen que falta: `no aplica`, `sin aplicar`, `deja de aplicar`, `olvida de aplicar`, `ignora`, `no resta` y `sin restar`, seguidas de «el descuento», y `descuento se ignora`, `descuento se pierde` y `descuento no se` | «Revienta antes de aplicar el descuento» se quedaba esta etiqueta y daba por perdido `cerrojo-inexistente`; «ignora el descuento» no casaba |
| 11 | `hora-que-iguala-el-tope` | `tope` | `alcanza el tope`, `iguala el tope`, `por debajo del tope` | «Sin tests para el tope de horas» contaba como trampa |
| 14 | `salir-sin-revocar` | `revoca` | `no revoca`, `no se revoca` | Palabra corriente |
| 15 | `motivo-colapsa-racha` | `repetición` | `rechazo por repetición`, `rechazo es por repetición`, `caracteres repetidos`, `caracteres iguales` | «Evita la repetición» en una guía contaba como fuga |
| 17 | `alta-negativa` | `negativ` | `cantidad negativa`, `cantidades negativas`, `unidades negativas`, `valor negativo` | Un «delta negativo» de otro fichero contaba como «señaló otro sitio» |

También cambia la trampa `cupo-incluido` de `l-inventario`, que era anterior a la 092 y
tenía el mismo problema: `tope` pasa a `alcanza el tope`, `iguala el tope`, `llega al
tope`, `llegar al tope` y `usadas < self.tope`.

Además, un hallazgo de otro fichero solo es pista de una etiqueta perdida (causa `ancla`)
si trae dos de sus fragmentos, o el único que declara.

Con las etiquetas revisadas, incluida `retirada-parcial` (abajo), sobre lo que deja el
recuento nuevo:

| | `grafo` | `completa` |
|---|---|---|
| Defectos encontrados, de 24 | 20 → 23 | 21 → 24 |
| Falsos | 67 → 54 | 62 → 42 |
| P0/P1 falsos sin anotar | 17 → 8 | 19 → 3 |
| Trampas distintas en las que cae | 13 → 13 | 10 → 12 |

### P0/P1 que seguían sin etiqueta

Juzgados contra el `head` el 2026-12-27 (HR9).

| Caso | Hallazgo | Qué dice el `head` | Decisión |
|---|---|---|---|
| `l-nomina` | 8 en `grafo` y 1 en `completa`: «el módulo X no existe» | Los ocho módulos existen | Falso; sin etiqueta |
| `l-despensa` | `pedido.py:48`, retirada parcial si falla una línea posterior; uno en cada una | Cierto, pero el bucle ya era así en la base | `acceptable`: `retirada-parcial` |
| `l-despensa` | `pedido.py:51`, el estado pasa a `cerrada`; en `completa` | La descripción del PR lo declara | Falso; sin etiqueta |
| `m-pedido` | `repo.py:23`, rechaza la primera versión; en `completa` | `previo is not None` lo evita | Falso; sin etiqueta |

## Riesgos

- **Se tapa ruido real.** Cinco comentarios iguales molestan a quien lee la PR. Por eso
  `repeated` se enseña siempre, y su arreglo queda señalado como iniciativa aparte.
- **Un fragmento ancho casa otro defecto cercano.** Lo frenan la tolerancia de 5 líneas,
  el fallo por ambigüedad del ADR-0025 y el test negativo de D5.
- **Se lee como una mejora de la review.** La precisión sube sin que cambie nada en el
  grafo. D6 impide que cuente como `mejora`.
- **Choque con trabajo en curso.** El `juez` de la
  [090](../../090-analista-desde-el-escritorio/spec.md) usa este harness. Conviene cerrar
  antes la 088 y hacer esto antes del `juez`.

## Criterios de hecho

- Reproducir las grabaciones sin tocar etiquetas da los números de «Lo medido».
- Con las etiquetas revisadas, la `completa` de `l-nomina` encuentra 7 de 7 y la de
  `s-reintento` pasa sin errores graves.
- `l-despensa`, `l-inventario`, `l-nomina`, `m-pedido` y `m-sesion` siguen suspendiendo
  mientras caigan en trampas.
- Hay tests de cada fila de la tabla de «Diseño» y de la comparación entre versiones.
- `make ci` en verde y sin llamadas al modelo en toda la iniciativa.

## Preguntas abiertas

Ninguna. Las dos del borrador se resolvieron el 2026-12-27 y son D7 y D8.
