Última modificación: 2026-12-22 | Creado: 2026-12-22

# La review gasta menos

> **Estado:** borrador

## Objetivo

Bajar lo que cuesta y lo que tarda una review grande del motor `llm` sin perder
recall. Se ataca por tres frentes: que las personas compartan la caché del
proveedor, que la hoja común no lleve lo que este motor no usa y que `verify` no
revise los hallazgos de uno en uno.

### La medida de partida

Es la review del PR 107 del 2026-12-21: head `2b0ecb4`, diff de 148 511 bytes, diez
personas y 8 lotes por persona. Su traza en LangSmith
([079](../archivo/079-trazas-en-langsmith/spec.md)) es
`01a29ae6-3238-70a9-b282-498052728d0b`.

| Nodo | Llamadas | Entrada | De ella, en caché | Salida | Pared |
|---|---|---|---|---|---|
| `reviewer` (diez personas) | 201, 58 con 429 | 3,47 M | 1,84 M (53 %) | 63 k | 2 min 49 s |
| `verify` (20 candidatos) | 76 | 0,71 M | 0,32 M (44 %) | 96 k, 82 k de razonamiento | 7 min 9 s |
| `depth`, `intent`, `select` | 3 | 57 k | 6 k | 0,7 k | 6 s |

En total: 4,40 M de tokens y 10 min 25 s. Salieron 66 hallazgos y no se publicó
ninguno. De los 20 que se verificaron, 16 quedaron `unproven`, 4 `refuted` y
ninguno confirmado.

### Por qué gasta tanto

1. **La caché no se comparte entre personas.** `assemble_prompt` abre el sistema
   con la guía de la persona
   ([ADR-0065](../../adr/0065-la-hoja-por-capas.md), decisión 1). El prefijo de dos
   personas diverge en el primer carácter. El contexto del PR, el diff del lote y
   los documentos, unos 13 000 tokens, se pagan sin caché diez veces por lote, una
   por persona. Lo que sí se cachea es el sistema de cada persona consigo misma
   (unos 11 000 tokens por llamada).
2. **La hoja común pesa unos 38 000 caracteres en cada llamada.** En la de
   `maintainability`, el sistema mide 45 995 caracteres:

   | Capa | Caracteres |
   |---|---|
   | Guía (`<persona>`) | 8 135 |
   | `<calibration>` | 483 |
   | `<scope-rules>` (`diff-scope.md`) | 4 956 |
   | `<output-contract>` (con el esquema) | 28 702 |
   | Cola | 1 796 |
   | Protocolo | 1 822 |

   Viaja en las 143 llamadas que respondieron. Parte no sirve en este motor: en
   `<scope-rules>`, «Scope Discovery» y «Remote scope» explican cómo obtener un
   diff que aquí ya llega en el mensaje.
3. **`verify` va de uno en uno.** El nodo recorre los candidatos en un bucle
   (`verify` en `graph/build.py`). Cada candidato son unos 5 turnos, y cada turno
   reenvía lo leído hasta entonces, hasta 70 000 caracteres. El revisor
   (`deepseek-v4-flash-revisor`) razona con `reasoning_effort: medium` y su tope
   de salida sube a 65 536 tokens (`reasoning_min_max_tokens`). Por eso una sola
   llamada sacó 22 990 tokens en 85 s y otra, 10 740 en 40 s.

## No-objetivos

- **Qué personas entran.** Diez de diecisiete entran por reglas baratas («entra
  siempre», «hay ficheros de código»). `security` y `performance` gastaron unos
  290 000 tokens cada una y no dejaron ningún hallazgo. Es terreno de la puerta y
  del orquestador ([077](../077-puerta-y-orquestador/spec.md)), no de esta
  iniciativa.
- **Los 429 del proveedor.** Hubo 58 (el 29 % de las llamadas de `reviewer`). No
  gastan tokens, pero alargan la pared y cuentan como `stream_cuts`. Aquí solo
  importa no empeorarlos (Riesgos).
- **El tope de presupuesto.** `tokens_spent` de las personas suma 3,10 M con
  `budget_total` de 2 M, y solo `adversarial` salió `budget_exhausted`. Es la
  deuda D42 de [`arquitectura.md`](../../arquitectura.md) §7, que no tiene
  iniciativa. Esta iniciativa baja el gasto, pero no arregla el tope.
- **El tamaño del lote.** `llm_batch_max_chars = 20000` tiene sus motivos (021
  R12/R15) y no se toca.
- **El modelo y el motor `claude`.**
- **Que el verificador confirme más.** Que no confirme ningún hallazgo puede ser
  correcto: en el PR 107 había 6 reales entre 65
  ([074](../archivo/074-defectos-del-pr-107/spec.md)). Esta iniciativa cambia
  cuánto cuesta verificar, no el criterio.

## Decisiones

Propuestas. Las dudas que bloquean están en «Preguntas abiertas».

1. **Primero lo común, al final la persona.** El orden de las capas pasa a ser:

   - Sistema: normas, contrato y protocolo. Son iguales para todas las personas
     de la review.
   - Usuario: contexto del PR, material del lote y, al final, la guía de la
     persona, su nombre y su cuaderno.

   Nada antes de la guía depende del rol. Hoy lo único que lo rompe es
   `Reviewer name: {reviewer_name}`, dentro de `<review-context>`: sale de ahí y
   va junto a la guía. Sustituye la decisión 1 de
   [ADR-0065](../../adr/0065-la-hoja-por-capas.md); va en un ADR nuevo.

   Descartado: dejar la guía al final del sistema. El material del lote va después
   y seguiría sin compartirse.
2. **La hoja del motor `llm` pierde lo que no usa.** Con el mismo mecanismo de
   ADR-0065 (decisión 2), con parches anclados del manifiesto. Salen «Scope
   Discovery» y «Remote scope» de `diff-scope.md`. Lo que sobre en
   `<output-contract>` se decide leyendo el tramo (P3).
3. **`verify` en paralelo.** Un dial nuevo, `verifier_max_concurrent` (3 por
   defecto), fija cuántos candidatos se verifican a la vez. Todos siguen bajo
   `llm_max_concurrent_calls`. El resultado se ensambla en el orden de los
   candidatos, no en el de llegada: `verifications`, `merged` y el fingerprint
   no dependen de quién termine antes. El contador propio del verificador
   (`budget:verify:*`) ya reserva de forma atómica, así que admite ramas a la vez.
4. **El razonamiento del verificador, con tope.** Pendiente de P2: bajar el
   esfuerzo, poner un tope por candidato o esperar a medir el paralelo.

## Diseño o contrato

- **`prompt_assembly.assemble_prompt`** devuelve las mismas seis secciones en este
  orden: normas, contrato y protocolo en `system`, y contexto, material y guía en
  `user`. El material deja el cuaderno para después de la guía. La vista de la
  ficha (`POST /api/config/node-prompts/{rol}/preview`) usa la misma lista y
  enseña el orden nuevo sin tocarla.
- **Manifiesto.** Parches nuevos en `_PATCHES` para los tramos de
  `diff-scope.md`, más los de `<output-contract>` que salgan de P3.
  `validate_manifest` los exige una sola vez, como hoy.
- **Fingerprint y grabaciones.** Cambiar el orden y la hoja cambia el fingerprint
  ([ADR-0017](../../adr/0017-replay-determinista-con-fingerprint.md)). Las
  grabaciones del gold set dejan de reproducirse y hay que regrabarlas (P6).
  Paralelizar `verify` no cambia ningún prompt.
- **Dial.** `verifier_max_concurrent` en `settings.py`, `.env.example` y la tabla de
  [`operacion.md`](../../operacion.md) §2.
- **La medida.** Se relanza la review del PR 107 en `2b0ecb4` con los mismos diales
  y se compara su traza de LangSmith con la de partida, nodo a nodo: llamadas,
  entrada, caché, salida y pared.

## Riesgos

- **La guía pesa menos en el mensaje de usuario que en el sistema.** El modelo
  puede seguir peor la lente. Se mide con el gold set y con los hallazgos por
  persona del relanzamiento del PR 107.
- **La caché del proveedor es de mejor esfuerzo.** En la traza, el mismo bucle
  lee 24 000 tokens de caché en un turno y 9 000 en el siguiente. Además, las diez
  personas abren el lote 1 a la vez y ninguna encuentra la caché escrita. El
  ahorro puede quedarse lejos del teórico. Por eso la decisión 1 lleva su propio
  checkpoint: si no baja la entrada sin caché, se revierte antes de seguir.
- **Más presión sobre el proveedor.** `verify` en paralelo puede subir los 429. El
  semáforo `llm_max_concurrent_calls` lo acota, y el relanzamiento los cuenta.
- **Más parches, más fragilidad.** Si un volcado de la skill mueve una frase
  anclada, el worker no arranca (ADR-0065, Consecuencias). Cada parche nuevo
  añade un ancla.

## Criterios de hecho

Umbrales propuestos (P5). Se miden en el relanzamiento del PR 107 frente a la
traza de partida:

- La entrada sin caché de `reviewer` baja al menos un 40 % (de 1,63 M a ≤ 0,98 M).
- La pared de `verify` baja al menos a la mitad (de 7 min 9 s a ≤ 3 min 35 s) con
  los mismos candidatos.
- La hoja común del motor `llm` no lleva «Scope Discovery» ni «Remote scope».
- El gold set regrabado no baja el recall ni sube los descartes frente a la
  grabación de la [059](../archivo/059-capas-del-prompt/spec.md).
- `make ci` en verde, incluido `make docs-check`.

## Preguntas abiertas

1. **¿Se acepta la guía en el mensaje de usuario?** Es la condición para compartir
   el lote entre personas. Si no, la decisión 1 se queda en compartir solo la hoja
   común, que ya se cachea por persona, y el ahorro es pequeño.
2. **Razonamiento del verificador:** ¿`reasoning_effort: low`, un tope de salida
   por candidato o nada hasta medir el paralelo?
3. **¿Qué tramos de `<output-contract>` sobran en el motor `llm`?** Son 28 702
   caracteres, la capa más grande. Se decide leyéndolos, antes del plan.
4. **ADR-0065:** ¿pasa a `Sustituido por` el ADR nuevo, o se anota con fecha que
   su decisión 1 queda sustituida y el resto sigue?
5. **¿Valen los umbrales de «Criterios de hecho»?**
6. **Regrabar el gold set llama al modelo** (`RECORD=1`). ¿Se autoriza al
   implementar?
