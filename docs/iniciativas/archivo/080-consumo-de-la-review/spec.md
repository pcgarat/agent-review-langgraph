Última modificación: 2026-12-22 | Creado: 2026-12-22

# La review gasta menos

> **Estado:** implementada
> **Implementada:** 2026-12-22, PR #119. La hoja por capas en `prompt_assembly.py`
> ([ADR-0076](../../../adr/0076-lo-comun-primero-y-la-guia-al-final.md)), `verify` en
> paralelo en `graph/build.py` (dial `verifier_max_concurrent`) y la medida en
> `scripts/medir_verify.py`. Las cifras están en el [plan](plan.md).

## Objetivo

Bajar lo que cuesta y lo que tarda una review grande del motor `llm` sin perder
recall. Se ataca por tres frentes: que las personas compartan la caché del
proveedor, que la hoja común no lleve lo que este motor no usa y que `verify` no
revise los hallazgos de uno en uno.

### La medida de partida

Es la review del PR 107 del 2026-12-21: head `2b0ecb4`, diff de 148 511 bytes, diez
personas y 8 lotes por persona. Su traza en LangSmith
([079](../079-trazas-en-langsmith/spec.md)) es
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
   ([ADR-0065](../../../adr/0065-la-hoja-por-capas.md), decisión 1). El prefijo de dos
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
  del orquestador ([077](../../077-puerta-y-orquestador/spec.md)), no de esta
  iniciativa.
- **Los 429 del proveedor.** Hubo 58 (el 29 % de las llamadas de `reviewer`). No
  gastan tokens, pero alargan la pared y cuentan como `stream_cuts`. Aquí solo
  importa no empeorarlos (Riesgos).
- **El tope de presupuesto.** `tokens_spent` de las personas suma 3,10 M con
  `budget_total` de 2 M, y solo `adversarial` salió `budget_exhausted`. Es la
  deuda D42 de [`arquitectura.md`](../../../arquitectura.md) §7, que no tiene
  iniciativa. Sus 3,19 M salen de una corrida anterior del mismo PR (11 personas,
  9 lotes), no de la de partida. Esta iniciativa baja el gasto, pero no arregla
  el tope. Tampoco debe empeorarlo: ver «Diseño o contrato», `verify` en paralelo.
- **El tamaño del lote.** `llm_batch_max_chars = 20000` tiene sus motivos (021
  R12/R15) y no se toca.
- **El modelo y el motor `claude`.**
- **Que el verificador confirme más.** Que no confirme ningún hallazgo puede ser
  correcto: en el PR 107 había 6 reales entre 65
  ([074](../074-defectos-del-pr-107/spec.md)). Esta iniciativa cambia
  cuánto cuesta verificar, no el criterio.
- **El razonamiento del verificador.** Sacó 82 k tokens en la traza, y el
  paralelo no los baja. Se decide después de medir el paralelo, en otra
  iniciativa (decidido el 2026-12-22).

## Decisiones

Aprobadas el 2026-12-22, con las respuestas de «Preguntas abiertas».

1. **Primero lo común, al final la persona.** El orden de las capas pasa a ser:

   - Sistema: normas, contrato y protocolo. Son iguales para todas las personas
     de la review.
   - Usuario: contexto del PR, material del lote y, al final, la guía de la
     persona, su nombre y su cuaderno. El cuaderno se queda antes de la guía:
     ver la enmienda del 2026-12-22 en «Diseño o contrato».

   Nada antes de la guía depende del rol. Hoy lo único que lo rompe es
   `Reviewer name: {reviewer_name}`, dentro de `<review-context>`: sale de ahí y
   va junto a la guía. Va en el ADR-0076, y
   [ADR-0065](../../../adr/0065-la-hoja-por-capas.md) pasa a `Sustituido por
   ADR-0076`. El ADR-0076 recoge las capas enteras, con el orden nuevo, para que
   la decisión viva en un solo sitio.

   El orden vale para las personas y `seams`.

   *Enmienda del 2026-12-22, al medir:* los pasos del orquestador (`depth`,
   `intent`, `select`) no siguen este orden y llevan la guía delante del
   sistema. La versión aprobada los incluía. En los dos relanzamientos del
   PR 107, `depth` eligió `focused` y entraron 3 personas en vez de 10. Con el
   estado de la partida, `depth` eligió `focused` 8 de 8 veces con la guía al
   final, y `full` 8 de 8 con la guía delante, tanto con el código de la 080
   como con el anterior. Los tramos de la decisión 2 no influyen. Los pasos no
   comparten prefijo entre ellos, así que no pierden caché.

   Descartado: dejar la guía al final del sistema. El material del lote va después
   y seguiría sin compartirse.

   Descartado: pasar el contexto y el material del lote al sistema, con la guía al
   final del sistema. Comparte la caché igual y la guía no sale del sistema, pero
   sube al canal del sistema lo que escribe el autor del PR (cuerpo y diff), que no
   es de fiar.

   El cuaderno (`notebook`) y lo que `persona_material` añade a `previous_comments`
   y `learnings` también dependen de la persona. Hoy ya van al final del mensaje
   de usuario y siguen ahí, después de la guía.
2. **La hoja del motor `llm` pierde lo que no usa.** Con el mismo mecanismo de
   ADR-0065 (decisión 2), con parches anclados del manifiesto. Salen:

   - De `diff-scope.md`, «Scope Discovery» y «Remote scope»: explican cómo
     obtener un diff que aquí ya llega en el mensaje.
   - De `<output-contract>`, cinco tramos (decidido el 2026-12-22):
     - «Synthesis suppresses anchors…»: describe la síntesis de la skill y dice
       que la confianza 50 se descarta, al revés que la cola.
     - La regla «You are a leaf reviewer inside an already-running
       compound-engineering review workflow…».
     - La regla que manda a `references/action-class-rubric.md`, que este motor
       no sirve.
     - En «Line provenance», la frase de `pr-remote` / `branch-remote`.
     - En el falso positivo «Pre-existing issues», la frase de «PR-comment
       output» y `mode:agent`.

   El resto de `<output-contract>` se queda. El esquema hace falta en el
   prompt, porque la llamada pide `json_object` y no un esquema estructurado. El
   lector de herramientas ofrece `git blame`, así que «Line provenance» se
   aplica.

   El ahorro es pequeño: unos 2 600 caracteres (unos 650 tokens) de un sistema
   que ya se cachea y que, con la decisión 1, pasa a ser común a todas las
   personas. No mueve la entrada sin caché. Lo que justifica los parches de
   `<output-contract>` es quitar una contradicción y órdenes de otro sistema.
3. **`verify` en paralelo.** Un dial nuevo, `verifier_max_concurrent` (3 por
   defecto), fija cuántos candidatos se verifican a la vez. Todos siguen bajo
   `llm_max_concurrent_calls`. El resultado se ensambla en el orden de los
   candidatos, no en el de llegada: `verifications`, `merged` y el fingerprint
   no dependen de quién termine antes. Hoy el verificador no admite ramas a la
   vez: hay que hacer antes lo que cuenta «Diseño o contrato».

## Diseño o contrato

- **`prompt_assembly.assemble_prompt`** devuelve las mismas seis secciones en este
  orden: normas, contrato y protocolo en `system`, y contexto, material y guía en
  `user`. La guía lleva delante `Reviewer name: <rol>`. La vista de la
  ficha (`POST /api/config/node-prompts/{rol}/preview`) usa la misma lista y
  enseña el orden nuevo sin tocarla.

  *Enmienda del 2026-12-22, al escribir el plan:* el cuaderno se queda en el
  material, antes de la guía. El cuaderno y la guía dependen los dos de la
  persona, así que su orden no cambia lo que se comparte. Así el ensamblado
  sigue en seis capas y la guía queda lo último del mensaje, junto a la
  respuesta.
- **El tramo de `<review-context>`.** La línea `Reviewer name: {reviewer_name}`
  se quita con un tramo anclado más del manifiesto.
- **Manifiesto.** Parches nuevos en `_PATCHES` para los tramos de
  `diff-scope.md`, más los cinco de `<output-contract>` de la decisión 2. En
  `diff-scope.md` sale también la última frase de «Evidence Tools», que remite
  a «Remote scope» (enmienda del 2026-12-22: sin ella, la frase apunta a una
  sección que ya no está).
  `validate_manifest` los exige una sola vez, como hoy.
- **Fingerprint y grabaciones.** Cambiar el orden y la hoja cambia el fingerprint
  ([ADR-0017](../../../adr/0017-replay-determinista-con-fingerprint.md)). Las
  grabaciones del gold set dejan de reproducirse y hay que regrabarlas
  (pregunta 6). Paralelizar `verify` no cambia ningún prompt, y la reproducción
  busca cada respuesta por su fingerprint, no por el orden de llegada.
- **`verify` en paralelo: lo que hay que cambiar antes.**
  - *Estado por llamada.* `LlmVerifier` guarda la última llamada en la instancia
    (`last_tokens`, `last_cached`, `last_tool_usage`) y el nodo los lee justo
    después (`verify` en `graph/build.py`). Con ramas a la vez se pisan. Cada
    candidato usa su propia instancia, o `verify` devuelve el uso junto al
    resultado.
  - *Comprobación de saldo.* La reserva de `budget:verify:*` es atómica, pero el
    verificador antes reserva una estimación y la suelta en el acto (073 D2).
    Con ramas a la vez, todas pueden pasar esa comprobación y fallar después en
    la primera reserva del bucle, que cae al turno final sin reserva (D42). La
    comprobación tiene que retener el saldo hasta que el bucle reserve su primer
    turno, o las ramas tienen que repartirse el saldo antes de empezar.
  - *Contexto de la traza.* El trazado se activa por contexto
    ([ADR-0075](../../../adr/0075-trazas-por-contexto-sin-puerto-propio.md)) y un
    hilo nuevo no hereda los `contextvars`. Cada rama corre dentro de una copia
    del contexto del nodo (`contextvars.copy_context().run`). Si no, sus llamadas
    salen sin padre en LangSmith o, con el dial apagado, obedecen a un
    `LANGSMITH_TRACING=true` heredado. Lo cubre un test.
  - *Error transitorio.* Si una rama lanza un error transitorio, el nodo deja de
    lanzar candidatos nuevos, espera a las ramas en curso y relanza, como hoy.
- **Dial.** `verifier_max_concurrent` sigue «Un dial nuevo» de
  [`desarrollo.md`](../../../desarrollo.md) §3: el campo en `Settings` con
  `Dial(...)`, su nombre en `escritorio/src/config/catalog.ts` y en `_CATALOG` de
  `tests/test_panel_config.py`, y la tabla de [`operacion.md`](../../../operacion.md)
  §2. El grafo lo lee de los `Settings` efectivos de la review.
- **La medida.** Se relanza la review del PR 107 en `2b0ecb4` con los mismos diales,
  dos veces, porque la caché del proveedor varía de una corrida a otra. Se compara
  la traza de LangSmith de cada relanzamiento con la de partida, nodo a nodo:
  llamadas, entrada, caché, salida y pared. Para `reviewer` se mira también la
  caché por lote y por persona.
- **La medida de `verify`.** La decisión 1 cambia lo que encuentran las
  personas, así que un relanzamiento no trae los mismos candidatos. `verify` se
  mide aparte: se verifican de nuevo los 20 candidatos de la traza de partida, en
  serie y en paralelo, con el mismo verificador.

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
- **Menos caché en `verify`.** El sistema del verificador es el mismo para todos
  los candidatos. En paralelo, las primeras ramas arrancan antes de que esté
  escrito en la caché, como les pasa a las personas en el lote 1.
- **Más parches, más fragilidad.** Si un volcado de la skill mueve una frase
  anclada, el worker no arranca (ADR-0065, Consecuencias). Cada parche nuevo
  añade un ancla.

## Criterios de hecho

Umbrales aprobados el 2026-12-22. Se miden frente a la traza de partida, como
cuenta «Diseño o contrato»:

- La entrada sin caché de `reviewer` baja al menos un 40 % (de 1,63 M a ≤ 0,98 M)
  en los dos relanzamientos del PR 107.
- La pared de `verify` con los 20 candidatos de partida baja al menos a la mitad
  (de 7 min 9 s a ≤ 3 min 35 s), y sus tokens no suben más de un 10 %.
- Con `verify` en paralelo, `node_tokens.verify` y `cached_tokens.verify` suman lo
  mismo que la traza, y las llamadas del verificador cuelgan del nodo en
  LangSmith.
- La hoja común del motor `llm` no lleva ninguno de los tramos de la decisión 2.
- El gold set regrabado no baja el recall ni sube los descartes frente a la
  grabación de la [059](../059-capas-del-prompt/spec.md).
- `make ci` en verde, incluido `make docs-check`.

**Resultado, 2026-12-22.** Se cumplen todos. Las cifras, en el
[plan](plan.md) («Medida de `verify`» y «Relanzamientos del PR 107»):

- `reviewer` sin caché: 0,76 M (−54 %) y 0,74 M (−55 %) en los relanzamientos
  `medida-080-3` y `-4`. Los dos primeros no cuentan: `depth` eligió `focused`
  por la guía al final del mensaje, y se corrigió (enmienda de D1).
- `verify` con los 20 candidatos de partida: 2 min 46 s, y 802 089 tokens frente
  a 810 404 (−1 %, entrada más salida en los dos lados).
- `node_tokens.verify` y `cached_tokens.verify` coinciden con la traza en los dos
  relanzamientos, y las llamadas del verificador cuelgan del nodo `verify`.
- La hoja sin los tramos de D2: lo fija `tests/test_prompt_assembly.py`.
- Gold set: recall de 12/16 a 15/16 y ningún descarte (GM10, en el plan).
- `make ci` en verde.

## Preguntas abiertas

Resueltas el 2026-12-22:

1. Sí: la guía va al final del mensaje de usuario (decisión 1).
2. Fuera de la 080: pasa a No-objetivos.
3. Salen los cinco tramos de la decisión 2.
4. ADR-0076 nuevo, y ADR-0065 pasa a `Sustituido por ADR-0076`.
5. Los umbrales de «Criterios de hecho» valen tal cual.
6. Autorizado: el gold set se regraba con el motor `llm` cuando llegue la tarea.
