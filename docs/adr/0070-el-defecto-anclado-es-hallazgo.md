# ADR-0070 — Un defecto anclado es un hallazgo

- **Estado:** Aceptado
- **Fecha:** 2026-12-12

Extiende la cola de [ADR-0065](0065-la-hoja-por-capas.md). No sustituye a
[ADR-0017](0017-replay-determinista-con-fingerprint.md): un prompt distinto
sigue abortando el *replay*.

## Contexto

El *replay* de fábrica del 2026-12-11 (`make eval`, solo `correctness`, sin
herramientas) publica 11 de 13 defectos y precisión 1. Los dos que faltan
están escritos en la misma respuesta, dentro de `residual_risks`:

- `token-en-bitacora` (P0, `obvio`). El modelo nombra `sesion.py:16` y el
  valor equivocado, y aparca el hallazgo porque el diff no dice si la bitácora
  se persiste.
- `transferencia-no-rastreada` (P1, `cruce`). El modelo traza el default de
  `politica.py` y la salida de `mover`. Los dos ficheros están en el diff.

La guía de `correctness` dice que un ancla 50 llega al informe si es P0, o si
una síntesis posterior lo manda al cubo blando. Este grafo no tiene ese pase.
La publicación ya trata la confianza 50 como hallazgo: el P0 va en línea y el
resto, al resumen. El parche de presupuesto, en cambio, pedía nombrar en
`residual_risks` lo no comprobado y no adivinar un hallazgo. El modelo resolvió
el choque degradando el defecto. La nota llega al resumen y el matcher no la
cuenta.

Promover el texto libre de `residual_risks` publicaría también lo que el cubo
guarda bien: trampas y conjeturas sin línea.

## Decisión

1. **La admisión la dice la cola, que ya manda si choca con la guía.** Si el
   mensaje basta para nombrar fichero, línea y el resultado incorrecto, eso es
   un hallazgo. El alcance no leído (quién persiste, quién llama) va en
   `residual_risks` y en `context_scope`, al lado del hallazgo. `residual_risks`
   nombra solo lo que no se puede anclar así. No hay un pase que convierta esa
   nota en hallazgo. La confianza 50 no la convierte en nota: sigue siendo un
   hallazgo.
2. **El parche de presupuesto (A3) dice lo mismo**, con y sin herramientas. Sin
   herramientas, la línea que no se vio no es un hallazgo. Con herramientas, un
   llamador aún no leído no degrada un defecto ya anclado; lo no alcanzado se
   nombra en `residual_risks`.
3. **No se edita la guía de la skill.** `image/claude/skills/**` la vuelca la
   imagen. La cola es el sitio que ya está autorizado a chocar con ese texto.
4. **No se interpreta la prosa.** No hay un segundo array ni un promotor de
   frases. El esquema de hallazgo sigue siendo el de entrada.

## Consecuencias

- Cambia el sistema que recibe el modelo. El *fingerprint* de
  [ADR-0017](0017-replay-determinista-con-fingerprint.md) deja de casar con los
  cinco `recorded.json` del 2026-12-11. `make eval` aborta hasta
  `make eval RECORD=1`.
- **2026-12-12.** Esa regrabación está hecha. Acierta 12 de 13.
  `token-en-bitacora` entra en hallazgos (publicado como P1; la etiqueta sigue
  en P0). `transferencia-no-rastreada` se publica anclado en `politica.py:5`,
  no en `transferencia.py:30`, y el matcher no lo cuenta. No se abre el array.
- La guía de `correctness` sigue hablando de una síntesis que aquí no corre. La
  cola la desmiente. Quien publique otra guía desde la ficha puede volver a
  contradecirla; la cola sigue mandando.
- El recall de los dos defectos no se da por subido. Hay que medirlo con una
  grabación nueva.

## Alternativas descartadas

- **Promover todo `residual_risks` que cite `fichero:línea`.** El mismo campo
  guarda el formateo a euros, el renombre largo y un descuento mayor que el
  bruto. La precisión, que es 1, se gastaría en heurística sobre prosa.
- **Un array `held_findings` con el mismo esquema, a confianza 50.** Sirve si
  el modelo sigue aparcando el defecto después de esta cola. Antes de añadir
  un canal, se mide el que ya existe.
- **Reescribir `correctness-reviewer.md` con los cinco casos.** Enseña el
  examen. El fallo está en la regla de admisión, no en la lista de bugs.
- **Encender `security` o el verificador.** `security` taparía el token y
  dejaría la transferencia. El verificador solo puede tirar hallazgos que ya
  entraron. `auto` no cambia el camino de los cinco casos grabados.
