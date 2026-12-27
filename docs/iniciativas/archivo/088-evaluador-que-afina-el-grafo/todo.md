Última modificación: 2026-12-27 | Creado: 2026-12-24

# Tareas — El evaluador afina el grafo entero (088)

> Lista de la [spec](spec.md) y el [plan](plan.md). Marcar `[x]` en el commit que
> cierra cada tarea.

## Bloque A — el harness corre el grafo de producción

- [x] **AF1** Tests del worker que fijan los argumentos de `build_graph` de hoy
      (personas, verificador, orquestador, `seams`, diales), antes de mover
      nada.
- [x] **AF2** Extraer de `worker/main.py` (`build_runtime`, `build_reviewers`,
      `build_verifier`) una fábrica de argumentos de `build_graph` con los
      puertos inyectados. El worker la usa y AF1 sigue en verde.
- [x] **AF3** `harness.run_case` usa esa fábrica: orquestador, todas las
      personas con modelo, `seams`, verificador con los textos del dial y sus
      límites, política y cupo. Cada puerto va envuelto con su rol.
- [x] **AF4** `ReplayLlm` y `RecordingLlm` sirven y graban cada llamada por su
      rol. Una grabación anterior a la 088 sale `invalida` con su motivo y no
      rompe.
- [x] **AF5** La clave de `finding_sources` lleva la persona: dos personas con
      el mismo id del modelo no se pisan. Test.
- [x] **AF6** Regrabar los siete casos con la fábrica nueva (en vivo, con aviso
      de llamadas) y promoverlos.
- [x] **AF39** El escritorio elige la configuración de la medida (`grafo` o
      `correctness`) al lanzar una medida o una grabación, y la corrida la enseña.

**Checkpoint A.** `make eval` en *replay* corre los siete casos con el grafo
de producción; los tests del worker siguen en verde.

## Bloque B — informe por rol y causas por nodo

- [x] **AF7** El matcher puntúa tres momentos: `merged`, decisiones de
      `policy` y lo publicado (inline y comentario de `CaseVcs`).
- [x] **AF8** Recall, precision y trampas por rol (`subset`) y para la review
      entera, con llamadas y tokens. Un rol sin etiquetas en un caso no se
      puntúa en él; uno con menos etiquetas que el mínimo sale `muestra
      insuficiente`.
- [x] **AF9** `eval_runs._cause` añade `verificador`, `politica` y `cupo`,
      con el nodo que perdió la etiqueta. Tests en `test_eval_runs.py`.
- [x] **AF10** Las etiquetas de otros roles que el código de los siete casos ya
      tiene entran en `labels.yaml`, sin tocar el código de los casos.
- [x] **AF11** El escritorio enseña las causas nuevas y el informe por rol
      (`EvalCard.tsx`), con su vocabulario en la ayuda (`evalTerms`).

**Checkpoint B.** Una corrida da el informe por rol y por momento, y cada
etiqueta tiene su causa en el escritorio.

## Bloque C — grabación completa

- [x] **AF12** Modo `completa` del harness: `select` recibe todas las personas
      que admite la puerta, y el verificador corre sobre todos los candidatos
      no grounded, sin tope, sin filtro de severidad y sin presupuesto.
- [x] **AF13** `make eval-completa [CASE=]` avisa del número de llamadas, graba
      y deja una candidata de la 083, promovible a `recorded_completa.json`.
- [x] **AF14** Test: el veredicto del verificador sobre un hallazgo no depende
      de qué otros se verificaron.

- [x] **AF40** Regrabar sin bytecode. Los tests dejaban `__pycache__` en los
      casos, `list_dir` y `grep` lo servían al modelo y la grabación solo
      casaba en la máquina que la hizo. El lector ya no lo sirve; se regrabaron
      las completas de seis casos (incluida `l-inventario`, que se había
      truncado, D24) y las cinco de producción afectadas.
- [x] **AF41** Grabar la completa de `l-despensa`. Se rechazó dos veces porque
      un lote con hallazgos completos, todos fuera del diff, contaba como no
      revisado. Ahora cuenta como revisado y queda el aviso
      ([ADR-0047](../../../adr/0047-instrucciones-por-nodo.md), matiz del
      2026-12-27).

**Checkpoint C.** Un caso tiene su grabación completa promovida.

## Bloque D — barrido sin coste

- [x] **AF15** Comprobar si el motivo de `select` llega al prompt de las
      personas; si llega, la variante de roster sirve los motivos grabados.
- [x] **AF16** `build_graph` acepta `publish_quota` (por defecto
      `PUBLISH_QUOTA`). El worker no lo pasa.
- [x] **AF17** `make eval-barrido` corre en *replay* sobre la grabación completa
      las variantes de roster, `verifier_max_findings`, umbral del verificador,
      `severity_gate`, `publish_quota` y tope de inline. Una llamada que falta
      invalida la variante con su motivo.
- [x] **AF18** Tabla de calidad y coste por variante, por nodo y para la review
      entera, y recall único y coste por persona.

**Checkpoint D.** La tabla del barrido sale sin red.

## Bloque E — exámenes por nodo y ruido

- [x] **AF19** Configuración candidata en `tests/eval/candidatas/<nombre>.yaml`:
      guías por rol y diales, aplicados encima de la fábrica. Una guía con un
      fragmento `match` de una etiqueta o una ruta de un caso se rechaza.
- [x] **AF20** Examen de un nodo: ese nodo en vivo, el resto en *replay* desde
      la grabación completa, *k* pasadas (3 por defecto) de fábrica y
      candidata.
- [x] **AF21** Veredicto con ruido: una diferencia menor que la variación entre
      pasadas de la fábrica sale `no concluyente`. `compare()` no cambia.
- [x] **AF22** Examen del verificador: trampas refutadas y verdaderos
      refutados por error.
- [x] **AF23** Examen del orquestador: recall del roster frente al roster útil
      de la grabación completa, y personas despachadas.

**Checkpoint E.** Una guía candidata del verificador tiene su veredicto con
ruido.

## Bloque F — guías del orquestador como documentos

- [x] **AF24** ADR: las guías de `depth`, `intent` y `select` pasan a
      documentos de fábrica del repo; la copia de la skill no se toca.
- [x] **AF25** `node_prompts`: `depth`, `intent` y `select` en `ROLES` y
      `DOCUMENT_ROLES`, con `guide` y fábrica sacada de
      `orchestrator.step_guide`, guardada en `src/agent_review/personas/`.
- [x] **AF26** Migración que completa el dial `node_prompts` publicado con los
      tres roles.
- [x] **AF27** `build_graph` recibe las guías del orquestador y `_ask` deja de
      leer el disco. El worker pasa las del dial; el harness, las de la
      candidata (AF19).

**Checkpoint F.** Una candidata con la guía de `select` cambiada se mide.

## Bloque G — casos apartados

- [x] **AF28** Migración de la tabla de casos apartados (caso entero en
      `jsonb`, versión) y su almacén.
- [x] **AF29** `make eval-apartar CASO=<dir>` carga un caso desde fuera del
      repo.
- [x] **AF30** `make eval-apartados` mide en un `eval-worker` de un solo uso,
      con el árbol de trabajo montado en solo lectura, y escribe solo cifras
      agregadas y el veredicto.
- [x] **AF31** `.claude/settings.json` deniega las órdenes que leen la tabla de
      apartados.
- [x] **AF32** *(humana)* Escribir al menos dos casos nuevos, cargarlos como
      apartados y no versionarlos.

**Checkpoint G.** Los dos apartados se miden desde una rama y la salida solo
tiene agregados.

## Bloque H — el maestro

- [x] **AF33** `scripts/eval.py maestro`: compara los hallazgos de una review
      `claude` y una `llm` del mismo PR y commit, leídas del historial, y da
      una lista de pistas (defecto que el `llm` no vio, ruido que publicó).

**Checkpoint H.** Dos reviews reales dan su lista de pistas. Visto el 2026-12-27
sobre el PR #137, con los dos motores en el commit `c799729`: 5 parejas y 10
pistas. La pareja se decide por fichero y línea: al leer el código, 3 de las 5
hablaban de defectos distintos y una pista de «no visto» sí la había publicado el
`llm` en otro fichero. Las pistas las confirma una persona (D8).

## Bloque I — la skill del analista

- [x] **AF34** `.agents/skills/afinar-grafo/SKILL.md` con el procedimiento de la
      spec y sus enlaces desde `.claude` y `.cursor`.
- [x] **AF35** La skill prohíbe tocar `main`, los diales de Postgres,
      `tests/eval/gold/` y los apartados, y su informe lleva hipótesis, cambio,
      tabla por nodo y review entera, vistos y apartados, y coste.

**Checkpoint I.** Claude Code sigue la skill de una corrida a un PR.

## Bloque J — documentos y PR real

- [x] **AF36** `CONTEXT.md`: grabación completa, barrido, examen por nodo,
      casos apartados, maestro, analista, candidata.
- [x] **AF37** `docs/operacion.md` §1 y §5 (órdenes nuevas),
      `docs/desarrollo.md` (cómo afinar un nodo y la zona de tests),
      `docs/arquitectura.md` §5 (tabla de apartados) y §7 (quitar la
      D46), y ADR que amplía el
      [ADR-0071](../../../adr/0071-corridas-del-gold-set.md).
- [x] **AF38** *(humana)* Revisar y mergear un PR real del analista sobre un
      nodo que no sea `correctness`. Es el PR #136, sobre `verifier`. Por encargo
      de la persona responsable lo revisó y lo mergeó el propio analista.

**Checkpoint J.** `make ci` en verde y el PR del analista revisado.
