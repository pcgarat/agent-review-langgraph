Última modificación: 2026-12-27 | Creado: 2026-12-24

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
  `invalida` con su motivo. El escritorio elige la
  configuración desde AF39 (2026-12-24): «Qué se mide» en el formulario Medir,
  con `grafo` por defecto; la API aplica la regla de la consola si el cuerpo no
  la trae, y una candidata impone la de su grabación (`config_of_recording`).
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
  *Enmienda del 2026-12-24 (AF7):* el resumen no lleva una marca por hallazgo,
  así que leerlo del texto sería frágil. `publish` delega la selección en
  `graph.build.publication_plan` (pura: política y cupo sobre el estado), y el
  harness la llama sobre el estado final. La cabecera del informe sigue siendo
  `merged`; los tres puntos van en `moments`.
- **La atribución por persona sale del estado.** `findings` y
  `finding_sources` dicen qué persona produjo cada hallazgo antes del merge, y
  `block_personas` quién estuvo en cada bloque. `finding_sources` pierde la
  atribución si dos personas devuelven el mismo id: el id de la clave pasa a
  llevar la persona.
- **Muestra mínima por rol: 5 etiquetas (2026-12-24, AF8).** La spec (D5) no
  fija el mínimo. Un rol que suma menos de 5 etiquetas esperadas en la corrida
  sale `insuficiente` (`harness.MIN_ROLE_LABELS`). Con los siete casos solo
  `correctness` llega (20 tras AF10). El informe por rol va en el JSON de cada caso y en la
  tabla final de la consola. *Con AF11:* la celda lo guarda en su `report`, la
  suma vive en `eval_runs.aggregate_by_role` (la usan el harness y la API) y el
  escritorio no recalcula.
- **Causas por nodo (2026-12-24, AF9).** La etiqueta que `merged` casa y no
  llega a lo que deja pasar la política es del `verificador` si su hallazgo
  salió `refuted`, y de `politica` si no; la que pasa la política y queda fuera
  del cupo, de `cupo`. Las decide `eval_runs.attribute` con las etiquetas que
  casan `kept` y `shown` (`publication_plan`); el detalle es `nodo: id`. El
  banco y el lanzamiento no traen esos puntos y siguen como antes. En los siete
  casos grabados no sale ninguna: lo que se pierde, se pierde en el revisor.
- **Etiquetas de otros roles (2026-12-24, AF10).** Salen de los hallazgos sin
  etiqueta de las grabaciones del grafo, comprobados contra el código. Cambian de
  rol `token-en-bitacora` y `salir-sin-revocar` (`security`) y `agotado-como-ok`
  (`reliability`), y siete trampas (`security` o `reliability`). Entra un defecto
  que faltaba: `cuota-por-diez-mil` en `l-nomina` (`correctness`). Se quedaron
  fuera dos que el oráculo no admite porque caen a menos de 6 líneas de otra
  etiqueta: el estado «cerrada» (`l-despensa/tienda/pedido.py:51`) y
  `caducados` (`tienda/despensa.py:20`). Ningún rol fuera de `correctness` llega
  a 5 etiquetas. Una búsqueda línea a línea de defectos que ninguna persona
  señaló queda para los casos nuevos.
- **Citas al diff (2026-12-24, fuera del todo).** Al preparar AF10 salió que el
  recall 0 de `l-nomina` no era un defecto fuera del diff: con herramientas,
  `_filter_served_evidence` quitaba las citas a líneas del diff que el modelo no
  pidió leer, y L0 tiraba el hallazgo por la cita que quedaba, la del fichero
  llamado. Ahora una cita a una línea de los hunks del diff cuenta como servida.
  `l-despensa` y `l-nomina` se regrabaron el 2026-12-24. El mismo cambio mueve
  las huellas del verificador de los otros cinco casos: hay que regrabarlos
  también.
- **El motivo de `select` no llega a las personas (2026-12-24, AF15).** El
  `Send` de cada persona lleva la petición, el diff y `review_context`; el
  motivo de `skill_roster` no entra. `select` solo cambia dos campos del
  contexto: `llm_peers` (cuántas personas con modelo salen), que reparte el
  tope de herramientas (`_limit_for`) y no está en el texto del prompt, y
  `review_comments`, que vienen del VCS y no varían con el roster. `intent` sí
  llega (`context.intent`), pero el barrido no lo cambia. Así una variante de
  roster reutiliza las llamadas grabadas de las personas sin servir motivos. Lo
  que sí cambia es el tope de cada persona: el barrido parte de la grabación
  completa, que no tiene presupuestos (AF12). Lo fija
  `test_el_motivo_de_select_no_llega_a_las_personas`.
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
  persona, y con más personas el representante puede ser otro. Un test lo deja
  escrito: entre `grafo` y la completa solo cambia ese `id`. *Enmienda del
  2026-12-24 (D17):* el barrido no sirve el verificador por huella ni invalida
  por el `id`; adjunta el veredicto del mismo grupo de merge.
- **`depth` distinto de `full` en el barrido (2026-12-24, AF12; enmienda
  D18).** La completa siempre sigue a `intent` y `select`, y las personas
  reciben la intención en su contexto. Una variante del barrido con `depth`
  `lite` o `focused` sale `invalida`. El barrido de roster corre sobre el
  camino `full`.
- **El barrido reutiliza el grafo en *replay*.** Una variante de roster se sirve
  como respuesta de `select`; una de verificador, como otro
  `verifier_max_findings` u otro umbral sobre los veredictos grabados; una de
  política o de cupo, como otro documento de política u otro `limit` de
  `quota()`. `build_graph` gana un parámetro `publish_quota`, con
  `PUBLISH_QUOTA` como valor por defecto. Una llamada grabada que la variante no
  pide se ignora; una que pide y no está, invalida la variante con su motivo.
  *Enmienda del 2026-12-24 (ola 0):* `run_graph_case` y `evaluate_graph_detail`
  aceptan `publish_quota` (por defecto el de fábrica) y lo pasan a
  `build_graph` y a `publication_plan`. El worker sigue sin pasarlo.
- **Decisiones de la ola 0 (2026-12-24).** Quedan fijadas para no pelear
  `harness.py` entre el barrido y la candidata:
  - Grabación completa: primero solo `s-reembolso`; los otros seis, cuando el
    barrido sepa adjuntar veredictos.
  - Barrido de roster: no se invalida por cambio de `id` del representante y
    no se re-sirve `ReplayLlm` del verificador por huella. Se adjunta el
    `VerificationResult` grabado del mismo grupo de merge (mismas reglas que
    `_merge_groups` / `_merge_key`). Bajar `verifier_max_findings` o el umbral
    solo elige a quién se adjunta; el resto queda `unverified`. Es una
    aproximación respecto de producción, donde se re-verificaría al nuevo
    representante. Sin match o grupo ambiguo, la variante sale `invalida` con
    su motivo. AF20 no depende de esto: verificador en vivo, roster fijo.
  - Rejilla uno a uno, no cartesiano. Ejes: roster, `verifier_max_findings`,
    umbral del verificador, `severity_gate`, `publish_quota` y tope de inline.
    Roster: fábrica, roster entero de la puerta, y dejar fuera o meter una
    persona cada vez.
  - Barrido y examen solo por CLI.
  - ADR nuevo 0081 que amplía el 0071. El texto del ADR es AF37.
  - YAML de candidata: solo las claves que cambian; `guias` (`guide` para
    personas y `depth`/`intent`/`select`; `system` e `instructions` para el
    verificador), `modelos` y diales de `Settings`. Se rechaza un rol
    desconocido, una guía vacía, un fragmento `match` o una ruta de caso. Sin
    `fixer` ni `cli`. El overlay real es AF19.
- **Ganchos del harness (2026-12-24, ola 0).** `run_graph_case` acepta
  `Settings` ya overlayados: el overlay del YAML es AF19. `CaseModels.mixed`
  pone unos roles en vivo y el resto en *replay*; el motor del examen (AF20)
  no entra en `harness.py`. El barrido tampoco: vive en `tests/eval/barrido.py`.
- **Cómo quedan el barrido y la candidata (2026-12-24, AF17–AF19).**
  `make eval-barrido [CASE=]` corre en local, sin contenedor: es *replay* sobre
  `recorded_completa.json`. Un caso sin esa grabación sale `invalida` con
  `sin completa` y no corta el resto. La rejilla es uno a uno. El roster de
  fábrica es el que despacha una corrida con el `select` grabado y `depth`
  `full`; `arch` no se deja fuera: `roster` lo reinserta si la puerta lo
  admite. El orquestador y las personas se sirven por huella; el verificador
  no: `SweepVerifier` adjunta el `VerificationResult` del mismo grupo de merge.
  Sin match o grupo ambiguo, la variante sale `invalida`. `depth` `lite` o
  `focused` también. La tabla da recall/precision/trampas en `merged`,
  `policy` y publicado, llamadas, tokens e inline; debajo, recall único y
  coste por persona de la grabación completa. La candidata es
  `tests/eval/candidatas/<nombre>.yaml` (`guias`, `modelos`, `diales`);
  `apply_candidata` la pone encima de `Settings`. Una guía de `select`
  cambiada altera el prompt: cierra el checkpoint F.
- **Cómo queda el examen (2026-12-24, AF20–AF23).**
  `make eval-examen NODO=… CANDIDATA=… [CASE=] [K=3]` pone ese nodo en vivo y
  reproduce el resto desde `recorded_completa.json`. `depth` se fija a `full`
  para casar la completa. El roster queda el de fábrica salvo en el examen del
  orquestador, donde `select` va en vivo. El verificador, si no es el nodo, se
  adjunta como en el barrido; un hallazgo nuevo queda `unproven`. El ruido de
  cada métrica es `max − min` de las pasadas de fábrica; una diferencia menor
  sale `no concluyente`. `compare()` no cambia. Un rol con menos de 5
  etiquetas sale `muestra insuficiente`. El motor vive en `tests/eval/examen.py`.
- **Correcciones de la revisión de código (2026-12-27).** Lo que cambia respecto
  de las notas anteriores:
  - El puerto del nodo en vivo va en `LivePort`: da su coste aparte y dice si el
    proveedor falló. No basta con la cobertura de la review: si otra persona leyó
    el mismo fichero, sale entera.
  - Una pasada inválida para el caso: no se pagan las que quedan. La consola
    escribe cada caso al terminarlo.
  - `run_graph_case` acepta `wrap_verifier`: el barrido mide con él todos los
    turnos de cada veredicto, no una llamada por veredicto.
  - Los diales de una candidata pasan `panel_config.publishable_value`, la misma
    regla que al publicarlos.
  - La base de «Lanzar reviews completas» es el último *replay* `grafo`
    (`eval_runs.BASELINE_CELL`), no el de `fabrica`, que mide un solo revisor.
  - La medida de los apartados corre con el log y la consola callados.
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
- **Cómo quedan las guías del orquestador (2026-12-24, al cerrar AF24–AF27).**
  Los ficheros `src/agent_review/personas/{depth,intent,select}.md` son, byte a
  byte, la salida de `step_guide` de ese día: las grabaciones
  `recorded_grafo.json` hechas con el código anterior siguen casando, y
  `tests/test_orchestrator_guides.py` fija el sha256 de cada guía y del
  `system` y el `prompt` de cada paso. `step_guide` no se borra: el grafo ya no
  lo llama, pero sirve para comparar la fábrica con la copia de la skill y para
  regenerarla (borrarlo arrastraba el parche del peer y el manifiesto que se
  valida al arrancar). Las guías se leen con `persona_files.orchestrator_guides`
  y no entran en `persona_texts`, para que `0011` no cambie de comportamiento.
  `graph_arguments` pasa las guías de `settings.node_prompts`. El harness
  monta con los `Settings` que recibe: por defecto los de fábrica, y una
  candidata puede inyectar otros ya overlayados (ola 0). El overlay del YAML
  es AF19. Un paso sin guía o con la guía vacía
  usa la de fábrica, en `build_graph`, en `role_body` y en
  `complete_node_prompts`. La migración que completa el dial es la `0028`; si
  otro bloque escribe otra migración antes de fusionar, se renumera la que
  llegue después. El `guide_sha256` de la configuración `grafo` cambia una vez,
  porque el documento de fábrica gana tres roles, aunque lo que llega al modelo
  es lo mismo.

- **El maestro empareja por sitio (2026-12-24, AF33).** `make eval-maestro`
  elige las dos reviews en el historial (`reviews:history`) por `REPO` y `PR`:
  sin `COMMIT`, la `claude` más reciente que tenga una `llm` del mismo commit;
  `--claude` y `--llm` fijan una `review_key`. El historial no guarda los
  hallazgos, así que se leen del último checkpoint del hilo (o de su
  `:partial`): `merged` sin los `drop` de la política. No se descuenta el cupo
  ni el tope de inline, y en el motor `claude` no se mira qué eligió publicar
  la persona: la pista la confirma una persona igualmente. Dos hallazgos son
  pareja si están en el mismo fichero a `BLOCK_MAX_DISTANCE` líneas o menos, o
  dicen el mismo título (081 D1). El texto no decide la pareja, porque los dos
  motores redactan distinto, pero ordena las candidatas de un mismo sitio, uno a
  uno. No se reutiliza el matcher del harness: casa hallazgos con etiquetas por
  fragmentos, y aquí no hay etiquetas. Como Postgres no publica puerto, la orden
  corre en un contenedor de un solo uso de `eval-worker`, como
  `make eval-promover`. La lógica vive en `src/agent_review/maestro.py` y el
  script solo traduce argumentos.

- **El almacén de los apartados es la frontera (2026-12-24, AF28).** La
  migración `0029` crea `eval_heldout_cases`, una fila por nombre y versión
  con el caso entero en `content` (cada fichero en texto, o en base64 si no
  es UTF-8). `src/agent_review/eval_heldout.py` solo ofrece tres métodos:
  `add`, `list`, que nunca selecciona `content` y da nombre, versión,
  ficheros, tamaño y fechas, y `materialize`, que escribe la última versión
  de cada caso en un directorio vacío fuera del repo y devuelve rutas, no
  contenido. Esa es la puerta de AF30. Cargar el mismo nombre siempre sube la
  versión, aunque el contenido no cambie: es lo conservador y lo que pide la
  tarea. Un caso que se llama como uno del gold set, o trae su mismo
  `diff.patch`, se rechaza, porque está en el historial de git (D11). También
  se rechazan los enlaces, porque podrían traer un fichero del repo, y los
  casos de más de 8 MB.
- **`make eval-apartar` comprueba el origen en el anfitrión (2026-12-24,
  AF29).** Dentro del contenedor el repo es `/app` y no se sabe dónde está el
  del anfitrión, así que el Makefile rechaza, antes de lanzar nada, un `CASO`
  dentro del árbol de trabajo o del repo principal (`git rev-parse
  --git-common-dir`: los worktrees viven dentro de él). `read_case_dir` repite
  la comprobación con el repo que ve (`/app` en la imagen) y con el gold set.
  El nombre del apartado es el `case` de `labels.yaml`, no el del directorio,
  y la orden no tiene `NOMBRE=`: así el caso se materializa con el mismo nombre
  que el harness carga. La orden solo imprime nombre, versión, ficheros y
  tamaño; los motivos de rechazo sí pueden citar el caso, porque los lee la
  persona que lo escribió.
- **Qué deniega `.claude/settings.json` (2026-12-24, AF31).** `.claude/*`
  estaba ignorado; `.gitignore` gana la excepción del fichero, que solo lleva
  `permissions.deny`. Se deniega por texto de la orden, que es lo que ve
  Claude Code: el nombre de la tabla, los volcados de la base, las clases y el
  módulo del almacén importados desde la consola, y además la carga
  (`make eval-apartar`, `eval.py apartar`), aunque no lea la tabla, porque
  cargar apartados es de una persona (AF32) y obliga a abrir el caso. No se
  deniega el nombre corto `eval_heldout` ni `psql` entero: bloquearía
  `pytest tests/test_eval_heldout.py`, los commits del propio código y el
  diagnóstico de otras tablas. `tests/test_claude_settings.py` fija qué
  órdenes se deniegan y cuáles no, con `fnmatch` como aproximación del
  matcher de Claude Code.
- **La medida de los apartados no nombra casos (2026-12-24, AF30).**
  `make eval-apartados` materializa fuera del repo, mide el grafo en *replay*
  y escribe dos líneas de agregados (vistos y apartados) y el veredicto, el
  peor de los dos (D7). Un caso sin grabación o con huella rota cuenta como
  no medible, sin decir cuál. Las compuertas son las de `banco.gate_hits`:
  un P0 perdido, un señuelo o un P0/P1 falso sin anotar tumba el veredicto
  sin nombrar el caso.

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
