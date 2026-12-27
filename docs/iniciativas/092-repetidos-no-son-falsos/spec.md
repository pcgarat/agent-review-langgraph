Última modificación: 2026-12-27 | Creado: 2026-12-27

# Un hallazgo repetido no es una falsa alarma

> **Estado:** aprobada

## Objetivo

Que el evaluador distinga tres cosas que hoy suma en una sola: lo que la review se
inventa, lo que repite y lo que acierta con otras palabras. El 2026-12-27, 11 de 13
mediciones en vivo de los casos del repo salieron con errores graves, y sus cifras no
permiten saber cuánto de eso es ruido real.

Hay dos causas, y las dos están en la medida, no en la review:

1. **El segundo hallazgo de un mismo defecto cuenta como falso.** La atribución es 1:1
   ([ADR-0025](../../adr/0025-matcher-del-gold-set-mide-el-defecto.md)): cada etiqueta se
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
  ([ADR-0014](../../adr/0014-criterio-de-merge-entre-personas.md)). Cambia lo que se
  publica y tiene su propia medida.
- Que la review caiga en menos trampas. Eso se afina con la
  [088](../archivo/088-evaluador-que-afina-el-grafo/spec.md).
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

### Etiquetas por revisar

Lista de partida; la revisión cubre los siete casos.

| Caso | Etiqueta | Fragmentos hoy |
|---|---|---|
| `l-nomina` | `embargo-sin-exceso` | `self.porcentaje` |
| `l-nomina` | `laborables-sobre-treinta` | `laborables_del_periodo` |
| `l-nomina` | `tramo-incluye-el-techo` | `tramo.hasta` |
| `m-pedido` | `iva-sin-escala` | `tipo_porcentaje`, `divide por 100` |
| `m-pedido` | `reserva-sin-libre` | `libre` |
| `s-reintento` | `agotado-como-ok` | `agotado` |
| `l-despensa` | `descuento-ignorado` | `descuento`; el ancla (52) queda a 9 líneas de donde lo señalan (43) |

## Riesgos

- **Se tapa ruido real.** Cinco comentarios iguales molestan a quien lee la PR. Por eso
  `repeated` se enseña siempre, y su arreglo queda señalado como iniciativa aparte.
- **Un fragmento ancho casa otro defecto cercano.** Lo frenan la tolerancia de 5 líneas,
  el fallo por ambigüedad del ADR-0025 y el test negativo de D5.
- **Se lee como una mejora de la review.** La precisión sube sin que cambie nada en el
  grafo. D6 impide que cuente como `mejora`.
- **Choque con trabajo en curso.** El `juez` de la
  [090](../090-analista-desde-el-escritorio/spec.md) usa este harness. Conviene cerrar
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
