Última modificación: 2026-12-23 | Creado: 2026-12-12

# El comentario publica un cupo

> **Estado:** implementada (2026-12-23)

> **Implementada:** 2026-12-23, con el PR #123. El corte vive en `ranking.quota`;
> el reparto y el comentario, en `_publish_review` y `_render_summary`
> (`graph/build.py`). El tope de inline del despliegue se queda en 3 (CU13).

## Objetivo

Que el comentario del PR sea una lista corta de hallazgos, no el cuaderno de
las once personas. En el
[PR 107](https://github.com/pcgarat/agent-review-langgraph/pull/107) se
publicaron 65, todos en el resumen, más el bloque de notas (ocho riesgos y
ocho huecos por persona), la profundidad, la intención y el roster.

Quien lee el PR tiene que ver los hallazgos que el sistema sostiene, con un
tope, y una línea que diga cuántos se quedaron fuera. El cuaderno sigue en el
estado de la review.

El cupo acorta el comentario, pero no lo hace más fiable. Contrastados con el
commit revisado, de los 65 hallazgos del 107 son reales 6, todos P3, y había
42 P2. Un cupo de ocho ordenado solo por severidad habría publicado ocho P2
falsos y ninguno de los seis reales. Lo que filtra es la
[073](../073-verificador-que-lee/spec.md). Aquí se ordena con la señal que
haya y se juntan las repeticiones.

Esta spec no redacta mejor cada hallazgo: la 072, que lo hacía con un modelo,
se retiró el 2026-12-22. Tampoco cambia qué emite el
modelo. Eso es [070](../070-admision-sin-adivinar/spec.md). Aquí se decide
qué de lo ya emitido entra en el comentario.

## No-objetivos

- Fundir hallazgos por parecido del título, o tocar `merged`. El merge sigue
  siendo el de
  [ADR-0014](../../../adr/0014-criterio-de-merge-entre-personas.md): mismo
  fichero, mismo título, anclas a cinco líneas, personas distintas. La
  agrupación de la decisión 7 es solo de pintado.
- Dejar de publicar la confianza 50. La confianza separa poco. De los 6
  reales del 107, 3 iban a 75 y 3 a 50. Tirar los de 50 sube la precisión del
  comentario del 7 % al 14 % y pierde la mitad de los aciertos.
  (Corregido el 2026-12-12: el borrador decía que «los cuatro defectos que sí
  se sostenían» iban a 50. Esos cuatro eran los que el autor aceptó en el PR,
  y contrastados con el código ninguno era un defecto.)
- Bajar de severidad dentro de este cupo. Un P2 sigue siendo P2. El gate de
  [ADR-0024](../../../adr/0024-gate-de-severidad-en-la-politica.md) no se toca.
- Pintar las notas en el escritorio. Siguen en `persona_notes`. Una vista
  nueva, si al aprobar se echan de menos, es otra iniciativa.
- Cambiar el cuerpo de cada viñeta. El resumen sigue usando título y
  `why_it_matters`.

## Decisiones

1. El comentario del PR lleva el recuento, una línea con los nombres de las
   personas que entraron, y como máximo ocho bloques de severidad efectiva
   distinta de P0. Un P0 no se queda fuera por el cupo: entra siempre. Los
   ocho se llenan con el resto en el orden de la decisión 8. El recuento dice
   cuántos se publican y cuántos no entran. Los que no entran siguen en
   `merged`.
2. No van al comentario: «Notas de las personas», «Profundidad», «Intención»
   y «Revisores». Esos datos siguen en el estado (`persona_notes`,
   `review_intent` y el resto que ya escribe el orquestador). El log del
   panel que ya repite quién entró no se reescribe.
3. La línea de nombres no explica por qué entró cada una ni lista las que
   tenían modelo y no tenían superficie. Con orquestador, nombra el roster, que
   es quien corrió, y no lo que admitió la puerta (enmienda del 2026-12-23). Ese detalle es el que hoy ocupa el
   bloque «Personas».
4. El cupo es una constante del publish, no un dial, y vale ocho.
   *(Decidido el 2026-12-22.)*
5. El corte es el mismo para los grafos `llm` y `claude`. En `claude`, el
   silencio sin elección sigue mandando: lo que no está aprobado no entra
   ni en el cupo ni en el recuento publicado.
6. Al aprobarse, un ADR nuevo extiende
   [ADR-0006](../../../adr/0006-publicacion-inline-primero-resumen-al-final.md):
   el resumen deja de ser el cuaderno. No se reescribe el 0006.
7. **Un bloque por sitio.** Antes de cortar, los publicables del mismo
   fichero cuyas anclas distan cinco líneas o menos forman un bloque, sean de
   la misma persona o no y digan lo que digan sus títulos. El bloque se pinta
   con el más grave y una línea «y N más en las líneas …», y ocupa un solo
   sitio del cupo. En el 107, el `reveal` de `ReviewLog.tsx:134-137` era
   cinco viñetas y el SSE de `NodeActivityLog.tsx:85`, tres. La agrupación es
   determinista.
   *(Enmienda del 2026-12-23, tras revisar el código.)* «El más grave» es el
   más grave de los que pueden publicarse enteros. Uno rechazado por una
   persona, refutado con `summary` o de confianza 50 sin P0 solo encabeza si
   no hay otro: si no, le quitaría el inline y el detalle a un vecino que se
   sostiene. El fix verificado de un miembro va en el inline de la cabeza,
   como `diff`.
8. **Orden dentro del cupo.** Primero lo que el verificador confirmó leyendo
   (`verified_grounded`), después por severidad efectiva, después por número
   de personas distintas del bloque y después por confianza. Fichero y línea
   desempatan, para que dos corridas iguales publiquen lo mismo. El primer
   escalón es del bloque: basta un miembro confirmado (enmienda del
   2026-12-23). Sin la 073,
   el primer criterio no separa nada: en el 107 el verificador no leyó y sus
   tres confirmaciones eran falsas.
   La [073](../073-verificador-que-lee/spec.md) ordena sus candidatos con esta
   misma función sin el primer escalón, y la que se implemente antes la crea.
   *(Decidido el 2026-12-12.)*
9. Un hallazgo que el gate de la 073 deja en `hold` no ocupa sitio. El
   recuento lo cuenta aparte, como «sin verificar».

## Diseño o contrato

`_publish_review` ya separa lo publicable (`PublicationMode.DROP`, decisión
humana `dropped`, silencio de `claude`). Sobre esa lista agrupa por cercanía
(decisión 7) con una función pura, ordena los bloques (decisión 8) y se queda
con todos los que encabeza un P0 y con los primeros ocho del resto. El resto
no se borra de `merged` y no se manda al VCS.

La cabeza del bloque es la que va en línea, con las reglas de hoy. Los demás
miembros salen en su cuerpo como «y N más en las líneas …», no como inline
propio. La marca inline sigue siendo `_finding_id` de la cabeza.

`_render_summary` deja de recibir las notas y las líneas del orquestador.
`_render_persona_notes` puede seguir existiendo para un test del tope; el
comentario no la llama. La cabecera pasa a ser el recuento («8 en el
comentario · 57 no entran») y una línea «Entraron: …» con los nombres. Sin
personas, esa línea no está.

Un hallazgo de confianza 50 que no es P0 sigue yendo al resumen, como ahora,
si le toca sitio en el cupo. Un P0 de confianza 50 sigue pudiendo ir en
línea. El cupo no convierte un inline en resumen: primero se elige quién
entra, y dentro de esos se reparte inline y resumen con las reglas de hoy
(ancla, confianza 50, tope de inline).

## Riesgos

- Ocho es un corte arbitrario. Un PR con nueve P1 deja uno fuera. El recuento
  lo dice; no lo esconde.
- Quitar las notas del PR las deja solo en el estado hasta que alguien las
  enseñe en la ficha. Es el coste aceptado: el comentario del 107 era
  ilegible con ellas dentro.
- La agrupación por cercanía puede juntar dos defectos distintos. En el 107,
  `ReviewLog.tsx:136` tenía a la vez «reveal por identidad» y «reveal con id
  de canal», dos tesis distintas (las dos falsas). El segundo queda como
  «y 1 más» dentro del bloque, no desaparece. Se acepta: es mejor que cinco
  viñetas del mismo `reveal`.
- **El mismo hecho en sitios lejanos ocupa varios bloques.** La agrupación
  solo junta anclas cercanas del mismo fichero. En el 107, la pausa con
  Eliminar y Relanzar habilitados salió desde `ReviewCommands.tsx:89`,
  `ReviewCommands.tsx:295` y `commands.py:182`: con el cupo, tres bloques.
  Juntarlos por sentido era la 072, retirada el 2026-12-22. Se acepta, y se
  mira en la review real de la tarea CU14: si se repite, es otra iniciativa.
  *(Resultado del 2026-12-23: se repite en 3 de las 5 reviews `llm` del 107;
  lo recoge la [081](../../081-mismo-hecho-un-solo-bloque/spec.md).)*
  *(Añadido el 2026-12-22.)*
- Sin la 073, el cupo ordena ruido. El comentario es más corto, pero no más
  fiable. El orden de implementación lo tiene en cuenta: la 073 va antes.

## Criterios de hecho

- Un grafo con más de ocho hallazgos publicables que no son P0 escribe en el
  PR solo ocho, más los P0 que haya, y el recuento nombra los dos números.
- Un P0 undécimo se publica aunque el cupo de los demás esté lleno.
- El comentario no contiene «Notas de las personas», «Profundidad»,
  «Intención» ni «Revisores». `persona_notes` sigue en el estado.
- La línea de nombres lista solo a quienes entraron.
- `test_ancla_50_que_no_es_p0_va_al_resumen_y_el_p0_sigue_en_linea` se
  actualiza al recuento nuevo y deja de exigir los bloques de notas dentro
  del comentario. El P0 sigue en línea y el de confianza 50 sigue en el
  resumen cuando caben.
- Un hallazgo `dropped` o con `PublicationMode.DROP` no ocupa sitio en el
  cupo.
- Cinco publicables del mismo fichero con anclas a menos de cinco líneas
  ocupan un sitio, se pintan con el más grave a la cabeza y nombran las
  líneas de los otros cuatro. Dos ficheros distintos nunca se juntan.
- Dos corridas con el mismo `merged` y las mismas decisiones publican los
  mismos bloques en el mismo orden. Con un `verified_grounded` entre los
  candidatos, va por delante de un P2 sin verificar.

## Preguntas abiertas

Ninguna. El número ocho se decidió el 2026-12-22 (decisión 4). No se añade un
dial para evitar un ajuste que nadie va a medir en el primer corte.
