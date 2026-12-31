Última modificación: 2026-12-31 | Creado: 2026-12-31

# 098 — Anclar, unir y después descartar

> **Estado:** implementada (2026-12-31)
>
> **Implementada:** 2026-12-31, en los PR #161 y #163. El anclaje vive en
> `verification/l0.py`; la unión, el descarte y el reparto de uniones grandes, en
> `graph/build.py`; los comentarios anteriores, en `adapters/llm_reviewer.py` y
> `personas/previous_comments.md`; el recuento, en `domain/tally.py`; la medida, en
> `scripts/medir_review.py`.
>
> **Se cerró con un criterio sin cumplir**, por decisión de Paco: las dos reviews de prueba
> pierden defectos que la del 27 publicó. Sigue en la
> [099](../../099-profundidad-y-verificador/spec.md).

Aprobada el 2026-12-31, los cinco bloques. El orden está en el [plan](plan.md) y las tareas,
en el [todo](todo.md).

## Objetivo

Que la review del motor `llm` junte los hallazgos repetidos y no pierda los buenos por
citar mal, y que las cifras que enseña digan lo que pasó.

Sale de comparar tres reviews del PR 137: la `llm` y la `claude` del 2026-12-27 sobre
`c799729`, y la `llm` del 2026-12-31 sobre `335da61`, con el agrupador (096) y el
verificador nuevo (097).

| | `llm` 27 | `claude` 27 | `llm` 31 |
|---|---|---|---|
| Hallazgos tras `merge` | 28 | 9 | 31 |
| Publicados | 11 | 0: el usuario los descartó todos | 7 |
| Anclados a una línea sin contenido, como `)` | 17 de 32 | 4 de 9 | 23 de 37 |
| Tokens de `verify` | 805 k | no tiene | 302 k |

Lo que falló:

1. **La cita se anclaba a la primera línea que se le pareciera.** Una línea `)` está
   «contenida» en casi cualquier cita de código, así que `main.py:202` acababa en
   `main.py:21`. Con las líneas mal, la cercanía junta lo que no es y separa lo que sí.
2. **L0 tiraba el hallazgo antes de la unión.** El motor `claude` encontró dos `P1` reales y
   L0 los descartó porque su primera cita no estaba en el diff. Por eso parecía que no
   había sacado ninguno.
3. **El agrupador acertó y no sirvió.** Propuso los mismos seis grupos en las dos pasadas.
   Encadenados por la cercanía sumaban 27 hallazgos, más de los 15 que admite un sitio, y
   se deshicieron todos.
4. **Diez hallazgos repetían comentarios ya resueltos.** `previous-comments` recibe el texto
   de los comentarios sin fichero, línea ni commit.
5. **La cifra «31 hallazgos» no distingue.** De esos 31, 7 se publicaron, 14 se
   retuvieron, 9 se refutaron y 1 era cierto pero no un fallo.

## No-objetivos

- Que las personas encuentren más o distinto.
- El presupuesto. Nueve de las once personas se quedaron sin él; es la deuda D42 de
  [`arquitectura.md`](../../../arquitectura.md).
- Un verificador para el motor `claude`.
- Cambiar la instrucción del agrupador.

## Decisiones

### A. Anclaje, y descarte después de la unión ([ADR-0094](../../../adr/0094-l0-ancla-y-no-descarta.md))

- **D1.** Una línea con menos de cuatro letras o cifras no sirve de ancla por estar dentro de
  la cita, y la línea no puede partir una palabra. Tampoco marca `pre_existing`.
- **D2.** Entre varias líneas que casan gana la que más se parece; después, añadida antes que
  contexto y que borrada; después, la más cercana a la línea citada.
- **D3.** Se prueban todas las citas, no solo la primera. El hallazgo solo cambia de fichero
  si el suyo no está en el diff.
- **D4.** Sin ancla no es descarte. El hallazgo sigue con la línea que dio el modelo y su
  motivo va al campo de estado `unanchored`. Solo se descarta lo que no se puede situar: sin
  línea o, en el motor `llm`, con una ruta que no está en el diff. Queda en `discarded` con
  título y persona.
- **D5.** Un hallazgo sin ancla llega al agrupador, pero no se une por cercanía. Fundido con
  uno anclado, manda el anclado. Los sitios donde nadie tiene ancla van los últimos en el
  tope del verificador.
- **D6.** Solo se publica si el verificador lo confirma, y en el resumen, nunca en línea. Sin
  confirmar no se publica (`gate:unanchored`), también si nadie llegó a mirarlo: antes ya se
  perdía, y ahora se ve en la ficha. Un `P3` no pasa por el verificador, así que no se
  publica.
- **D7.** En el motor `claude` va a la selección con el aviso «sin ancla: motivo». Si se
  elige, sale en el resumen.

### B. Una unión de más de 15 se parte por grupos ([ADR-0095](../../../adr/0095-una-union-grande-se-parte-por-grupos.md))

- **D8.** Si al sumar cercanía y agrupador se pasa de 15, cada grupo del agrupador que cruza
  sitios forma el suyo, y el resto se queda por cercanía. Un grupo que por sí solo pasa de 15
  se parte en tramos.

### C. Los comentarios anteriores llevan su sitio

- **D9.** `review_comments` devuelve, además del cuerpo, `path`, `line`, `original_line` y
  `original_commit_id`, que la API REST de GitHub ya da. Bitbucket sigue devolviendo `None`.
- **D10.** Un «sigue pendiente» se admite solo si cita código actual, servido en esa review,
  del fichero del comentario. El número sale de «Comentario N» en la evidencia; sin él vale
  cualquier fichero comentado. Lo comprueba el código, no la instrucción. Los diez de la
  review del 31 citaban `stack_status/main.py`: se habrían rechazado todos.
- **D11.** La guía publicada de la persona deja de pedir `gh`, que no tiene. Su fábrica pasa a ser
  `personas/previous_comments.md` y la migración `0042` cambia esa sección en lo publicado.

### D. El recuento dice qué pasó con cada hallazgo

- **D12.** La ficha y `/api/history` cuentan por separado publicados, retenidos, refutados,
  ciertos que no son un fallo y sin ancla, con la severidad efectiva. Hoy
  `ReviewSummary.from_outcome` y `_finding_count` cuentan `merged` con la severidad original.
- **D13.** El total se conserva y es la suma de las partes.

### E. Medir contra lo ya conocido

- **D14.** Primero lo barato: agrupador y verificador sobre los hallazgos guardados,
  re-anclados. `scripts/medir_verify.py` no monta el agrupador; hay que añadirlo.
- **D15.** Después, dos corridas `llm` completas sobre `c799729`, con el diff del checkpoint y
  un `pipeline_id` propio. Sin «Relanzar», que borra el hilo original, y sin lanzar por URL,
  que usa la cabeza actual.
- **D16.** Sin los comentarios de la review, porque el PR ya tiene las doce respuestas, y sin
  publicar.
- **D17.** La referencia son los doce comentarios del PR más los defectos ya corregidos: la
  rama nueva, la relectura que fallaba y `created`.

## Diseño o contrato

- `verification.l0.anchor_finding(files, *, file, hint, evidence) -> Anchor` es la única
  entrada de quien admite hallazgos. `Anchor` lleva fichero, línea, `disposition`,
  `pre_existing` y motivo. `L0Disposition.DROP` pasa a `UNANCHORED`.
- `ReviewerResult.unanchored` y el estado `unanchored` son `finding_id → motivo`. No está en
  `Finding`: el contrato no cambia. Un hilo anterior no lo tiene y se lee como vacío.
- `DiscardedFinding.persona` dice quién lo escribió; vacío en los de `claude`.
- `PolicyEngine.decide(..., unanchored=motivo)` devuelve `gate:unanchored`.

Medido con lo guardado del PR 137, sin llamar a ningún modelo:

| | Antes | Ahora |
|---|---|---|
| En una línea sin contenido, `llm` 27 | 17 de 32 | 0 |
| En una línea sin contenido, `llm` 31 | 23 de 37 | 0 |
| Hallazgos de `claude` que llegan a la selección | 9 de 11 | 11 de 11, con los dos `P1` anclados |
| Sitios de la del 31 | 10 por cercanía, 9 con el agrupador | 13 por cercanía, 7 con el agrupador |

### Medida barata (D14)

Agrupador, verificador y política sobre los hallazgos guardados y re-anclados, dos pasadas por
review, el 2026-12-31. Entre 285 k y 391 k tokens cada una.

| | Quedan | Se publican | Sin decidir (`unproven`) |
|---|---|---|---|
| `llm` 27, como salió | 28 | 11 | — |
| `llm` 27, dos pasadas | 18 y 18 | 8 y 11 | 14 y 3 de 25 |
| `llm` 31, como salió | 31 | 7 | — |
| `llm` 31, dos pasadas | 26 y 28 | 6 y 7 | 24 y 13 de 33 |

- La unión repite el resultado; el verificador, no. En una pasada dejó sin publicar «el push sin
  upstream», que es cierto, y en la otra lo confirmó.
- Refutó con razón un `P2` que la review del 31 publicó: «la relectura puede pisar la ficha de
  otra candidata». Cada candidata abre su propio panel, así que no puede pasar.

### Dos reviews completas (D15 a D17)

Dos corridas `llm` sobre `c799729` el 2026-12-31, sin publicar. Se comparan con la `llm` del 27,
que revisó ese mismo commit. La del 31 revisó otro posterior y no sirve de referencia.

| | `llm` 27 | Primera | Segunda |
|---|---|---|---|
| Profundidad: revisores | completa | parcial: 3 | completa: 10 |
| Quedan tras la unión | 28 | 13 | 14 |
| Se publican | 11 | 6 | 6 |
| Refutados | 4 | 4 | 4 |
| Sin ancla | — | 0 | 0 |
| Tokens | 4,1 M | 1,5 M | 3,2 M |

Lo que la del 27 publicó y está en la referencia:

| Defecto | Primera | Segunda |
|---|---|---|
| La rama nueva: el push sin upstream | encontrado y refutado | publicado |
| La relectura que falla tras hacer oficial | publicado, con otro síntoma | no encontrado |
| `created`: el commit que no se hace si el fichero ya estaba igual | encontrado y refutado | encontrado y refutado |
| Se sube algo distinto de lo confirmado (comentario 4) | no encontrado | no encontrado |

- **El criterio de E no se cumple.** Las dos pierden defectos que la del 27 publicó.
- La unión sí hace su parte: quedan la mitad de hallazgos y ninguno se pierde por el ancla.
- En la segunda, solo uno de los seis publicados es de la referencia. Cuatro no se sostienen en
  el código: el botón de subir y el de hacer oficial esperan con el diálogo cargando, git rechaza
  un push si el remoto avanzó, y el commit lleva solo su ruta. El otro es de estilo.
- En la primera, «el preview de push no se niega con HEAD separado» también es falso: `_branch`
  lanza el error.
- Con dos corridas, y una de ellas parcial, no se separa el efecto de la 098 de la variación
  entre pasadas. Lo que falla está en los revisores, el verificador y la elección de
  profundidad, que esta iniciativa no cambia.

### Las seis grabaciones rehechas (AL4)

Recall y precisión de lo publicado, con la grabación anterior y con la nueva:

| Grabación | Antes | Ahora |
|---|---|---|
| `l-despensa` (grafo) | 1,00 / 0,67 | 1,00 / 0,67 |
| `l-nomina` (grafo) | 0,86 / 0,60 | 0,71 / 1,00 |
| `m-sesion` (grafo) | 1,00 / 0,57 | 1,00 / 0,67 |
| `l-despensa` (completa) | 1,00 / 0,57 | 1,00 / 0,57 |
| `l-inventario` (completa) | 1,00 / 0,57 | 0,75 / 0,60 |
| `m-sesion` (completa) | 1,00 / 0,57 | 1,00 / 0,67 |

- `l-nomina` pierde `cuota-por-diez-mil` porque ningún revisor lo vio: `depth` la clasificó como
  parcial y corrieron tres personas en vez de todas. Es lo mismo que pasó en la primera corrida
  de E.
- `l-inventario` no pierde `transferencia-no-rastreada`: se publica en la causa
  (`politica.py:5`), con el efecto en el texto, y la etiqueta lo espera en `transferencia.py:30`.
  El grupo lo representa el que trae más evidencia, una regla anterior a esta iniciativa.

## Riesgos

- **El gold set no ve este fallo.** En sus 59 ficheros hay cinco líneas añadidas triviales.
  Lo cubren tests con la forma del PR 137.
- **Seis de las catorce grabaciones oficiales dejan de casar con A**, porque cambian las líneas o
  los hallazgos que ven el cuaderno y el agrupador: `l-despensa` (completa y grafo),
  `l-inventario` (completa), `l-nomina` (grafo) y `m-sesion` (completa y grafo). Se
  rehicieron el 2026-12-31, después de mergear el código.
- **Más trabajo para el verificador, sin medir.** Le llega lo que L0 tiraba, y el motor `llm`
  no guardaba cuántos eran: lo dirá E. Va al final del tope, así que no desplaza a nadie.
- **Un hallazgo cierto que cita mal y nadie confirma no se publica.** Se ve en la ficha.

## Criterios de hecho

- [x] Ningún hallazgo guardado del PR 137 queda en una línea sin contenido.
- [x] Los seis grupos del agrupador dejan los 33 candidatos del 31 en 7 sitios.
- [x] En el motor `claude`, un hallazgo cuya cita no está en el diff llega a la selección.
- [x] Las seis grabaciones están regrabadas y `make ci` pasa.
- [x] `previous-comments` no repite un comentario resuelto del PR 137 (C).
- [x] La ficha de la review del 31 dice 7 publicados de 31 (D).
- [ ] Las dos corridas de E no pierden ningún defecto de D17 que la `llm` del 27 encontrara,
  y publican menos falsos. **No se cumple**; pasa a la 099.

## Preguntas abiertas

1. En la selección del motor `claude`, ¿lo que está sin ancla debe salir sin preseleccionar?
   Hoy solo lleva el aviso.
2. ¿Se leen también los hilos marcados como resueltos? Solo los da la API GraphQL.
