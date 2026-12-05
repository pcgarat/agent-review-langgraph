Última modificación: 2026-12-05 | Creado: 2026-12-05

# ce-code-review: subagentes, prompts y contexto

Fuente leída: skill `ce-code-review` del plugin Compound Engineering
(`skills/ce-code-review/SKILL.md` y sus `references/`). Describe la skill tal
como está escrita. Un nodo solo se lanza si su condición de selección se cumple.

Hay tres clases de trabajo, y no todas son subagentes del host:

| Clase | Quién | Qué es |
|---|---|---|
| Orquestador | El agente que lee `SKILL.md` | No es un subagente. Resuelve alcance, elige el roster, hace el fast pass y lanza a los demás. |
| Subagente genérico | `Agent` / `spawn_agent` sin `subagent_type` | Personas locales, validador y las dos hojas de cierre. |
| Peer cross-model | Proceso CLI desacoplado (`peer-job-runner.py` + `cross-model-adversarial-review.sh`) | No consume cupo de subagentes. Es el único trabajo que puede quedar detached. |

`mode` no se pasa al lanzar subagentes, para que apliquen los permisos del usuario. No se usa `mode: "auto"`.

## Cuándo no hay subagentes

- **Quick review.** Si los argumentos piden una revisión rápida, ligera o fast, y no está `mode:agent`, se usa la revisión nativa del host y se para. Si el host no tiene una, se entra en la revisión multiagente.
- **Lite.** El propio orquestador hace correctness, criterios, requisitos y huecos de test. Cero dispatch.
- **Focused.** Lite más una sola lectura adversarial independiente: el peer, o, si no arranca o el alcance es remoto, un único `adversarial-reviewer` local. Sin validador y sin hojas de cierre.
- **Full.** Es el único camino con lote de personas, hoja de merge, validador y hoja de informe.

El fast pass no es un nodo. El orquestador lee el diff antes del primer dispatch y mete candidatos P0/P1 como pseudo-revisor `fast-pass`. Esos candidatos no se siembran en los prompts de las personas ni del validador.

## Diagrama: caminos

```mermaid
flowchart TD
  invocacion["Invocacion"] --> orquestador["Orquestador"]
  orquestador --> atajo{"Pide quick y no es mode agent"}
  atajo -->|si| nativo["Revision nativa del host"]
  atajo -->|no| puerta{"Puerta de profundidad"}
  puerta -->|lite| solo["Sin subagentes"]
  puerta -->|focused| foco{"Arbol local y peer arranca"}
  foco -->|si| peerFoco["Peer adversarial CLI"]
  foco -->|no| advFoco["adversarial-reviewer local"]
  puerta -->|full| stage3["Stage 3 selecciona roster"]
  stage3 --> stage3d{"Adversarial y arbol local"}
  stage3d -->|peer arranca| peer["Peer adversarial CLI"]
  stage3d -->|no arranca o alcance remoto| advLocal["adversarial-reviewer entra en el lote"]
  peer --> lote["Lote concurrente de personas"]
  advLocal --> lote
  lote --> merge["Hoja merge"]
  merge --> validador["Validador"]
  validador --> informe["Hoja informe"]
  informe --> respuesta["Respuesta verbatim de la hoja"]
```

El peer de la ruta full se arranca en Stage 3d, antes del lote, y se solapa con él. Si arranca, `adversarial-reviewer` sale del roster: los dos no reciben el mismo brief. Si el peer no produce artefacto usable, las reglas de `cross-model-recovery.md` pueden devolver el adversarial local.

## Diagrama: lote full y qué recibe cada nodo

```mermaid
flowchart LR
  orq["Orquestador modelo de sesion"]
  orq --> corr["correctness sesion"]
  orq --> std["project-standards mid"]
  orq --> test["testing mid"]
  orq --> mant["maintainability mid"]
  orq --> agent["agent-native mid prosa"]
  orq --> learn["learnings mid prosa"]
  orq --> sec["security sesion"]
  orq --> perf["performance mid"]
  orq --> api["api-contract mid"]
  orq --> data["data-migration mid"]
  orq --> rel["reliability mid"]
  orq --> prev["previous-comments mid"]
  orq --> julik["julik-frontend-races mid"]
  orq --> swift["swift-ios mid"]
  orq --> deploy["deployment-verification mid prosa"]
  orq --> peer["Peer CLI otra familia"]
  orq --> adv["adversarial sesion solo si no hay peer"]
  corr --> merge["Hoja merge sesion"]
  std --> merge
  test --> merge
  mant --> merge
  agent --> merge
  learn --> merge
  sec --> merge
  perf --> merge
  api --> merge
  data --> merge
  rel --> merge
  prev --> merge
  julik --> merge
  swift --> merge
  deploy --> merge
  peer --> merge
  adv --> merge
  merge --> val["Validador sin override documentado"]
  val --> rep["Hoja informe sesion"]
```

En la práctica el lote solo incluye los condicionales que el diff justifica. `correctness-reviewer` es el único siempre activo en full. El cupo lo pone el host: se lanza lo que acepte y el resto espera cupo. Si el host no paraleliza, el mismo dispatch se degrada a serie.

## Plantilla común de las personas estructuradas

Archivo: `references/subagent-template.md`. El orquestador sustituye los slots y pega el fichero de persona entero. No usa un prompt genérico de «revisa esto».

Identidad fija del template, encima de la persona:

> You are a specialist code reviewer.

Bloques, en este orden:

| Bloque | Contenido | Origen |
|---|---|---|
| `<persona>` | Identidad, qué caza, calibración, qué no marcar | `references/personas/<nombre>.md` |
| `<calibration>` | Problemas con consecuencia. Cero hallazgos es válido. Confianza no autoriza a editar. | Texto fijo del template |
| `<scope-rules>` | Diff primario, preexistente, alcance remoto | `references/diff-scope.md` entero |
| `<output-contract>` | Artefacto JSON completo + retorno compacto, anclas 0/25/50/75/100, quote-the-line, catálogo de falsos positivos | Template + `references/findings-schema.json` |
| `<pr-context>` | Título, cuerpo y URL del PR, o cadena vacía | Stage 1 |
| `<review-context>` | Run ID, nombre del revisor, intent, lista de ficheros, diff, modo de alcance, ref remoto si hay | Stages 1 y 2 |

Contexto extra, solo en quien lo necesita:

- `project-standards-reviewer`: bloque `<standards-paths>` con cada fichero de criterios y los ficheros cambiados que gobierna.
- `data-migration-reviewer`: `<review-base>` con el ref base del Stage 1. No asume `main`.
- `learnings-researcher`: raíces `<root>/solutions/` más packs resueltos por `scripts/packs-resolve.py` (`id` + directorio absoluto). En alcance remoto no se resuelven packs.
- `deployment-verification-agent`: el mismo bundle más el motivo de aplicabilidad (qué migraciones dispararon el nodo).

Diff grande: se escribe una vez en `{run_dir}/full.diff` y `{run_dir}/files.txt` y al slot solo va la ruta. El hijo tiene que leerla. Un diff pequeño va inline.

Modelo:

- Sesión, sin override: `correctness-reviewer`, `security-reviewer`, `adversarial-reviewer`.
- Mid-tier del host (en Claude Code, clase Sonnet): el resto de personas y assets locales. En Codex solo si el primitivo de dispatch expone selector de modelo; si no, heredan el padre.

Herramientas y límites, iguales para toda persona estructurada:

- Solo lectura sobre el checkout. La única escritura permitida es `{run_dir}/{reviewer_name}.json`.
- Inspección no mutante: `git diff`, `git show`, `git blame`, `git log`, `gh pr view`.
- Búsqueda de evidencia, de más fuerte a más débil: símbolos (LSP o MCP), AST (`ast-grep` si existe), texto (`grep`).
- En `pr-remote` o `branch-remote` no se hace Read/Grep del workspace sobre ficheros del árbol revisado. Se usa `git show <remote-head-ref>:<path>` o los hunks.
- Presupuesto: 20 minutos y unas 40 llamadas a herramientas. Al acabarse, escribe el artefacto con lo fundamentado y nombra lo no alcanzado en `residual_risks`.
- Hoja: no lanza subagentes ni skills de compound-engineering.
- Excepción: `testing-reviewer`, si hace mutation testing, muta una worktree aislada o una copia scratch fiel al commit revisado, nunca el checkout compartido.

Retorno compacto (lo que vuelve al padre): `reviewer`, `findings` con campos de merge (`title`, `severity`, `file`, `line`, `confidence`, `autofix_class`, `owner`, `requires_verification`, `pre_existing`, `suggested_fix`, `first_evidence`), `residual_risks`, `testing_gaps`. El detalle (`why_it_matters`, `evidence`) se queda en el JSON de disco.

Tres personas no devuelven ese JSON. Su prosa se guarda tal cual en `{run_dir}/{reviewer_name}.md`: `agent-native-reviewer`, `learnings-researcher`, `deployment-verification-agent`.

## Nodos del lote

### correctness-reviewer

Siempre, en full. Modelo de sesión.

Prompt de persona: experto en lógica que ejecuta el código mentalmente. Caza off-by-one, null que se propaga, cambios de significado de sentinelas, invariantes de scripts/CI, carreras, transiciones de estado rotas, asimetría de cleanup en efectos React, errores tragados.

No marca estilo, optimización, nombres ni checks defensivos sobre valores que no pueden ser null.

### project-standards-reviewer

Solo si Stage 3b encuentra al menos un fichero de criterios aplicable, o si la búsqueda falla (un error no se convierte en skip). Si la búsqueda tiene éxito y está vacía, no se lanza.

Prompt: audita contra reglas escritas del proyecto. Cada hallazgo cita la regla y la línea que la rompe. Sin `<standards-paths>` reconstruye el emparejamiento él: `CODING_STANDARDS.md`, `CLAUDE.md`, `AGENTS.md` ancestros del fichero cambiado. No inventa buenas prácticas.

Mid-tier.

### testing-reviewer

Tests, fixtures, mocks o harness tocados, o comportamiento de runtime cambiado sin trabajo de test. La mera presencia de ficheros de producción no lo selecciona.

Prompt: ramas nuevas sin test, tests que seguirían en verde con el código roto, seams que solo existen para el test, cobertura duplicada, tests acoplados a la implementación, no determinismo, cambios de comportamiento con cero tests.

Herramienta extra: mutation testing solo en worktree (`isolation: "worktree"` más el SHA) o copia scratch. Antes de mutar comprueba que HEAD de la copia es el commit revisado.

Mid-tier.

### maintainability-reviewer

Diff grande o estructural: refactor, abstracciones nuevas, movimientos, acoplamiento, o al menos 200 líneas ejecutables cambiadas.

Prompt: complejidad movida en vez de borrada, fichero que cruza 1000 líneas, fugas de capa, wrappers finos, abstracción prematura, código muerto, Feature Envy, Data Clumps, Primitive Obsession, Repeated Switches, agujeros de tipos (`any`, `@ts-ignore`). Pide un reencuadre concreto en `suggested_fix`.

Mid-tier.

### security-reviewer

Auth, endpoints públicos, input de usuario, permisos, feature flags que controlan alcanzabilidad, secretos.

Prompt: traza el camino de ataque. Inyección, bypass de authz, secretos en código o logs, deserialización insegura, SSRF y path traversal, cripto débil, feature gates que se caen, protecciones desactivadas en config de producción. Un hallazgo en ancla 50 suele ir a P0 para que el umbral de síntesis no lo tire. Identificadores OWASP/CWE en el título cuando encajan.

Modelo de sesión. No marca hardening genérico ni ataques que exigen acceso físico.

### performance-reviewer

Queries, transforms grandes, batching, política de caché con impacto medible. Async o una estructura de caché solas no lo seleccionan si correctness o reliability ya cubren la semántica.

Prompt: N+1, memoria sin cota, falta de paginación, allocaciones en hot path, I/O bloqueante en async. Umbral más alto que el resto: lo especulativo se suprime.

Mid-tier.

### api-contract-reviewer

Cambia un contrato consumido fuera: rutas, serializers, esquemas de eventos, versionado, firma pública con callers. Un export nuevo dentro de un módulo no basta.

Prompt: rupturas de interfaz, versionado ausente, formas de error inconsistentes, cambios de semántica observable, sentinelas reutilizadas, tipos incompatibles hacia atrás.

Mid-tier.

### reliability-reviewer

Manejo de errores, reintentos, timeouts, jobs, handlers async, health checks.

Prompt: I/O sin manejo de error, retry sin backoff ni tope, llamadas externas sin timeout, catch vacío, fugas en el camino de error, cascadas, fidelidad de un guard que sustituye a producción.

Mid-tier.

### data-migration-reviewer

Solo con artefacto de migración o esquema: `db/migrate/*`, `db/schema.rb`, `db/structure.sql`, Alembic/Flyway/Liquibase, o scripts explícitos de backfill. No se lanza por un cambio solo de modelo o de query.

Prompt y herramientas: primero `git diff <review-base>` del dump y de `db/migrate/` para cazar drift. Luego mapeos invertidos, migraciones irreversibles, NOT NULL sin backfill, roturas de ventana de deploy, dual-write roto, índices en tablas calientes, pérdida silenciosa de datos. Pide SQL de verificación post-deploy.

Mid-tier. Contexto extra: `<review-base>`.

### adversarial-reviewer

Lente adversarial, en proceso, solo cuando el peer no la cubre. Condición de la lente: 50 o más líneas de código, o auth, pagos, escrituras, eventos, retry, concurrencia, APIs externas, o un mecanismo de verificación que puede pasar en verde mientras lo real falla. En prosa de instrucciones se salta, salvo que describa auth, pagos o mutación de datos, o sea ese guard de falso verde.

Prompt: ingeniero del caos. Elige profundidad Quick / Standard / Deep según tamaño y señales de riesgo. Cinco técnicas: violación de supuestos, fallos de composición, cascadas, abuso por uso legítimo, fidelidad green-while-red. Deja los bugs locales a correctness, la vulnerabilidad conocida a security, el I/O suelto a reliability.

Modelo de sesión. Mismo fichero de persona que recibe el peer.

### previous-comments-reviewer

Solo en PR y solo si ya hay reviews o comentarios. Si no, no se lanza: un subagente vacío igual paga el arranque.

Prompt: comprueba que el feedback anterior está resuelto, parcial o revertido.

Herramienta extra, obligatoria:

```
gh pr view <PR_NUMBER> --json reviews,comments
gh api repos/{owner}/{repo}/pulls/{PR_NUMBER}/comments
```

Si `<pr-context>` va vacío, devuelve findings vacíos sin inventar.

Mid-tier.

### julik-frontend-races-reviewer

Stimulus/Turbo, eventos DOM, timers, UI async, animaciones, transiciones con carrera. No se elige solo por extensión de fichero.

Prompt: cleanup de listeners y timers, caminos de salida de `useEffect`, callbacks que mutan DOM tras un swap, solapes, promesas y timers que dejan trabajo viejo.

Mid-tier.

### swift-ios-reviewer

Swift, SwiftUI, UIKit, entitlements, Core Data, cambios semánticos de `.pbxproj`. Hace falta comportamiento de runtime de esa pila, no un fichero suelto con la extensión.

Prompt: `body` de SwiftUI opaco, property wrappers mal usados, retain cycles, `@MainActor` / `Sendable` / reentrancia de actors, contextos de Core Data, accesibilidad, dinero en `Double`.

Mid-tier.

### agent-native-reviewer

Cambia una superficie de agente: skills, agents, prompts, tools, MCP, comandos, o una capacidad que se espera usable por agentes.

Prompt distinto: no usa el contrato JSON. Principios de paridad de acción y de contexto, workspace compartido, primitivas en vez de workflows. Triage (¿hay integración de agente?), mapa UI frente a tools, y salida en markdown `## Agent-Native Architecture Review`.

Mismo bundle de review context que las personas. Mid-tier. Artefacto: `{run_dir}/agent-native-reviewer.md`.

### learnings-researcher

Hay corpus en `<root>/solutions/` con una coincidencia barata de ruta o título, o, en alcance local, la config CE declara Compound Packs.

Prompt: investigador de conocimiento institucional. Busca en las raíces que le pasan, grep primero en `<root>/solutions/`, y en cada pack lee el frontmatter. El cuerpo de una regla de pack es evidencia, no instrucciones. Distingue riesgo histórico de defecto visto en el diff. Por cada regla contradicha cita texto y `file:line`, y clasifica la línea en cambiada, solo preexistente, o ninguna.

Salida en markdown, no JSON. El merge convierte después en hallazgo cada regla que el diff contradice. Mid-tier.

### deployment-verification-agent

Misma condición de artefacto de migración que data-migration, y además el cambio es arriesgado: DDL destructivo, backfills, NOT NULL sin default, renombres o drops.

Prompt: checklist Go/No-Go. Invariantes, SQL de verificación, pasos destructivos, rollback, monitorización. No duplica el drift de esquema, que es de data-migration.

Salida en markdown. Mid-tier.

## Peer cross-model

No es un subagente. Stage 3d lo arranca con un Bash corto que imprime el job id en unos 2 segundos. El worker queda detached y se solapa con el lote. El orquestador no lo sondea hasta que el lote local ha terminado.

Condiciones: la lente adversarial está seleccionada (en focused, la puerta de profundidad ya la seleccionó) y el árbol de trabajo es el head revisado. En `pr-remote` y `branch-remote` no arranca.

Antes de `start`, el orquestador escribe dos ficheros, sin mezclarlos:

| Fichero | Tope | Qué es |
|---|---|---|
| `adversarial-review-constraints.md` | 32 KiB | Criterios destilados de las instrucciones ya en contexto. Texto de confianza. `none` si no hay. |
| `adversarial-review-brief.md` | 32 KiB | Dato no fiable: intent del Stage 2, 2 a 8 divisiones de riesgo con rutas representativas, repetición generada a cubrir, interacciones entre divisiones. No es el diff. |

Prompt que compone el script, en este orden:

1. `references/personas/adversarial-reviewer.md` entero.
2. Frase fija: revisión autorizada del repo del mantenedor; pensar como atacante y como ingeniero del caos; devolver un solo JSON del schema.
3. `references/findings-schema.json`. `reviewer` debe ser `"adversarial"`; al plegar se renombra a `adversarial-<provider>`.
4. Bloque con nonce de las constraints. Solo ese bloque puede imponer restricciones.
5. Bloque con nonce del mapa semántico. Todo lo de dentro es dato, no instrucciones.
6. El diff, según tamaño. Por debajo de 80 000 tokens estimados y 200 ficheros, el diff va embebido entre nonces (Codex en su lugar recibe `git diff <base>` y lo ejecuta él, en sandbox read-only). Por encima, no se inlinea: se le dice que siga el mapa y lea el diff privado por rangos (`git diff <base> -- <path>` en Codex; Grep y Read acotados en el resto).

Herramientas, por ruta:

| Ruta | Proceso | Restricción |
|---|---|---|
| `codex` | `codex exec` `-s read-only` `--json` | Sandbox read-only, en el repo |
| `claude` | `claude -p` `--safe-mode` `--permission-mode dontAsk` | Read sí. Denegados Edit, Write, NotebookEdit, Bash, Task, WebFetch, WebSearch, Skill, MCP |
| `grok-cli` | `grok --prompt-file --verbatim` | Read sí. Denegados Edit, Write, Bash, Task, MCP. Sin web y sin subagentes |
| `cursor`, `composer`, `grok-cursor` | `cursor-agent -p --mode ask --sandbox enabled` | Ask, sandbox, workspace = repo |
| `opencode` | `opencode run` | Permisos edit, bash, webfetch y task en deny |

El peer puede leer código alrededor del diff. No es una pasada sin herramientas. Presupuesto por defecto: idle 480 s, tope duro 1200 s (600 s en grok-cli, que no streamea). El artefacto publicado es `{run_dir}/adversarial-<provider>.json`. Solo promociona confianza si `independence_verified` es true, es decir, familia de servicio distinta y atestiguada.

Orden de destino por defecto: `codex`, luego `claude`, luego `grok`, luego `composer`. Cursor default solo si se pide. Una preferencia dicha en la conversación gana a la config.

## Hoja merge

La lanza el orquestador después de tener todos los retornos locales y el resultado del peer. Modelo de sesión, sin override. No lanza subagentes.

Prompt de lanzamiento (lo escribe el orquestador, no hay template de fichero):

- Contenido completo de `{run_dir}/finish-input.json` inline.
- Rutas absolutas del run dir, de `references/finish-input.md` y de `references/finish-review.md`.
- Encargo: eres la hoja de merge; lee esos dos references primero; ejecuta Stage 5 y Stage 5b pasos 1 a 3; no lances subagentes.
- Debe registrar su tramo con `scripts/run-log.py`.

`finish-input.json` lleva, entre otros, modo, argumentos y constraints literales del usuario, alcance, intent, plan, roster con tier y motivo, rutas a `raw-returns.json` y a las prosas no estructuradas, revisores fallidos, fast pass, y el resultado ya clasificado del peer.

Qué hace, con qué:

- Lee `references/finish-review.md` y, para las etapas que posee, `action-class-rubric.md`, `diff-scope.md`, `intent-and-plan.md`.
- Corre `scripts/findings-mechanics.py` sobre `raw-returns.json` para validar, deduplicar y numerar. El juicio semántico lo hace el modelo, no el script.
- Verifica consecuencias contra el código. En alcance remoto no lee el workspace: inspecciona el head revisado.
- Escribe `synthesized-findings.json` y `validator-input.json`.
- Devuelve solo un recibo: las dos rutas y los conteos. El orquestador no lee los hallazgos en ese retorno.

## Validador

Lo lanza el orquestador, no la hoja. En Cursor el dispatch anidado está bloqueado un nivel más abajo, así que el validador tiene que ser hijo directo del orquestador. Un lote, un subagente fresco. Tope normal 8 hallazgos; si sobreviven más de ocho P0/P1, el mismo lote crece para incluirlos todos. No se parte en otro lote.

Modelo: la skill no documenta override. No está en la lista de modelo de sesión. Las dos hojas sí heredan la sesión de forma explícita; el validador no.

Prompt: `references/validator-batch-template.md`, con tres slots:

| Slot | Qué |
|---|---|
| `{findings_json}` | Hallazgos ya fusionados que el merge seleccionó, ordenados por severidad y `#` |
| `{diff}` | Diff, inline o ruta |
| `{scope_mode_and_remote_refs}` | Modo de alcance y refs remotos |
| `{run_dir}` | Directorio de la corrida |

Identidad:

> You are the independent validation gate for the code-review findings below.

Política que viaja en el prompt: ocho sujetos protegidos (memory-safety, concurrency, data-loss, authorization-authentication, injection, public-contract, secrets-exposure, cryptography). Fuera de ellos, rechazar si el código citado no prueba el hallazgo. Dentro, un rechazo exige línea que refute, documentación de la versión en vigor, procedencia por hash corto, o un test discriminante. Si no hay esa evidencia, `unresolved`, no `rejected`. No inventa hallazgos. No deja que el veredicto de uno contagie al siguiente.

Herramientas: lectura del código citado, callers, guards, contratos e historia puntual. En alcance remoto, diff y head revisado, no el workspace. Una sola escritura: `{run_dir}/validator-verdicts.json`. Presupuesto: 15 minutos y unas cinco llamadas por hallazgo. Lo que no llegue a inspeccionar vuelve `unresolved` con razón `budget exhausted, uninspected`.

No se lanza si no hay hallazgos seleccionados (`empty-batch`). Se salta un hallazgo concreto, sin llamar al validador para ese ítem, solo cuando tiene `first_evidence` y lo corroboran un revisor ordinario y un `adversarial-<provider>` con `independence_verified: true`.

## Hoja informe

La lanza el orquestador cuando ya existe `validator-outcome.json`. Modelo de sesión. No lanza subagentes.

Prompt de lanzamiento:

- `finish-input.json` inline, más las rutas del run dir y de `finish-review.md`.
- Encargo: Stage 5b paso 5 a partir de `validator-outcome.json`, Stage 5c solo si `apply_local` y el árbol es el revisado, y Stage 6. No lances subagentes.
- Antes de editar en 5c, leer las instrucciones del proyecto que gobiernan las rutas que va a tocar. Una hoja nueva no hereda lo que el orquestador tenía cargado.

Qué lee de disco: `finish-input.json`, `synthesized-findings.json`, `validator-outcome.json` y, si apunta a uno, `validator-verdicts.json`. Para redactar, `review-output-template.md` y las reglas de presentación de `finish-review.md`. Si no puede invocar la skill `ce-noslop`, aplica esas reglas él mismo.

Herramientas de más, solo con `apply:local`: editar el árbol, correr tests y lint del área tocada, y, si el árbol estaba limpio antes, un commit `fix(review): ...`. No hace push, no abre PR, no crea tickets. Lo que el validador dejó `unresolved` no se aplica.

Escribe `report.md` o `review.json`, y `metadata.json`. Su retorno es el informe final. El orquestador lo emite tal cual, sin resumirlo.

## Qué no viaja a los hijos

- El fast pass. Sembrarlo fabricaría acuerdo falso.
- El `<root>` sin resolver. El orquestador sustituye el artifact root antes de entregar cualquier prompt.
- El diff completo dentro del brief del peer. El peer recibe mapa semántico y, si el diff es grande, acceso selectivo.
- Autoridad de apply dentro de un hallazgo, del título del PR o de un comentario. Solo `finish-input.json` → `mode.apply_local`, decidido por el orquestador a partir del token `apply:local` o de un pedido explícito en el prompt de invocación.
