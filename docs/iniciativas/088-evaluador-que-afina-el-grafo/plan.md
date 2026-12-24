Última modificación: 2026-12-24 | Creado: 2026-12-24

# Plan: el evaluador afina el grafo entero

## Overview

Nueve bloques. Los cuatro primeros construyen la medida: el harness monta el
grafo de producción (A), el informe se parte por rol y por nodo (B), se graba
todo lo que el grafo podría hacer (C) y se prueba sin coste lo que no necesita
modelo (D). Después vienen los exámenes en vivo con el ruido medido (E), las
guías del orquestador como documentos (F), los casos apartados (G) y el maestro
(H). La skill del analista (I) se escribe cuando la medida existe, y el bloque J
cierra con documentos y un PR real del analista. El orden de las tareas está
en el [todo](todo.md); el qué y el porqué, en la [spec](spec.md).

## Decisiones de implementación

- **Una sola fábrica del grafo para el worker y el harness.** Hoy
  `harness.run_case` llama a `build_graph` a mano: un solo `LlmReviewer`
  llamado `correctness`, sin orquestador ni `seams`, y un verificador sin los
  textos del dial, con 8 llamadas de herramienta (80 en producción) y
  `verifier_max_findings` 5 (20 en producción). Se extrae de
  `worker/main.py` (`build_runtime`, `build_reviewers`, `build_verifier`) una
  función que arma los argumentos de `build_graph` a partir de `Settings`, el
  registro y unos puertos inyectados. El worker la usa con sus puertos y el
  harness con los de grabación o *replay*. El worker no cambia de
  comportamiento: sus tests lo fijan antes de mover nada.
- **Dos configuraciones de la medida (2026-12-24, al empezar AF3).** `make eval`
  mide por defecto el grafo de producción (`grafo`) y lo graba en
  `recorded_grafo.json`. La medida de hoy queda como configuración `correctness`,
  con `TOOLS`/`VERIFIER` y sus ficheros de siempre (`recorded.json`,
  `recorded_tools.json`), así que las grabaciones anteriores siguen valiendo para
  ella. La grabación declara su configuración; usada con la otra, la medida sale
  `invalida` con su motivo. El escritorio sigue pidiendo `correctness` hasta que
  pueda elegir (AF39).
- **Un envoltorio por rol.** `ModelRegistry` cachea los puertos por modelo y el
  puerto no sabe su rol. El harness envuelve cada puerto que entrega con
  `RecordingLlm` o `ReplayLlm` con su rol: `orchestrator` (con `depth`,
  `intent` y `select` como paso), cada persona, `seams` y `verifier`.
  `ReplayLlm` deja de filtrar por un único rol y sirve cada llamada por su rol y
  su fingerprint.
- **Tres puntos de medida.** El matcher puntúa `merged` (lo que encontró el
  grafo), las decisiones de `policy` y lo publicado. Lo publicado no se guarda
  en el estado (`published` es un bool): el harness lo lee de `CaseVcs`
  (inline y comentario), y el barrido lo recalcula con `ranking.quota()`.
- **La atribución por persona sale del estado.** `findings` y
  `finding_sources` dicen qué persona produjo cada hallazgo antes del merge, y
  `block_personas` quién estuvo en cada bloque. `finding_sources` pierde la
  atribución si dos personas devuelven el mismo id: el id de la clave pasa a
  llevar la persona.
- **Una candidata es un fichero en la rama.** Las guías de fábrica de las
  personas salen de la copia de la skill (`image/claude/skills/**`), que no se
  edita. Por eso el analista no edita guías en su sitio: escribe una
  configuración candidata en `tests/eval/candidatas/<nombre>.yaml` con las
  guías y los diales que cambia, y el banco la aplica encima de la fábrica.
  Llevarla a producción lo hace una persona al publicar el dial
  `node_prompts` o la política. Un cambio de código va en el mismo PR.
- **La grabación completa es un modo del harness, no del producto.** En ese
  modo, el harness entrega a `select` un roster con todas las personas que la
  puerta admite, quita el tope y el filtro de severidad del verificador y
  quita los presupuestos. El grafo de producción no gana ningún modo nuevo.
- **Cómo es el modo completa (2026-12-24, al cerrar AF12–AF14).** Sin tocar
  `build_graph`: el harness envuelve al orquestador (`CompleteOrchestrator`), que
  graba la respuesta real de `depth` y `select` y le da al grafo `depth` `full`
  y un `select` que propone todas las personas; `roster` deja las que admite la
  puerta, más `correctness` y las que dependen de su dato si lo hay. El paso se
  reconoce por el contrato de salida que lleva el prompt
  (`orchestrator._CONTRACTS`). El verificador va sin presupuesto, con
  `verifier_max_findings` sin tope y con una vista de la política
  (`VerifyAllPolicy`) que pone P0–P3 en el umbral sin cambiar lo que decide.
  **El presupuesto de las personas no se quita**, en contra de lo que decía
  este plan: entra en la nota de `select` y en el reparto de `auto`, así que
  cambiarlo movería esas llamadas respecto de `grafo`. A cambio, una completa
  en la que una persona lo agota, o que deja un candidato sin verificar, no
  vale (`IncompleteMeasurement`). Con el presupuesto de fábrica (2 000 000) no
  pasa en ningún caso de hoy.
- **`make eval-completa` corre en un `eval-worker` (2026-12-24, AF13).** La
  candidata vive en Postgres, que no publica puerto: la orden va como
  `eval-promover`, con `src` y `scripts` del árbol de trabajo encima de la
  imagen. El aviso de llamadas sale de un ensayo del grafo completa con un
  modelo que no encuentra nada: puerta, lotes y personas de verdad, una llamada
  por lote. Es «al menos»: no cuenta turnos de herramientas ni el verificador,
  que va sin tope. Una guardia (`test_eval_completa`) fija las huellas de
  `grafo` y `correctness` sobre `s-reembolso`: el modo no cambia lo que esas
  configuraciones mandan al modelo.
- **El `id` que ve el verificador depende del roster (2026-12-24, AF14).** El
  veredicto de un hallazgo no depende de qué otros se verifican ni del orden:
  una llamada por hallazgo, en serie, sin los demás en el prompt (test). Pero el
  prompt lleva el `id` del hallazgo representante del merge, que lleva la
  persona, y con más personas el representante puede ser otro. El barrido de
  roster (AF15–AF17) no podrá servir por huella el veredicto grabado en la
  completa cuando cambie el representante: tendrá que casarlo por hallazgo
  (fichero, línea y título) o tratarlo como llamada que falta. Un test lo deja
  escrito: entre `grafo` y la completa solo cambia ese `id`.
- **`depth` distinto de `full` en el barrido (2026-12-24, AF12).** La completa
  siempre sigue a `intent` y `select`, y las personas reciben la intención en su
  contexto. Una variante del barrido con `depth` `lite` o `focused` necesitaría
  las llamadas de las personas sin intención, que la completa no tiene: saldrá
  `invalida` por llamada que falta, salvo que D lo resuelva.
- **El barrido reutiliza el grafo en *replay*.** Una variante de roster se sirve
  como respuesta de `select`; una de verificador, como otro
  `verifier_max_findings` u otro umbral sobre los veredictos grabados; una de
  política o de cupo, como otro documento de política u otro `limit` de
  `quota()`. `build_graph` gana un parámetro `publish_quota`, con
  `PUBLISH_QUOTA` como valor por defecto. Una llamada grabada que la variante no
  pide se ignora; una que pide y no está, invalida la variante con su motivo.
- **El ruido sale de la fábrica.** Un examen en vivo corre *k* veces la fábrica
  y *k* la candidata sobre los mismos casos. El umbral de cada métrica es la
  diferencia más grande entre dos pasadas de la fábrica. `compare()` no cambia:
  el veredicto con ruido es una capa encima.
- **Los casos apartados se miden en un contenedor de un solo uso.**
  `make eval-apartados` lanza `eval-worker` con el árbol de trabajo montado en
  solo lectura, como `make eval-promover`, lee los casos de Postgres y escribe
  solo cifras agregadas y el veredicto. Así mide el código de la rama, no el de
  la imagen.
- **Las guías del orquestador entran en `node_prompts`.** `depth`, `intent` y
  `select` pasan a `DOCUMENT_ROLES` con una clave `guide`, cuya fábrica es el
  extracto de `orchestrator.step_guide`. `build_graph` recibe las guías y
  `_ask` deja de leer el disco. `_CONTRACTS` sigue en el código. El escritorio
  no gana editor: como el verificador, se editan en el JSON del dial.

## Orden y dependencias

```mermaid
flowchart LR
  A[A · harness = grafo de producción] --> B[B · informe por rol y causas]
  A --> C[C · grabación completa]
  A --> F[F · guías del orquestador]
  A --> H[H · maestro]
  C --> D[D · barrido sin coste]
  B --> D
  B --> E[E · exámenes y ruido]
  C --> E
  E --> G[G · casos apartados]
  D --> I[I · skill afinar-grafo]
  E --> I
  F --> I
  G --> I
  H --> I
  I --> J[J · documentos y PR real]
```

A va primero: todo lo demás mide sobre el grafo de producción. F y H solo
dependen de A y pueden ir en paralelo con el resto. La skill (I) se escribe
cuando todas sus órdenes existen, y J cierra con un PR real del analista.

## Checkpoints

- **A.** `make eval` en *replay* corre los siete casos con el grafo de
  producción y las grabaciones regrabadas. Una grabación anterior sale
  `invalida` con su motivo. Los tests del worker siguen en verde sin cambiar.
- **B.** Una corrida da recall, precision y trampas por rol y para la review
  entera, en los tres puntos de medida, con su coste. Cada etiqueta tiene su
  causa, incluidas `verificador`, `politica` y `cupo`, y el escritorio las
  enseña.
- **C.** `make eval-completa` graba un caso con todas las personas admitidas y
  el verificador sobre todos los candidatos, avisa antes de las llamadas y deja
  una candidata promovible.
- **D.** `make eval-barrido` da, sin red, la tabla de variantes de roster,
  verificador, política, cupo e inline, y el recall único y el coste de cada
  persona.
- **E.** El examen del verificador mide una guía candidata en vivo, con el
  resto en *replay*, y da su veredicto con el ruido de *k* pasadas.
- **F.** Las guías de `depth`, `intent` y `select` están en `node_prompts`, el
  worker las usa y una candidata con una de ellas cambiada se mide.
- **G.** Un caso apartado cargado en Postgres se mide desde la rama y la salida
  solo tiene cifras agregadas.
- **H.** Dos reviews del mismo PR y commit, una `claude` y una `llm`, dan su
  lista de pistas.
- **I.** La skill lleva a Claude Code desde una corrida hasta un PR con el
  informe.
- **J.** `make ci` en verde, documentos al día y un PR real del analista sobre
  un nodo que no es `correctness`.

## Riesgos

- **Mover la fábrica del worker.** Es código de producción. Se fija con tests
  del worker antes de moverlo, y el bloque A no cambia ningún valor por
  defecto.
- **El roster de `select` puede llegar al prompt de las personas.** Si el
  motivo de `select` entra en el prompt de una persona, una variante de roster
  cambia su fingerprint y el barrido no puede reutilizar la llamada. Se
  comprueba al empezar D; si pasa, la variante sirve los motivos grabados.
- **El verificador por hallazgo.** El barrido supone que el veredicto de un
  hallazgo no depende de qué otros se verificaron. Con
  `verifier_max_concurrent=1` y llamadas por hallazgo debería cumplirse; un
  test lo comprueba en C.
- **Regrabar cuesta.** El bloque A invalida las siete grabaciones de hoy, y la
  grabación completa de C es la más cara. Cada orden avisa antes del número de
  llamadas.
- **Pocas etiquetas por rol.** Hasta que el maestro (H) y los casos nuevos
  hagan crecer el gold set, casi todos los roles saldrán `muestra
  insuficiente`. La medida existe antes que los datos.
