Última modificación: 2026-12-31 | Creado: 2026-10-11

# Desarrollo

Cómo trabajar en el repo y cómo extenderlo sin romper los invariantes. Antes de
tocar nada, lee [`CONTEXT.md`](../CONTEXT.md) y los ADR de la zona que vas a cambiar.

---

## 1. Puesta en marcha

```bash
make help        # lista todos los atajos, agrupados
make install     # uv sync --extra dev (Python 3.12; el CI fija UV_FROZEN=true)
make ci          # ruff check + ruff format --check + mypy (strict) + pytest + docs-check (+ escritorio-ci)
```

`make ci` ejecuta lo mismo y en el mismo orden que `.github/workflows/ci.yml`. Los
tests `live` (contra Bitbucket real) quedan excluidos por defecto (`-m 'not live'`);
`make test-live` los pide en positivo (red y credenciales reales). El escritorio
entra como `escritorio-ci` cuando existe `escritorio/`: instala si falta
`node_modules` y corre tipos, tests y build.

El `Makefile` es el índice de tareas del repo, no solo de calidad. `make help`
enseña las seis del día a día (`up`, `down`, `status`, `logs`, `test`, `ci`,
marcadas con `##!`); `make help-all`, todas (incluida `test-fast`). Además de
`make ci`:

```bash
make test T=tests/test_web.py     # acota la suite a una ruta o a -k
make test-fast                    # la misma suite en 4 procesos (~11 s, N= para cambiarlo)
make fix                          # arregla lint y formato
make env                          # materializa .env desde secrets/dev.env (0600, atomico)
make env-edit                     # edita el fichero cifrado (descifra, $EDITOR, recifra)
make env-check                    # invariantes de los ficheros de entorno (sin llave)
make env-reencrypt                # recifra tras ampliar `encrypted_regex` de .sops.yaml
make up                           # el sistema entero; prueba y pide las credenciales (037)
make down                         # lo para, perfil stack incluido, sin borrar datos
make reset                        # borra las reviews y conserva la configuración
make logs S=api                   # sigue los logs de un servicio (por defecto worker)
make smoke PR=417                 # smoke Nivel 2 real contra un PR (docs/operacion.md §6)
make status                       # contenedores, URLs y prueba de credenciales
make escritorio-install           # npm ci del escritorio (una vez; `ci` lo hace si falta)
```

### La suite de tests no tarda: espera

`pytest` arranca con `DATABASE_URL=""` (`tests/conftest.py`), el modo «sin
Postgres» que ya prevé el código. Sin eso manda el default de `Settings`
(`...@localhost:5432`), y cada `with TestClient(app)` paga el `timeout=5` del pool
antes de caer a memoria: la suite pasa de ~25 s a ~240 s sin un solo test más.
Apuntar la URL a un puerto cerrado **no** sirve, sigue agotando el timeout. Redis
no se toca: su conexión es perezosa y vaciarlo desmonta la bandeja.

Con la espera fuera, lo que queda se reparte: `make ci` corre los tests con
`test-fast` (4 procesos, ~11 s; `auto` en 16 núcleos no mejora). Sin `-n` el reloj
lo marcan los timeouts, no la CPU. El workflow de GitHub sigue con `pytest` a
secas: allí sobra reloj y el reparto solo añadiría una variable.

`tests/conftest.py` aísla la suite del host: desactiva el `.env` en `Settings` y
borra del proceso las variables que el modelo conoce. Los tests parten siempre de los
valores por defecto. Añadir un campo a `Settings` no obliga a tocar el `conftest`.

### Evaluación de la review (gold set)

El corpus está en `tests/eval/gold/` ([ADR-0066](adr/0066-gold-set-sintetico.md),
[ADR-0069](adr/0069-el-fichero-que-el-diff-no-toca.md),
[064](iniciativas/archivo/064-gold-set-sintetico/spec.md)). Siete casos sintéticos, no una
copia de este repo. Cada uno trae `labels.yaml`, `diff.patch` y los árboles
`fixtures/base` y `fixtures/head`. Los cinco de la hoja (059, 2026-12-08) y el de
la forma del PR 107 (070) tienen `recorded.json` del 2026-12-12
([068](iniciativas/archivo/068-el-defecto-anclado-es-hallazgo/spec.md),
[ADR-0070](adr/0070-el-defecto-anclado-es-hallazgo.md),
[ADR-0073](adr/0073-el-defecto-anclado-y-el-supuesto.md)). `make eval CONFIG=correctness`
reproduce esa grabación. `l-nomina` sigue sin grabación: se imprime el oráculo y
no hay recall.

La medida tiene tres configuraciones
([088](iniciativas/archivo/088-evaluador-que-afina-el-grafo/spec.md)):

- **`grafo`**, la de `make eval` sin más: el grafo de producción con los diales
  de fábrica. Orquestador (`depth`, `intent`, `select`), todas las personas con
  modelo y herramientas según `review_tools_roles`, `seams` si tiene modelo, el
  verificador con los textos del dial y la política bajo el techo `report`. Lo
  monta `review_assembly`, lo mismo que el worker, con el VCS y los fixtures del
  caso y presupuestos en memoria (`harness.run_graph_case`). El lector del caso
  niega lo que niega el del worker: el `context_denylist` del perfil. Cada rol
  tiene su puerto (`harness.CaseModels`) y la grabación guarda quién hizo cada
  llamada. El grafo corre en serie (`max_concurrency=1` y un verificador a la
  vez): las personas comparten presupuesto y reserva la primera que llega, así
  que en paralelo cuál se queda sin él dependería de los hilos y el *replay* no
  reproduciría la grabación. La atribución toma de la corrida las personas que
  entraron (`skill_roster` o, sin orquestador, la puerta), las declinadas y si
  alguna lee ficheros. Los diales de la medida son los de fábrica en cualquier
  máquina: un dial no se lee del entorno ni del `.env`.
  Graba en `recorded_grafo.json`, que tienen los siete casos (regrabados el
  2026-12-24 tras D47). Un caso sin `fixtures/head` no se mide con esta
  configuración.
  Grabar el grafo con la clave del stack, y no con la del `.env` local, es
  correr `scripts/eval.py record` en un contenedor de un solo uso de
  `eval-worker` con `tests/eval` montado con escritura, como `make eval-promover`.
- **`correctness`**, la medida de siempre: un revisor, sin orquestador ni
  `seams`, con `TOOLS` y `VERIFIER` como interruptores. Lee `recorded.json` o
  `recorded_tools.json`. `TOOLS=1` y `VERIFIER=1` la eligen solos, también con
  `LIVE=1`.
- **`completa`**, la grabación completa: el grafo de `grafo` en un modo del
  harness (`run_graph_case(completa=True)`), no del producto. El orquestador va
  envuelto en `CompleteOrchestrator`: se graba la respuesta real de `depth` y de
  `select`, pero el grafo sigue con `depth` `full` y con `select` proponiendo
  todas las personas, que `roster` recorta a las que admite la puerta. El
  verificador juzga todos los candidatos no grounded: sin presupuesto, sin tope
  (`COMPLETA_SIN_TOPE`) y con todas las severidades en el umbral
  (`VerifyAllPolicy`; la política decide igual). El presupuesto de las personas
  se queda, porque entra en la nota de `select`: si una lo agota, o queda un
  candidato sin verificar, la grabación no vale. Las personas reciben los mismos
  prompts que en `grafo`. Graba en `recorded_completa.json` con
  `make eval-completa`, que deja una candidata. El veredicto de un hallazgo no
  depende de qué otros se verificaron, pero su `id` lleva la persona que
  representa al grupo en el merge, y con otro roster puede ser otra.
  `make eval-barrido` mide, sin red, las variantes de roster, verificador,
  política, cupo e inline sobre esa grabación (`tests/eval/barrido.py`). El
  verificador no se re-sirve por huella: se adjunta el veredicto del mismo
  grupo de merge. Un caso sin `recorded_completa.json` sale inválido con
  `sin completa`. La candidata de configuración vive en
  `tests/eval/candidatas/` y se aplica encima de la fábrica.
  `make eval-examen NODO=… CANDIDATA=…` pone un nodo en vivo, reproduce el
  resto desde la completa y da el veredicto con el ruido de *k* pasadas
  (`tests/eval/examen.py`). `compare()` no entra en ese veredicto.

La grabación declara su configuración (`config`; sin la clave es `correctness`).
Usada con la otra, la medida sale inválida con el motivo antes de la primera
llamada. Medir en vivo o grabar el grafo avisa antes del mínimo de llamadas; la
completa lo calcula con un ensayo del grafo sin modelo (puerta, lotes y personas
de verdad, una llamada por lote) y avisa de que el verificador va aparte, sin
tope.
Una grabación que deja lotes sin revisar (el proveedor rechazó la llamada, un
error de parseo) no se guarda, ni en fichero ni como candidata: la consola sale 2.

`l-despensa` es el caso de la forma del 107: `auto` con `batch_max_chars: 1700` lo
parte en tres lotes, el llamador (`tienda/pedido.py`) y el llamado
(`tienda/despensa.py`) caen en lotes distintos, y su `labels.yaml` trae un bloque
`pr:` con `title` y `description`. `CaseVcs.get_pull_request` los devuelve, así que
la intención y el `pr-context` de las personas leen lo que declara el autor. El
caso guarda además `recorded_referencia.json`, grabado con la cola de antes de la
070: la comparación entre las dos medidas es lo que dice si la cola nueva pierde
un defecto real ([070](iniciativas/archivo/070-admision-sin-adivinar/spec.md) D7).

No hay `recorded_tools.json` ni `expected_report.json`. La medida anterior del
PR #3 se retiró.

`l-nomina` no cabe en un lote (`llm_batch_max_chars`, 20 000). Con el dial en
`entero` el revisor lo parte en lotes; con `auto`, `prepare_auto` arma grupos.
Varios defectos y varias trampas son `ajeno`: el otro dato está en un fichero
idéntico en `base` y en `head`, así que el diff no lo trae. Sin herramientas de
lectura ese fichero no se ve.

```bash
make eval                  # replay del grafo de producción (recorded_grafo.json)
make eval CONFIG=correctness  # replay de un revisor (grabación del 2026-12-12)
make eval STRICT=1         # sale 1 si una compuerta falla (P0, trampa, lote); 2 si hay medida inválida
make eval TOOLS=1          # con herramientas, cuando el caso ya tenga grabación
make eval VERIFIER=1       # además el verificador L2 (implica TOOLS)
make eval LIVE=1           # corrida real, sin grabar (marca live, fuera de CI)
make eval LIVE=1 TOOLS=1   # corrida real de correctness con herramientas, no del grafo
make eval RECORD=1         # graba recorded_grafo.json de cada caso contra el modelo real
make eval RECORD=1 CONFIG=correctness  # graba recorded.json
make eval RECORD=1 TOOLS=1 # graba la variante con herramientas (recorded_tools.json)
make eval-banco            # fábrica y auto; auto no lee recorded.json
make eval-buscar           # sale con error y no llama al proveedor
make eval-promover CANDIDATA=gr-…  # con el stack en marcha: escribe en su caso una candidata (sin commit)
make eval-maestro REPO=… PR=…      # con el stack en marcha: pistas de una review claude frente a una llm
make eval-completa CASE=s-reembolso  # con el stack en marcha: grabación completa en vivo, deja una candidata
make eval-barrido CASE=s-reembolso   # replay sin red sobre recorded_completa.json; tabla de variantes
make eval-examen NODO=verifier CANDIDATA=<nombre> CASE=s-reembolso  # un nodo en vivo; k pasadas
make eval-apartar CASO=<dir>      # con el stack en marcha: guarda en Postgres un caso apartado de fuera del repo
make eval-apartados              # con el stack en marcha: mide vistos y apartados; solo agregados
uv run --extra dev python scripts/eval.py report --case tests/eval/gold/s-reembolso
```

`make eval CONFIG=correctness` es la guardia de la configuración de fábrica
([067](iniciativas/archivo/067-banco-del-gold-set/spec.md)): `entero`, lote de 20 000,
sin herramientas, solo `correctness`. Escribe el informe en la salida estándar
y las compuertas en la de error. Sale 0 aunque falte un P0 o se publique una
trampa: la compuerta no cambia el código de salida. `STRICT=1` sí. Un caso
con medida inválida (la huella rota, un lote sin revisar) no corta la medida:
sale su línea «medida invalida» en la de error, se mide el caso siguiente y,
al final, se guarda una sola corrida con todas las filas y sale 2
([085](iniciativas/archivo/085-corrida-sin-equivocos/spec.md)). Con varios casos rotos
hay una línea por caso. La
regrabación del 2026-12-12 acierta 12 de 13. Entra `token-en-bitacora` (el
modelo lo publica como P1; la etiqueta sigue en P0).
`transferencia-no-rastreada` se publica anclado en `politica.py:5` y el matcher
no lo cuenta: el ancla del oráculo sigue en `transferencia.py:30`
([ADR-0025](adr/0025-matcher-del-gold-set-mide-el-defecto.md)). Esa corrida
publica dos trampas ya etiquetadas, `faltantes-por-linea` y `csrf-predecible`.
`make ci` no lleva
`STRICT` ni `eval-banco` ni `eval-buscar`.

`make eval-banco` cruza cada caso con la fábrica y con `auto`, las dos de la
configuración `correctness`. Antes de las
celdas imprime el documento de cada configuración, con el hash de la guía de
`correctness`. La grabación de `auto` sería `recorded-auto.json`; no existe, y
la celda es medida inválida, no el recall de `recorded.json`. Con el lote de
fábrica los cinco casos de la hoja no parten: `grupos=0` y el camino es
«mismo camino». `l-nomina` sí arma grupos. La fábrica, cuando tiene informe,
sale con veredicto `base`. Otra configuración solo trae `mejora`, `empeora` o
`no concluyente` si las dos tienen informe: `compare()` contra la fábrica. Sin
informe no hay veredicto. Un hash de guía que no es el de la hoja actual deja
la celda inválida y no abre la grabación. `make eval-buscar` no llama al
proveedor: sin `LLM_API_KEY` lo dice, y con ella tampoco, porque no hay un
número de repeticiones con el que quedarse un ganador.

El escritorio también puede lanzar el conjunto
([063](iniciativas/archivo/063-goldset-en-el-escritorio/spec.md),
[ADR-0064](adr/0064-goldset-en-el-escritorio.md)). Cada caso entra en la cola como
una review del motor `llm`, con el diff y los árboles del directorio, y se abre
con la misma ficha que el resto. No publica, no avisa y no propone arreglos.
El clic abre una corrida `muestra`: al terminar, el worker puntúa `merged` y
la conclusión de esa corrida sigue siendo `muestra`
([069](iniciativas/archivo/069-corridas-del-gold-set/spec.md),
[ADR-0071](adr/0071-corridas-del-gold-set.md)). `make eval` y `make eval-banco`
guardan la suya si Postgres responde. Si no, el código de salida no cambia.
`LIVE=1` y `RECORD=1` también guardan la suya (modo `live`); la guardia no la
toma como base.

Lo que hace `make eval` también se puede pedir desde el escritorio, en el panel
**Gold set** ([083](iniciativas/archivo/083-gold-set-desde-el-escritorio/spec.md),
[ADR-0078](adr/0078-el-gold-set-se-opera-desde-el-escritorio.md)).
`scripts/eval.py` solo traduce argumentos a un `EvalRequest`, y
`agent_review.eval_jobs.run_eval()` es el único que mide. La consola lo llama
directamente. El escritorio pasa por `POST /api/eval/jobs` y el `eval-worker`.
Desde el escritorio, regrabar no escribe `recorded*.json`: deja una candidata en
Postgres, que se puede usar en un *replay*. El botón **Hacerla oficial** la
escribe y commitea ese fichero; `make eval-promover` escribe y no commitea
([ADR-0082](adr/0082-hacer-oficial-desde-el-escritorio.md)). Hacerla oficial mide
antes: `eval_jobs.measure_recording()` reproduce la candidata en su caso y, si
la medida es inválida (huella cambiada, lote sin cubrir), se niega sin escribir;
una que solo suspende una compuerta sí entra
([ADR-0086](adr/0086-solo-se-hace-oficial-lo-medible.md)). El CI reproduce todas
las oficiales con `test_toda_grabacion_oficial_se_puede_medir`, que falla y nombra
el caso, el fichero y el motivo: un cambio de prompt que las invalide obliga a
regrabar antes de mergear (D9). Un cambio en la
forma de medir va en `eval_jobs.py`, no en el script.

Las variables sustituyen a los antiguos `eval-tools`, `eval-live`, `eval-record`… (037
D12); las iniciativas cerradas los citan con ese nombre.

`make eval RECORD=1` es el **único** camino de la consola que escribe
grabaciones en el caso. Una candidata del escritorio entra al hacerla oficial
(el botón, o `make eval-promover`). Un cambio que
altera lo que recibe el modelo invalida el fingerprint y el *replay* aborta en
vez de medir el pasado
([ADR-0017](adr/0017-replay-determinista-con-fingerprint.md)). El verificador y
el orquestador no tragan esa huella: si lo hicieran, el *replay* puntuaría otra
review. La CLI pasa la
guía de fábrica de `correctness`, la misma que monta el worker sin un dial
publicado. El harness vive en `tests/eval/harness.py` (sin paquete); el barrido
en `tests/eval/barrido.py`, el examen en `tests/eval/examen.py` y la candidata
en `tests/eval/candidata.py`; el núcleo que lo
corre, en `src/agent_review/eval_jobs.py`; la CLI, en `scripts/eval.py`.

Una grabación guarda `order`: la lista de llamadas en el orden en que ocurrieron,
con `seq`, `call_id`, `batch_index` y `turn`, y `calls` como índice por *fingerprint*.
El *replay* consume una llamada por vez, así que dos turnos con el mismo *prompt* no
se confunden. Una grabación anterior a ese formato (sin `order`) sigue sirviendo para
*replay* por *fingerprint*, pero `Recording.measurable_by_batch` es `False`: no se le
inventa el orden ni el lote.

Un caso declara sus ficheros en `fixtures/head/` y `fixtures/base/` (los árboles a
`head_sha` y `base_sha` de `labels.yaml`; los directorios tocados por el diff más los
que lea la grabación, Q4 de 014).
El harness los carga solos: `CaseVcs` sirve el árbol a L1 (008) y `fixture_reader_factory`
construye el `FixtureContextReader` determinista del bucle de herramientas. La variante
con herramientas es **opt-in** con `--tools` (`make eval TOOLS=1`), el mismo rol que
el dial `review_tools_roles` del worker, y graba
en `recorded_tools.json` para no pisar el baseline de 008. Sin `--tools` el eval
apaga ese dial aunque de fábrica esté encendido: la medida base es una llamada por
lote.

El caso puede fijar su reparto en `labels.yaml` con `scope.diff_strategy` y
`scope.batch_max_chars` (070 C2): sin ellos manda la fábrica. Hace falta en cuanto el
caso se parte en grupos, porque una review con grupos sin presupuesto no lanza ningún
par y sale vacía sin decirlo; `scope.budget_tokens_per_pr` es la otra palanca.

Grabar necesita una credencial real y un modelo para cada rol que se graba (en
`grafo`, todos los que tienen modelo en el registro de fábrica; en `correctness`,
el de `correctness`): `make eval RECORD=1`, con `LLM_API_KEY` (o la clave que referencie el registro) en el
`.env`. El eval usa el registro de fábrica (`Settings().models_registry`, lo que sembró
la migración `0006`), no lo publicado, y no mira el dial `llm_reviewer_enabled`. Una grabación nueva produce otros hallazgos: antes
de dar una grabación por buena, cada hallazgo publicado sin etiqueta se juzga
contra el `head` del caso y se etiqueta en `labels.yaml`. Un `fp_unknown` es un
hallazgo que el oráculo todavía no nombra: no es un acierto.

La atribución es 1:1: cada etiqueta se queda con un hallazgo. Lo que sobra se reparte
según la etiqueta que casa
([ADR-0083](adr/0083-un-repetido-no-es-un-falso.md)): si es un defecto esperado, es
un **repetido** (`repeated`), ni acierto ni falso, y no entra en la precisión; si es una
trampa, sigue siendo falso (`fp`) y va a `fp_labeled_repeated`, porque `fp_labeled`
cuenta trampas distintas; si es un tolerable, también es tolerable. Solo lo que no casa
nada es `fp_unknown` y queda en `unmatched`. La regla vive en `harness.match()` y la
heredan la cabecera, los tres puntos de medida, el reparto por persona (donde un repetido
es el de esa persona consigo misma) y el examen por nodo.

Si cambia cómo se cuenta, se sube `harness.CRITERION`, que viaja en el informe
(`criterion`; uno guardado sin el campo es de la versión 1). `compare()` entre versiones
distintas da `no concluyente` y `criterion_mismatch()` da el motivo, que la celda guarda
en `reason` junto al veredicto. Las corridas
guardadas no se recalculan.

El matcher mide **el defecto, no la redacción**
([ADR-0025](adr/0025-matcher-del-gold-set-mide-el-defecto.md)): `file`+`line` (≤ 5)
es ancla primaria y basta un fragmento discriminante; sin línea el `match` sigue
siendo conjuntivo. Un caso se valida al cargar: `line` sin `file`, una etiqueta sin
fragmento, un `id` repetido o un `expected`/`must_not_report` indistinguible fallan
con el `id` en el mensaje. Las etiquetas se reanclan contra el código del `head_sha`
(`fixtures/head`), nunca contra la grabación. Un fragmento es una frase que dice el
defecto, no una palabra corriente: una palabra suelta casa apuntes ajenos y, si una guía
la lleva, `candidata.py` la rechaza por filtrar el gold set.

El informe (`harness.Report`, serializado por `to_json`) no es solo recall: lleva
`usage` (`prompt`, `completion` y el `reasoning` que va dentro de *completion*),
`operations` (peticiones servidas por herramienta y modo: `read_file:outline`,
`grep:regex`…) y `skipped` (ficheros omitidos por motivo, incluido `budget`). Los
tres explican de dónde sale el número, porque una palanca que se paga y no se usa
no se ve en un total de tokens. `moments` puntúa tres puntos de la review
([088](iniciativas/archivo/088-evaluador-que-afina-el-grafo/spec.md) AF7): `merged` (lo
que encontró el grafo), `policy` (lo que deja pasar la política) y `published` (lo
que entra en el cupo del comentario), cada uno con `tp`, `fp`, `fp_labeled`,
`fp_labeled_repeated`, `repeated`, `fn`, recall y precision. Los dos últimos salen de `graph.build.publication_plan`, la
misma selección que usa `publish`, sobre el estado final. `counts` y `metrics`
siguen siendo los de `merged`. `by_role` (AF8) parte lo mismo por rol: la persona
de cada hallazgo sale de `finding_sources` (o del prefijo del id), y cada rol lleva
sus etiquetas (`subset` es el rol que debería encontrarla: `correctness`, `security`,
`reliability`…), sus llamadas y tokens, y por punto de medida sus
hallazgos, `tp`, `fp`, `fp_labeled`, `repeated`, recall y precision. Un rol sin etiquetas en
el caso no se puntúa (recall y precision `null`), pero sí cuenta trampas y coste;
`verifier` y `orchestrator` entran solo por su coste. Al final de la corrida la
consola imprime la tabla de `harness.aggregate_by_role`, que suma los casos y
marca `insuficiente` el rol con menos de `MIN_ROLE_LABELS` (5) etiquetas. La suma
es `eval_runs.aggregate_by_role`: la celda guardada lleva el informe con `moments`
y `by_role` (`eval_score.score_published`), y `GET /api/eval-runs/{id}` sirve la
suma de la corrida, que el escritorio pinta sin recalcular (AF11). Una comparativa
o un lanzamiento solo traen `merged`, sin coste. Cuando vuelva a haber baseline, uno por
configuración (sin herramientas y con herramientas) y no se comparan entre sí.

Tamaños: **S** un fichero y menos de 40 líneas de diff, **M** de 4 a 6 ficheros y
entre 60 y 120 líneas, **L** 12 ficheros o más y al menos 250 líneas. Dificultad de
un defecto o de una trampa: **obvio** (la contradicción está en el hunk), **local**
(el otro dato está en el mismo fichero, fuera de las 3 líneas de contexto),
**cruce** (está en otro fichero que también cambia) y **sutil** (la línea parece
normal). `must_not_report` son trampas: código correcto que parece un fallo.
`acceptable` es un apunte cierto y de poco valor. `local` y `cruce` piden leer el
fichero; sin `TOOLS=1` el revisor solo ve el diff.

## 2. Mapa de tests

| Zona | Tests |
|---|---|
| Contrato y dominio | `test_domain`, `test_contracts`, `test_fix_domain` |
| Política | `test_policy` (reglas, gate, el techo por argumento, la política como documento y su validación al publicar) |
| Ingesta y API | `test_api`, `test_pending`, `test_queue` |
| Grafo y publicación | `test_graph` (incluida la review parcial: cabecera, marca y lista plegable; L0 en publish; etiqueta preexistente; `ReviewContext` leído una vez; una huella caducada del verificador no deja el hallazgo `unverified`), `test_scope` (clasificación, prioridad y cobertura de 012; ensamblaje L1), `test_gate` (puerta de entrada de 048: tabla por rol, patrones en la raíz y en subdirectorios, churn, ficheros de criterios y `scope.surfaces`; el suelo de profundidad de la 099 y los ficheros de CI), `test_orchestrator` (filtro del roster, extractos sin peer, el grafo con `lite`, el material de `learnings` y `previous_comments`, la cita de un tema protegido, y una huella caducada que no deja el paso sin leer), `test_orchestrator_guides` (la fábrica de `depth`, `intent` y `select` es el extracto de `step_guide` y el `system` y el `prompt` de cada paso no cambian de huella con la guía inyectada, [ADR-0080](adr/0080-guias-del-orquestador-en-el-repo.md)), `test_e2e_tooling` |
| L0 / L1 (008, 070, 098) | `test_verification_l0` (anclaje estricto, un `)` que no ancla, la línea más cercana a la citada, todas las citas, sin ancla con su motivo, `pre_existing` y `context_scope_for`: añadida, contexto, ruta ausente), `test_diff_parser` (lado viejo del diff), `test_llm_reviewer` (L0 en `_to_finding`, el alcance del modelo ignorado, L1 por lote y humildad), `test_graph` (el merge estampa `context_scope` y conserva el de tooling), `test_profile` (`context_docs`) |
| Hoja de la persona (059) | `test_prompt_assembly` (seis capas, parches, manifiesto y la admisión del defecto anclado, [068](iniciativas/archivo/068-el-defecto-anclado-es-hallazgo/spec.md)), `test_llm_reviewer` (esquema de la skill, `failure_scenario`, `residual_risks` y el protocolo una sola vez), `test_tool_loop` (el bucle no repite un protocolo que el sistema ya trae), `test_eval_harness` (un byte de `references/` cambia la huella), `test_node_prompts` y `test_migrations` (solo `guide`, la `0019` y el aviso que nombra el campo), `test_web_config_api` (la vista, los diales publicados y el tope de la guía) y `test_graph` (ancla 50, las notas que se quedan en el estado y las lecturas que recibe el verificador) |
| Reintentos | `test_retry`, `test_revision_main` (regresiones B1–B10) |
| HITL | `test_hitl`, `test_hitl_e2e`, `test_hitl_persistence`, `test_paused`, `test_cli`, `test_checkpointer` |
| Recorrido y panel (019) | `test_trace` (recorrido reconstruido del `saver` sin grafo: completado, pausado humano/fix y a medias, contrastado contra `get_state_history`; gasto por nodo y por persona del fan-out, forma del grafo y URL del PR; lector sin DDL y sin saver; de la 075, la ventana de la tarea con sellos conocidos, un solo `merge` tras doce ramas, «Reintentos» sin ramas, `seams` separado por `task_id`, el contrato de `_output_of` con los dos grafos y la salida de cada nodo), `test_progress` (semántica del `ProgressPort` sobre `fakeredis` y envoltura de nodo: firma/`Runtime`/`RetryPolicy` preservados), `test_cancel` (cancelación: `Cancelled` no se reintenta, la frontera aborta sin ejecutar el nodo, el worker borra el hilo y limpia el inbox), `test_web` (panel: endpoints `/api/state` y `/api/trace` con un read model falso, read model real sobre `fakeredis`, sesión con rol `401`/`403` y cuentas en vez del token compartido), `test_web_review_detail` (ficha agregada de la 029: los campos de A1, el `404` de A2 y `pins` de A3), `test_web_spa` (`GET /api/inexistente` sigue siendo `404` JSON; la raíz de `web` no sirve HTML), `test_web_config_api` (contrato HTTP de `/api/config` y `POST /config`: `409` de revisión, `stale`, `400` del campo, `503` y `403`), `test_web_commands` (comandos por estado: cancelar antes/después de publicar, reintentar, reanudar y **decidir** —022—, incluida la validación con `build_decision`), `test_bandeja` (la bandeja lista las pausas humanas, sella la primera respuesta y pide retirar la tarjeta si Teams está activo), `test_pr_url` y `test_web_launch` (lanzar una review con la URL del PR, ADR-0029) y `test_worker` (el worker resuelve el commit antes del grafo); `test_compose` cubre que ningún servicio tiene perfil y que la imagen de la app no lleva Node, y `test_makefile` el `ci` con el escritorio |
| Fix | `test_fix_selection`, `test_fix_validation`, `test_fix_node`, `test_fix_render`, `test_fix_e2e`, `test_llm_fixer` |
| Handoff (E7) | `test_fix_worker` (verificación e idempotencia del `fix-worker`), `test_queue` (colas `reviews:fixes`), `test_compose` (aislamiento del servicio) |
| Sandbox | `test_http_sandbox`, `test_sandbox_runner`, `test_sandbox_console` (consola en vivo: `on_line` no altera el `VerifyReport`, `Popen` separa `stdout`/`stderr` y emite al vuelo, buffer circular y SSE, `404` sin `run_key`), `test_compose` |
| Lectura de contexto (016, 066) | `test_context_ports` (contrato paramétrico de los tres adaptadores, `FixtureContextReader` y el dialecto portable de 023), `test_outline` (índice de símbolos: AST, heurística declarada y fichero no indexable), `test_context_vcs`, `test_context_workspace` (también `blame`/`log`/`commit` y el rechazo si el runner no anuncia la capacidad), `test_read_workspace` (workspace *bare*, la línea del merge-base, un sha de fuera y los tres endpoints), `test_context_factory` (elección y degradación), `test_context_cache` (la caché de E/S cubre `read_file` y las tres lecturas git), `test_tool_loop` (bucle, topes, citas, registro de lecturas, presupuesto y el protocolo git solo con runner) |
| Cuaderno y página de diff (042) | `test_notebook` (orden, recorte, lista de ficheros y qué deja entrar `_notebook_block`), `test_diff_page` (corte por hunk, cupos, ruta y numeración de un hunk partido), `test_llm_reviewer` y `test_tool_loop` (el cuaderno desde el segundo lote en los dos caminos, sin lo que L0 tiró, sin ficheros `failed` o `too_large` y sin lo de un lote partido; `read_diff` sin contar como lectura) |
| Presupuesto (017) | `test_budget` (contrato paramétrico de `InMemoryBudget` y `RedisBudget` sobre `fakeredis`, reserva/confirmación y el consumo desde el bucle), `test_llm_reviewer` y `test_llm_fixer` (reserva, tope blando, corte y devolución en el error), `test_worker` (reparto `2×total/N` en `build_reviewers` y el contador propio del verificador), `test_graph` (el hecho del corte en el `ReviewOutcome`) |
| `verify` en paralelo (080) | `test_verify_paralelo` (con ancho 1 o sin `fork`, en serie y sin hilos; nunca más ramas que el ancho, una bifurcación por rama; cada rama hereda el `contextvar` del nodo; un error para el reparto y relanza el del primer candidato; `verifications`, `merged`, tokens, caché y lecturas iguales en serie y en paralelo con llegadas desordenadas), `test_tool_loop` (la reserva previa del primer turno se ajusta o se devuelve), `test_prompt_assembly` (dos personas comparten sistema y usuario hasta la guía; los tramos de la 080 no viajan; un ancla nueva que falta impide arrancar), `test_migrations` (`0026` no pisa lo publicado) |
| Verificador que lee (073) | `test_llm_verifier` (con el presupuesto de la review agotado sigue leyendo; con el del verificador agotado no hay llamada y el motivo es «sin presupuesto para leer»; la comprobación previa mide el system con el protocolo de herramientas y su reserva es la del primer turno, sin soltarse antes (080); `fork` no comparte el último gasto; `resolve_cited` con sufijo único, dos candidatas y sin forma de ruta; la ruta completa fuera del diff que existe se conserva), `test_ranking` (bloques de anclas cercanas, personas distintas y el orden estable con y sin el escalón del veredicto), `test_policy` (`hold`, `step`, `degrade_to` fijo, `could_not_read`, el fallo con detalle vacío y el hallazgo que el tope dejó fuera), `test_graph` (con `hold` el `unproven` leído sigue en `merged`, no se publica ni entra en `fix_dispatch`; el de presupuesto sale degradado; sin verificador `hold` no esconde; el resumen avisa; `_block_personas` conserva la persona de un bloque de un miembro), `test_worker` (`build_verifier` con contador `budget:verify` y el cliente compartido) y `test_web` (el contador `budget:verify` no se lista como review) |
| Un veredicto por sitio (096) | `test_orchestrator` (el tope cuenta sitios y no hallazgos, y un sitio entra por su candidato más grave), `test_policy` y `test_graph` (`hold` publica degradado un confirmado con citas servidas y sin escenario, y sigue reteniendo el de cita no servida; los hallazgos de un defecto quedan en uno con una llamada, dos defectos del mismo sitio no se tapan, un grounded no se funde), `test_llm_verifier` (reparto de veredictos, ids que faltan o se repiten, lecturas exigidas por defecto), `test_ranking` (`seen_by`) y `test_migrations` (`0036`). `test_revision_096` (lo que se queda sin veredicto se publica, un sitio enorme se parte, la fusión prefiere la línea añadida, un cierre devuelto no se pierde) y `test_eval_revision_096` (gasto y trampas fundidas en el examen) |
| Sin ancla y uniones grandes (098) | `test_llm_grouper` (una unión de más de quince se parte por grupos, y uno sin ancla solo se une por el agrupador), `test_revision_096` (al fundir manda el anclado, y sin ancla y sin confirmar no se publica), `test_claude_graph` (llega a la selección con aviso y va al resumen) y `test_group_plan` (`reanchor` lo marca) |
| Comentarios anteriores y recuento (098) | `test_github_vcs` (el comentario trae su sitio), `test_llm_reviewer` (un «sigue pendiente» sin código actual del fichero del comentario se descarta), `test_migrations` (`0042`), `test_tally` (cada regla del gate tiene su destino y el total es la suma) y `reviewFacts.test.ts` |
| Agrupador de repetidos (096) | `test_llm_grouper` (une las dos pasadas, un fallo o la falta de presupuesto no proponen nada, lee la respuesta con cuidado, se suma a la cercanía y respeta los 15), `test_graph` (un repetido en otro fichero sale una vez y el verificador puede separarlo), `test_llm_verifier` (el *hunk* de cada fichero), `test_eval_barrido` (el barrido repite los grupos grabados), `test_worker` y `test_migrations` (`0038`) |
| Verdad y consecuencia (097) | `test_citation_lines` (la línea sale del texto literal; repetido, la más cercana; lo que no está, es corto o es de un fichero no leído se queda igual), `test_llm_verifier` (`impact` solo en un confirmado y una sola petición de corrección), `test_policy` y `test_graph` (`gate:impact` no toca un fallo, un `P0` ni un tema protegido, y no publica lo demás) y `test_migrations` (`0037`) |
| Origen de la entrada (099) | `test_llm_verifier` (`trigger` y escenario se piden juntos y una vez, `unreached` no lo elige el modelo, el título corregido, los sueltos se juzgan aparte), `test_graph` (`assumed` no se publica, un corte se reintenta en su sitio), `test_policy` (`gate:impact` con `unreached`), `test_text_utils` (el tema protegido casa por palabra) y `test_migrations` (`0043`) |
| El cambio entero (097, enmienda) | `test_llm_verifier` (el diff llega al abrir un fichero cambiado y una sola vez; una cita que no prueba se devuelve una vez y solo si se publicaría; `undecided` solo cuando lo contesta el modelo), `test_citation_lines` (la ruta abreviada se completa si no hay duda), `test_policy` (lo grave sin decidir sale un escalón abajo) y `test_migrations` (`0039`) |
| Cupo del comentario (071) | `test_ranking` (`quota`: un P0 undécimo entra, nueve P1 dejan uno fuera, un P0 degradado ocupa sitio, lo confirmado leyendo va delante de un P2, un miembro confirmado sube todo el bloque, cinco anclas cercanas son un sitio, la cabeza por severidad efectiva y dos corridas iguales), `test_graph` (más de ocho bloques publican ocho y los P0; `DROP`, `dropped` y `hold` no ocupan sitio; un miembro que no es cabeza no recibe inline; un refutado no encabeza a un vecino que se sostiene; el fix verificado de un miembro va en el inline de la cabeza como `diff`; con orquestador «Entraron» es el roster; el comentario no lleva notas, profundidad, intención, roster ni «Personas», y sí «Entraron: …» y «No se leyó») y `test_claude_graph` (en `claude`, dos hallazgos del mismo sitio son un bloque) |
| El mismo título, un solo sitio (081) | `test_ranking` (`title_key` y `quota`: los títulos del menú de `medida-080-1` son un bloque, los del encaje de `medida-080-3` y `medida-080-4` siguen separados, dos ficheros no se juntan, un título de menos de tres palabras no une anclas lejanas, la cercanía de cinco líneas sigue juntando títulos distintos, la cabeza del bloque unido es la de severidad efectiva, las personas se suman y dos corridas dan el mismo orden; `blocks()` sigue sin mirar el título), `test_graph` (la cabecera de un `gate:hold` dice «1 retenido»; el aviso de presupuesto sigue diciendo «sin verificar por presupuesto») y `test_revision_main` (B5: el merge no fusiona el mismo título en líneas distintas; el cupo los pinta en un bloque y solo la cabeza va en línea) |
| Razonamiento (021) | `test_reasoning` (sink y lector Redis sobre `fakeredis`: agrupación de trozos, TTL, tope, lotes paralelos, Redis caído), `test_openai_llm` (*streaming*, oyente roto, corte a mitad), `test_llm_reviewer` (diff numerado y eventos por lote) y `test_web` (SSE y cierre). En el escritorio, el panel inferior de la ficha es una barra de pestañas: el diario entra abierto y se cierra; los iconos de la derecha abren el diario, el razonamiento y, si el detalle los anuncia, la consola y la transcripción |
| Histórico (021) | `test_history` (resumen completa/parcial/incompleta, almacén en memoria y sobre `fakeredis`, poda, Redis caído, el worker anota solo lo que no queda pausado) y `test_web` (`/api/history`: filtros, orden y lista vacía). El escritorio los lista en Reviews |
| Escritorio (038, 056, 062) | `escritorio/src/**/*.test.ts(x)` con Vitest y Testing Library: catálogo, borrador del formulario, espacio de trabajo (publicar, el `400` de un dial, los diales documento y el `409` que pinta lo recién leído), el registro de modelos (documento, fichas, renombrado y techo), el orden nombre-control-explicación, el acceso a herramientas y al sandbox del nodo (`nodeAccess.test.ts`, la ficha y Nodos), el grafo, que abre un cuadrado por persona del revisor, lo coloca por capas (de arriba abajo; un atajo sale por fuera y a trazos), se centra al abrir la ficha y puede ocultar los nodos que no corrieron (`onlyExecuted`), y el log de un nodo (`nodeActivity.test.ts`: la ficha abre la pestaña con el botón derecho y las secciones nacen cerradas). `make escritorio-check`, incluido en `make ci` cuando existe `escritorio/package.json` |
| Contenedores (045, 046) | `test_stack_status` (el resumen de Docker, el socket de mentira, `GET /api/stack`, la degradación, el reinicio del contenedor que corre y el `403`/`404` de quien no puede) y `test_compose` (el socket del host solo en `stack-status`, ya no de solo lectura, y `stack-status` fuera de la red `reviews`). `servers.test.ts` exige una frase por servicio del Compose, en el mismo orden; `ServersSection.test.tsx` comprueba nombre, estado, explicación y que Reiniciar y Logs solo salen en la lista blanca. El log de un contenedor (057): `test_stack_logs` (tramas partidas, TTY, el corte que conserva el final, el secreto tapado fuera del nombre, `follow=0`, el `403` y el `404` sin llamar) y, en el escritorio, `containerLog.test.ts` (el grupo y el `nonce`) y `ContainerLogPanel.test.tsx` (el ejemplo no llama, el corte y **Recargar**). El log del arranque (052): `test_stack_file` (cada paso, la redacción de los valores y de la contraseña de una URL, el secreto que sale en la ruta, el comentario al final de un valor, el `rm -f` solo con la red caducada, el plazo que mata el grupo, `boot` y `now`, el ejecutable que falta) y `test_stack_status` (`GET /stack/up/log`, el `409`, el operador); en el escritorio, `store.test.ts` (el arranque anterior oculto, otro `boot`, el `409`, el reloj de `stack-status`), `StackLogPanel.test.tsx` (la casilla «Seguir el final», también con el log lleno) y `stackLog.test.ts` (el panel va debajo de la ficha). El reinicio pendiente (053): `test_stack_pending` (la hora de Docker, el entorno esperado del perfil y el `$$` de Compose, solo nombres y nunca valores, el cruce con el historial, el cambio deshecho y `GET /api/stack/pending` con Postgres caído), `test_stack_file` (`value` solo de lo no secreto, al lector solo lo que tiene `choices`, el `400` de un proveedor desconocido, y todo secreto de tercero del contrato es campo del fichero), `test_web_launch` y `test_api` (el repo esperado con el proveedor anunciado o el de `data/stack.env`, y la identidad publicada); en el escritorio, `pending.test.ts` (qué se recrea, qué se reinicia y qué queda a mano, la respuesta que llega tarde y el arranque que falla), `PendingChanges.test.tsx` (el aviso antes de publicar y el panel que sigue sin cambios) y `ProviderBlock.test.tsx` |
| Adaptadores | `test_twg_vcs`, `test_github_vcs`, `test_openai_llm`, `test_llm_reviewer`, `test_tooling_reviewer`, `test_tooling_source`, `test_text_utils` |
| PR grandes (060) | `test_diff_source` (406 de tamaño, otro 406, caché por `head`, línea solo del clon, ancla de la lista y clon vacío), `test_diff_reduce`, `test_change_map`, `test_group_diff`, `test_group_plan` (pares, presupuesto, anclaje guardado, el grafo `auto` frente a `entero`, `seams` y un par en caché), `test_read_workspace` (`git diff`, el renombre vetado, el tope de bytes y `GET /workspaces/{id}/diff`) |
| Canal (chat) | `test_chat_outbox` (contrato `ChatNotice`, incluido `withdraw`, y outbox), `test_teams` (tarjeta, estado por usuario, `build_decision`), `test_claude_card` (lote de publicación y la tarjeta de `llm` sin `pause_kind`), `test_teams_threads` (hilo por PR y borrado de la tarjeta), `test_teams_bot_service` (consumo de la outbox, `withdraw`, pausa ya sellada y barrido), `test_teams_bot_settings` (secretos y Compose), `test_teams_bot_ingress` (acciones de tarjeta → encolado y borrado del mensaje; wiring del SDK con fakes), `test_hitl_e2e` (ciclo pausa → tarjeta → reanudación → aviso, bot caído, pausa vencida, CLI) |
| Modelos | `test_models_config` (contrato del registro, el rechazo de `bindings` y sus referencias `${VAR}`), `test_models_registry` (`for_review`, `probe` y `RegistryProvider`: rehace el registro si cambia lo publicado, un dial de rol o el margen de ventana) |
| Catálogo de capacidades (054, 056) | `test_model_catalog` (fixture congelado de models.dev: barra final, puerto por defecto, puerto ilegible, URL repetida, caché de 24 h, TTL de error de 60 s, tipos y el worker que no lo importa; sin red) y `test_web_model_catalog` (`GET /api/models/catalog`: sesión, alias, motivos, `available: false`, puerto ilegible del registro y `503` del almacén o del registro inválido; `POST /api/models/catalog` lee el borrador, no escribe y responde `400` si no carga) |
| Techo de salida y ventana (049) | `test_tokens` (un solo `CHARS_PER_TOKEN`; la firma no acepta el tope), `test_openai_llm` (realce recortado, `max_completion_tokens` solo, ventana, margen a 0, `capped_from`, longitud vacía tras recorte, `llm.tokens`), `test_models_config` y `test_web_config_api` (publicar un techo o un presupuesto incoherente es 400), `test_migrations` (la `0016` no pisa, no toca lo ajeno, deja como estaba un modelo que dejaría de cargar y la fábrica es la siembra más la tabla; la `0006` no lleva las claves), `test_llm_reviewer` y `test_tool_loop` (el recorte de un truncado cuenta en el resultado), `test_eval_harness` (el truncado recortado se graba y el *replay* lo levanta), `test_graph` (el recuento en el canal y en la traza) |
| Motor y modelos por review (036, 055) | `test_engines` (diales de «Motor», `resolve_roles`, `for_review` y la fijación en la foto del hilo), `test_engines_worker` (montaje por review, DLQ de un modelo no disponible, aparcamiento por modelo, anuncio sin `bindings` y `check_choice`), `test_web_engines` (`engines` en `/api/config`, `400` con `field`, lo que se suelta al cambiar de destino y motor y modelos en las filas), `test_web_launch` (`panel` o `panel-claude`), `test_migrations` (la `0017` copia el binding al dial vacío, respeta `off` y quita la clave) |
| Diales y migraciones (027, 039, 040) | `test_panel_config` (catálogo, documento completo, valor publicado y de fábrica, diales y variables retiradas del entorno ignorados, `max_autonomy` que sube y baja, foto por tramo con motor y modelos del hilo, encender una integración sin secretos o sin anuncio es `400`), `test_web_config_api` (`initial` y `factory` en `/api/config`, `POST /config` guarda el documento entero; los diales documento como objetos, publicados como YAML u objeto, `400` con la línea o con el campo del cargador, una clave del registro que no es referencia), `test_migrations` (la siembra cubre el catálogo y conserva lo publicado; `0003` no sube el techo; cada documento sembrado pasa su validación; con `PANEL_CONFIG_TEST_DATABASE_URL`, una vez, con dos procesos a la vez y cada documento en su revisión), `test_config_store_postgres` (contrato del almacén real, con la misma variable), `test_env_secrets` (`make env-check` rechaza un dial en el fichero) |
| Diales de «Operación» (040) | `test_diales_operacion` (el bucle relee lo publicado en cada job y cada poda; TTL de pausa, retención, reintentos y entrega publicados; el interruptor del LLM solo afecta a reviews nuevas y el registro se monta igual; la cola sella la wave con los intentos y el `fix-worker` los usa; Teams encendido ahora en la bandeja; `400` al encender una integración sin secretos; lo que el worker anuncia por integración), `test_secrets` (presencia de una integración: sin secretos no se exige, a medias exige el resto), `test_fix_worker` y `test_http_sandbox` (el perfil viaja en la wave y en `POST /verify`) |
| Perfil y worker | `test_profile`, `test_worker` (también los argumentos de `build_graph` que arma `review_assembly` con la fábrica, 088 AF1), `test_claude_session_check` (sesión sin caducidad, `POST /session/check`, `GET /api/claude/session` sin el token, caída con token rechazado → `409` y aparcamiento `session`, caída con comprobación sin respuesta o con el token ya sustituido → la sesión se queda, panel que no guarda un token que no funciona), `test_vcs_token` (fichero `0600` de twg, el hijo y el fetch lo releen, un rechazo no lo crea), `test_claude_runner` (puerto del CLI, entorno del subproceso, una llamada por `head_sha`, aislamiento del servicio, paridad del argv con Anthropic y 429 del clúster), `test_claude_backend` (elección del panel y destino de cada `POST /run`), `test_claude_parking` (parking, aviso único, login del operador, cupo de Anthropic, espera del 429 del clúster y gateway caído), `test_compose` (egress de `nan-gateway`: el sidecar tiene `NET_ADMIN`, LiteLLM no) |
| Trazas en LangSmith (079) | `test_tracing` (con un `Client` real de opciones de producción que graba en vez de enviar: el dial apagado no emite ni con `LANGSMITH_TRACING=true`; sin clave o sin ajustes no hay cliente; el árbol de nodos con sus metadatos y etiquetas; el fan-out por `Send` y lo que llama cada persona cuelgan de su traza; pausa y reanudación son dos trazas del mismo hilo, que es la `review_key` con `~` en vez de `/` mientras el checkpointer conserva la suya; la pasada degradada es otro hilo con la misma `review_key`; ningún *run* lleva el diff, un secreto ni pasa de 1 MB; la redacción no tapa palabras como `desk-…` y tapa el token de twg sustituido; un `langsmith_endpoint` que no es la API de LangSmith no monta cliente; el modo `metadatos` conserva el árbol y `usage_metadata`; LangSmith inalcanzable o con `429` no tumba la review; un cliente por par y no uno por job; `_consume` con y sin ajustes de traza; las fronteras: el *run* `llm` de `TracedLlm` con su `usage` traducido, también desde el JSON real del proveedor, y un `LlmError` que se relanza el mismo; el *fingerprint* del gold set igual con y sin decorador; el prompt pasa entero aunque supere 256 KiB; cada lectura del bucle es un *run* `tool` sin el contenido; la llamada al runner, con su duración y su error; una review del motor `claude` deja la llamada y los nodos en el mismo hilo; ningún secreto en el modelo, el runner ni las lecturas; un SDK que falla al abrir no tumba la llamada), `test_web_review_detail` (`langsmith_url` de la ficha: sin dial o sin URL no hay enlace; con los dos, el hilo codificado y sin los filtros de la URL copiada, también en una review sin recorrido, y el hilo `:partial` si solo hubo pasada degradada), `test_web_config_api` (una `langsmith_project_url` que no es `http(s)` es `400`, y un `langsmith_endpoint` que no es la API de LangSmith también) y `ReviewCard.test` («Abrir en LangSmith» solo con URL). Sin red: en el de «inalcanzable» falla el adaptador HTTP |
| Real (opt-in) | `test_live_twg` (`-m live`, `REVIEWS_LIVE_PR`), `test_live_models` (`-m live`, `LLM_API_KEY`; comprueba las capacidades declaradas) |
| Operación | `test_status` (`make status`: puertos, credencial aceptada o rechazada, módulo apagado sin prueba; sin red ni Docker), `test_credenciales` (037: toda `tercero` tiene prueba o motivo, internos que se generan y los que no, pedir con terminal y fallar sin ella; sin red ni llave), `test_up` (migración de Redis, contraseña de Postgres y `make reset`), `test_env_secrets` (invariante 2 de la 035: toda clave del fichero versionado está clasificada, todo secreto está cifrado o vacío, y el `encrypted_regex` de `.sops.yaml` cubre los `Secret` de `Settings`; sin llave) |
| Evaluación (gold set) | `test_eval_harness` (matcher, métricas, dominancia, desglose de gasto y omisiones, replay, y una huella del verificador que no casa invalida el *replay*), `test_eval_barrido` (rejilla uno a uno, caso sin completa, llamada que falta, grupo ambiguo, coste de cada veredicto con todos sus turnos, replay de `s-reembolso`), `test_eval_candidata` (overlay, rechazos de la spec, la fábrica de cada rol carga, valores que el panel no publicaría y huella distinta si cambia la guía de `select`), `test_eval_examen` (ruido, verificador, orquestador y persona con fakes, fallo del proveedor, coste en vivo, veredicto conjunto y duplicados de un defecto), `test_eval_completa` (la grabación completa de la [088](iniciativas/archivo/088-evaluador-que-afina-el-grafo/spec.md): la puerta entera, la respuesta real de `depth` y `select`, el verificador sin tope ni severidad ni presupuesto, los mismos prompts de las personas, el veredicto que no depende de los demás, la candidata y su ensayo sin modelo; y la **guardia de huellas** de `grafo` y `correctness`, que fija lo que mandan al modelo sobre `s-reembolso`), `test_eval_goldset` (oráculo de `tests/eval/gold`: anclas, tamaños, dificultades, el comportamiento plantado y el replay de la regrabación del 2026-12-12, [068](iniciativas/archivo/068-el-defecto-anclado-es-hallazgo/spec.md), con el caso de la forma del 107 y su referencia, [070](iniciativas/archivo/070-admision-sin-adivinar/spec.md), y que cada `recorded*.json` oficial, salvo `recorded_referencia.json`, se puede medir con el código de la rama, [093](iniciativas/archivo/093-grabacion-oficial-medible/spec.md)), `test_eval_banco` (compuerta del P0 `token-en-bitacora`, el detalle de la compuerta `trampa` por motivo, señuelo o P0/P1 sin anotar, y el de un informe viejo, [085](iniciativas/archivo/085-corrida-sin-equivocos/spec.md), `auto` sin leer `recorded.json`, «mismo camino» con grupos a cero, el lote estrecho que sí parte, el hash de la guía, el veredicto de `compare()` contra la fábrica y `buscar` sin proveedor), `test_live_eval` (`-m live`, `LLM_API_KEY`; corrida real, sin baseline), `test_goldset` (carga, VCS del caso, lector de fixtures, techo `report`, una ejecución nueva por clic, el bloque `pr:` del caso, un enqueue a medias y la raíz `/app/tests/eval` cuando el paquete no está junto al repo), `test_web_goldset` (`GET /api/goldset`, `POST /api/goldset/launch` con `run_id`, `GET /api/eval-runs` con `cases`, `404` sin casos, `400` ilegible y `403` del lector), `test_eval_runs` (atribución, conclusión, tope de 100 cerradas y una abierta que no se borra; los `cases` del listado, distintos y ordenados, en memoria y en Postgres, [086](iniciativas/archivo/086-evaluaciones-en-claro/spec.md)), `test_eval_score` (un caso sin hallazgos, una celda de la DLQ sin recall, `remember` que descarta la corrida si un cierre falla, el CLI sin base y un fingerprint que sale 2) |
| Ayuda del escritorio (084) | `test_web_help_api` (índice con `inicio` primero, página sin cabecera, términos del glosario sin los de un bloque de código, `404` de lo que no está en el índice o no es un nombre válido, `401` sin sesión, cabecera inválida), `test_help_content` (el contenido real: portada, glosario, las cuatro pantallas de Evaluaciones con su panel registrado y los capítulos del manual, numerados sin saltos y citados con su número; ningún enlace interno ni ancla rotos, con el mismo algoritmo de anclas que el escritorio; cada `HelpTip` y cada valor de `evalTerms.ts` existe en el glosario; cada definición corta sin enlaces, de 200 caracteres como mucho, distinta de las demás y sin repetir su etiqueta) y en el escritorio `help.test` (anclas, enlaces, qué página abre el botón según el panel activo, el panel con su índice, migas, avisos, atrás, `404` y sin servidor, el panel que baja al término pedido, también la primera vez y al pedirlo otra vez, y el `HelpTip` que abre su entrada sin pulsar el botón que lo contiene), `runLabel.test` (el nombre de una medición: qué se hizo, el alcance, la hora local y «N de M · %») y `evalVocabulary.test` (la lista y la ficha no enseñan ningún código en crudo, [086](iniciativas/archivo/086-evaluaciones-en-claro/spec.md)) |
| Gold set desde el escritorio (083) | `test_eval_jobs` (**paridad**: con la misma petición, `scripts/eval.py` y un trabajo guardan la misma corrida salvo `origin`, también con un caso de huella rota en medio, que no corta el *replay* ([085](iniciativas/archivo/085-corrida-sin-equivocos/spec.md)); la petición como diccionario; el avance por caso; grabar desde un trabajo deja una candidata y no toca el caso; un *replay* con candidata lo dice y no es base de la guardia; promover y sus negativas, también con `--raiz`; el banco y el *replay* se guardan `replay`; la estimación, que es «al menos»; `measure_recording()` con una grabación válida, con una huella cambiada, con un contenido ilegible, con llamadas del verificador que no casan y con una que solo suspende una compuerta, y `promote()` que se niega sin escribir si la medida es inválida, también con `--raiz`, [093](iniciativas/archivo/093-grabacion-oficial-medible/spec.md)), `test_eval_recordings` (candidatas en memoria y en Postgres, la poda de las 20 sin promover), `test_eval_worker` (sin Redis espera y no lee una cola en memoria, lo que quedó en vuelo va a la DLQ y no vuelve a la cola, un *replay* encolado deja corrida y avance, un fallo va a la DLQ con el motivo, el `ack` aunque falle), `test_web_eval_api` (`409` sin `confirm` en lo que gasta, un *replay* sin confirmar, la lista con candidatas y sin base, la diferencia de una candidata, comparar dos corridas, hacer oficial con `confirm` y el commit de ese path, el push que pide confirmación, `measurable`, `measure_error`, `code_matches` y `official` en la ficha, la negativa `409` con el motivo y el aviso de `make up` si el código no casa, [093](iniciativas/archivo/093-grabacion-oficial-medible/spec.md)), `test_gold_git` (el commit solo incluye la grabación, la vista previa sin agente, la negativa si la rama va por detrás y la huella de la rama, que cambia con los `.py` y con los prompts en markdown y no pide que se pueda commitear), `test_web_goldset` (el `409` del lanzamiento y el trabajo fuera del bucle de eventos), `test_makefile` (`eval-promover` en un contenedor de `eval-worker`), `test_compose` (`eval-worker`, el montaje de solo lectura, el gold en escritura de `web` y de `stack-status`, y cada secreto de `data/stack.env` vacío salvo `LLM_API_KEY`) y en el escritorio `goldset.test`, `GoldsetCard.test`, `CandidateCard.test`, `PushBranch.test` y `EvalCard.test` (el diálogo que confirma, hacer oficial y subir la rama, una candidata que no se lleva los casos al cambiar de modo, «Terminar con error si hay errores graves» que solo viaja con «Con grabación» y se desmarca al cambiar de modo, el veredicto de la guardia estricta, un caso sin grabación en gris también en una corrida vieja, la comparación, y medir una candidata sin mandar `config`; y «no se puede medir» con el botón desactivado, «fue oficial», los avisos de más antigua y de otro código en el diálogo, y el de otro código en la ficha si no se puede medir). El test de paridad es el que vigila que las dos puertas no se separen: un cambio en `scripts/eval.py` que no pase por `EvalRequest` lo rompe |
| Casos apartados (088 D7 y D11) | `test_eval_heldout` (en memoria y en Postgres: leer un caso de fuera del repo entero, con sus grabaciones y binarios y sin `.git`; las negativas: un directorio del repo o del gold set, el nombre o el `diff.patch` de un caso visto, un caso que el harness no carga, un enlace, el tope de tamaño, un nombre que no vale; cargar otra vez el mismo nombre sube la versión; la frontera: la lista solo trae nombre, versión, ficheros, tamaño y fechas, y ningún método público devuelve el contenido; materializar escribe la última versión fuera del repo, vuelve a cargar con la misma huella y rechaza el repo, un directorio lleno o una ruta fuera del caso; el script `apartar` solo dice nombre, versión y tamaño, y sale `2` sin `--caso`, con un caso del repo o sin base; `apartados` solo escribe agregados y el veredicto, con las mismas compuertas que `STRICT=1`, y un fallo inesperado no nombra el caso) y `test_makefile` (`eval-apartar` monta el caso en solo lectura en un contenedor de `eval-worker`, sin el gold set, y sale `2` sin lanzarlo si falta `CASO`, si no existe o si está dentro del repo; `eval-apartados` monta el árbol en solo lectura) y `test_claude_settings` (`.claude/settings.json` solo deniega, está versionado, nombra la tabla de la migración 29 y deniega las órdenes que leen los apartados sin denegar `make ci`, `make eval` ni los tests) |
| Analista (090) | `test_analyst_service` (los pasos de una sesión, con todo falso: motivos de fallo, cancelación, tope y gasto), `test_analyst_claude` (el entorno de Claude no lleva la clave del proveedor, el token de GitHub ni la base; tope de tiempo y barrido de procesos), `test_analyst_workspace` (clon, rama y *bundle* con git real en `tmp_path`), `test_analyst_guard` (secretos por valor en cualquier commit y rutas protegidas), `test_analyst_publish` (push y PR con GitHub simulado), `test_analyst_gateway` (recuento y corte en el tope), `test_analyst_queue`, `test_analyst_store` (también con Postgres, si hay), `test_analyst_layout`, `test_analyst_main`, `test_analyst_verdict` (recuentos, ruido y conclusión del `juez`), `test_analyst_apply` (una condición de D9 que falta cada vez, lo que nunca se publica ni se acepta solo, y «Deshacer»), `test_analyst_schedule` (cuándo sale una sola), `test_analyst_judge` (qué mide, sobre qué configuración y con qué tope, qué ve el hijo, y el hijo de verdad contra un proveedor simulado) y `test_web_analyst_api` (`confirm`, topes, `403` del lector). Lo que cambia de usuario solo corre como root y, si no, se salta |
| Maestro (088 D8) | `test_maestro` (elegir en el historial la `claude` más reciente con una `llm` del mismo commit, por prefijo de SHA o por `review_key`, y los errores: falta un motor, entradas sin motor, commits distintos, clave ajena o de otro motor; los hallazgos son `merged` sin los `drop`, o los crudos, también como diccionario del checkpoint; las parejas por sitio o por título, uno a uno y gana la que más se parece; el hilo podado; la salida en texto y `--json` del script y su salida `2`; el checkpoint de una review `llm` real en un `InMemorySaver`; Redis caído no es un historial vacío) y `test_makefile` (`eval-maestro` en un contenedor de `eval-worker`, sin montar el gold set) |

Regla de estilo: ningún test depende de red, de `twg` real ni de Docker. Los puertos
se sustituyen por fakes (por ejemplo, el `DiffLineVcs` de los e2e).

Los tests que necesitan la política, el registro o el perfil de siempre leen copias en
`tests/fixtures/` (`autonomy.yaml`, `models.yaml`, `repo_profile.emotivoo-v2.yaml`): los
ficheros que vivían en `config/` ya no existen ([ADR-0046](adr/0046-la-configuracion-de-despliegue-pasa-a-diales.md)). Un test que escribe un
YAML en `tmp_path` lo convierte en el documento del dial con
`tests/documents.py` (`yaml_document`) y lo pasa a `Settings`. Las copias no son lo
que siembran las migraciones: el valor de fábrica de un dial documento está escrito
en `agent_review.migrations`.

## 3. Cómo extender

### Un proveedor de VCS nuevo

1. Implementa `VcsPort` (`ports/vcs.py`) en `adapters/`.
2. Los fallos recuperables heredan de `TransientError` y el resto, de
   `PermanentError`. Eso basta para que el grafo reintente bien
   ([ADR-0007](adr/0007-reintento-en-dos-capas.md)). Un `get_file` de una ruta que
   no existe lanza un `errors.NotFound`: la puerta de entrada y el lector VCS lo
   leen como «no está», y cualquier otro fallo como «no se sabe».
3. `resolve_inline_anchor` devuelve `None` si no hay coincidencia. **Nunca** inventa
   una línea. Si el host no resuelve anclas, usa `diff_parser.resolve_added_line`.
4. `list_review_markers` tiene que paginar: una marca no vista significa una review
   duplicada.
5. `file_url` devuelve el permalink al fichero anclado a una línea (lo pinta el aviso
   de pausa); `None` si el host no lo soporta. Nunca aborta.
6. Añade el valor a `settings._VCS_PROVIDERS`, ramifica `worker.build_vcs` y
   `api._expected_repo`, y cubre la credencial en `insecure_secrets`.

### Una fuente de catálogo nueva

El puerto es `ModelCatalog` (`catalog/ports.py`): `suggestions(base_url)`
devuelve `CatalogEntry` y `knows(base_url)` dice si esa URL está en la fuente.
`read_at` es `None` cuando la última lectura falló. Un adaptador nuevo traduce
su JSON ahí y se inyecta en `app.state.model_catalog`; `GET /api/models/catalog`
no cambia. El worker no importa `agent_review.catalog`.

### El CLI de Claude (025)

El puerto es `ClaudeRunner` (`ports/claude.py`): `run` devuelve stdout. El
worker lo llama en `ensure_claude_artifact` antes de `invoke`, y no vuelve a
llamar si el artefacto de ese `head_sha` ya es válido y se llamó con la misma
plantilla. El tiempo agotado, el
cupo y un proceso caído son excepciones distintas. Un JSON que no es la lista
de hallazgos lo rechaza el worker (`ClaudeInvalidOutput`); el CLI no lo
convierte en «cero hallazgos». El objeto `mode:agent` lo traduce
`adapters/agent_mode.py`: un `evidence` que llega como texto se envuelve en
lista, y `first_evidence` (la cita literal) va delante si la primera evidencia
no la contiene. L0 prueba todas las citas, en orden. Un hallazgo que no cumple el
contrato se descarta, y el log del worker dice cuál y por qué (`#1: evidence:
…`). Si se descartan todos, la salida es inválida. El techo de turnos y el cupo se clasifican por
el **desenlace estructurado** del CLI (`type: result` y su `subtype`), nunca por
buscar palabras en el texto: el informe de una review puede citar
`error_max_turns` o `quota` sin haberlos agotado, y una review de este repo los
cita. La prosa de `stderr` solo decide el cupo cuando el CLI se cayó antes de
emitir su `result`.

El adaptador `SubprocessClaudeRunner` (`adapters/claude_cli.py`) vive en el
servicio `claude-runner`, no en el worker. La etapa `claude-runner` del
`Dockerfile` instala `claude-code`, `bubblewrap` y `socat`, y copia la skill
`ce-code-review`. El ejecutable es `claude`. Sin `claude`, `bwrap` o `socat` el
proceso no arranca. El subproceso recibe `DISABLE_UPDATES=1` y
`--setting-sources user`. El argv pide `/ce-code-review mode:agent base:<merge-base>`,
permite `Read`, `Grep`, `Glob` y `Bash`, deniega edición, `WebFetch` y
`WebSearch`, y usa `--permission-mode dontAsk`. Los techos son los diales
`claude_max_turns` (de fábrica 200) y `claude_timeout_s` (21600). El panel los
publica (sección Claude: el tiempo entre 1 y 21600 s no se apaga; los turnos, 0 o
1–2000) y el worker los manda en `POST /run`; sin ellos, el runner usa los de
fábrica. El `settings.json` del config
dir exige el sandbox: lista estricta `api.anthropic.com`, sin salir de él,
checkout no escribible, `/tmp` sí y `enableWeakerNestedSandbox`
([ADR-0033](adr/0033-skill-fuera-del-nucleo.md)). En Compose ese servicio
lleva `seccomp=unconfined` y el perfil AppArmor `agent-review-claude-runner`
(`config/apparmor/`, cargado por `make apparmor`): sin los dos, `bwrap` no
crea el user namespace y el sandbox no arranca. `apparmor=unconfined` no
sirve en Ubuntu: el perfil `bwrap` del host se engancha a `/usr/bin/bwrap` y
deja al sandbox sin capacidades ([ADR-0040](adr/0040-perfil-apparmor-del-runner.md)).
El test `test_el_perfil_apparmor_del_runner_esta_versionado_y_no_cede_bwrap`
fija que el perfil exista, permita `userns` y ejecute con `ix`. El flag débil evita el
`Can't mount proc` de un `/proc` nuevo dentro de Docker; la jaula ve los
procesos del contenedor.
El entorno del hijo es la lista `CHILD_ENV_ALLOW`: no se construye tachando
secretos. El token de sesión, si el fichero sigue vigente, se inyecta aparte
(`CLAUDE_CODE_OAUTH_TOKEN`); no se hereda del padre. `CLAUDE_CONFIG_DIR` apunta
fuera del checkout. **El hijo no corre como root**: se baja a `nobody` entre
`fork` y `exec`, porque si no el kernel le deja leer `/proc/1/environ`, donde
siguen los tokens del runner por mucho que se borren del entorno en memoria
([ADR-0035](adr/0035-el-hijo-del-runner-no-es-root.md)). Por eso la config se cede
a ese usuario y el hijo recibe `HOME` y `TMPDIR` propios dentro de ella; el
checkout lo sigue escribiendo `git` como root. Si el proceso es root y el usuario
no existe, el runner no arranca. El checkout (`claude_runner/checkout.py`) deja `review` en
el `head_sha` y `base` en el `base_sha`, quita los remotos y no arranca el CLI
sin base o si el fetch de la base falla. `base_sha` es la punta viva de la rama
destino, no la bifurcación: los dos fetch son `--depth 1` y después se
profundiza por pasos (`--deepen` 50, 200 y 1000) hasta que `git merge-base
review base` resuelve. Ese merge-base es el `base:` que recibe la skill. Sin él,
el diff contra la punta mete invertido lo que entró en destino tras la
bifurcación. Si no aparece, el checkout falla cerrado. Un reintento sobre el mismo árbol
suelta HEAD antes del fetch: Git no actualiza la rama que está checked out.
`core.symlinks` queda en falso. Git
corre con un entorno sin los tokens del proceso. La transcripción es el fichero
entero en `claude_session`; el panel la sigue por SSE y la descarga con sesión.
El SSE **siempre termina**: sin transcripción, `404` antes de abrir el stream
(mismo criterio que la consola); con ella, cierra al llegar `finished_at` o, si
el runner murió a mitad, tras `IDLE_S` (180 s) sin una línea nueva. Antes, un
`finished_at` que nunca llegaba dejaba el bucle girando: cada petición se comía un
hilo del threadpool y unas pocas dejaban el panel sin servir.

Sin sesión, `dispatch_job` mueve el job a `reviews:claude:parked` y no llama a
`invoke`, salvo que el job ya traiga `decision` o `fix_resolution`. El aviso
sale una vez (`claim_notice`). `POST /api/claude/session`
(`require_command_session`) escribe el fichero `0600` y suelta solo el motivo
`session`. El job que agota el cupo parkea con `quota` y no se reintenta. El
que agota el tiempo de pared parkea con `ceiling`; si el tope de turnos está activo y se agota, también. El login no lo suelta.
Mientras `reviews:claude:notice:quota` sigue, el job siguiente parkea como
`quota-wait` (no gasta otra llamada) y vuelve cuando el aviso caduca. Un
artefacto ya válido no espera. Con el clúster
([ADR-0038](adr/0038-el-cluster-se-espera.md)) la sonda es
`HttpClaudeRunner.blocker()`: devuelve `None`, `session` o `gateway`, y
`claude_blocker` aparca con ese motivo. `ClaudeClusterLimited` (el `503` del
runner) aparca como `cluster-wait` y pone `reviews:claude:notice:cluster-wait`;
mientras siga, los jobs siguientes esperan igual que con `quota-wait`.

El aviso de parqueo que se manda a Teams **caduca siempre**: 900 s para `quota`
y 300 s para `cluster-wait` (los enfriamientos), y 24 h para `session`,
`gateway` y `ceiling`. El de `gateway` se borra además en cuanto el gateway
responde. `ceiling` no se desbloquea
solo, así que sin fecha el aviso no volvería a salir nunca, ni tras subir el
techo y volver a chocarlo. Caducado, el siguiente parqueo vuelve a avisar.

### Una persona nueva

1. Implementa `ReviewerPort` (`name` + `review(...) -> ReviewerResult`). Acepta
   `context: ReviewContext | None` (008); ignóralo si no usas L1.
2. Valida cada hallazgo con `domain.contracts.validate_finding` y ancla solo en
   líneas **añadidas** del diff. Si la persona emite hipótesis, invoca L0
   (`verification.l0.anchor_finding`), no copies `pre_existing` del modelo y devuelve en
   `unanchored` lo que no ancle.
3. Si depende de una fuente externa, devuelve `tooling_status`. Si no, `None`.
4. Regístrala en `review_assembly.persona_reviewers`, que comparten el worker y el
   harness del gold set. Si es una persona LLM del fan-out,
   añádela a `PERSONA_ROLES`: el factory de `node_prompts`, los marcadores y
   `LLM_REVIEW_ROLES` salen de esa lista. La guía es el markdown del rol, en
   `references/personas/` o, si no está en la skill, en
   `src/agent_review/personas/<rol>.md`. `persona_texts` lo lee y «Restaurar
   valores» lo copia a `guide`. No escribas el enfoque en `reviewer_prompts.py`:
   ahí quedan `PERSONA_ROLES` y las constantes que leen las migraciones
   anteriores. La guía dice qué emitir y qué callar; no le mandes devolver vacío
   si el cambio no es de su área
   ([ADR-0076](adr/0076-lo-comun-primero-y-la-guia-al-final.md)). Declara su superficie en
   `agent_review/gate.py` (clase de fichero, `SURFACE_PATTERNS` o churn): sin
   ella, la puerta de entrada no la admite nunca, salvo que el perfil le dé
   patrones en `scope.surfaces`. Añade el markdown a
   `escritorio/src/config/personaTexts.ts` para que la ayuda enseñe el fichero
   de fábrica. El merge la trata como una persona distinta para la fusión
   ([ADR-0014](adr/0014-criterio-de-merge-entre-personas.md)). Una base ya
   migrada necesita otra migración que añada el rol a `node_prompts` con
   `guide`. Si el fichero entra en la hoja (plantilla, alcance o esquema), el
   manifiesto de `prompt_assembly` tiene que encontrarlo: si no, el worker no
   arranca.
5. Si su rol entra en `models_config.ROLES`, declara el dial `llm_model_<rol>` en
   `Settings` (sección «Motor», vacío por defecto) y su variable en
   `docker-compose.yml` y en `secrets/dev.env` (con `scripts/env.py`); `tests/test_engines.py` falla si falta.
   En el escritorio, nómbralo en `escritorio/src/config/catalog.ts` y, si el nodo
   enseña el modelo, en `escritorio/src/config/nodes.ts`
   ([036](iniciativas/archivo/036-motor-elegido-desde-el-panel/spec.md)).

### Afinar un nodo del grafo (088)

La medida del grafo entero está en
[ADR-0081](adr/0081-barrido-y-examen-del-grafo.md). El orden, según lo que
cambia:

1. Si el cambio solo elige entre salidas ya grabadas (roster, tope o umbral del
   verificador, `severity_gate`, cupo o tope de inline), córrelo con
   `make eval-barrido`. No gasta modelo. Hace falta `recorded_completa.json`
   del caso. Los siete casos del gold set la tienen.
2. Si cambia la guía o el modelo de un nodo, escribe una **candidata de
   configuración** en `tests/eval/candidatas/<nombre>.yaml` con solo las claves
   que cambian. La guía de fábrica de una persona sale de la copia de la skill,
   que no se toca: el cambio va en la candidata. Las de `depth`, `intent` y
   `select` sí son ficheros del repo (`src/agent_review/personas/`); una
   candidata puede overlayarlas sin cambiar el fichero.
3. Mide ese nodo con `make eval-examen NODO=… CANDIDATA=…`. Gasta modelo: el
   nodo va en vivo y el resto se reproduce. El veredicto lleva el ruido de *k*
   pasadas y es el del `conjunto`, que suma los casos medidos. `NODO` es una persona, `orchestrator`, `verifier` o `seams`.
4. Los casos apartados se miden aparte, con `make eval-apartados`: la salida
   solo trae agregados. Cargarlos (`make eval-apartar`) es de una persona.

El barrido vive en `tests/eval/barrido.py`, el examen en `tests/eval/examen.py`
y la candidata en `tests/eval/candidata.py`. El harness no los contiene.

### La guía de un paso del orquestador (088)

La guía de fábrica de `depth`, `intent` y `select` es
`src/agent_review/personas/<paso>.md`, sin cabecera de fecha: «Restaurar
valores» y la migración `0028` leen esos bytes. El grafo la recibe en
`build_graph(orchestrator_guides=...)`; el worker pasa la del dial
(`review_assembly.graph_arguments`) y el harness, la de `Settings()`, que es la
de fábrica. El contrato de salida (`orchestrator._CONTRACTS`) no se toca desde
la guía. Cambiar el fichero cambia la huella de las llamadas del orquestador:
hay que regrabar el gold set y poner las huellas nuevas en
`tests/test_orchestrator_guides.py`. `orchestrator.step_guide` ya no lo llama
el grafo; sirve para comparar la fábrica con la copia de la skill o para
regenerarla si se decide traer un cambio de la skill
([ADR-0080](adr/0080-guias-del-orquestador-en-el-repo.md)).

### Documentos de contexto del perfil (`context_docs`)

En el perfil del repo revisado (YAML):

```yaml
context_docs:
  glossary: CONTEXT.md
  decisions:
    - docs/adr/0013-secretos-por-entorno-fail-closed.md
  extra: ["docs/operacion.md#2"]
```

`scope` los lee una vez al `head_sha` (con recorte de sección si hay `#N`) y viajan
en `ReviewContext.docs`. El `LlmReviewer` los mete en cada lote bajo
`llm_context_max_chars` sin desplazar el diff. Sin la clave, solo hay fichero
completo del hunk.

### Un proveedor de modelo nuevo

1. Declara el proveedor y sus modelos en el registro, el dial documento
   `models_registry` (se publica como YAML en `POST /config`; ver
   [operación §2](operacion.md)): `protocol`, `base_url`, `api_key`
   (vacía o referencia `${VAR}`) y, por modelo, sus capacidades (`json_mode`,
   `context_window`). Si los despliegues nuevos deben traerlo de fábrica, añade una
   migración que lo escriba (§3, «Una migración nueva»).
2. Añade el campo del secreto a `Settings` con `Secret(origin="tercero", …)` y a
   `secrets/dev.env` (§3 de `operacion.md`: `make env-edit`). Publicar una referencia
   a algo que no sea un `Secret` de tercero responde `400`; el registro no lee el
   entorno crudo.
3. Bindealo a los roles que corresponda. El código no conoce nombres de modelo.
   Para usar el **mismo modelo con otros parámetros** en un rol (p. ej. el revisor
   que razona y el fixer que no), declara otra entrada con `api_model` (el nombre
   real en la API) y `params` (se aplican encima de los `defaults` del proveedor):
   es `deepseek-v4-flash-revisor` en el registro ([021](iniciativas/archivo/021-razonamiento-visible/spec.md) R10).
4. Cubre el contrato en `tests/test_live_models.py` (`-m live`): es lo que verifica
   que las capacidades declaradas se cumplen, cosa que `/v1/models` no publica.
5. El adaptador pide **siempre** *streaming* y acepta una respuesta normal si el
   proveedor lo ignora; el razonamiento (`reasoning_content`) sale en
   `LlmReply.reasoning` y, a trozos, por el `on_reasoning` opcional (021 R1/R2). Un
   adaptador nuevo que no razone puede ignorar `on_reasoning`.
6. Si el proveedor **no** habla `/chat/completions`, añade un adaptador de
   `LlmPort` y ramifica el registro por `protocol`
   ([ADR-0015](adr/0015-registro-declarativo-de-modelos.md)).

### Una herramienta estática nueva (p. ej. `deptrac`)

Hoy `ToolingReviewer` solo interpreta PHPStan. Hace falta:

- un parser para la herramienta;
- añadirla a `expected_tools` del perfil (la barrera esperará su artefacto);
- que el CI la publique.

Antes de invertir aquí, recuerda que la ingesta es un puente desechable
([ADR-0004](adr/0004-ingesta-diferida-por-artefacto-del-ci.md)).

### Un tipo nuevo en el estado del grafo

Añádelo a `checkpointer._STATE_TYPES`, y también cualquier tipo del dominio que
lleve dentro (un enum en un campo, por ejemplo). Si no, langgraph-checkpoint 4
bloquea su deserialización y el valor vuelve como `str` o `dict` al reanudar un
hilo; el log dice `Blocked deserialization`. `test_la_allowlist_cubre_los_tipos_anidados`
recorre `ReviewState` y los campos de cada tipo registrado, y falla si falta uno.
Ejemplo: `ReviewCoverage`, `SkipReason` y `FileClass`
(012), o `Verdict` / `VerificationResult` (009), con un test de pausa y reanudación
en `test_checkpointer`. Los **read models** derivados (como el recorrido de
019, `domain/trace.py`) no van aquí: no viajan por el estado.

### Un verificador adversarial (009)

El `VerifierPort` (`ports/verifier.py`) es el segundo juicio entre `merge` y
`policy`. El adaptador `LlmVerifier` (`adapters/llm_verifier.py`) usa el bucle
`run_tool_loop` y un lector de `build_reader_factory` (016); el *prompt* **refuta**.
El nodo le pasa `repo`, `head_sha`, `base_sha` y el `diff` para que el lector pueda
comparar con la base (`pre_existing`) y sembrar el modo degradado. `Verdict` y
`VerificationResult` viven en `domain/models` (el puerto los reexporta)
para viajar en `ReviewState.verifications` y en `ReviewOutcome.verifications`.
`SiteVerifierPort` añade `verify_site`, que juzga de una vez los hallazgos de un sitio y
dice cuáles son el mismo defecto (`defect_ids`,
[ADR-0090](adr/0090-un-veredicto-por-defecto.md)). Un puerto que solo tenga `verify` va
uno a uno y no funde nada: sirve para un doble de test.
`GrouperPort` propone repetidos que la cercanía no ve
([ADR-0092](adr/0092-un-agrupador-junto-a-la-cercania.md)). Devuelve posiciones, no lanza
por un fallo del modelo y lo monta `build_grouper`, con el contador del verificador.

Al extenderlo:

1. **Inyección como el fixer**: `build_verifier` en el worker, que arma el puerto
   con `review_assembly.llm_verifier`; `build_graph(..., verifier=None)` es paso
   directo. No construyas el puerto dentro del grafo.
2. **Independencia del modelo**: el dial `llm_model_verifier` no puede coincidir
   con el de una persona encendida. Lo rechazan `for_review`, al montar, y
   `check_choice`, al publicar con el motor `llm`.
3. **Candidatos acotados**: el nodo filtra por umbral, grounded y
   `verifier_max_findings`, que cuenta sitios del código; el presupuesto es el de la review (017), no el del fix.
4. **No toques `severity`**: solo `verification`, evidencia y, en `CONFIRMED`, el
   `failure_scenario`. El gate de 011 es el dueño de la severidad publicada.

### Trazar una frontera que LangGraph no ve (079)

LangGraph emite un *run* por nodo solo. Lo que un nodo llama por su cuenta (un
modelo, una lectura, un servicio HTTP) no sale en LangSmith si su frontera no lo
abre. Para trazarlo, envuelve la llamada en `tracing.boundary_run` y cierra con
`finish`:

```python
with tracing.boundary_run("claude-runner", run_type="chain", inputs={...}) as run:
    stdout = self._post_run(...)
    run.finish({"stdout": stdout})
```

- Fuera de `tracing.py` nadie importa `langsmith`. Fuera de un contexto de traza,
  `boundary_run` no crea nada.
- Una excepción de la llamada cierra el *run* con error y se relanza la misma. Un
  fallo del SDK al abrir o al cerrar se registra, y la llamada sigue sin *run*.
- Las entradas y las salidas pasan por el anonimizador: se tapan los secretos y se
  recorta lo grande por la ruta de la clave (`LARGE_KEYS`, más de 256 KiB). No
  metas contenido que ya viaja en otro *run*. Una lectura del bucle lleva la ruta y
  el tamaño, no el fichero, que ya va en el prompt del turno siguiente.
- Un modelo nuevo no necesita nada: `ModelRegistry._build` envuelve cada puerto en
  `TracedLlm`, que escribe `messages` y `choices` (las únicas rutas que pasan
  enteras) y `usage_metadata`.
- Fíjalo en `tests/test_tracing.py` con `RecordingClient`.

### Leer el recorrido de una review (sin grafo)

`trace.read_trace(saver, thread_id)` (`src/agent_review/trace.py`) reconstruye del
checkpointer qué nodos corrieron, en qué orden y dónde está parada la review. Es
intencionadamente independiente del grafo compilado (D1 de la iniciativa 019): se
apoya solo en `BaseCheckpointSaver.list` y en la convención de LangGraph para las
aristas de salida (`branch:to:<nodo>` y los `Send` del fan-out en `__pregel_tasks`).
El proceso que lo consume construye su saver con
`checkpointer.build_reader_checkpointer` (solo lectura, sin `setup()`), nunca con el
`build_checkpointer` del worker. Si LangGraph cambia esa convención, lo delata
`tests/test_trace.py::test_recorrido_coincide_con_get_state_history`.

Un nodo nuevo necesita su rama en `_output_of` y su nombre en `trace.OUTPUT_NODES`
(075 D2). `test_todo_nodo_de_los_dos_grafos_tiene_rama_en_output_of` falla si un
nodo de `build_graph` o de `build_claude_graph` no la tiene. Si el nodo decide algo
que no queda en el estado, escribe un canal con el dato, como `notified` o
`quota_left_out`. La ficha no adivina.

### Progreso del worker y envoltura de nodo (019)

El `ProgressPort` (`ports/progress.py`) anota, por review, el nodo en curso
(`start_node`/`finish_node`) y limpia la marca (`clear`). Es **best-effort**: sus
helpers (`start_node`, `finish_node`, `clear` del módulo) nunca propagan un fallo, y
`RedisProgress` degrada solo. Hay dos adaptadores y ambos pasan el mismo contrato
(`tests/test_progress.py`): `RedisProgress` (hash `reviews:active:<key>` con scripts
Lua atómicos, cuenta ramas del fan-out) y `NullProgress` (no-op, el default del
worker sin panel).

Se elige por configuración (`build_progress`, como `build_chat`), y **no** se editan
los nodos: se envuelven en un único punto, el *seam* de `graph/wrapper.node_wrapper`
(019 D2), aplicado al registrar cada nodo en `build_graph`. La 018 añadirá su traza
en ese mismo *seam*, no en una segunda envoltura. Al extenderlo, dos reglas:

1. **Preservar la firma del nodo** (`functools.wraps`): LangGraph lee de ella el
   `Runtime` que inyecta a `reviewer` y la `RetryPolicy` del nodo. Una envoltura que la
   pierda rompe el fan-out o el reintento (riesgo R1 del plan; lo fija `test_progress`).
2. **No tragarse excepciones**: el `finally` cierra la marca, pero deja pasar el
   `interrupt` (pausa) y el error del nodo.

El mismo *seam* comprueba la **cancelación** (019 W4): un `cancel: CancelCheck | None`
opcional que recibe `build_graph` igual que el progreso (no un estado global de módulo).
Si la review tiene marca `reviews:cancel:<key>`, la envoltura lanza `Cancelled` **antes**
de entrar al nodo. Al añadir un chequeo nuevo, dos reglas más:

3. **La frontera es el único punto seguro**: LangGraph no cancela un `invoke`, así que
   el aborto cae **entre** nodos, nunca a mitad de uno (riesgo R5).
4. **La marca no basta para una pausa**: una review pausada no pasa por ninguna
   frontera. Su cancelación viaja como un `ReviewRequest` marcado (`cancelled=True`) y
   `_consume` la aborta **antes** de tocar el grafo; comprobarlo después del `invoke`
   reanudaría la pausa y publicaría.
5. **La marca es un tombstone**: el worker no la retira al abortar. Sin hilo, cualquier
   job rezagado de la misma review (la reanudación del fix-worker, una decisión
   encolada) arrancaría desde `START`; la marca, con su TTL (`CANCEL_TTL_S`), hace que
   `_consume` lo aborte. «Reintentar» y «Eliminar» la retiran. Por la misma razón una
   pausa de **fix** no se marca: la marca abortaría el job que resuelve la wave.

### La web del panel (019)

El panel (`web/`) es CQRS-lite ([ADR-0020](adr/0020-panel-como-servicio-aparte.md)):
**lee** y **encola comandos**, nunca muta el estado del grafo. Al extenderlo:

1. **Un puerto por fuente**: el estado (Redis) y el recorrido (Postgres) viven tras
   `PanelReadModel`; los endpoints se prueban con un fake en memoria, sin Redis ni
   Postgres. Un adaptador nuevo (otra fuente) se añade sin tocar los endpoints.
2. **La semántica de los comandos vive en `web/commands.py`**, no en los endpoints:
   `CommandService` resuelve cada comando contra la cola y el inbox y devuelve un
   `CommandEffect`. Los endpoints solo validan la sesión (`require_operador`) y traducen
   el `CommandError` a `409`. Antes de añadir un comando, decide su semántica por estado
   (spec §5.4/§5.5) y su efecto. Una **decisión humana** ([022](iniciativas/archivo/022-decision-humana-en-el-panel/spec.md))
   no tiene semántica propia: se construye con `build_decision` (`decision.py`), la misma
   del CLI, la API y Teams, y se encola.
3. **La bandeja no es otro validador.** `GET /api/bandeja` lee las pausas
   humanas sin sello. `POST /api/bandeja/{key}/decision` llama a
   `DecisionSubmitter`, el mismo que la tarjeta. El detalle, si el proceso tiene
   Redis, usa ese submitter: no vuelvas a encolar una `HitlDecision` al lado.
4. **La sesión viaja por cabecera o cookie**: `require_session` acepta
   `X-Panel-Session` (CLI, tests) y la cookie `panel_session` (navegador). Un endpoint
   nuevo que ejecute algo usa `require_operador`, nunca `require_session` a secas.
5. **Lanzar una review no llama al VCS.** `POST /api/launch` (`web/launch.py`)
   parsea la URL y encola `launch=True`. El commit lo lee `resolve_launch` en el
   worker, antes de `graph.invoke`
   ([ADR-0029](adr/0029-lanzamiento-desde-el-panel.md)).
6. **Eliminar no borra el hilo en el panel.** `POST /api/reviews/{key}/forget`
   sube `reviews:generation:<key>` y encola `forget=True`. El worker borra hilos,
   artefactos y estado local ([ADR-0034](adr/0034-olvidar-una-ejecucion.md)) sin
   montar los modelos fijados ni consultar el runner ([ADR-0042](adr/0042-motor-y-modelo-por-review.md)). Un
   job con generación menor no corre. Un lanzamiento nuevo adopta la vigente al
   resolver el SHA. Los comentarios del PR se quedan. `POST /api/reviews/{key}/relaunch`
   es ese borrado y, al terminar, un lanzamiento nuevo con el motor publicado.
   Ninguno de los dos borra una review que un worker tiene en su lista
   `processing` (`ReviewQueue.in_flight`): responden `409`. Se mira antes de
   subir la generación y otra vez después de retirar la cola, para cerrar la
   carrera con un worker que la tome en medio. Un lanzamiento sin SHA cuenta
   para todo su PR y pipeline hasta que el worker lo reescribe con el SHA
   resuelto (`rekey_inflight`).
7. **Un descarte sin recorrido no es un 404.** Si `trace` no existe y la clave
   está en la DLQ, el detalle pinta el motivo y el campo `error` (log de los
   intentos). El worker lo acumula en `reviews:failure:<review_key>` y lo copia
   al descartar. Un fallo del `claude-runner` incluye el `detail` de la respuesta,
   no solo el código HTTP. La ficha de una review con recorrido tiene el mismo
   apartado **Log**: el motivo leído del estado (`source_status`, ficheros sin
   revisar) y las líneas de `reviews:journal:<review_key>`, que no se borran al
   terminar.

### La interfaz

La interfaz es el escritorio. `web` sirve la API JSON y no un build: la raíz
responde `404` y un endpoint que no existe sigue siendo `404` JSON
(`tests/test_web_spa.py`). Cómo se extiende el escritorio está más abajo.

### Un dial nuevo (027, 039, 040)

1. Declara el campo en `Settings` con `Annotated[tipo, Dial("Sección", "ayuda")]` y su
   valor de fábrica. La sección es una de `panel_config.SECTIONS`. No va en
   `secrets/dev.env`: `make env-check` lo rechazaría y el proceso lo ignoraría igual.
   Si sustituye a una variable de entorno, añade esa variable a
   `settings.RETIRED_VARIABLES` con el motivo y quítala de `docker-compose.yml`.
2. Si su valor de fábrica no es el que quieres en los despliegues que ya existen, añade
   una migración que lo escriba en el documento publicado. Si no, basta con el default:
   un dial que falta en el documento usa el de fábrica hasta la siguiente publicación.
3. Ponle nombre y explicación en `escritorio/src/config/catalog.ts` y añádelo a
   `_CATALOG` de `tests/test_panel_config.py`.
4. Léelo de los `Settings` **efectivos**, no de los de arranque: el grafo los recibe
   montados por review; lo que vive en el bucle del worker, de `LiveDials` (se relee
   al tomar cada job y antes de cada poda). Un proceso que no lee Postgres
   (`fix-worker`, `sandbox-runner`, `claude-runner`) lo recibe dentro del job o de la
   petición, sellado por el worker, como `FixJob.max_attempts` o los techos del CLI
   en `POST /run`.
5. Si enciende una integración con secretos, añádelo a
   `settings.INTEGRATION_SWITCHES` con las condiciones de `_FEATURES` cuyos secretos
   necesita: el worker anunciará lo que falta y el panel no lo dejará encender
   incompleto.
6. Si un proceso solo lo lee al arrancar («Cuenta al volver a arrancar»), declara
   qué servicios lo leen: `Dial(..., restart=frozenset({"worker"}))`. Sin eso, el
   panel de cambios no avisará de que hay que reiniciarlos
   ([ADR-0059](adr/0059-reinicio-pendiente-calculado.md)). El servicio tiene que
   estar en `RESTARTABLE_SERVICES` o ser `web`; un test lo exige.

**Un dial documento** (un objeto, no un escalar) se declara con
`DocumentDial("Sección", "ayuda", loader="módulo:función")`: el cargador recibe un
`Mapping` y lanza si no arrancaría, y es lo que valida al publicar. Su valor de
fábrica es `Field(default_factory=_seed("NOMBRE_SEED"))`, una constante escrita en
`agent_review.migrations` que siembra su propia migración (`with_document`). El
escritorio lo edita como YAML, con `YamlField`. El servidor valida al publicar con el cargador
del dial y responde `400` con `field` y la línea («YAML inválido (línea 7): …»), que
el cliente pinta bajo el campo de ese dial (040 IM16). El texto viaja sin recortar
para que esa línea sea la del campo.

### Una migración nueva (039)

Añade una `Migration(versión, nombre, función)` al final de `MIGRATIONS` en
`src/agent_review/migrations.py`, con la siguiente versión libre. La función recibe la
conexión ya dentro de la transacción y del cerrojo: no abras otra ni hagas `commit`.
Una migración publicada no se edita ni se renumera; para corregirla, añade otra. Un
valor de datos va escrito en la migración, no leído del código vivo, que puede cambiar.
Pruébala en `tests/test_migrations.py` con `PANEL_CONFIG_TEST_DATABASE_URL` apuntando a
un Postgres desechable, nunca al de desarrollo: los tests borran las tablas. `make ci` se los
salta. Si solo cambia el esquema y no escribe diales, añádela a `_SOLO_ESQUEMA`.

### El escritorio (038)

`escritorio/` es la interfaz (Vite, React 19, Ant Design 6, Dockview 8).
`web` no lo sirve: en Compose lo hace nginx, el servicio `escritorio`, y
reenvía `/api` a `web`.
`make escritorio-install` una vez, `make escritorio-check` (tipos, tests y
build) y `make escritorio-dev` (Vite en `:5174`, proxy de `/api` y `/config` al
`web` de `:8090`). Los nombres de los diales viven en
`escritorio/src/config/catalog.ts`. Un dial nuevo del servidor se pinta igual,
en «Otros», para que el formulario siga completo. Cada fila compara con lo publicado
(`initial`): «Restaurar» vuelve ahí y «Valor de fábrica» pone `factory`.

La ficha se navega con tres pestañas fijas a la izquierda, en este orden:
Revisión, Grafo y Despliegue. No tienen botón de cerrar. Revisión decide cómo
es una revisión: Motor, Nodos, Registro de modelos, Alcance y autonomía, Vida
de una revisión y Claude. Un dial que esta versión no nombra cae en Sin
clasificar, en esa misma pestaña, y sigue en el formulario. Grafo es la
mecánica del motor de revisores: Lotes y coste, Lectura, Verificador, Parches
y Reintentos. Con el motor Claude esas secciones no se listan, porque ese
grafo no las lee; el valor sigue viajando al publicar. Despliegue junta cada
servicio con su interruptor, sus números y sus secretos: Servidores (el estado
de cada contenedor y qué hace, sin diales; el operador reinicia los procesos
que vuelven solos;
[045](iniciativas/archivo/045-estado-de-los-contenedores/spec.md),
[046](iniciativas/archivo/046-reinicio-de-un-servicio/spec.md)), Arranque (escribe
`data/stack.env` y arranca el perfil `stack`;
[050](iniciativas/archivo/050-escritorio-arranca-el-stack/spec.md)), Entorno,
Repositorio, Panel, Teams, Runner de Claude, Sandbox, Ingesta y Credenciales.
Repositorio abre con el bloque Proveedor (`ProviderBlock`): el selector y el
token del elegido, que guarda en `data/stack.env`. Los diales de debajo son los
del proveedor elegido, no solo los del que corre
([053](iniciativas/archivo/053-selector-de-proveedor-vcs/spec.md)). Si hay cambios sin
publicar, un panel a la derecha de la pantalla lista cada uno con el valor
publicado, el nuevo y Deshacer. Descartar y Publicar están en ese panel, que no
forma parte de la disposición guardada: aparece y desaparece con el borrador.
Ese panel también avisa de qué servidores habrá que reiniciar (con `startup`
del documento) y, una vez publicado o guardado, sigue a la vista con el aviso y
el botón Reiniciar mientras `GET /api/stack/pending` diga que falta algo
(`src/restart/pending.ts`). La ficha que sigue
al menú se titula con la sección que muestra y cambia de nombre al elegir otra.
El botón derecho sobre una sección abre «Abrir en pestaña nueva»: esa sección
queda en otra pestaña del mismo grupo, con su nombre, y no sustituye a las que
ya están. Si esa sección ya tiene pestaña, se muestra esa.
Lo que el worker o el panel pueden leer de Postgres se edita y se publica
(migración `0012`). Una clave del perfil `stack` se añade en `FIELDS` de
`src/agent_review/stack_file.py`: Arranque la enseña (o la sección que diga su
`section`) y `data/stack.env` la guarda. La fila no muestra el valor de un
secreto; `choices` limita los valores que se aceptan. Un dial no va en ese fichero. La
disposición guardada es la versión 4; una anterior se descarta.

### La ayuda de una sección del escritorio (084)

La ayuda vive en `src/agent_review/help/<sección>/`, un markdown por página;
`web` la sirve en `/api/help` y el panel `help` del escritorio la pinta con
`react-markdown` y los componentes de antd. El botón de la barra de título y
`F1` abren la página cuya cabecera declara `panel:` igual al componente de
Dockview de la pestaña activa (`src/help/context.ts`); si no hay, la portada de
la sección del menú. Para dar ayuda a una sección nueva:

1. Crea `src/agent_review/help/<sección>/` con `index.md` (`kind: indice`),
   `glosario.md` (`kind: glosario`), una `pantalla-*.md` por pantalla
   (`kind: pantalla` y `panel: <componente>`) y los capítulos del manual
   (`kind: guia`, con el número en el título y el orden en `order`), con nombre
   por lo que se quiere hacer (`probar-un-cambio.md`). Lo que se explica es el
   manual; la página de pantalla solo dice qué es cada cosa y enlaza.
   La cabecera YAML lleva `title`, `order`, `kind`, `summary` y, en las
   pantallas, `panel`. El cuerpo no repite el título como `#`.
2. Si la sección del menú del panel de control tiene otro nombre, añádelo en
   `DESK_NAV_SECTION` de `src/help/context.ts`.
3. En el glosario, cada término es un encabezado con `{#id}`; su primer párrafo
   es la definición corta del tooltip: texto plano, sin enlaces. Se lee sola,
   sin el título delante: dice qué significa y qué hacer con ello, no repite la
   etiqueta ni otro tooltip, y cabe en 200 caracteres.
4. Envuelve los términos de la pantalla en `<HelpTip term="id" section="…">`.
   Un valor que viene de la API (un resultado, un motivo) se traduce a su nombre
   y a su id en un mapa como `src/help/evalTerms.ts`: la pantalla enseña el
   nombre, nunca el código.
5. Enlaces internos sin `.md` (`glosario#fallos-encontrados`, `../inicio/index`); avisos con
   `> [!TIP]`, `> [!NOTE]`, `> [!WARNING]` o `> [!TECH]` (el detalle técnico).
   Escribe para quien no conoce el proyecto: las palabras del código van en un
   recuadro `[!TECH]` o en el cuerpo del glosario.

`test_help_content` comprueba los enlaces, las anclas, los paneles y los ids de
los tooltips; `make docs-check` no mira los enlaces de la ayuda porque van sin
`.md`.

### Un lector de contexto nuevo
El `ContextReaderPort` (`ports/context.py`) da el repo a un modelo que razona: tres
operaciones de **solo lectura** —`read_file`, `grep` y `list_dir`— que el
bucle `run_tool_loop` (`adapters/tool_loop.py`) sirve turno a turno. Los **modos**
(`mode` de lectura y de patrón, `path`/`ref`, `files_only`, `glob`, `depth`) son
parámetros del puerto, no operaciones nuevas; un adaptador que no puede servirlos
lanza `ToolError` en vez de ignorarlos. Desde 023 el
puerto no devuelve `str`/`list`: devuelve **value objects** ([ADR-0026](adr/0026-contrato-de-lectura-con-tamano-real.md)):

- `ReadResult(content, total_bytes, truncated, served_range)`, o `None` si la ruta no
  existe o está vetada. Si existe pero ahora no se pudo leer (VCS caído, 5xx), el
  adaptador lanza `ReadUnavailable`, un `ToolError`: el verificador no la toma por
  ausente. `total_bytes` es el tamaño **real** del fichero en bytes UTF-8
  antes del rango y del recorte; `None` si la superficie no lo conoce.
- `ToolResult(items, total, truncated)` para `grep` y `list_dir`; `total` cuenta lo que
  había antes del tope y `None` significa «no medido», nunca cero.

Hay tres adaptadores y todos pasan el mismo test de contrato:

1. **`FixtureContextReader`** (`adapters/context_fixture.py`): sirve un directorio
   local (y, con `base_root`, el arbol de `base` para `ref="base"`). Es el lector
   determinista del *replay* ([ADR-0017](adr/0017-replay-determinista-con-fingerprint.md))
   y el que usa el gold set (`fixtures/head`, `fixtures/base`). No sirve lo que un
   repositorio no versiona y Python deja junto al código (`__pycache__`, `*.pyc`):
   cambia con cada máquina y cada ruta, y en un `grep` rompía el *fingerprint* del
   turno siguiente. Los tests que importan el código de un caso lo hacen sin
   escribir bytecode (088 AF6).
2. **`VcsContextReader`** (`adapters/context_vcs.py`): modo degradado por
   `VcsPort.get_file`. Sin árbol, `grep` y `list_dir` solo ven lo ya servido y los
   ficheros del diff; conviene sembrarlo (`seed`/`seed_findings`). El lado `base` lo
   lee en `VcsPort.merge_base`: GitHub lo da con `compare`; `twg` no, y entonces
   `ref="base"` no se sirve.
3. **`WorkspaceContextReader`** (`adapters/context_workspace.py`): HTTP contra los
   `/workspaces` del `sandbox-runner`; es el único que hace `grep` del árbol completo.
   El runner profundiza el clon hasta el merge-base (`git_merge_base.py`) y sirve
   ahí `ref="base"`; si no aparece, no lo sirve.

**El lado `base` es la bifurcación.** El `base_sha` del PR es la punta viva de la
rama destino. Leer o diffear ahí hace pasar por «antes del PR» lo que entró en
destino después de abrir la rama. Ningún lector sirve la punta como `base`: o el
merge-base, o nada.

Encima de cualquiera de ellos puede ir un **`CachingReader`**
(`adapters/context_cache.py`, 023 C1): un decorador que comparte un caché **por
review** y cachea solo `read_file` (inmutable para una `ref` fija). `grep` y
`list_dir` no se cachean porque en el lector VCS dependen del *seed* del lote.
Aparte, el `ReadingRegistry` (`ports/context.py`) es el registro de lecturas de la
review: prueba las citas `path:line` (solo `full`/`range` de la misma `ref`) y
alimenta el bloque `LECTURAS` cuando `review_tools_read_state` está encendido.

Para añadir uno: implementa los tres métodos, respeta `is_denied` (rutas vetadas) en
**todos** los niveles de `list_dir`, usa `slice_lines` y `truncate_bytes` de
`ports/context.py` (no reimplementes el corte) y añade el adaptador
a `build_reader_factory` (`adapters/context_factory.py`) con su degradación. Distingue
los dos fracasos: una **lectura** imposible (`read_file` de algo ausente o vetado)
devuelve `None`; una **petición** imposible (rango invertido, `depth < 1`, patrón no
portable, `list_dir` de una ruta que no existe o que es un fichero) lanza `ToolError`
con un mensaje accionable, para que el modelo corrija en el turno siguiente. Un
directorio **vacío** sí es un `ToolResult` vacío: vacío e inexistente no se confunden
(L1 de 023). La fábrica
es lo que ve el consumidor: recibe `(repo, head_sha, base_sha)` y devuelve el puerto,
de modo que el bucle no sepa si detrás está el runner o el VCS. Un fallo del lector
dentro del bucle se sirve al modelo como error y la review sigue. Cubre el contrato en
`tests/test_context_ports.py` (paramétrico sobre los tres adaptadores) y el adaptador
nuevo en su propia suite.

### Una fuente de presupuesto nueva

El `BudgetPort` (`ports/budget.py`) cuenta tokens **por review** (`reserve`,
`commit`, `remaining`), con un contador compartido por el fan-out y el fix. Hay dos
adaptadores y ambos pasan el mismo test de contrato:

1. **`InMemoryBudget`** (`adapters/budget_memory.py`): `dict` por `review_key` con un
   `Lock`. Es el de los tests, el *replay* y el despliegue sin Redis.
2. **`RedisBudget`** (`adapters/budget_redis.py`): script Lua atómico (`INCRBY` con
   comprobación de tope y TTL). Es lo único que ven a la vez las ramas paralelas del
   fan-out y el `fix-worker`. Si Redis no responde, cae a un contador local.

Para añadir uno: implementa la semántica de `remaining` (`total − confirmado −
reservado sin confirmar`, que fija `tests/test_budget.py`), trata `False` de
`reserve` como vinculante y devuelve la reserva con `commit(..., 0)` en el error. Al
consumidor le llegue el puerto, no un entero: `reserve_tokens`/`release_tokens`
encapsulan las dos reglas para que ningún consumidor olvide mirar el resultado.

### Una receta nueva en el sandbox

Declárala en `checks:` del perfil y, si toca, en `verify:`. Es una decisión humana
revisada. El runner no ejecuta nada que no esté declarado y nunca usa una shell.

### Una fuente de razonamiento nueva (021)

El razonamiento tiene un solo punto de captura
([ADR-0023](adr/0023-razonamiento-por-streaming-y-stream-de-redis.md)):

1. **El adaptador** del modelo emite cada trozo por el `on_reasoning` opcional de
   `LlmPort.complete` y lo deja entero en `LlmReply.reasoning`. Un adaptador que no
   razone lo ignora; uno nuevo que sí razone solo tiene que llamarlo.
2. **Quien llama** solo pasa `on_reasoning` si alguien escucha (los dobles de test no
   tienen por qué aceptarlo) y le añade el contexto en un `ReasoningEvent` (`start`,
   `reasoning`, `end`, `error`; persona, lote *i/N*, `meta`).
3. **El destino** es un `ReasoningSink`: `emit_safely` lo hace *best-effort*. El
   adaptador Redis agrupa trozos y escribe `reviews:reasoning:<review_key>`; el panel
   lo lee con `ReasoningReader` y lo sirve por SSE (`web/reasoning.py`).

Para que otro rol (el fixer, el verificador de 009) emita su razonamiento, pasa el sink
al construirlo y emite con su `role`: el panel lo agrupa solo.

### La consola en vivo del sandbox (019)

`ContainerRuntime.start` acepta un `on_line(stream, line)` **opcional** con `stream`
en `{"stdout", "stderr"}`. El `Verifier` lo conecta al `ConsoleBuffer` (memoria del
runner, indexado por `run_key`) y `GET /verify/{run_key}/console` sirve ese buffer como
SSE. Para añadir una fuente de consola nueva basta con emitir por `on_line`: es
*best-effort* y nunca altera el `VerifyReport`, que se sigue acumulando por separado
(019 W8). El buffer es efímero: no persiste y un reinicio del runner da `404`.

### Cambiar la política

La política es el dial documento `autonomy_policy` y el techo, el dial `max_autonomy`:
se cambian publicando, no en el código
([operación §2](operacion.md)). Claves válidas en `when`:
`protected_subject`, `severity`, `autofix_class`, `confidence` y `paths`; una
desconocida se rechaza al publicar (`validate_policy_document`). Un campo nuevo de
`when` es código: añádelo a `_WHEN_FIELDS` y a `_check_condition` de
`policy/engine.py`, con un test en `test_policy` que lea `tests/fixtures/autonomy.yaml`.
Subir `max_autonomy` es un cambio de comportamiento: publícalo solo con revisión.

### El canal de chat (Teams u otro)

El worker solo conoce `ChatPort` (`ports/chat.py`): **encola** un `ChatNotice` vía
`OutboxChatAdapter` (`chat_outbox.py`). `notify` devuelve `False` si la outbox no
respondió y el aviso se perdió: `notify` lo deja en `notified` como `perdido` (075).
Un adaptador nuevo que no lo sepa devuelve `None`. El transporte vive en `teams_bot/`:

1. **Egress:** `TeamsBotService` drena `reviews:notices` y publica con
   `ChannelTransport` (hilo por PR, edición de tarjeta).
2. **Ingress:** `CardIngress` traduce las acciones; `sdk_handlers` cablea el SDK.
   La decisión pasa por `build_decision` y se **encola** en `reviews:jobs` (C4): el
   bot no reanuda el grafo. Un lote de `pause_kind=publication` entra por
   `submit_batch` y no se acepta sobre una pausa del motor `llm`. Al encolar, el
   bot borra el mensaje. Un `ChatNotice` `withdraw` hace lo mismo desde otro
   proceso (la bandeja). Un aviso de pausa con la pausa ya sellada se descarta.
3. Un canal nuevo (Slack, etc.) es otro consumidor de la outbox + otro ingress; el
   worker y el grafo no cambian. El SDK de Teams solo se importa en
   `sdk_client.py` / `sdk_handlers.py`.
4. Tests con fakes del cliente y de la outbox (`test_teams_*`, `test_hitl_e2e`);
   sin Teams real.

## 4. Invariantes que no se rompen

- **Cero escrituras en el repo revisado.** No puede existir ningún camino a commit,
  push o creación de ramas.
- **La historia git que ve una persona llega hasta el merge-base.** `git_blame`,
  `git_log` y `git_show` las construye el runner con argv cerrado (ruta, rango o
  un sha que ya está en el rango). Una línea del borde no lleva autor ni fecha.
  Un sha de fuera no se muestra. Sin runner, el protocolo no las nombra
  ([066](iniciativas/archivo/066-herramientas-de-lectura-git/spec.md)).
- **El diff del clon no sirve una ruta vetada.** El filtro mira el path `b/`,
  el path `a/` y las líneas `rename`/`copy`. Si el cuerpo pasa de 32 MiB, el
  proceso se mata y esa fuente no sirve: no se devuelve un diff truncado.
- **Un nodo con efectos externos es idempotente**, porque se reintenta.
- **El grafo `llm` se monta en un solo sitio.** Personas, verificador y
  argumentos de `build_graph` salen de `review_assembly` a partir de los diales;
  el worker y el harness del gold set solo ponen sus puertos. Un argumento nuevo
  de `build_graph` que salga de un dial va en `graph_arguments`, no en el worker:
  si no, la medida corre un grafo distinto del de producción
  ([088](iniciativas/archivo/088-evaluador-que-afina-el-grafo/spec.md)). Lo fijan los
  tests `test_build_runtime_fija_*` de `test_worker`.
- **El id de un hallazgo lleva su persona**, también cuando el modelo trae el
  suyo (`_persona_id`). Todo el estado va por id: dos personas con el mismo id
  se pisarían en `finding_sources`, en los veredictos y en las lecturas.
- **Todo nodo de los dos grafos tiene rama en `trace._output_of`**, también para el
  paso que no hizo nada ([075](iniciativas/archivo/075-recorrido-que-cuenta/spec.md) D2).
  Lo fija un test de contrato contra `trace.OUTPUT_NODES`.
- **El resultado de `verify` no depende del orden de llegada.** Con candidatos en
  paralelo, `verifications`, `merged` y las sumas se arman en el orden de los
  sitios, y cada rama corre en una copia del contexto del nodo
  ([080](iniciativas/archivo/080-consumo-de-la-review/spec.md) D3).
- **Antes de la guía, el prompt de una persona no depende del rol.** El sistema
  es el mismo para todas las personas de la review, y el contexto y el material
  sin el cuaderno, para todas las del lote. Un byte del rol antes de la guía
  rompe la caché compartida
  ([ADR-0076](adr/0076-lo-comun-primero-y-la-guia-al-final.md)).
- **La hoja recorta sus etiquetas antes de pegar lo que escribe el autor del PR.**
  Contexto del PR, intención, lista de ficheros y diff se rellenan después, en
  una sola pasada (`_fill`). Una etiqueta en el cuerpo del PR o en el diff es
  texto, no una capa. Nada ajeno va detrás de la guía de una persona (ADR-0076).
- **Un paso del orquestador abre el sistema con su guía** (`guide_first`). Con la
  guía al final del mensaje de usuario, `depth` cambió de `full` a `focused` en
  el PR 107 (ADR-0076, corrección del 2026-12-22).
- **La marca de resumen es la última escritura de `publish`.** El aviso de pausa no
  lleva marca.
- **El cupo no borra nada.** Lo que no entra en el comentario sigue en `merged`, y
  dos corridas con el mismo `merged` y las mismas decisiones publican los mismos
  bloques en el mismo orden (`publication_plan` es pura). El cupo agrupa por
  cercanía y, en el mismo fichero, une también el mismo título. Solo la cabeza de un bloque recibe inline, con su
  propia marca ([ADR-0077](adr/0077-el-resumen-publica-un-cupo.md)).
- **`hitl` no lleva `RetryPolicy`.**
- **La identidad de ejecución, el hilo y el token de dedupe no divergen.**
- **El panel no resuelve el commit de un lanzamiento.** Encola la URL ya parseada;
  el worker lee el SHA antes de invocar el grafo y no lo vuelve a leer en un
  reintento ([ADR-0029](adr/0029-lanzamiento-desde-el-panel.md)).
- **Un endpoint que no existe sigue siendo `404`.** `web` no sirve HTML. Un
  `GET /api/inexistente` es `404` JSON, y lo mismo `/healthz` cuando la ruta no
  existe: no hay un *fallback* que responda `200` con un `index.html`. La
  interfaz es el escritorio, en su puerto.
- **La protección manda sobre la aprobación.**
- **La traza nunca tumba una review.** `tracing.job_context` monta el cliente dentro
  de un `try`: si falla, la review sigue con el contexto apagado. El SDK envía por
  lotes en un hilo de fondo, y `tracing.flush` y `tracing.close` tienen tope y no
  lanzan. Con el dial apagado el contexto es `tracing_context(enabled=False)`, que
  manda sobre un `LANGSMITH_TRACING=true` del entorno. Las fronteras (modelo,
  lecturas, runner) abren su *run* con `tracing.boundary_run`, que tampoco lanza
  por la traza y relanza tal cual el error de la llamada
  ([079](iniciativas/archivo/079-trazas-en-langsmith/spec.md), decisión 6).
- **Una medida inválida del gold set no es un recall de cero.** Cada
  configuración lee solo su grabación. Si `auto` no arma grupos, el banco dice
  «mismo camino»
  ([067](iniciativas/archivo/067-banco-del-gold-set/spec.md)).
- **Claude no alcanza los secretos del analista.** Corre con otro uid, sin red interna y
  con un entorno construido desde cero. Ningún proceso con el token de GitHub ejecuta
  git dentro del clon de Claude: sus hooks correrían con él. Solo se sube la rama que
  dejó `BranchGuard` en `refs/comprobada/<sesión>`
  ([ADR-0084](adr/0084-el-analista-en-su-contenedor.md)).
- **Del `juez` solo salen agregados.** El grafo de la rama nunca ve una etiqueta, la base
  ni otra red que la pasarela, y de lo que devuelve solo se aceptan hallazgos que casan
  con el esquema. Un fallo se cuenta con un motivo de una lista cerrada: el texto de una
  excepción podría citar un caso apartado. Las cifras de los apartados no van en el PR:
  es público y la sesión siguiente de Claude podría leerlas
  ([ADR-0084](adr/0084-el-analista-en-su-contenedor.md)).
- **El `juez` mide sobre lo publicado, y solo se aplica lo que se midió.** Los dos lados
  corren con `autonomy.measured_values` de una misma lectura, y la puerta compara lo
  publicado con la revisión que guarda el veredicto, sin poner la propuesta encima: taparía
  lo que una persona publicó en el mismo dial. Lo que fija el `scope` de un caso manda en
  los dos lados. Un dial que lea el grafo y no esté en `measured_dials` ni en
  `_READ_BY_GRAPH` se mediría con su valor de fábrica
  ([ADR-0084](adr/0084-el-analista-en-su-contenedor.md)).
- **El analista no puede darse más permisos.** Solo se publican solos los diales que mide
  el `juez` (`autonomy.measured_dials`), nunca los suyos, y no se acepta solo un PR que
  toca `settings.py`, la configuración, las migraciones, `web/` o algo sin medir. Lo que se
  acepta solo es una lista cerrada (`autonomy._MERGEABLE`): un módulo nuevo del grafo queda
  fuera hasta que se añada, y `graph/build.py` lo está a propósito. Un dial
  nuevo de las secciones de afinado cuenta como medido salvo que entre en
  `UNMEASURED_DIALS`
  ([ADR-0084](adr/0084-el-analista-en-su-contenedor.md)).
- **Hacer oficial desde el escritorio solo commitea ese `recorded*.json`.**
  `stack-status` no acepta otra ruta. Git corre como el dueño del repo, no
  como root. El push no usa `--force` y sube solo la rama y el commit que
  enseñó la vista previa
  ([ADR-0082](adr/0082-hacer-oficial-desde-el-escritorio.md)).
  `worker` y `eval-worker` siguen sin poder escribir `tests/eval`.
- **Sin `llm_model_orchestrator`, el roster es el de la puerta.** Con él,
  `select` propone y el código decide: un rol que no existe o no tiene modelo
  no se despacha, `correctness` se recupera, y `arch` en `full` entra por la
  puerta ([ADR-0068](adr/0068-orquestador-en-el-grafo-llm.md)).
- **El fixer nunca ve secretos ni el perfil completo.**
- **«Sin hallazgos» con una fuente sin cubrir se publica como incompleta**, nunca como
  limpia. Un artefacto que no se depositó no es una fuente sin cubrir: la persona
  estática no participa y la review puede empezar y terminar sin él. Una salida
  presente pero ilegible sí deja la review incompleta. Volver a lanzar una review
  incompleta borra su hilo y la ejecuta otra vez; una completa reutiliza el hilo.
  **La excepción es la pasada degradada**: se encola porque el artefacto no llegó,
  así que ahí su ausencia *sí* es una fuente sin cubrir. `build_runtime` recibe
  `degraded` y monta el `ToolingReviewer` con `required=True`, que declara
  `MISSING`. Sin eso, la pasada que existe para avisar de la falta de artefacto
  terminaba publicándose como si PHPStan hubiera pasado. Cuando la pasada
  degradada no llega a montar personas (motor `claude`), la marca `:partial` del
  publicador sigue diciéndolo.
- **Un hallazgo no se autopromueve.** Un `P0`–`P2` `unverified` lleva
  `failure_scenario`; un `verification` distinto de `unverified` lleva
  `verification_evidence`; ningún emisor declara más que su nivel (`LlmReviewer` →
  `unverified`, `ToolingReviewer` → `verified_static`) y ninguna capa cambia
  `severity` ([ADR-0021](adr/0021-cascada-de-verificacion-del-hallazgo.md)). Lo
  comprueba `Finding` al validarse.
- **Ninguna persona compara su propia llamada contra un entero de presupuesto.** El
  gasto se reserva y se confirma contra el `BudgetPort` compartido; el hecho del
  corte (`budget_exhausted`) viaja, no se silencia.
- **El token de la sesión de Claude no entra en Redis ni en el aviso.** El worker
  pregunta `GET /session`. El fichero `0600` lo escriben el panel y lo lee el
  runner.
- **Una review conserva su motor y sus modelos; el resto de diales, no.** Cada vez
  que el worker toma un job monta lo publicado y añade un tramo a
  `dial_snapshot.segments`, pero `engine` y `models` se copian de la foto del hilo.
  El panel enseña los de cada review, no los publicados
  ([ADR-0042](adr/0042-motor-y-modelo-por-review.md),
  [ADR-0045](adr/0045-lo-publicado-manda-en-cada-tramo.md)).
- **Lo que la ficha edita, viaja.** En una persona, la ficha edita solo `guide`
  y ese texto entra al final del mensaje de usuario, dentro de la hoja. Publicar `system`,
  `lens`, `instructions` o `persona` en una persona responde 400. El
  verificador, el corrector y `cli` no tienen `persona`: publicarla responde
  400, y su markdown está en la ayuda, de solo lectura. Su `system` y sus
  `instructions` siguen en el dial y el modelo los recibe
  ([ADR-0076](adr/0076-lo-comun-primero-y-la-guia-al-final.md)).
- **Un dial vive en un solo sitio.** Su valor es el documento de `panel_config` y, si
  falta, el de fábrica. Ningún proceso lo lee del entorno ni de un fichero de
  `config/`, y `make env-check` y `tests/test_compose.py` impiden que vuelva a
  `secrets/dev.env` o a un `environment` de Compose
  ([ADR-0044](adr/0044-los-diales-viven-en-la-base-de-datos.md), [ADR-0046](adr/0046-la-configuracion-de-despliegue-pasa-a-diales.md)).
  No hay techo de autonomía fuera del dial `max_autonomy`.
- **Quien no lee Postgres recibe lo publicado sellado.** El `fix-worker` y el
  `sandbox-runner` ejecutan con datos del PR y no tienen acceso a la configuración: el
  perfil y los intentos de una wave viajan en el `FixJob` y en `POST /verify`, y el
  veto de rutas en `POST /workspaces`. Darles una conexión a Postgres les daría toda
  la configuración ([ADR-0046](adr/0046-la-configuracion-de-despliegue-pasa-a-diales.md)).
- **El registro de modelos no guarda claves.** `api_key` es vacía o una referencia
  `${VAR}` a un `Secret` de origen tercero; publicar otra cosa es `400`.
- **El catálogo no entra en una review.** `web` lo lee para sugerir capacidades;
  el worker no importa `agent_review.catalog` y publicar no depende de que la
  fuente responda (054). Lo fija `test_solo_el_panel_importa_el_catalogo`.
- **Una integración incompleta no se enciende ni arranca a medias.** Con alguno de
  sus secretos declarados, el arranque exige el resto; el panel rechaza encender un
  interruptor si el worker anuncia que le falta algo o no anuncia nada.
- **Ninguna orden del `Makefile` pide sudo ni deja en el repo algo de root.** Lo
  que necesita privilegios va en un contenedor de un solo uso (el perfil AppArmor,
  [ADR-0057](adr/0057-apparmor-sin-sudo.md); `make permisos`; el vaciado de
  volúmenes de `make reset`), y lo de root en `./var` o `./data` se borra o se
  devuelve desde un contenedor, nunca con `rm` desde el host. Un punto de montaje
  del repo tiene que existir antes de `docker compose up`, o Docker lo crea como
  root: por eso `data/` y `var/` llevan `.gitkeep` y `web` monta `./data`, no
  `./data/stack.env` ([051](iniciativas/archivo/051-arranque-sin-sudo/spec.md)).
  `tests/test_apparmor.py` comprueba que `scripts/` y el `Makefile` no ejecutan
  `sudo`.
- **Una migración se aplica una vez y no se edita.** `schema_migrations` la anota en
  la misma transacción que la aplica, bajo un cerrojo consultivo.
- **Un secreto, una declaración.** El contrato de arranque se deriva de `Settings`
  (`secrets_for`), no de una lista a mano: cada campo secreto declara su descriptor
  `Secret` y el valor de ejemplo vive en `PLACEHOLDER_VALUES`
  ([ADR-0022](adr/0022-contrato-de-secretos-declarado.md)). Un campo secreto nuevo sin
  declarar rompe `tests/test_secrets.py`.
- **Un patrón de `grep` se lee igual en las cuatro superficies.** El puerto emite
  una sola cadena canónica (`portable_pattern`) válida en `re` y en `git grep -E`;
  lo que cada motor interpreta distinto se rechaza con `ToolError`, nunca se degrada
  a «sin coincidencias» ([ADR-0027](adr/0027-dialecto-portable-de-grep.md)).
  `glob` se mide contra la ruta relativa a `path`, con `*` que no cruza `/`.
- **La grabación de la medida contiene *todas* las llamadas, también las fallidas.**
  Un intento que lanza (`LlmTruncatedError`, `LlmTransientError`) guarda su tipo y
  su mensaje, y el *replay* levanta el mismo error; sin esa entrada el *replay* se
  salta un turno y aborta por *fingerprint* (023 T0c/D30). Si el truncado trae
  `capped_from`, la entrada lo guarda y el *replay* lo devuelve en el error. Un turno con contenido en
  blanco no es una review limpia: el bucle lo repite con un recordatorio, un lote que
  cierra sin JSON de hallazgos se reintenta y, si aun así no lo cierra, se parte en
  dos para que sus ficheros no salgan `failed` (solo se rinde con un único bloque).
- **Una huella que no casa aborta el *replay*.** El verificador y el orquestador
  no la tratan como un fallo permanente del modelo: si lo hicieran, el hallazgo
  quedaría `unverified` o el `depth` caería a `full` y la medida seguiría
  ([ADR-0017](adr/0017-replay-determinista-con-fingerprint.md)).
- **Una celda sin informe no tiene veredicto.** El banco llama a `compare()` solo
  cuando la configuración y la fábrica tienen informe. La fábrica es la base, no
  una comparación consigo misma. Si el hash de la guía del documento no es el de
  la hoja que monta el runner, la celda es medida inválida y no abre la grabación
  ([067](iniciativas/archivo/067-banco-del-gold-set/spec.md)).

## 5. Convenciones

- Código, comentarios, logs y textos publicados en **español** (sin tildes en el
  código fuente; con tildes en la documentación). Identificadores y rutas, en inglés.
- Commits: Conventional Commits en español (`feat(scope): …`).
- `mypy` estricto y `ruff` (línea de 100) sin excepciones nuevas.
- Documentación: estructura, nomenclatura y ciclo de vida en la regla
  [`documentacion`](../.agents/rules/documentacion.md); qué actualizar en cada cambio,
  en [`documentacion-mantenimiento`](../.agents/rules/documentacion-mantenimiento.md).
  Ambas se cargan solas en Cursor (`.cursor/rules/`) y en Claude Code
  (`.claude/rules/`) mediante enlaces simbólicos. `make docs-check` las valida.
- `.claude/settings.json` está versionado y solo lleva reglas `deny`: las de las
  órdenes que leen los casos apartados (088 D11; la lista razonada está en
  [operación §5](operacion.md#5-api-y-cli)). Los permisos `allow` van en el
  `settings.local.json` de cada uno, que no se versiona.
