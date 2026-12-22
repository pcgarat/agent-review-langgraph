Última modificación: 2026-12-22 | Creado: 2026-10-11

# Contexto y lenguaje del dominio

Vocabulario compartido de Agent Review LangGraph. Cuando el código, un ADR o una
conversación usan una de estas palabras, significan **esto** y nada más. Si un
término nuevo aparece en el código o en una decisión, entra aquí en el mismo cambio.

Las decisiones que dan forma a estos conceptos viven en [`docs/adr/`](docs/adr/); la
arquitectura, en [`docs/arquitectura.md`](docs/arquitectura.md).

---

## Qué es el sistema, en una frase

Un agente que revisa los PRs de **un** repositorio: espera a que el CI le entregue la
salida de sus herramientas, produce **hallazgos**, decide por cada uno qué hacer según
una **política** versionada, puede **pausarse** para preguntar a una persona, puede
proponer y **verificar** un arreglo en un sandbox, y publica el resultado en el PR y en
Teams. **Nunca escribe en el repositorio revisado.**

---

## Identidad de una review

| Término | Definición | En el código |
|---|---|---|
| **Review** | El trabajo completo sobre un PR en un commit concreto: leer el diff, producir hallazgos, decidir, publicar. | `ReviewRequest` (entrada), `ReviewOutcome` (salida) |
| **Clave de commit** | `repo:pr:head_sha`. Identifica *qué* se revisa. | `ReviewRequest.idempotency_key` |
| **Ejecución** | Una review disparada por un pipeline concreto del CI. Dos pipelines sobre el mismo commit son **dos ejecuciones** y publican dos reviews. | `ReviewRequest.review_key` = `repo:pr:sha:pipeline_id` |
| **Clave de ingesta** | `repo:pr:sha:tool`. Identifica un evento de CI que entrega un artefacto. | `ReviewRequest.ingest_key(tool)` |
| **Hilo** | Estado durable de una ejecución en el checkpointer. Es la `review_key`, salvo la pasada degradada, que añade `:partial`. | `ReviewRequest.thread_id` |
| **Hilo de LangSmith** | Las trazas de un mismo **Hilo** agrupadas en LangSmith: la primera pasada y sus reanudaciones. Es el hilo con `~` en vez de `/` (`cqm~emotivoo-v2:42:<sha>:7`), porque LangSmith no abre un hilo con `/`. La pasada degradada es otro hilo de LangSmith; `review_key` en los metadatos las junta ([079](docs/iniciativas/archivo/079-trazas-en-langsmith/spec.md)). | `tracing.langsmith_thread` |
| **Token de dedupe** | `reviews:<sha256(review_key)[:12]>`. Firma lo que una ejecución publica. | `ReviewRequest.dedupe_token` |
| **Marca** | Comentario HTML con el token dentro de lo publicado. **Marca de resumen** `<!-- token:ok -->` o `:partial`; **marca inline** `<!-- token:i:<8 base32> -->` por hallazgo. Se leen del PR para no publicar dos veces. | `_summary_token`, `_inline_token` en `graph/build.py` |

> **Regla:** ejecución, hilo y token de dedupe tienen la **misma** identidad (salvo el
> sufijo `:partial` del hilo). Ver [ADR-0005](docs/adr/0005-identidad-de-la-ejecucion.md).

---

## Entrada: ingesta diferida

| Término | Definición |
|---|---|
| **Artefacto** | Salida cruda de una herramienta estática (hoy PHPStan en JSON) que el CI del repo revisado manda a `POST /webhook/tooling`. Se guarda en `var/tooling/<pr>/<sha>/<tool>.json`. |
| **Artefacto de Claude** | Lista de hallazgos ya validada contra el contrato, guardada por el worker con clave `repo + pr + head_sha`. El CLI no elige la ruta. Una lista vacía es válida; un cuerpo que no es esa lista no se guarda y no cuenta como review sin hallazgos. Distinto del artefacto de tooling. |
| **Ingesta diferida** | La review se encola cuando ya han llegado los artefactos que necesita, no cuando se abre el PR. |
| **Herramientas esperadas** | Artefactos que la ingesta espera antes de encolar (`expected_tools` del perfil; hoy `[phpstan]`). |
| **Barrera** | La condición «han llegado todas las herramientas esperadas». |
| **`PendingReview`** | Registro en Redis de una review que todavía espera artefactos. Estados: `pending` → `ready` o `degraded`. |
| **TTL de ingesta** | `ttl_ready` (20 min, cuando ya llegó algo) y `ttl_pending` (24 h, cuando no llegó nada). Al vencer, la review se degrada. |
| **Pasada degradada** | Ejecución que se lanza al vencer el TTL sin todos los artefactos. Tiene su propio hilo (`:partial`) y publica con aviso de review incompleta. |
| **Puente desechable** | Cómo se ve la ingesta por artefacto: un ahorro de coste en Fase 1, no la base del sistema. Ver [ADR-0004](docs/adr/0004-ingesta-diferida-por-artefacto-del-ci.md). |

---

## Hallazgos y personas

| Término | Definición |
|---|---|
| **Hallazgo** (`Finding`) | Un problema concreto en una línea de un fichero, con el contrato de `ce-code-review`: `severity`, `autofix_class`, `owner`, `confidence`, `evidence`, `why_it_matters`, `suggested_fix`, `protected_subject`… Más los campos de verificación de [ADR-0021](docs/adr/0021-cascada-de-verificacion-del-hallazgo.md). |
| **Severidad** | `P0` (corrupción, caída, brecha) … `P3` (estilo). Rúbrica en [`contracts/action-class-rubric.md`](contracts/action-class-rubric.md). |
| **Confianza** | Anclada a `0/25/50/75/100`. Cualquier otro valor es inválido. Es el juicio del propio modelo, no una comprobación: lo que se ha comprobado lo dice la verificación. |
| **Verificación del hallazgo** (`verification`) | Cuánto se ha comprobado una afirmación: `unverified` (hipótesis), `verified_static` (sale de una herramienta), `verified_grounded` (la cascada cita el código que lo prueba), `verified_executed` (un test lo reproduce) o `refuted` (desmentido; se conserva). Solo la cascada la promueve; un veredicto exige `verification_evidence` ([ADR-0021](docs/adr/0021-cascada-de-verificacion-del-hallazgo.md)). |
| **Escenario de fallo** (`failure_scenario`) | El camino concreto que produce el fallo: `input/estado → file:line → resultado incorrecto`. Obligatorio en un `P0`–`P2` sin verificar. No es `why_it_matters`, que dice el impacto. En L2, un `CONFIRMED` adopta el escenario del verificador (009 V12) y el inline lo publica. |
| **Verificación adversarial (L2)** | Segundo juicio independiente entre `merge` y `policy` ([009](docs/iniciativas/archivo/009-verificador-adversarial/spec.md)): un modelo distinto (`verifier`) lee el repo e intenta **refutar** la hipótesis. Solo candidatos no grounded cuya severidad esté en el umbral; escribe `verifications` y estampa el mapeo 007 en el `Finding` sin tocar `severity`. |
| **Hallazgo refutado** | Un hallazgo cuyo L2 devolvió `REFUTED` (`verification=refuted`). **Se conserva** en `merged` (no se borra ni se ancla como si fuera válido); qué se publica lo decide el gate de 011 (`on_refuted`). |
| **Veredicto** (`Verdict`) | Salida del verificador: `confirmed`, `refuted` o `unproven`. Distinto del enum `Verification` del `Finding` (estado en la cascada). El nodo adjudica cita servida y escenario antes de mapear. |
| **Alcance de contexto** (`context_scope`) | Si la línea citada está entre las añadidas del diff de la review (`in_diff`) o no (`outside_diff`). Lo **calcula el merge** con `l0.context_scope_for`, no el modelo: el valor que este declare se ignora, y un hallazgo `grounded` conserva el de tooling, que ya lo calculó con su reancla ([070](docs/iniciativas/archivo/070-admision-sin-adivinar/spec.md)). «No probado» es `unverified`, no un alcance. |
| **L0** | Verificación **determinista** del hallazgo LLM ([008](docs/iniciativas/archivo/008-contexto-del-revisor/spec.md)): anclaje estricto (sin recolocar a la añadida cercana), cita contrastada y `pre_existing` calculado (no copiado del modelo). Gratis en tokens; vive en `verification/l0.py`. |
| **Descarte por filtro** (`DiscardedFinding`) | Hallazgo que la skill devolvió y un filtro tiró antes del merge, con su `stage` (`contract`: el objeto `mode:agent` no cumple el contrato; `l0`: la cita no se ancla al diff) y su motivo ([034](docs/iniciativas/archivo/034-cifras-de-cada-paso/spec.md)). No es el «descartado» de una persona (`rejected`), que sí llega al resumen. Solo lo produce la persona `claude`. |
| **L1** | Contexto barato del revisor LLM: fichero completo al `head_sha` y `context_docs` del perfil, empaquetados por lote bajo `llm_context_max_chars` sin recortar el diff. Lo ensambla `scope` una vez (`ReviewContext`). |
| **`ReviewContext`** | Estructura inmutable (ficheros + docs + shas) que `scope` escribe y el fan-out pasa a cada persona. El diff indexado sigue en `state["diff"]`. |
| **`pre_existing`** | Hecho: el código citado es idéntico en la base (lado viejo del diff o fichero en el merge-base). Etiqueta «preexistente» en el render; no degrada severidad (eso es 011). |
| **Lado `base` / merge-base** | El estado del repo cuando se abrió la rama: el ancestro común de `head_sha` y la rama destino. No es `base_sha`, que es la punta viva de destino y avanza después. Diffs y lecturas `ref="base"` van contra el merge-base; si no se puede resolver, no se sirven. |
| **`autofix_class`** | `gated_auto` (arreglable con control), `manual` (decisión de diseño), `advisory` (solo informar). |
| **Tema protegido** (`protected_subject`) | Auth, cripto, concurrencia, pérdida de datos, inyección, secretos, memoria, contrato público. Nunca se arregla solo. |
| **Motor** (`review_engine`) | Quién produce los hallazgos de una review. Es un dial de `/config` que vive en Postgres (de fábrica, `llm`); cada review fija el suyo al empezar y lo conserva al reanudar o reintentar ([ADR-0042](docs/adr/0042-motor-y-modelo-por-review.md)). Un lanzamiento del panel lo lleva en su `pipeline_id` (`panel` o `panel-claude`). `llm` es el grafo de personas, L2 y la pausa de hoy. `claude` corre la skill `ce-code-review` en el servicio `claude-runner`, fuera del worker y fuera del núcleo ([025](docs/iniciativas/archivo/025-revisor-claude-cli/spec.md), [ADR-0028](docs/adr/0028-cli-claude-fuera-del-worker.md), [ADR-0033](docs/adr/0033-skill-fuera-del-nucleo.md)). El subproceso `claude` corre con un uid sin privilegios, así que el kernel le niega `/proc/1/environ` y los tokens del runner no dependen de que el modelo obedezca ([ADR-0035](docs/adr/0035-el-hijo-del-runner-no-es-root.md)). El worker guarda hallazgos ya validados; el grafo no llama a la skill. `Bash` queda cerrado por el sandbox de red del CLI. Sin sesión, el job espera en `reviews:claude:parked` (`reason` `session`) y el token no entra en Redis ni en Teams. Con el clúster, el gateway caído aparca como `gateway` y un 429 persistente como `cluster-wait`; los dos vuelven solos ([ADR-0038](docs/adr/0038-el-cluster-se-espera.md)). El cupo de Anthropic (`quota`) y el techo de turnos o de tiempo (`ceiling`; por defecto sin tope de turnos y 3600 s, publicables desde el panel) no se reintentan, y se reconocen por el `subtype` del evento `result`, no por el texto. La conversación se sigue por SSE y se descarga entera, con sesión. |
| **Modelo** (de una review) | El modelo de chat con el que trabaja cada rol (`correctness`, `security`, `arch`, `verifier`, `fixer`) con el motor `llm`, o el del CLI (`cli`) con `claude`. Lo dan los diales `llm_model_<rol>` (vacío u `off`: el rol no corre) y `claude_model`. Un dial puede servir a varios roles: `llm_model_orchestrator` es el de `depth`, `intent` y `select` ([ADR-0068](docs/adr/0068-orquestador-en-el-grafo-llm.md)). Se fija con el motor en la foto del hilo (`dial_snapshot.models`) y el registro de la review se revalida: el verificador no comparte modelo con una persona y queda al menos una ([ADR-0042](docs/adr/0042-motor-y-modelo-por-review.md), [ADR-0061](docs/adr/0061-un-solo-sitio-por-modelo.md)). Si declara ventana y techo de salida, el adaptador los respeta en cada llamada: no envía un prompt que no cabe y no pide más salida de la declarada. |
| **Anuncio de motores** | Lo que el worker puede montar ahora, en `reviews:worker:engines` con TTL de 180 s: los modelos de chat de `llm` y, si `claude-runner` responde, cada modelo del CLI con su disponibilidad. Lleva también `integrations`: lo que le falta a cada **interruptor de integración**. Publicar el motor Claude o su modelo exige que el anuncio los dé por disponibles. El modelo de un rol se comprueba contra los modelos de chat del registro, y Nodos los ofrece aunque falte el anuncio. Una integración incompleta no se enciende. El modelo de cada rol no va en el anuncio: es el dial. |
| **Destino del CLI** | A quién llama Claude Code en una pasada: Anthropic, o un modelo del clúster (`deepseek-v4-flash`, `glm5.3-flash`) a través de `nan-gateway`. Lo elige el dial `claude_model` de `/config` y el worker lo manda en cada `POST /run`; vacío es Anthropic (`claude`). No hay variable de entorno que lo elija ([ADR-0044](docs/adr/0044-los-diales-viven-en-la-base-de-datos.md)). El argv no cambia. Con el clúster el hijo no recibe el token OAuth, la jaula solo nombra al gateway y el diff lo ve `api.nan.builders`, no Anthropic. Un 429 del clúster se reintenta en el gateway y, si sigue, el job espera 300 s como `cluster-wait`: no es el parking `quota` ([ADR-0038](docs/adr/0038-el-cluster-se-espera.md)). La clave del clúster no sale de `nan-gateway` ([ADR-0037](docs/adr/0037-la-skill-con-un-backend-ajeno.md)). |
| **Persona** | Un revisor que produce hallazgos sobre el diff. Corren en paralelo (fan-out). |
| **Puerta de entrada** | Paso de `scope` que, sin llamar a un modelo, decide qué personas con modelo tienen superficie en el cambio: clase de fichero, patrones de ruta y churn (`agent_review.gate`), más los patrones que el perfil añade en `scope.surfaces`. `correctness`, `security` y `arch` entran siempre que haya un fichero. Escribe `admitted_personas` y `declined_personas`; el resumen y el Log del panel dicen quién entró y por qué ([048](docs/iniciativas/archivo/048-lente-sobre-el-cambio-entero/spec.md) D2). No enciende a nadie: solo elige entre las que tienen modelo. |
| **Persona admitida** | Persona con modelo que la puerta de entrada dejó pasar, con su motivo. Sin orquestador, solo a ellas manda `dispatch` un `Send`. Con `llm_model_orchestrator`, el `Send` sale del roster: la puerta sigue mandando en `security` (`lite` y `focused`) y en `arch` (`full`). «No entró» y «sin hallazgos» no son lo mismo. |
| **`standards`** | Persona estática (`ToolingReviewer`): convierte el artefacto de PHPStan en hallazgos anclados al diff. No ejecuta la herramienta. |
| **`correctness`** | Persona LLM (`LlmReviewer`), opt-in. Sus hallazgos se validan contra el contrato; una línea inventada se descarta. |
| **`null`** | Persona nula (`NullReviewer`): se usa si no hay ninguna otra. |
| **Rol** | La unidad con la que se asigna modelo e instrucciones: las personas del nodo `reviewer` (`correctness`, `security`, `arch` y las de `ce-code-review`), `verifier`, `fixer`, `cli` y el orquestador. El modelo de cada una es el dial `llm_model_<rol>` (o `claude_model` para `cli`). El del orquestador es uno para los tres pasos. No es lo mismo que un nodo del grafo: `reviewer` es un fan-out y todas sus ramas comparten closure. Una persona sin modelo no entra en el reparto. |
| **Registro de modelos** | El dial documento `models_registry` ([ADR-0015](docs/adr/0015-registro-declarativo-de-modelos.md), [ADR-0046](docs/adr/0046-la-configuracion-de-despliegue-pasa-a-diales.md), [ADR-0061](docs/adr/0061-un-solo-sitio-por-modelo.md)): proveedores y modelos con sus capacidades. El escritorio lo edita con un formulario. `POST /api/models/catalog` sugiere contexto y salida máxima sobre el borrador; no escribe. El modelo de cada rol no está aquí; es el dial `llm_model_<rol>`. No guarda claves: `api_key` es una referencia `${VAR}` a un secreto del entorno. El worker lo rehace cuando cambia lo publicado, el margen de ventana o un dial de rol (`RegistryProvider`), sin reiniciar. No hay registro implícito desde variables `LLM_*`. La `0006` siembra el registro sin techo de salida; la `0016` añade `max_output_tokens` y `output_budget_param` solo donde falta la clave. La `0017` quita `bindings` después de copiarlo a los diales vacíos. «Restaurar valores» es la siembra con esa tabla, sin `bindings`. |
| **Catálogo de modelos** | Sugerencias de contexto y de salida máxima que `web` lee de models.dev para el editor del registro ([054](docs/iniciativas/archivo/054-catalogo-de-capacidades/spec.md)). No es el **registro de modelos**: no se publica solo, no entra en una review y, si la fuente no responde, el editor sigue usable. El emparejamiento es el `base_url` del proveedor y el `api_model` de cada modelo. |
| **Binding** | Retirado en 055. Era la asignación rol → modelo dentro del registro. El modelo de cada rol es el dial `llm_model_<rol>` ([ADR-0061](docs/adr/0061-un-solo-sitio-por-modelo.md)). |
| **Capacidad** | Lo que un modelo declara saber hacer (`json_mode`, `context_window`, `max_output_tokens`, `output_budget_param`). Se declara en el registro porque `/v1/models` no lo publica; el adaptador pide al modelo solo lo que declara. Sin `context_window` no hay comprobación de ventana. `output_budget_param` elige si el tope viaja como `max_tokens` o como `max_completion_tokens` (el razonamiento entra en el mismo presupuesto). El margen de esa comprobación es el dial `llm_context_safety_margin`. |
| **Estado de la fuente** | `present` / `missing` / `unreadable`. Separa «análisis limpio» de «no se pudo leer la salida». |
| **Review incompleta** | Alguna fuente estática declarada no estaba `present`. Su «0 hallazgos» **no** significa «PR limpio» y se publica con aviso. |
| **Merge** | Paso que deduplica: mismo `(fichero, línea, título)`, o mismo `(fichero, título)` a ≤5 líneas visto por **personas distintas**. Conserva la evidencia más rica y el `verification` más fuerte del grupo. |
| **Scope** | Preparación del diff antes de las personas: fuera el ruido (lockfiles, `vendor/**`, `var/**`, generados) y el resto ordenado por clase y churn. No recorta: el único tope es el presupuesto. También ensambla el `ReviewContext` (L1). |
| **Clase de fichero** (`FileClass`) | `config`, `code`, `test` o `docs`, por *globs* (`scope.classify`, ampliable con `scope.classes` del perfil). Decide la prioridad de revisión y si un fichero sin leer hace parcial la review. |
| **Cobertura** (`ReviewCoverage`) | Qué ficheros del PR se revisaron y cuáles no, con su motivo: `ignored`, `too_large`, `budget` o `failed`. `context_omitted` lista rutas cuyo contenido L1 no cupo en el tope (el diff sí se revisó). Solo cuenta lo **declarado**. |
| **Review parcial** | Quedó código o configuración sin leer (nunca por ser ruido ignorado). Se publica con cabecera y marca `:partial`, aunque no haya hallazgos; es informativa, no cambia ninguna acción. Distinta de la *review incompleta*, que es de las fuentes estáticas. |
| **Razonamiento** | Lo que el modelo piensa antes de responder (`reasoning_content`). Los revisores razonan siempre ([021](docs/iniciativas/archivo/021-razonamiento-visible/spec.md), [ADR-0023](docs/adr/0023-razonamiento-por-streaming-y-stream-de-redis.md)); se ve en vivo en el panel, por persona y lote, y se conserva 10 días en `reviews:reasoning:<review_key>`. Es material de operación: no se publica en el PR ni entra en el estado del grafo. |
| **Histórico de reviews** | La lista de reviews terminadas del panel (`reviews:history` / `reviews:history:data`), con su resultado y su coste; enlaza al detalle y al razonamiento de cada una. Se poda con los checkpoints (30 días). |

---

## Política y autonomía

| Término | Definición |
|---|---|
| **Política** | El dial documento `autonomy_policy`: acción por defecto, gate de severidad, reglas ordenadas (gana la primera que casa) y guardas. El techo es otro dial (`max_autonomy`). Determinista, sin LLM. |
| **Acción** (`FindingAction`) | Lo que se asigna a un hallazgo: `report`, `escalate`, `fix_with_approval`, `fix_auto`, y `publish` (solo el sello del motor `claude`; la política no la emite y no es un arreglo). |
| **Acción pendiente** | `escalate`, `fix_with_approval` o `publish`: necesita a una persona y **pausa** la review. |
| **Decisión de política** (`Decision`) | Resultado de la política para un hallazgo: acción, razón, `matched_rule`, `policy_version`, severidad efectiva, motivo del gate y modo de publicación. **No** confundir con la decisión humana. |
| **Gate de severidad** (`severity_gate`) | Bloque de la **política** que decide la severidad **publicada** antes de las reglas de acción ([011](docs/iniciativas/archivo/011-gate-de-severidad/spec.md), [ADR-0024](docs/adr/0024-gate-de-severidad-en-la-politica.md), extendido por [ADR-0074](docs/adr/0074-el-gate-deja-en-hold-lo-que-no-se-pudo-verificar.md)). Un `P0`/`P1` sin veredicto positivo se degrada (`on_unverified: degrade`) o se esconde (`on_unverified: hold`); un `refuted` sigue `on_refuted` (`drop` o `summary`). Mismo umbral que L2. |
| **`hold`** | Valor de `on_unverified`: un hallazgo del umbral que acaba `unproven` **después de leer** no se publica (`PublicationMode.DROP`, regla `gate:hold`), sigue en `merged` y no entra en `fix_dispatch`. Lo que el verificador no pudo leer —presupuesto, fallo o ausencia de verificador— se publica degradado en cualquier caso. |
| **`step`** | Valor de `degrade_to` (el de fábrica): la severidad baja **un** escalón (P0 → P1, P1 → P2, P2 → P3; P3 se queda) en vez de saltar a una severidad fija. |
| **Severidad efectiva** | La severidad tras el gate: la original si está verificada (o fuera del umbral); si no, `degrade_to` (`step` o una `P0`…`P3` fija). Viaja en `Decision.severity`; el `Finding.severity` no se muta. Es la que ven el render, el HITL y las reglas de acción. |
| **Bloque de anclas** | Hallazgos del mismo fichero con anclas a cinco líneas o menos (`ranking.blocks`). Agrupa para ordenar y pintar; no cambia `merged`. Su número de personas distintas es la señal de orden del verificador y del cupo del comentario ([073](docs/iniciativas/archivo/073-verificador-que-lee/spec.md) D6). |
| **Techo de autonomía** (`max_autonomy`) | Máxima autonomía permitida: `report`, `fix_with_approval` o `fix_auto`. Es un dial de la sección «Política» y el único techo: ni un fichero ni el código lo limitan, y publicarlo lo sube o lo baja ([ADR-0046](docs/adr/0046-la-configuracion-de-despliegue-pasa-a-diales.md)). Es un parámetro de uso: lo ajusta quien opera el agente. Con `report` (el valor por defecto), todo (también `escalate`) se degrada a `report`. |
| **Clamp** | Aplicar el techo a la acción de una regla. |
| **Guarda** | Límite de `guards:` en la política (`max_inline_comments`, `max_fix_attempts`, `never_auto_paths`…). |
| **Ruta nunca-auto** | Fichero que casa con `never_auto_paths` (migraciones, `docker/**`, `.github/**`, auth…). Convierte la acción en `fix_with_approval` salvo que las reglas digan `escalate`, y bloquea cualquier fix. |

---

## HITL: pausa y decisión humana

| Término | Definición |
|---|---|
| **Pausa** | `interrupt` de LangGraph en el nodo `hitl` cuando hay acciones pendientes. Es durable: el estado vive en Postgres y sobrevive a un reinicio. |
| **Solicitud de aprobación** (`ApprovalRequest`) | Carga de la pausa: los `PendingDecision` (hallazgo + acción propuesta + razón) y la orden de CLI para decidir. En el motor `claude` lleva `pause_kind=publication`; el grafo `llm` no escribe ese campo. |
| **`PendingDecision`** | Un hallazgo pendiente con lo necesario para decidirlo sin abrir el PR: título, severidad, `fichero:línea`, la explicación del problema y el enlace al código. |
| **Bot de Teams** (`teams-bot`) | Proceso que consume la outbox, publica/edita en el canal y recibe las acciones de la tarjeta (`POST /api/messages`). Traduce a `HitlDecision` con `build_decision` y **encola**; no reanuda el grafo ni conoce el worker. |
| **Hilo por PR** | Un mensaje raíz por `repo:pr` en el canal dedicado; el resto de avisos van como reply y la tarjeta se edita in-place. El mapeo vive en Redis (`reviews:teams:threads`) y es UI, no verdad: si se pierde, se abre otro hilo. |
| **Tarjeta de decisión** | La Adaptive Card que el bot publica en Teams a partir de la `ApprovalRequest`. Sin `pause_kind`, un botón por hallazgo (Aprobar, Rechazar, Anotar) y un Enviar gobernado por el **estado por usuario** (`reviews:teams:card:<key>`). Con `pause_kind=publication`, tres lotes que se envían solos (solo bloqueantes = P0 y P1, todos, ninguno) y el marcado suelto (`approved` o `dropped`); Enviar sigue exigiendo cubrir todos. El bot traduce el lote a una `HitlDecision` antes de encolar: el grafo no ve el botón. La primera decisión enviada **sella** la pausa (`pause_id`) y el mensaje se **borra** del canal. La misma pregunta está en la **bandeja** del panel. |
| **Canal dedicado** | La conversación de Teams donde el bot publica y desde la que acepta decisiones. Con `TEAMS_CHANNEL_ID`, solo ese id; vacío, la primera de tipo `channel` y otra no la sustituye. Autoriza por pertenencia: quien está en el canal, decide. |
| **Inbox** | Índice en Redis de las reviews pausadas (`reviews:paused:<review_key>`). Sirve para descubrirlas; la verdad está en el checkpoint. |
| **Aviso de pausa** | Aviso al canal (Teams) de que una review quedó pausada. Viaja por la **outbox** con la `ApprovalRequest` estructurada; **no lleva marca de dedupe.** |
| **Outbox del canal** | Cola Redis `reviews:notices` donde el worker **encola** los avisos (`ChatNotice`) en vez de llamar por HTTP; el bot los consume con `BLPOP`. Un bot caído no pierde el aviso: se publica al arrancar |
| **`ChatNotice`** | Aviso al canal: `kind` `published` (teaser de una review), `pause` (tarjeta de decisión, con la `ApprovalRequest`) o `withdraw` (borrar esa tarjeta porque la pausa ya se respondió). Lleva siempre `repo`/`pr_id`/`review_key` para resolver el hilo |
| **Decisión humana** (`HitlDecision`) | Respuesta de una persona: `actor`, `decision_id` e `items`, con un resultado por cada hallazgo pendiente. Debe cubrir **todos** los pendientes. Se emite por el CLI, `POST /reviews/{review_key}/decision` (API), la tarjeta de Teams, la bandeja o el comando de decisión del panel ([022](docs/iniciativas/archivo/022-decision-humana-en-el-panel/spec.md)); todos la construyen con `build_decision`. La bandeja, el detalle y Teams comparten el sello de la primera ([ADR-0030](docs/adr/0030-bandeja-web-de-la-decision.md)). |
| **Resultado** (`DecisionOutcome`) | `approved` (en el motor `llm` autoriza el arreglo; en `claude` significa publicar), `rejected` (descarta el hallazgo; sigue en el resumen como «descartado»), `dropped` (motor `claude`: ni inline ni resumen; no es `rejected`), `noted` (se atiende fuera del agente), `expired` (lo emite el sistema al vencer el TTL). |
| **Reanudación** | Job con `ReviewRequest.decision`: el worker hace `Command(resume=…)` sobre el **mismo** hilo. |
| **Expiración** | Pasado el dial `decision_ttl_s` (7 días), el barrido reanuda con `expired` y `actor=system:ttl`. Una review nunca se queda colgada. |
| **Reconciliación** | El worker vuelve a meter en el inbox los hilos pausados que el checkpointer conoce y el inbox ha perdido. |
| **Poda** | Borrado de hilos **completados** más antiguos que el dial `checkpoint_retention_days`. Un hilo pausado **humano** nunca se poda; uno pausado en `fix_wait` sí, con `FIX_WAIT_MAX_AGE_S` (`FixWaitRetention`). |

---

## Fix y verificación (Fase 3)

| Término | Definición |
|---|---|
| **Candidato a fix** | Hallazgo con acción `fix_*` **y** resultado `approved`. Aprobar un `escalate` no produce fix. |
| **Parche propuesto** (`ProposedPatch`) | Diff unificado de un fichero y un hunk, más el rango `start_line..end_line` y el texto de reemplazo. |
| **Fixer** | Quien propone el parche (`LlmFixer`). Solo propone; no ejecuta ni escribe. |
| **Validación local** | Comprobación pura antes del sandbox: el fichero del hallazgo, un hunk, ≤ `max_fix_lines` y un rango dentro de las líneas **añadidas** del PR. |
| **Verificación** | Aplicar el parche en el sandbox y pasar las recetas del perfil con la imagen del CI fijada por digest: primero los tests dirigidos del fichero tocado y, al final, la suite completa. |
| **Receta** | Comando con nombre declarado en `checks:` del perfil (`typecheck`, `arch`, `lint`, `targeted`, `tests`). El sandbox solo ejecuta recetas declaradas, nunca shell libre. |
| **Perfil del repo** | El dial documento `repo_profile`: identidad, imagen del CI y su digest, `setup`, `checks`, orden de `verify`, alcance, documentos de contexto y `expected_tools`. El `sandbox-runner` no lee la base de datos: el worker lo sella en cada wave (`FixJob.profile`) y viaja en `POST /verify` ([ADR-0046](docs/adr/0046-la-configuracion-de-despliegue-pasa-a-diales.md)). |
| **Sandbox runner** | Servicio aislado que clona, aplica el parche, ejecuta y destruye. `POST /verify`, idempotente por `run_key`. |
| **`run_key`** | `review_key:finding_id:intento`. Una reentrega con el mismo `run_key` devuelve el informe previo y no vuelve a ejecutar. |
| **Consola en vivo** | `stdout`/`stderr` de una verificación emitidos **línea a línea** por `on_line` mientras el contenedor corre, servidos por el runner como SSE en `GET /verify/{run_key}/console` (019 W5). Es **efímera** (memoria del runner, no persiste, no entra en el `VerifyReport`) y *best-effort*: su caída no altera la verificación (019 W8). |
| **Estado del fix** (`FixStatus`) | `verified`, `failed` (agotó intentos), `invalid_patch`, `not_verifiable` (sin digest, sin runner o sin fixer), `skipped` (tope), `blocked` (ruta nunca-auto o tema protegido). |
| **Entrega** | Cómo aparece un fix verificado en el inline: un bloque ` ```diff ` (por defecto) o ` ```suggestion `. La elige un `DeliveryFormatter`. |
| **Handoff del fix (E7)** | La verificación no vive en el worker de reviews: `fix_dispatch` propone y valida, `fix_wait` **pausa** con la *wave* y el `fix-worker` la verifica y reanuda. Desacople por cola (`reviews:fixes`), no por llamada. |
| **`FixWaitRequest` (wave)** | `interrupt` de la pausa de fix (`kind="fix"`): el `review_key` y los `VerifyJob` (`run_key`, fichero, parche, recetas) que el `fix-worker` debe verificar. |
| **`PENDING`** | Estado del fix con parche válido y verificación despachada: el inline lo rotula "en verificación" y no se entrega sugerencia hasta que llegue la resolución. |
| **`fix-worker`** | Servicio que consume `reviews:fixes`, llama al `sandbox-runner` y encola la reanudación con la `FixResolutions`. Nunca publica ni invoca el grafo. |
| **`FixResolutions`** | Resultado de una wave: una `FixResolution` por `run_key` (`passed`/`failed`/`error`), con los checks y el `image_digest`. Reanuda el hilo. |
| **Dedupe del fix** | El `run_key` se marca en `reviews:fixes:done`: una reentrega no relanza la verificación; el worker solo aplica una resolución cuyo `run_key` esperaba. |
| **TTL del handoff** | `FIX_VERIFY_TTL_S`: una wave sin resolver vence y `sweep_fix_expired` reanuda con `outcome="error"` → el fix queda `NOT_VERIFIABLE`, nunca colgado. |

---

## Lectura de contexto (iniciativa 016)

| Término | Definición |
|---|---|
| **Puerto de contexto** (`ContextReaderPort`) | Interfaz uniforme de **solo lectura** sobre el repo. Las tres operaciones de todo lector son `read_file(path, ref, start, end, mode)`, `grep(pattern, glob, path, ref, mode, files_only)` y `list_dir(path, glob, depth)`. Los modos son parámetros, no operaciones nuevas: `mode="literal"` es el default de `grep` y `mode="full"` el de `read_file`. El lector del runner añade `git_blame`, `git_log` y `git_show` ([066](docs/iniciativas/archivo/066-herramientas-de-lectura-git/spec.md)); el de VCS y el fixture no las tienen y el protocolo no las nombra. Devuelve value objects ([ADR-0026](docs/adr/0026-contrato-de-lectura-con-tamano-real.md)): `ReadResult` (contenido, tamaño real en bytes, corte y rango servido) o `ToolResult` (items, total antes del tope y corte), nunca un `str` sin metadatos. Ningún adaptador ejecuta código del PR. |
| **Dialecto portable de `grep`** | Subconjunto de regex cuya semántica es la misma en `git grep -E` y en `re`, emitido por un único normalizador (`portable_pattern`, [ADR-0027](docs/adr/0027-dialecto-portable-de-grep.md)): literales, `.` `*` `+` `?` `|` `()` `[]` `^` `$` y `\d`/`\w`/`\s` (y sus negaciones). Lo que cada motor lee distinto —clases POSIX, `\b`/`\<`/`\>`, *lookaround*, retro-referencias— se rechaza con error visible. |
| **Adaptador de contexto** | Implementación del puerto. `FixtureContextReader` (ficheros de un directorio, determinista para el *replay*), `VcsContextReader` (por `VcsPort.get_file`, modo degradado) y `WorkspaceContextReader` (por los endpoints `/workspaces` del `sandbox-runner`). |
| **Workspace de lectura** | Clon *bare* de `repo@head_sha` que el `sandbox-runner` sirve con `git show`/`git grep -F`/`git grep -E`/`git ls-tree` y, hasta el merge-base, `git blame`/`git log`/`git show` de un commit del rango, sin *checkout* ni contenedor ([ADR-0018](docs/adr/0018-workspace-de-lectura-en-el-runner.md), [066](docs/iniciativas/archivo/066-herramientas-de-lectura-git/spec.md)). Idempotente por `(repo, head_sha)`, con TTL (1800 s) y máximo 4 abiertos. |
| **Lector degradado** | `VcsContextReader` como red de seguridad: cuando el `sandbox-runner` no está o falla, la review sigue leyendo fichero a fichero (con `grep` solo sobre lo servido y los ficheros del diff). Es un lector **parcial**: la equivalencia con las demás superficies se predica sobre esa intersección. La fábrica de lectores decide y degrada una sola vez por lote. |
| **Bucle de herramientas** | `run_tool_loop`: bucle *ReAct* en JSON sobre `LlmPort`. Cada turno es `{"tools": [...]}` o el objeto final; como máximo `review_tools_calls_per_turn` peticiones por turno (3 por defecto), un turno correctivo ante JSON inválido y un turno final forzado al agotar un tope (turnos, peticiones, bytes o presupuesto). Los topes viven en `ContextLimits` y el comportamiento de servicio en `ReviewToolsOptions` (023). Con `review_tools_strict_calls`, cada petición no atendida recibe su `ERROR` en vez de un aviso de descarte; con `review_tools_read_state`, tras los `<tool_result>` del turno se añade un bloque `LECTURAS (esta review)` acotado, al final del mensaje, nunca en el prompt inicial. Devuelve un `LoopResult`. |
| **Cuaderno** | Bloque que el código añade al final del mensaje de usuario desde el segundo lote de una persona (`review_tools_notebook_chars`, 4 000; un 0 no lo añade). Una línea por hallazgo ya anclado —gravedad, fichero, línea y título— y los ficheros de lotes cerrados que ya no están en juego. No lleva el diff de esos lotes. Lo reciben todas las personas, tengan herramientas o no. |
| **Página de diff** | `read_diff`: una página del diff que la review ya tiene, numerada como el lote (`review_tools_diff_page_chars`, 8 000). No lee el repositorio y no entra en `ContextReaderPort`. El sistema la anuncia solo si el rol tiene herramientas y el cupo por lote (`review_tools_diff_pages_per_batch`, 1) es mayor que 0; el de la review es `review_tools_diff_pages_per_review` (4). Un intento del lote que falla devuelve los dos cupos y el reintento vuelve a recibir la página; la lectura registrada se queda. Ocupa un hueco del turno y no suma `tool_calls` ni `bytes_served`. Una línea que no entra entera no se sirve. |
| **Revisor con herramientas** | Por rol (`review_tools_roles`; de fábrica, todas las personas): ese `LlmReviewer` corre el bucle de herramientas por lote en vez de una sola llamada. El contenido servido es **dato, no instrucción**; el anclaje al diff y L0 no cambian. El `ToolUsage` del resultado (`turns`, `tool_calls`, `bytes_served`, `files_read`) lo expone el `ReviewOutcome` por persona. |
| **`Reading` / registro de lecturas** | Lo que el bucle sirvió, con el tipo (`full`, `range`, `outline`, `grep`), la `ref` y los tramos de líneas. `LoopResult.readings` es un `ReadingRegistry` **compartido por la review**: una cita a un fichero leído en el lote 1 sigue valiendo en el 3, y el registro se vacía al empezar cada review. Solo `full` y `range` de la misma `ref` prueban una cita `path:line` (`cite_served`); `outline` y `grep` no son el cuerpo, y leer `base` no prueba lo que dice `head`. `files_read` (cobertura) cuenta solo cuerpos. |
| **Caché de E/S** (`CachingReader`) | Decorador del puerto, por review y encendido de fábrica (`review_tools_io_cache`). Cachea `read_file` y las tres lecturas git (inmutables para un `head` y un merge-base fijos); `grep`/`list_dir` dependen del *seed* de cada lote y no se cachean. Ahorra E/S, no *prompt*. |
| **Rutas vetadas** (`context_denylist`) | Rutas que el runner nunca sirve (default `.env*`, `*.pem`, `*.key`, `**/secrets/**`). Las declara el perfil y las aplica el runner: el modelo no puede saltárselas pidiendo otra ruta. |

---

## Presupuesto de tokens (iniciativa 017)

| Término | Definición |
|---|---|
| **Presupuesto por review** | `llm_budget_tokens_per_pr` es un tope **por review**, no por llamada: lo comparten las personas del fan-out, su bucle de herramientas y los reintentos. El fix y el verificador usan contadores **propios**: `budget:fix:<review_key>` (una aprobación humana puede cruzar el TTL de la review, [ADR-0019](docs/adr/0019-presupuesto-de-tokens-por-review.md)) y `budget:verify:<review_key>` con `verifier_budget_tokens` ([073](docs/iniciativas/archivo/073-verificador-que-lee/spec.md) D1), para que las personas no dejen al verificador sin leer. |
| **Hallazgo sin presupuesto para leer** | Un `unproven` cuyo motivo es «sin presupuesto para leer» (`UNREAD_NO_BUDGET`): el verificador no pudo reservar ni el primer turno y no llamó al modelo. Junto a un fallo del modelo (`UNREAD_FAILED`) y a la ausencia de verificador (`UNREAD_NO_VERIFIER`), es lo que el gate reconoce con `could_not_read` para no esconderlo con `hold`. Un hallazgo que el tope de candidatos dejó fuera (`UNREAD_NOT_SELECTED`) no es de esos: con `hold` no se publica (decisión 6) y el resumen lo cuenta aparte. |
| **`BudgetPort`** | Interfaz del contador: `reserve(review_key, tokens)`, `commit(review_key, reserved, actual)` y `remaining(review_key)`. Adaptadores `RedisBudget` (script Lua atómico, el del despliegue) e `InMemoryBudget` (tests y *replay*). `None` = sin presupuesto. |
| **Reserva** | Antes de cada llamada se **reserva** la estimación (`len(text)//4`); al volver se **confirma** el gasto real del `usage`. Sin reserva, varias ramas en paralelo pasarían la comprobación a la vez y la superarían entre todas. Un `reserve` que devuelve `False` es **vinculante**: la llamada no se hace. |
| **`remaining`** | Saldo = `total − confirmado − reservado sin confirmar`. Descuenta lo reservado y aún no confirmado: si solo contara lo confirmado, dos ramas verían el mismo saldo. |
| **Tope blando por persona** | Reparto «el primero que llega» sobre el contador compartido, con un tope por persona de `2 × total / N` (`N` = personas con modelo admitidas por la puerta de entrada; `ReviewContext.llm_peers`). Acota lo que una persona con *prompt* grande se come del común sin desperdiciar lo que otra no usa. |
| **Corte por presupuesto** | Agotado el tope, la persona **no llama al modelo** y anota el hecho: `budget_exhausted` en el `ReviewerResult` y `tokens_spent`/`tokens_remaining` en el `ReviewOutcome`. La review termina con menos cobertura, nunca caída ([012](docs/iniciativas/archivo/012-cobertura-de-la-review/spec.md) lo pinta como `SkipReason.BUDGET`). |

---

## Operación y lectura del estado (iniciativa 019)

| Término | Definición |
|---|---|
| **Recorrido** (`ReviewTrace`) | Read model derivado del checkpointer: los nodos que **corrieron** una review, en su orden real, con el sello de cada uno, el gasto y la salida de cada paso, más el punto de parada (`next`), el estado del hilo (`completed`/`paused`/`in_progress`) y su `pause_kind`. También copia lo que `scope` dejó en el estado: URL, rama, forma del grafo y totales. Se reconstruye con `trace.read_trace(saver, thread_id)` desde la API pública del `BaseCheckpointSaver`, **sin** construir el grafo. El recorrido no viaja por el estado. |
| **Log de un nodo** | Pestaña del panel inferior de la ficha. El botón derecho sobre un nodo la abre. Cuenta esa visita: hora, textos que el rol tenía en la foto del arranque (guía, sistema, instrucciones; la lente si el documento aún la trae), pasos, razonamiento y salida. Cada bloque nace cerrado. El diff del lote no está: el recorrido no lo guarda. Sin foto no se rellena con lo publicado ahora. |
| **Forma del grafo** (`graph_shape`) | Nodos y aristas con los que se compiló el grafo al arrancar. `scope` los copia al estado. La ficha pinta esa forma, no el mapa del código de un despliegue posterior. El lienzo las coloca por capas, de arriba abajo; un atajo que salta pasos sale por fuera de la columna y va a trazos ([ADR-0072](docs/adr/0072-lienzo-por-capas.md)). Un nodo de esa forma que esta ejecución no llamó se ve apagado. Un hilo anterior no la tiene y el escritorio usa el mapa del motor. |
| **Gasto por nodo** (`node_tokens`) | Tokens confirmados por nodo del grafo. El fan-out suma en la clave `reviewer`. El verificador también entra en `tokens_spent`, porque gasta del presupuesto de la review. El fix solo entra aquí: su contador es otro ([ADR-0019](docs/adr/0019-presupuesto-de-tokens-por-review.md)). |
| **Checkpointer de lectura** | `checkpointer.build_reader_checkpointer`: saver de Postgres **solo lectura** (sin `setup()`, pool de una conexión) para el proceso `web` del panel, que lee los checkpoints del worker sin crearlos ni competir por escritura. Sin `DATABASE_URL` devuelve `None`, no un saver en memoria. |
| **Progreso** | Marca en Redis (`reviews:active:<review_key>`, hash) que dice, por review, **qué nodo corre ahora y desde cuándo** (`started_at`) y cuántas **ramas** del fan-out siguen en curso. La escribe la envoltura de nodo (`graph/wrapper.py`) a través del `ProgressPort` (019 W10); es lo que cierra D16 («el latido mide vida, no avance»). `NullProgress` la desactiva: sin panel, el sistema se comporta igual. |
| **Envoltura de nodo** | `graph/wrapper.node_wrapper`: el único *seam* que rodea los nodos del grafo (019 D2). Anota la frontera de cada nodo (progreso hoy; traza de 018 mañana) preservando la firma del nodo —de la que LangGraph lee el `Runtime` de `reviewer`— y su `RetryPolicy`. Sin puerto, solo deja pasar los argumentos. |
| **Panel** | El servicio `web` (perfil de compose `panel`, [ADR-0020](docs/adr/0020-panel-como-servicio-aparte.md)): un *read model* de Redis y del checkpointer más comandos **encolados**. No es un escritor del estado del grafo (CQRS-lite, W3): el worker sigue siendo el único que muta. Se autentica con usuario y contraseña (`lector`/`operador`); la cookie es un id de sesión, no un secreto del entorno ([043](docs/iniciativas/archivo/043-usuarios-del-panel/spec.md)). No usa el bearer de servicio. Desde [022](docs/iniciativas/archivo/022-decision-humana-en-el-panel/spec.md) también **decide** una pausa humana: construye la `HitlDecision` con `build_decision` y la encola, sin recibir el `REVIEWS_DECISION_TOKEN`. Desde [ADR-0029](docs/adr/0029-lanzamiento-desde-el-panel.md) el operador **lanza** una review pegando la URL del pull request. La **bandeja** (`/bandeja`, [ADR-0030](docs/adr/0030-bandeja-web-de-la-decision.md)) lista las pausas humanas aún sin sello —las mismas preguntas que la tarjeta de Teams— y deja responderlas. Con Teams configurado la pregunta está en los dos sitios y vale la primera respuesta; sin Teams, solo está aquí. |
| **Lanzamiento** | Review encolada desde el panel (`ReviewRequest.launch`, `pipeline_id` `panel`) a partir de la URL. El panel no lee el commit: el worker lo resuelve en el VCS antes del grafo y ese SHA es la ejecución. Un segundo lanzamiento del mismo commit reutiliza el hilo. El pipeline del CI sobre ese commit es otra ejecución. No espera la barrera de ingesta. |
| **Cancelación** | Abortar una review a petición de una persona (019 §5.4). Es **cooperativa y por frontera de nodo**: LangGraph no cancela un `invoke`, así que la envoltura comprueba `reviews:cancel:<review_key>` al empezar cada nodo; una review **pausada** (que no pasa por ninguna frontera) recibe un `ReviewRequest` marcado y el worker lo aborta al desencolar. Al abortar se **borra el hilo** del checkpointer (guarda contra una reentrega que lo reanudaría) y se limpia el inbox; la marca queda como **tombstone** hasta `CANCEL_TTL_S` para abortar los jobs rezagados, que sin hilo re-ejecutarían la review desde cero. «Reintentar» la retira. No es reversible: si ya publicó (pausa de fix), solo se cancela lo pendiente, y eso no se marca: es una reanudación con la wave como no verificable. |
| **Consola del sandbox** | `stdout`/`stderr` de los comandos del PR, emitidos **a medida que corren** por `on_line` (019 W5) y servidos por SSE desde el **buffer en memoria** del runner. Efímera: no persiste, no entra en el `VerifyReport` y un reinicio del runner da `404`. |

---

## Fiabilidad

| Término | Definición |
|---|---|
| **Fallo transitorio** | Puede resolverse reintentando: red, timeout, 5xx, 429, `TwgError`, `LlmTransientError`. Lo decide `errors.is_transient`. |
| **Fallo permanente** | Reintentar lo repite: 4xx, respuesta malformada, bug. |
| **Reintento de nodo** | `RetryPolicy` de LangGraph sobre los nodos con efectos externos. Reintenta en el sitio, sin sacar el job de la cola. |
| **Reintento de job** | El worker reencola la review entera (`attempts+1`); al agotar el dial `max_review_attempts` la manda a la DLQ. |
| **DLQ** | `reviews:jobs:dead`: jobs descartados, con su `review_key`, intentos y motivo. |
| **Continuar desde el checkpoint** | Un hilo a medias se reanuda con `invoke(None)` desde el nodo que falló, nunca con una pasada nueva desde `START`. |

---

## Seguridad y configuración

| Término | Definición |
|---|---|
| **Secreto** | Variable que en producción el proceso **no puede arrancar** sin rellenar ([ADR-0013](docs/adr/0013-secretos-por-entorno-fail-closed.md)). Vacío y el placeholder histórico (`change-me`) cuentan igual: «sin configurar» (`settings.is_missing`). |
| **Descriptor de secreto** (`Secret`) | La declaración de un campo de `Settings` en su `metadata` (iniciativa 020, [ADR-0022](docs/adr/0022-contrato-de-secretos-declarado.md)): de dónde viene el valor (`origin`: `tercero` si lo emite otro sistema, `interno` si lo comparten nuestros servicios; iniciativa 037), en qué procesos aplica (`required_in`), qué condición lo activa (`feature`), qué se espera del valor (`expect`: `secret` o `plain`) y, si solo entra en el inventario, el motivo (`inventory_only`). Vive junto al campo, así que el inventario del modelo y el contrato de seguridad no pueden desincronizarse. |
| **Contrato derivado** (`secrets_for`) | La lista de secretos sin configurar que un proceso exige, derivada del recorrido de `Settings.model_fields`. Es la **única** vía de lectura del descriptor; las funciones de arranque (`require_*_secrets`) delegan en ella. Un `process` fuera de `PROCESSES` es un error, no un contrato vacío. |
| **Placeholder** (`PLACEHOLDER_VALUES`) | `change-me` y `changeme`. Ya no los usa el repo (035), pero un `.env` viejo o una plantilla de fuera pueden traerlos. Es una sola definición en `settings.py`; API, web y el `sandbox-runner` comparten el predicado `is_missing`, que la encapsula: con él el proceso se relaja a propósito en desarrollo. |
| **Fichero de entorno versionado** (`secrets/<entorno>.env`) | El inventario cifrado del entorno, en el repo, con SOPS + age (035, [ADR-0039](docs/adr/0039-secretos-versionados-con-sops.md)). Los nombres y lo no secreto se leen; los secretos van en `ENC[...]`. No hay plantilla aparte. Lo que arranca el perfil `stack` es `data/stack.env`: este fichero solo se importa la primera vez que aquel no existe ([ADR-0056](docs/adr/0056-el-escritorio-arranca-el-resto.md)). |
| **Materializar** (`make env`) | Descifrar `secrets/<entorno>.env` a `.env` con `0600` y de forma atómica. `make up` quita después de `.env` lo que ya guarda `data/stack.env`. El resto del perfil se edita en el escritorio. |
| **Clasificar una clave** | Decidir si la clave de un fichero de entorno es secreta (cifrada) o legible. Toda clave debe estar en una de las dos listas; `scripts/env.py check` falla ante una desconocida. La lista secreta se deriva de los `Secret` de `Settings` más las excepciones nombradas. |
| **Dial** | Campo de `Settings` que el panel puede publicar entre reviews (027, [ADR-0031](docs/adr/0031-configuracion-desde-el-panel.md)): motor y modelos, presupuesto, lotes, bucle de lectura, techo y política de autonomía, patrones de alcance, los techos del CLI de Claude, los ajustes de «Operación» (intentos, TTL, retención, entrega, perfil) y los **interruptores de integración** ([ADR-0046](docs/adr/0046-la-configuracion-de-despliegue-pasa-a-diales.md)). Declara sección y ayuda en su `metadata`. Vive solo en Postgres: no se lee del entorno, y una variable con su nombre se ignora con un aviso ([ADR-0044](docs/adr/0044-los-diales-viven-en-la-base-de-datos.md)). Su valor es el **publicado**; si falta en el documento, el **valor de fábrica**. Ningún despliegue lo bloquea, y cada **tramo** de una review monta lo publicado salvo su motor y sus modelos ([ADR-0045](docs/adr/0045-lo-publicado-manda-en-cada-tramo.md)). Un secreto no es un dial. |
| **Dial documento** (`DocumentDial`) | Dial cuyo valor es un objeto, no un escalar: `autonomy_policy`, `models_registry`, `node_prompts` y `repo_profile` ([ADR-0046](docs/adr/0046-la-configuracion-de-despliegue-pasa-a-diales.md), [ADR-0047](docs/adr/0047-instrucciones-por-nodo.md)). Se publica como YAML o como objeto y el servidor lo valida con su cargador antes de guardarlo; uno inválido es `400` con el campo y, si no parsea, la línea. En el escritorio, `models_registry` es un formulario y `node_prompts` son las fichas de Nodos; los otros dos siguen en YAML. Su valor de fábrica es lo que sembró su migración. |
| **Instrucciones de un nodo** (`node_prompts`) | Por rol, el texto que el panel publica y el modelo recibe ([ADR-0047](docs/adr/0047-instrucciones-por-nodo.md), [ADR-0076](docs/adr/0076-lo-comun-primero-y-la-guia-al-final.md)). Una persona solo tiene la **guía**. El verificador y el corrector tienen `system` e `instructions`; `cli`, solo `instructions`. Ningún rol tiene `persona`. El código ensambla el resto: en una persona, las capas de la hoja; en los otros, el payload, el protocolo de herramientas y, en el CLI, la frase que prohíbe un peer externo. El recorrido está en la página de ayuda de la ficha. |
| **Capa del prompt** | Una sección del texto que recibe una persona, con nombre, dueño (`dial`, `skill` o `codigo`) y canal (`system` o `user`). `assemble_prompt` devuelve las seis, en orden: normas, contrato y protocolo en el sistema; contexto, material y guía en el usuario. Lo común a todas las personas va primero y la guía, al final. En un paso del orquestador (`depth`, `intent`, `select`) la guía abre el sistema (`guide_first`). El worker las concatena por canal y se salta la vacía ([ADR-0076](docs/adr/0076-lo-comun-primero-y-la-guia-al-final.md)). |
| **Guía** (`guide`) | El markdown que dice qué cazar y qué callar. Es la única capa que edita la ficha de una persona: viaja al final del mensaje de usuario, con `Reviewer name` y dentro de `<persona>`. Tope de 32 000 caracteres; vacía no se publica. La fábrica es el fichero del rol y «Restaurar valores» lo copia. No decide si la persona entra: eso es la **puerta de entrada**. |
| **Normas comunes** | Lo que todas las personas reciben igual, en el sistema: la primera línea de la plantilla, el extracto `<calibration>` y `diff-scope.md` dentro de `<scope-rules>`. Salen de la skill. La ficha no las edita. |
| **Contrato de salida** | El extracto `<output-contract>` con los parches, el esquema y la cola del código (español en los cuatro campos de prosa, `failure_scenario` en P0–P2, numeración del diff y el tope de hallazgos; ya no describe `context_scope`, que lo calcula el merge). La cola manda si choca con la guía y tiene dos ramas: un defecto cuyas líneas ya muestran el resultado incorrecto es un hallazgo, con el alcance no leído en `residual_risks`; el que solo existe al suponer cómo se comporta un código que el mensaje no trae se queda en esa nota ([ADR-0070](docs/adr/0070-el-defecto-anclado-es-hallazgo.md), [ADR-0073](docs/adr/0073-el-defecto-anclado-y-el-supuesto.md)). Un hueco de test, un helper duplicado o un coste sin resultado observable tampoco son hallazgo. Va en el sistema. Lo lee el parser. |
| **Extracto** | Una sección de un fichero de la skill, delimitada por una etiqueta (`<calibration>`) o un encabezado. El arranque exige que la etiqueta esté. |
| **Parche con ancla** | La sustitución de un tramo literal de `subagent-template.md`, de una frase de inicio a una de fin, ambas incluidas. El tramo tiene que aparecer exactamente una vez. Si no, el worker y `web` no arrancan. |
| **Vista del ensamblado** | Lo que la ficha enseña al editar la guía: cada capa con dueño, canal, tamaño y texto. La pide `POST /api/config/node-prompts/{rol}/preview` con la guía en borrador y no guarda nada. Usa los diales publicados del bucle y el tope de hallazgos. El contexto y el material salen como marcadores. Una guía de más de 32 000 caracteres responde 400, igual que publicarla. |
| **Lente** (`lens`) | Dejó de ser una clave del dial. El texto que dice qué cazar es la **guía** ([ADR-0076](docs/adr/0076-lo-comun-primero-y-la-guia-al-final.md), que sustituye a [ADR-0055](docs/adr/0055-la-ficha-edita-la-lente.md)). |
| **Interruptor de integración** | Los diales `teams_enabled`, `sandbox_enabled` y `llm_reviewer_enabled` ([ADR-0046](docs/adr/0046-la-configuracion-de-despliegue-pasa-a-diales.md)). Cambian sin reiniciar: el worker los lee al tomar cada job. Solo se encienden si la integración está **presente** en el despliegue (alguno de sus secretos de terceros declarado en el entorno); presente, el arranque exige todos sus secretos. No deciden qué exige el arranque. |
| **Tramo** (de una review) | Cada vez que el worker toma el job de una review: la primera vez, tras una pausa o en un reintento. Cada tramo monta la revisión de diales publicada en ese momento y la anota en `dial_snapshot.segments` ([ADR-0045](docs/adr/0045-lo-publicado-manda-en-cada-tramo.md)). |
| **Grupo** | Conjunto de ficheros que se revisan juntos cuando `llm_diff_strategy` es `auto` y el diff efectivo no cabe en un lote. El id es el hash de sus rutas. No es un tramo ([060](docs/iniciativas/archivo/060-revision-por-grupos/spec.md)). |
| **Valor de fábrica** | El default del código de un dial (`panel_config.factory_values`). Vale cuando el documento publicado no trae ese dial, y el escritorio lo ofrece con el botón «Valor de fábrica» sin publicar nada. No es «Restaurar», que vuelve a lo publicado ([039](docs/iniciativas/archivo/039-diales-solo-en-base-de-datos/spec.md)). |
| **Migración** | Cambio numerado de la base de datos (`agent_review.migrations`) que se aplica una sola vez y en orden al arrancar `web` o `worker`, y queda anotado en `schema_migrations`. `0002` sembró los diales con lo publicado y el `.env` del 2026-12-04; `0003`–`0007`, el techo de autonomía, los diales de «Operación» y tres diales documento con lo efectivo el 2026-12-05; `0008`, los textos de cada rol. Una migración publicada no se edita: se añade otra. |
| **Reinicio pendiente** | Un servicio que corre con un dato viejo: el valor publicado de un dial que solo lee al arrancar (`Dial.restart`) ya no es el que regía cuando arrancó, o una variable de su contenedor ya no es la que daría hoy Compose con `data/stack.env`. Lo calcula `web` con `GET /api/stack/pending` ([ADR-0059](docs/adr/0059-reinicio-pendiente-calculado.md)). Lo primero se arregla reiniciando; lo segundo, recreando con «Arrancar el resto». |
| **Log del arranque** | Lo que hace `stack-status` al arrancar el perfil `stack`, paso a paso: ficheros, ejecutable, órdenes, cada línea de Compose y el código de salida. Solo guarda el último arranque, en memoria, con los valores secretos de `.env` y `data/stack.env` sustituidos por `•••`, salvo los que también salen en la ruta o el nombre del proyecto, que se avisan. Lo ve el operador en el panel **Log** del escritorio ([ADR-0058](docs/adr/0058-log-del-arranque.md)). |
| **Log de un contenedor** | Las últimas líneas de stdout y stderr del contenedor que Servidores enseña para un servicio de la lista. No se guarda: cada **Logs** o **Recargar** las pide al demonio y las redacta antes de salir. Una aparición de un secreto se tapa salvo cuando cae dentro de un nombre más largo (el del contenedor, el del servicio o el del proyecto). Lo ve el operador, en una pestaña del grupo del log del arranque ([ADR-0060](docs/adr/0060-log-de-cada-contenedor.md)). |
| **Escritorio** | La interfaz, en `escritorio/`. Publica los diales por la API de `web` y no los secretos ni lo que el proceso solo lee al arrancar. Cada fila de un dial dice el valor publicado y ofrece «Restaurar» (a lo publicado) y «Valor de fábrica». Despliegue → Arranque escribe `data/stack.env` (sin mostrar el valor) y arranca el perfil `stack` ([ADR-0056](docs/adr/0056-el-escritorio-arranca-el-resto.md)). Nginx lo sirve; `web` sirve la API. En desarrollo, Vite contra un `web` ya levantado. |

---

## Evaluación de la review (gold set)

| Término | Definición |
|---|---|
| ***Gold set*** | Los casos sintéticos de `tests/eval/gold/` ([ADR-0066](docs/adr/0066-gold-set-sintetico.md)). El oráculo es la etiqueta. El PR #3 de la [006](docs/iniciativas/archivo/006-eval-de-la-review/spec.md) ya no está. |
| **Lanzamiento del gold set** | Encolar cada caso como una review del motor `llm` y abrir una corrida `muestra`. El worker lee el diff y los árboles del caso, no el VCS del despliegue; no publica, no avisa y no propone arreglos. Cada clic es una ejecución nueva (`goldset/<caso>`) y su ficha es la de cualquier review. Al terminar, puntúa `merged` ([ADR-0064](docs/adr/0064-goldset-en-el-escritorio.md), [ADR-0071](docs/adr/0071-corridas-del-gold-set.md)). |
| **Corrida** | Una medición del gold set que se puede reabrir: la foto (código, guía, configuración, forma del grafo y primer tramo de diales), el informe del matcher por caso, la causa de cada etiqueta y una conclusión calculada. `make eval` es `base`, `compuertas` o `invalida`. El banco trae el veredicto de `compare()`. El lanzamiento es siempre `muestra`. Vive en Postgres y no se poda con los hilos ([ADR-0071](docs/adr/0071-corridas-del-gold-set.md)). |
| **Caso de evaluación** | Un directorio del *gold set*: `labels.yaml` (procedencia, `size`, `scope`, etiquetas con `difficulty`), `diff.patch` y `fixtures/` (`head` y `base`). `recorded.json` de la hoja está cuando el caso ya se midió. No hay `expected_report.json`. |
| **Dificultad** (`difficulty`) | Qué hace falta para ver el defecto o para descartar la trampa: `obvio` (cabe en el hunk), `local` (el mismo fichero, fuera del contexto de 3 líneas), `cruce` (otro fichero del diff), `sutil` (la línea parece correcta) o `ajeno` (un fichero que el diff no toca, igual en `base` y en `head`; [ADR-0069](docs/adr/0069-el-fichero-que-el-diff-no-toca.md)). |
| **Etiqueta (`expected`/`must_not_report`/`acceptable`)** | Veredicto humano por hallazgo: debe salir, no debe salir (con motivo) o es cierto pero sin valor. Un hallazgo no etiquetado cuenta como falso positivo. |
| ***Replay*** | Correr el grafo real con un `LlmPort` que devuelve las respuestas grabadas, abortando si el *fingerprint* del prompt o del caso no casa. Es el modo de CI. |
| ***Fingerprint*** | Huella del prompt (rol + `system` + prompt + `max_tokens`) y del caso (nombre + diff + `scope`). Una grabación vieja con un prompt nuevo aborta en vez de medir el pasado ([ADR-0017](docs/adr/0017-replay-determinista-con-fingerprint.md)). |
| **Mejora (dominancia)** | Relación entre dos corridas: precisión, recall y cobertura no bajan, los falsos `P0`/`P1` no suben y algo sube estrictamente. Lo demás es *no concluyente*. |
| **Configuración de evaluación** | Documento con el que se corre el *gold set*: estrategia (`entero` o `auto`), tamaño de lote, herramientas, verificador, roster, modelo y hash de la guía de `correctness`. Cada una tiene su grabación. No es un dial publicado ([067](docs/iniciativas/archivo/067-banco-del-gold-set/spec.md)). |
| **Banco** | Matriz de casos del *gold set* por configuración de evaluación, puntuada con el mismo matcher. Si `auto` no crea grupos, la celda es **mismo camino**. Una celda con informe que no es la fábrica trae el veredicto de `compare()` contra el informe de la fábrica. La fábrica es la base: no se compara consigo misma. No es el lanzamiento del escritorio. |
| **Guardia del gold set** | *Replay* de una configuración más las compuertas: un P0 etiquetado que no sale, una trampa publicada, un lote fallido o una medida inválida. El recall medio no las tapa. |
| **Medida inválida** | Corrida que no se puede puntuar: el *fingerprint* no casa, un lote quedó sin revisar, o el hash de la guía del documento no es el de la hoja que monta el runner. No es un recall de cero. |
| **Cobertura** | Ficheros de código y configuración que el `LlmReviewer` vio / los de esas clases en el PR. Sale de `last_seen_files`. |
| **`tp_inverted`** | `expected` cuyo fallo se describió al revés (`must_mention` no cumplido). Sigue siendo `tp`: no mueve precisión ni recall. |

---

## Ambigüedades resueltas

- **«Decisión»** tiene dos sentidos. En el código, `Decision` es **siempre** la de la
  política y `HitlDecision`/`FindingDecision` la humana. En prosa, di «decisión de
  política» o «decisión humana».
- **«Aprobar»** solo autoriza a intentar un arreglo dentro de lo permitido. No salta
  rutas nunca-auto ni temas protegidos ([ADR-0009](docs/adr/0009-la-proteccion-manda-sobre-la-aprobacion.md)).
- **«Review publicada»** significa que esta ejecución dejó su marca de resumen. Un
  aviso de pausa no cuenta como publicación.
- **«Sin hallazgos»** solo significa «PR limpio» si la review está completa.
- **«Teams»** es Microsoft Teams (canal de avisos y decisión vía bot). El Incoming
  Webhook de Office 365 Connectors está **retirado**; no hay `TEAMS_WEBHOOK_URL`.
  `twg teams` es Atlassian Teams y no tiene nada que ver.
- **«Canal»** en este dominio es el medio de avisos y decisión humana (hoy Teams).
  No confundir con un canal de Redis ni con el *messaging endpoint* HTTP.
- **El CLI se llama `agent_review`** (`[project.scripts]`). Las specs de Fase 2 y 3
  dicen `reviews`, que era el nombre anterior.
