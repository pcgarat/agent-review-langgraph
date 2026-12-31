Última modificación: 2026-12-31 | Creado: 2026-10-11

# Arquitectura

Cómo está construido el agente **hoy**, contado desde el código. El vocabulario está
en [`CONTEXT.md`](../CONTEXT.md) y el porqué de cada decisión, en [`adr/`](adr/).
Para arrancarlo y operarlo, ver [`operacion.md`](operacion.md).

---

## 1. Vista de conjunto

```mermaid
flowchart LR
    subgraph EXT["Externos"]
        CI["CI del repo revisado<br/>(emotivoo-v2)"]
        VCS["Bitbucket (twg)<br/>o GitHub (REST)"]
        TEAMS["Microsoft Teams<br/>(canal dedicado)"]
        LLM["Proveedor LLM<br/>(compatible OpenAI)"]
        HUMAN["Persona"]
    end

    subgraph PLAT["docker compose"]
        API["api · FastAPI :8000"]
        WORKER["worker · grafo LangGraph"]
        FIXW["fix-worker<br/>verifica · nunca publica"]
        EVALW["eval-worker<br/>mide el gold set"]
        ANA["analista<br/>Claude Code en su clon"]
        ANAGW["analista-gateway :4100<br/>clave, recuento y tope"]
        JUEZ["juez<br/>mide la rama con el harness de main"]
        BOT["teams-bot<br/>outbox · POST /api/messages"]
        RUNNER["sandbox-runner :8099<br/>(sin puertos publicados)"]
        WEB["web :8090 · API JSON"]
        DESK["escritorio :5174<br/>interfaz"]
        STACK["stack-status<br/>lista, reinicia y lee el log"]
        REDIS[("redis<br/>cola · DLQ · idempotencia<br/>ingesta · inbox · fixes · outbox")]
        PG[("postgres<br/>checkpoints · diales · corridas")]
        VAR[/"./var · artefactos"/]
        CFG[/"./config · política + perfil + modelos"/]
    end

    CI -->|"POST /webhook/tooling (HMAC)"| API
    API --> VAR
    API --> REDIS
    HUMAN -->|"CLI agent_review / POST decision"| API
    HUMAN -->|"navegador"| DESK
    DESK -->|"/api · /healthz"| WEB
    WEB -->|"lee estado y encola comandos"| REDIS
    WEB -->|"GET /stack"| STACK
    WEB -->|"recorrido (solo lectura)"| PG
    REDIS -->|BLMOVE| WORKER
    WORKER --> VAR
    WORKER --> CFG
    WORKER <-->|checkpoint| PG
    WORKER -->|"diff · inline · resumen"| VCS
    WORKER -->|"aviso: encola en la outbox"| REDIS
    REDIS -->|"BLPOP"| BOT
    BOT -->|"publica / edita hilo"| TEAMS
    TEAMS -->|"Action.Execute"| BOT
    BOT -->|"HitlDecision → reviews:jobs"| REDIS
    WORKER -->|"personas · fixer<br/>(modelo por rol)"| LLM
    WORKER -->|"wave de fix"| REDIS
    REDIS -->|dequeue| FIXW
    FIXW -->|"POST /verify (bearer)"| RUNNER
    FIXW -->|"reanudacion + resolucion"| REDIS
    WORKER -->|"POST /workspaces (bearer)"| RUNNER
    REDIS -->|"reviews:evals"| EVALW
    EVALW -->|"corrida · candidata"| PG
    EVALW -->|"correctness (vivo, regrabar)"| LLM
    RUNNER -->|"clona (token solo lectura)"| VCS
    REDIS -->|"reviews:analyses"| ANA
    ANA -->|"sesión"| PG
    ANA -->|"mide el grafo"| ANAGW
    ANAGW --> LLM
    PG <-->|"encargo · veredicto"| JUEZ
    JUEZ -->|"mide la rama"| ANAGW
    ANA -->|"rama y PR de este repo"| GH["GitHub"]
    TEAMS -.-> HUMAN
```

> **Canal de Teams ([ADR-0016](adr/0016-bot-de-teams-para-el-canal-de-decision.md),
> iniciativa 013).** El worker **encola** avisos en `reviews:notices`; `teams-bot`
> los consume, publica/edita en el hilo del PR y traduce las acciones de la
> tarjeta a una `HitlDecision` encolada en `reviews:jobs` (no reanuda el grafo).
> Solo acepta acciones del canal capturado y, con `TEAMS_BOT_TENANT_ID`, de ese
> tenant (C5): sin canal capturado, rechaza todas. `TEAMS_CHANNEL_ID` fija cuál
> es ese canal ([ADR-0043](adr/0043-canal-de-teams-fijado.md)); vacío, gana la
> primera actividad de tipo `channel`. La **bandeja** del panel
> ([ADR-0030](adr/0030-bandeja-web-de-la-decision.md)) lista las mismas pausas
> humanas y responde con el mismo sello: la primera respuesta borra la tarjeta
> de Teams. Sin Teams, la bandeja es la única superficie. El CLI y
> `POST /decision` siguen siendo respaldo. Pendiente humano: alta del bot en el
> tenant (T10).

| Proceso | Entrada | Responsabilidad |
|---|---|---|
| `api` (`api/main.py`) | `uvicorn agent_review.api.main:app` | Valida firma y tamaño, filtra `repo`, deposita artefactos, aplica la barrera de ingesta, encola. Expone el canal de decisión y el inbox. No construye el grafo. |
| `worker` (`worker/main.py`) | `python -m agent_review.worker.main` | Consume la cola **de uno en uno**, ejecuta el grafo con checkpointer, gestiona pausa, reanudación, reintentos y DLQ, y lanza los barridos periódicos. Un lanzamiento del panel (`launch`, sin SHA) lo resuelve contra el VCS antes de invocar el grafo ([ADR-0029](adr/0029-lanzamiento-desde-el-panel.md)). **No** toca el sandbox (E7). |
| `eval-worker` (`evalworker/main.py`) | `python -m agent_review.evalworker.main` | Consume `reviews:evals` de uno en uno y ejecuta cada medida del gold set con `eval_jobs.run_eval()`, el mismo núcleo que `make eval` ([ADR-0078](adr/0078-el-gold-set-se-opera-desde-el-escritorio.md)). Escribe el avance en `reviews:evals:progress:<id>`, la corrida en `eval_runs` y lo que graba en `eval_recordings`, nunca en `tests/eval`. Solo llama al modelo en vivo o al regrabar. No toca el checkpointer, el VCS ni el sandbox. Al arrancar, un trabajo que quedó a medias va a la DLQ sin repetirse. |
| `analista` (`analyst/main.py`) | `python -m agent_review.analyst.main` | Consume `reviews:analyses` de una en una. Clona `main`, abre la rama `analista/<sesión>`, exporta las mediciones y lanza a Claude Code como otro usuario y con la red interna cortada. Saca la rama en un *bundle*, busca secretos y rutas protegidas en ella, pide el veredicto al `juez`, la sube y abre el PR. Con el PR abierto, y si el dial `analyst_autonomy` lo permite, publica los ajustes con la sesión como autora o pide a GitHub el *auto-merge*. Entre sesiones mira cada minuto si toca lanzar una (`analyst_launch`). Nunca ejecuta git dentro del clon de Claude con el token a mano. No repite una sesión que quedó a medias: al arrancar la cierra y retira su encargo al `juez` ([090](iniciativas/archivo/090-analista-desde-el-escritorio/spec.md), [ADR-0084](adr/0084-el-analista-en-su-contenedor.md)) |
| `analista-gateway` (`analyst/gateway.py`) | `python -m agent_review.analyst.gateway` | Proxy entre el examen que corre Claude y el proveedor LLM. Cambia la clave de sesión por la real, cuenta y corta con `402` en el tope |
| `juez` (`analyst/judge_main.py`) | `python -m agent_review.analyst.judge_main` | Recoge de Postgres el encargo del `analista` y mide la rama ya comprobada: sin la propuesta y con ella, las dos sobre la configuración publicada, en vivo y con tres pasadas por lado, en los casos vistos y, si ahí mejora, en los apartados. Saca los dos árboles de `salida.git` con `git archive`. El grafo de la rama corre en un hijo sin privilegios que recibe casos sin etiquetas y devuelve hallazgos; puntúa el padre, con el harness de su imagen. Apunta el gasto en cada señal, no al acabar. Contesta solo agregados; los de los apartados se ven en el escritorio y no en el PR |
| `fix-worker` (`fixworker/main.py`) | `python -m agent_review.fixworker.main` | Consume `reviews:fixes`, verifica cada `VerifyJob` contra el `sandbox-runner` y encola la reanudación con la `FixResolutions`. Nunca publica ni invoca el grafo. Aislado: sin socket, `TWG_*`, Postgres ni token de decisión. |
| `sandbox-runner` (`sandbox_runner/`) | `python -m agent_review.sandbox_runner.main` | Verifica un parche con la imagen del CI por digest y sirve **workspaces de lectura** (`/workspaces`): clon *bare* que un lector de contexto lee con `git show`/`git grep`/`git ls-tree`, y, desde la [066](iniciativas/archivo/066-herramientas-de-lectura-git/spec.md), `git blame`/`git log`/`git show` de un commit del rango ([016](iniciativas/archivo/016-lector-de-contexto/spec.md), [ADR-0018](adr/0018-workspace-de-lectura-en-el-runner.md)). Habla con su propio demonio Docker rootless. |
| `teams-bot` (`teams_bot/`) | `python -m agent_review.teams_bot.main` | Canal de Teams: consume la outbox, publica/edita el hilo por PR, borra la tarjeta al responderse (`withdraw` o barrido) y recibe `POST /api/messages` (acciones de la tarjeta → `build_decision` → encola). **No** conoce el grafo. |
| `web` (`web/main.py`) | `python -m agent_review.web.main` | API del panel. No sirve interfaz: la interfaz es el escritorio. Lee el estado de Redis y el recorrido del checkpointer con un pool de solo lectura, y **encola** comandos, decisiones y lanzamientos. No escribe el estado del grafo ni habla con el VCS (`launch` lo resuelve el worker). Una ruta que no existe, también la raíz, responde `404`: no hay un HTML que capture `/api/*` ni `/healthz` ([058](iniciativas/archivo/058-panel-de-control/spec.md), D12). Arranca siempre (037). `GET /api/stack` reenvía el estado de los contenedores y `POST /api/stack/{servicio}/restart` pide el reinicio de uno de la lista blanca; no monta el socket de Docker ([ADR-0051](adr/0051-el-panel-no-monta-el-socket.md), [ADR-0052](adr/0052-reinicio-de-un-servicio.md)). `GET`/`POST /api/stack/env` dicen si cada clave de `data/stack.env` está puesta y la sustituyen; `POST /api/stack/up` pide a `stack-status` que arranque el perfil `stack` ([ADR-0056](adr/0056-el-escritorio-arranca-el-resto.md)); `GET /api/stack/up/log` reenvía al operador el log de ese arranque ([ADR-0058](adr/0058-log-del-arranque.md)). `GET /api/stack/{servicio}/logs` reenvía el log de un contenedor de la lista ([ADR-0060](adr/0060-log-de-cada-contenedor.md)). Hace oficial una candidata: reproduce primero la grabación en su caso (sin guardar corrida ni llamar al modelo) y, si es inválida, se niega sin escribir; si vale, escribe el `recorded*.json` en `tests/eval/gold` y pide a `stack-status` el commit de ese path; el push de la rama también lo pide a `stack-status` ([ADR-0082](adr/0082-hacer-oficial-desde-el-escritorio.md), [ADR-0086](adr/0086-solo-se-hace-oficial-lo-medible.md)). No monta `.git`. |
| `escritorio` | nginx | Sirve el build de `escritorio/` en el puerto 5174 y reenvía `/api`, `/config` y `/healthz` a `web`. Arranca con el plano de control. |
| `stack-status` (`stack_status/`) | `python -m agent_review.stack_status.main` | Lista los contenedores de este Compose, reinicia los de la lista blanca, lee su log (`GET /stack/{servicio}/logs`, [ADR-0060](adr/0060-log-de-cada-contenedor.md)) y arranca el perfil `stack` con un argv fijo. Guarda en memoria el log del último arranque, redactado (`GET /stack/up/log`, [ADR-0058](adr/0058-log-del-arranque.md)). `GET /stack/pending` da la hora de arranque de cada contenedor y los nombres de las variables que ya no coinciden con `compose config` ([ADR-0059](adr/0059-reinicio-pendiente-calculado.md)). Es el único que monta `/var/run/docker.sock` (el sandbox monta otro demonio). Hace el commit de un `recorded*.json` y el push de la rama actual, sin force, con el agente SSH del host y como el dueño del repo, no como root ([ADR-0082](adr/0082-hacer-oficial-desde-el-escritorio.md)). No publica puertos y no está en la red `reviews`: solo comparte la red `stack` con `web`. No reenvía la API de Docker. |
| CLI (`cli.py`) | `agent_review list` / `agent_review decide` | Lista las pausas y encola decisiones. No toca el grafo ni el PR. El **panel** ([022](iniciativas/archivo/022-decision-humana-en-el-panel/spec.md)) decide por su propio endpoint, con la misma `build_decision`. La **bandeja** ([026](iniciativas/archivo/026-bandeja-de-decisiones/spec.md)) es la lista de esas preguntas y comparte el sello con Teams y con el detalle. |

---

## 2. Capas del código

```
src/agent_review/
├── domain/        Modelos puros (Finding, ReviewRequest, Decision, HITL, Fix) y contrato
├── ports/         Protocolos: VcsPort, ReviewerPort, LlmPort, ChatPort, ToolingOutputSource,
│                  FixerPort, SandboxPort, ContextReaderPort, BudgetPort, ProgressPort,
│                  VerifierPort (L2 adversarial, 009)
├── adapters/      twg_vcs, github_vcs, tooling_reviewer, llm_reviewer, llm_fixer,
│                  llm_verifier (009), openai_llm, http_sandbox, tooling_source, diff_parser,
│                  context_fixture/context_vcs/context_workspace + tool_loop (lector de contexto, 016),
│                  progress_redis/progress_null (progreso del worker, 019)
├── teams_bot/     Canal de Teams (iniciativa 013): cards, state, service,
│                  ingress, sdk_client/handlers. El worker no importa este paquete.
├── chat_outbox.py Outbox `reviews:notices` + `OutboxChatAdapter` (`ChatPort`)
├── models_config.py  Registro declarativo de modelos (dial models_registry): esquema y validacion
├── models_registry.py Roles de los diales resueltos a LlmPort; RegistryProvider (y `probe`)
├── catalog/       Puerto ModelCatalog y adaptador de models.dev (054). Lo usa web;
│                  el worker no importa este paquete
├── graph/build.py Grafo, nodos (incl. `verify` L2), merge, render y marcas de dedupe
│              wrapper.py (seam de nodo, 019 D2: progreso hoy, traza de 018 mañana)
├── policy/        PolicyEngine (dial autonomy_policy; techo max_autonomy)
├── fix/           Selección, validación local, nodo fix, formatters de entrega
├── fixworker/     Servicio de fixes (consume la wave, verifica, reanuda)
├── sandbox_runner/ Servicio de verificación y workspace de lectura (verifier, workspace,
│                  read_workspace, runtime, recipes)
├── web/           API del panel: `main` (app), `review_detail`/`config_api`/`catalog_api`/
│                  `bandeja`/`commands`, `read_model` (Redis + checkpointer) y `deps` (inyección)
├── analyst/       El analista (090): `service` orquesta la sesión; `workspace`, `claude`, `guard`
│                  y `publish` son sus pasos; `store`, `queue` y `gateway`, sus adaptadores.
│                  `autonomy` es la puerta de lo que se aplica solo; `apply`, quien lo aplica y lo
│                  deshace; `schedule` y `launch`, cuándo sale una sesión y con qué topes.
│                  `judge*` y `verdict` son del `juez`; `judge_desk`, lo que ve de él el analista
├── api/  worker/  cli.py   Procesos (raíces de composición)
└── settings.py profile.py errors.py queue.py idempotency.py pending_store.py
    paused_store.py checkpointer.py scope.py decision.py trace.py
    tracing.py      Trazas en LangSmith (079): cliente, contexto del job, redacción y
                    el run de las fronteras (modelo, lecturas, runner)
```

La interfaz no vive en Python: es el escritorio (`escritorio/`, Vite, React y
TypeScript). Nginx lo sirve en el puerto 5174 y reenvía `/api` a `web`. `web`
sirve la API y no ese build. El servidor no sabe cómo se pinta una review.
La ayuda del escritorio es la excepción que confirma la regla: su texto vive en
el servidor (`src/agent_review/help/`, markdown) y `web` la sirve en
`/api/help`, pero la pinta el escritorio
([084](iniciativas/archivo/084-ayuda-del-escritorio/spec.md)).

Patrones: **Ports & Adapters** (el grafo no conoce proveedores), **policy-as-data**
(los diales documento `autonomy_policy` y `models_registry`), **Strategy** (`FixerPort`, `DeliveryFormatter`,
`RetentionPolicy`), **Registry** (`ModelRegistry`: rol → puerto), **map-reduce**
(fan-out de personas con `Send` + reducer), **ejecución durable** (checkpoint +
`interrupt`) y **degradación por capas** (el lector de contexto cae del workspace del
runner al VCS sin tumbar la review).

### Modelos por rol

El modelo de cada persona, del verificador, del agrupador y del corrector es el dial
`llm_model_<rol>`. El registro, el dial documento `models_registry`, declara
proveedores y modelos con sus capacidades
([ADR-0015](adr/0015-registro-declarativo-de-modelos.md),
[ADR-0046](adr/0046-la-configuracion-de-despliegue-pasa-a-diales.md),
[ADR-0061](adr/0061-un-solo-sitio-por-modelo.md)). `ModelRegistry` resuelve el
dial contra ese registro. El escritorio lo edita con un formulario (056).
`POST /api/models/catalog` sugiere contexto y salida máxima sobre el borrador;
el `GET` sigue leyendo lo publicado. Los `max_tokens` que piden los adaptadores
viven en `agent_review.output_budgets` y `GET /api/config` los devuelve como
`output_budgets`. El worker tiene un único `RegistryProvider`: monta el
registro de lo publicado y lo rehace cuando cambia ese documento o el margen de
ventana `llm_context_safety_margin` (va horneado en cada puerto), conservando
los puertos y su caché si no cambió. Lo monta sin mirar `llm_reviewer_enabled`, que
decide en cada review nueva si se usan modelos; un hilo que ya los fijó los conserva.
Al arrancar, el worker contrasta los modelos bindeados contra `GET /v1/models` antes
de procesar el primer job.

Antes de cada `POST`, el adaptador aplica un orden fijo: realza `max_tokens` si
el modelo declara `reasoning_min_max_tokens`, recorta ese candidato a
`max_output_tokens` si el modelo lo declara, y, solo si hay `context_window`,
comprueba que `estimate_tokens(system, prompt) × (1 + margen) + tope efectivo`
cabe. Si no cabe, lanza `LlmContextWindowError` (permanente, subclase de
`LlmError`) y no llama: el lote sale `failed` por el mismo camino que cualquier
error permanente de una llamada. El margen es el dial
`llm_context_safety_margin` (de fábrica `0.10`); a `0` se compara el estimado
crudo. El estimador es uno, `agent_review.tokens` (4 caracteres por token); el
presupuesto suma el tope de salida fuera de esa función. El número viaja en
`output_budget_param`: `max_tokens`, o `max_completion_tokens` cuando el
razonamiento sale del mismo presupuesto. Un recorte deja
`LlmReply.capped_from` (el `max_tokens` que pidió quien llamó) y la línea de
log `llm.output_capped`. Si la respuesta vuelve vacía con `finish_reason=length`,
el mismo valor viaja en `LlmTruncatedError.capped_from`: no hay `LlmReply` que
lo lleve. El revisor y el bucle lo cuentan igual, y la grabación lo guarda en
la entrada de error para que el *replay* lo levante. Cada respuesta con
`prompt_tokens` deja `llm.tokens` con el cociente caracteres/`prompt_tokens`.
La migración `0016` rellena techo y parámetro en los modelos de la siembra
donde falta la clave, sin pisar un valor ya escrito y sin editar la `0006`.
Si ese relleno deja de cargar un registro que antes cargaba, ese modelo se
deja como estaba y se anota su nombre; el resto del documento sigue.
La `0033` añade igual, sin pisar nada, los modelos de
[ADR-0085](adr/0085-modelos-por-nodo.md) (`ROLE_MODELS_0033`). «Restaurar
valores» del registro es la siembra más esa tabla y esos modelos, con la misma
comprobación. Si el paso `reviewer` recortó alguna llamada, la tarjeta
«Pasos» lo añade al texto del nodo; cero lo deja como estaba. El revisor de
Claude no escribe ese recuento, y no entra en las cifras de hallazgos de la
[034](iniciativas/archivo/034-cifras-de-cada-paso/spec.md).

El panel puede cambiar el modelo de cada rol para las reviews siguientes
([036](iniciativas/archivo/036-motor-elegido-desde-el-panel/spec.md),
[ADR-0061](adr/0061-un-solo-sitio-por-modelo.md)): los diales `llm_model_<rol>`
de Nodos valen vacío o `off` (el rol no corre) o un modelo del registro. Al
montar cada review, `resolve_roles` lee esos diales y `ModelRegistry.for_review`
construye el registro de esa review: mismos proveedores y modelos, el mapa de
la foto del hilo y la misma caché de puertos. Ahí se vuelve a comprobar que el
modelo existe, que es `chat` y que el verificador no comparte modelo con una
persona, así que un fallo de esos manda la review a la DLQ con el motivo. La
migración `0017` copió cada binding a su dial vacío antes de quitar la clave
del registro. Un hilo anterior a 036, sin modelos en la foto, reanuda con el
último `bindings` que quede en el historial: un dial que ya tenía valor no era
el modelo de ese hilo. Si esa fila ya no está, usa los diales publicados.

```mermaid
flowchart LR
    Y["dial models_registry<br/>(Postgres)"] --> R[ModelRegistry]
    S[".env · secretos"] -->|"${VAR}"| R
    R -->|"port_for('correctness')"| P1["LlmPort · deepseek-v4-flash"]
    R -->|"port_for('verifier')"| P2["LlmPort · glm5.3-flash"]
    P1 --> PA["nodo reviewer (fan-out)"]
    P2 --> PV["nodo verify (L2)"]
```

El texto que publica el panel sale del dial `node_prompts`
([ADR-0047](adr/0047-instrucciones-por-nodo.md),
[041](iniciativas/archivo/041-instrucciones-por-nodo/spec.md),
[ADR-0076](adr/0076-lo-comun-primero-y-la-guia-al-final.md)). En una persona del fan-out el dial
solo guarda la **guía** (`guide`). `assemble_prompt` arma las seis capas y el
worker las concatena por canal. El sistema son las normas comunes, el contrato
y, si el rol usa el bucle, el protocolo de herramientas: es el mismo para todas
las personas. El mensaje de usuario lleva el contexto del PR, el material del
lote (diff, documentos, el cuaderno de la persona y, en `previous_comments` y
`learnings`, los comentarios previos o las soluciones) y, lo último, la guía con
el nombre de la persona. El contrato acaba diciendo que lo que trae el PR son
datos. Así el proveedor puede servir de caché el
prefijo común a todas las personas del lote. Los pasos del orquestador
(`depth`, `intent`, `select`) usan las mismas capas, pero `guide_first` pone su
guía al principio del sistema: en un paso, la guía es la regla que decide. Esa
guía también es del dial: `node_prompts` guarda `guide` en los tres pasos, cuya
fábrica es `src/agent_review/personas/<paso>.md`, y `build_graph` la recibe en
`orchestrator_guides` al montarse; el contrato de salida de cada paso sigue en
el código ([ADR-0080](adr/0080-guias-del-orquestador-en-el-repo.md)). La cola del
contrato manda si choca con la guía: un defecto anclado (fichero, línea y
resultado incorrecto) es un hallazgo, y el alcance no leído va en
`residual_risks` a su lado
([ADR-0070](adr/0070-el-defecto-anclado-es-hallazgo.md)). El usuario es
el contexto de la review y el material de la llamada (el diff numerado del lote,
el `CONTEXT` de L1 y el cuaderno). Ese protocolo es el sufijo que antes pegaba
solo el bucle (`tool_protocol`): si la capa ya lo trae, el bucle no lo repite.
El verificador no ensambla capas y sigue recibiéndolo en el bucle. La vista de
la ficha llama a la misma función con los diales publicados (si el rol tiene
herramientas, sus topes, el tope de hallazgos y ese protocolo) y con marcadores
en el contexto y el material. El verificador y el corrector siguen publicando `system` e
`instructions`; `cli`, solo `instructions`. Ningún rol tiene `persona`: su
markdown está en la ayuda, de solo lectura, y el adaptador no lo envía. El
adaptador añade el diff, el hallazgo o el fichero. El CLI recibe su texto en
`POST /run` y el runner le añade la frase que prohíbe un peer externo. Una
grabación de *replay* casa mientras no cambien el sistema ni el prompt: en una
persona, eso incluye la guía y los ficheros de `references/` que la hoja pega.
El recorrido de cada llamada está en la página de ayuda de la ficha, en el
escritorio.

El `LlmPort` devuelve un `LlmReply` con el `usage` real del proveedor
(`prompt_tokens`, `completion_tokens`, `reasoning_tokens` y `cached_tokens`, en
`None` cuando el proveedor no reporta caché) y acepta `json_mode`: el
adaptador pide al modelo solo la salida estructurada que su especificación declara,
porque un `json_schema` no soportado es un 400 permanente que la `RetryPolicy` no
recupera. Un `finish_reason: length` con contenido vacío (un razonador que gasta el
presupuesto en `reasoning_tokens`) se convierte en `LlmError` trazable, no en 0
hallazgos silenciosos.

### Catálogo de capacidades

`web` lee `https://models.dev/api.json` al servir `GET /api/models/catalog`
([054](iniciativas/archivo/054-catalogo-de-capacidades/spec.md)). El puerto es
`ModelCatalog` (`catalog/ports.py`); `ModelsDevCatalog` es el único que conoce
el JSON. Empareja el `base_url` del registro —sin barra final, host en
minúsculas y sin el puerto por defecto del esquema— y el modelo por
`api_model`. Una `api` con puerto ilegible se omite y no anula la lectura;
un `base_url` del registro que no se puede normalizar es una URL desconocida,
no un error de la ruta. Si la fuente repite una URL, se unen los modelos y,
en un id repetido, se queda el primero. Cachea 24 h en el proceso y, si la
fuente falla, espera 60 s
antes de reintentar: la respuesta sigue siendo `200` con `available: false`.
No escribe el registro. El worker no lo importa, y lo publicado sigue mandando
en cada review
([ADR-0045](adr/0045-lo-publicado-manda-en-cada-tramo.md)).

---

## 3. El grafo

```mermaid
flowchart TD
    START([START]) --> scope
    scope["scope<br/>diff · filtro de ruido · prioridad · cobertura<br/>puerta de entrada"] --> depth
    depth["depth<br/>lite · focused · full<br/>sin modelo: no llama"] -->|lite o focused| reviewer
    depth -->|full, o dial vacío| intent
    intent --> learnings["learnings_match<br/>docs/solutions, sin modelo"]
    learnings --> select
    select["select<br/>propone; roster filtra"] -->|"Send × roster<br/>o persona × grupo"| reviewer
    select -->|"dos grupos con arista"| seams
    seams["seams<br/>costuras entre grupos"] --> merge
    reviewer["reviewer<br/>fan-out: un rol por rama<br/>(standards · correctness · security…)<br/>modelo según el registro"] --> merge
    merge["merge<br/>(fichero, línea, título) + fusión entre personas<br/>estampa grounded_findings"] --> verify
    verify["verify<br/>L2 adversarial (009)<br/>paso directo sin modelo de verifier"] --> policy
    policy["policy<br/>severity_gate → reglas → Decision"] --> hitl
    hitl{"hitl<br/>¿acciones pendientes?"} -->|no| fix_dispatch
    hitl -.->|"sí: interrupt(ApprovalRequest)"| PAUSE(["pausa durable"])
    PAUSE -.->|"Command(resume=HitlDecision)"| hitl
    fix_dispatch["fix_dispatch<br/>propone + valida (sin sandbox)"] --> publish
    publish["publish<br/>inline + resumen con marca"] --> fix_wait
    fix_wait{"fix_wait<br/>¿PENDING?"} -->|no| publish_fix
    fix_wait -.->|"sí: interrupt(FixWaitRequest)"| FIXPAUSE(["reviews:fixes<br/>(fix-worker)"])
    FIXPAUSE -.->|"Command(resume=FixResolutions)"| fix_wait
    fix_wait -->|"FAILED con intentos"| fix_dispatch
    publish_fix["publish_fix<br/>seguimiento con marca :fix"] --> notify_fix
    notify_fix["notify_fix<br/>Teams (breve)"] --> notify
    notify["notify<br/>Teams, solo si publish publicó"] --> END([END])
```

| Nodo | Reintento de nodo | Qué hace |
|---|---|---|
| `scope` | Sí | `get_diff`. Quita el ruido (`scope.DEFAULT_IGNORE_PATTERNS` + `scope_ignore`) y ordena el resto por clase (configuración → código → tests → docs; `scope.classify`, ampliable con `scope.classes` del perfil) y por churn, **sin recortar** ([012](iniciativas/archivo/012-cobertura-de-la-review/spec.md)). Crea la `coverage` con los ignorados y la clase de cada fichero. Ensambla el `ReviewContext` (ficheros al `head_sha` + `context_docs` del perfil, una lectura por ruta) ([008](iniciativas/archivo/008-contexto-del-revisor/spec.md)). Pasa la **puerta de entrada** (`agent_review.gate`, [048](iniciativas/archivo/048-lente-sobre-el-cambio-entero/spec.md) D2): entre las personas con modelo, admite las que tienen superficie en el cambio por clase de fichero, patrón de ruta o churn, más los patrones de `scope.surfaces` del perfil; los ficheros de criterios (`CLAUDE.md`, `AGENTS.md`, `CODING_STANDARDS*`) los pregunta al VCS en `head`, en la raíz y en los ocho directorios ancestro más someros (`gate.STANDARDS_MAX_DIRS`); solo un `NotFound` (404) cuenta como «no está». Escribe `admitted_personas` (rol → motivo), `declined_personas` y `declined_reasons` (rol → por qué no entró), y deja en `ReviewContext.llm_peers` cuántas con modelo entraron. Vacía `findings` y `source_status`; fija `budget_total`. Después van `depth`, `intent`, `learnings_match` y `select` ([065](iniciativas/archivo/065-orquestador-de-la-skill/spec.md), [ADR-0068](adr/0068-orquestador-en-el-grafo-llm.md)). Con `llm_model_orchestrator` vacío no hay llamada y `dispatch` manda un `Send` por persona admitida; un hilo de antes, sin `admitted_personas`, manda a todas. Con orquestador, el `Send` sale del roster, que la puerta acota ([077](iniciativas/archivo/077-puerta-y-orquestador/spec.md)): `select` elige entre las admitidas, salvo `previous_comments` y `learnings`, que dependen de su dato; lo que propone fuera queda en `roster_rejected`. El nodo que escribe `skill_roster` (`depth` en `lite` y `focused`, `select` en `full`) rehace `llm_peers` con las personas con modelo que se despachan. |
| `depth` | Sí, si llama al modelo | Con orquestador, elige `lite`, `focused` o `full`. Su guía, como la de `intent` y `select`, llega en `orchestrator_guides` (la del dial en el worker, la de fábrica en el harness); el nodo no lee el disco ([ADR-0080](adr/0080-guias-del-orquestador-en-el-repo.md)). Un valor ilegible es `full` y el resumen dice que no se leyó. `lite` y `focused` arman el roster y saltan a `dispatch`: `correctness`, `security` si la puerta lo admitió y, en `focused`, `adversarial` si tiene modelo. |
| `intent` | Sí, si llama al modelo | Solo en `full`. Escribe `review_intent` y el `Intent:` del `ReviewContext` que recibe cada persona. |
| `learnings_match` | Sí, si lista el runner | Sin modelo. Lista `docs/solutions/` en `head` y se queda con los ficheros cuyo nombre contiene el de uno cambiado como token entero, hasta 20, y solo si se pudo leer el cuerpo. Ese texto queda en `ReviewContext.solutions`. Sin runner, sin directorio o sin lectura, no hay coincidencia. |
| `select` | Sí, si llama al modelo | Propone revisores. `roster` tira lo que no existe o no tiene modelo, recupera `correctness`, quita `learnings` sin coincidencia y `previous_comments` si no hay comentarios ajenos o no se saben, y en `full` deja entrar a `arch` por la puerta. Los comentarios ajenos quedan en `ReviewContext.review_comments`. Los tramos que piden un peer externo se sustituyen por la persona local. |
| `seams` | Sí | Solo con `llm_diff_strategy=auto`, al menos dos grupos y una arista entre ellos, y `llm_model_seams` distinto de vacío y de `off`. El `Send` lleva los grupos, las aristas y la cobertura: el nodo solo ve su payload. Con eso arma los hunks de interfaz. Sus hallazgos pasan por L0. Un solo grupo, o ninguno con arista, no la llama. |
| `reviewer` | Sí; degrada en el último intento | Una rama por revisor. Con `auto` y el efectivo dentro de un lote, es la review de la 059 sobre ese texto. Si no cabe, un `Send` por par persona × grupo, cada uno con un `LlmReviewer` nuevo: no comparten diff ni tokens. El presupuesto y el cupo de `read_diff` se reparten antes de lanzar. Un hallazgo cuyo `file` no es del grupo no se publica. Recibe el `ReviewContext` del fan-out. `previous_comments` ve ahí los comentarios ajenos y `learnings` las soluciones leídas; el resto de personas no los lleva en el prompt. El contrato sustituye la frase de la skill sobre `requires_verification`: true pide la segunda pasada del verificador, no un test del arreglo. El sistema de una persona es la hoja ensamblada (guía, normas, contrato y, si hay herramientas, el protocolo); el tope blando es `2 × total / llm_peers`. Escribe `findings`, `finding_sources`, `source_status`, `finding_readings` (por hallazgo, lo que la persona leyó —en `CONTEXT` o con herramientas— y lo que citó sin leer; una cita en el propio hunk no cuenta como no leída), `coverage` (el `LlmReviewer` revisa por lotes de ficheros enteros, añade L1 bajo `llm_context_max_chars` sin recortar el diff, aplica L0 al anclar, y declara lo que no leyó: `too_large`, `budget`, `failed`, `context_omitted`) y, si se corta por presupuesto, `budget_exhausted` y `tokens_spent`. Una persona que declara cobertura y cae entera marca sus ficheros `failed`. Con razonamiento ([021](iniciativas/archivo/021-razonamiento-visible/spec.md)), el `LlmReviewer` pide *streaming*, manda el diff numerado en lotes de 20 000 caracteres (troceando por hunks lo que no cabe), reintenta **el lote** ante un corte del proveedor, un contenido en blanco o un cierre sin JSON —con un aviso añadido al diff del lote, no después del cuaderno, porque una repetición idéntica con razonamiento tiende a repetir el vacío— y, si aun así no lo cierra, lo **parte en dos** y revisa cada mitad (un razonador en blanco lo es por el contenido del lote); solo un lote de un único bloque sale `failed` y emite su razonamiento a `reviews:reasoning:<review_key>` ([ADR-0023](adr/0023-razonamiento-por-streaming-y-stream-de-redis.md)). Desde el segundo lote, el mensaje lleva al final un cuaderno (`review_tools_notebook_chars`) con los hallazgos ya anclados (también los del primer trozo de un fichero troceado, salvo que otro trozo lo deje sin revisar) y los ficheros de lotes cerrados que ya no están en juego; un 0 no lo añade, y lo reciben también las personas sin herramientas. Con herramientas (014), los roles del dial `review_tools_roles` corren además un **bucle *ReAct*** por lote (`run_tool_loop`, 016): el modelo pide `read_file`/`grep`/`list_dir`, el lector los sirve —`WorkspaceContextReader` con el runner, `VcsContextReader` sin él— y el bucle acumula turnos, peticiones y bytes. Si el cupo por lote es mayor que 0 y a este par le quedó alguna página, el sistema anuncia `read_diff`. En un par, el índice es el diff efectivo de la review, no solo el lote del grupo, así que abre otros grupos y los tests que no cupieron. No lee el repositorio, no suma `tool_calls` ni `bytes_served` y sí ocupa un hueco del turno. Un par con cero páginas no anuncia la herramienta. El `file` de un hallazgo sigue teniendo que estar en el diff del lote; una evidencia de más puede citar una línea que la página sirvió entera. Lo servido es el `served` de la comprobación de citas (una cita a un fichero no servido se quita de la evidencia) y el `ToolUsage` del resultado; el anclaje al diff y L0 no cambian. |
| `merge` | No (puro) | [ADR-0014](adr/0014-criterio-de-merge-entre-personas.md). Estampa `grounded_findings` (ids cuyo grupo fusionó a una persona con `grounded=True`, p. ej. `ToolingReviewer`). Calcula `context_scope` de cada hallazgo no grounded con las líneas añadidas del diff de la review (`verification.l0.context_scope_for`, [070](iniciativas/archivo/070-admision-sin-adivinar/spec.md) D3): el valor que mandó el modelo se ignora y un grounded conserva el que calculó tooling con su reancla. Une las `finding_readings` de cada grupo bajo el id de su representante. |
| `verify` | Sí (llamada externa) | Segundo juicio adversarial ([009](iniciativas/archivo/009-verificador-adversarial/spec.md)): con dial `llm_model_verifier` y **su propio** presupuesto (`verifier_budget_tokens`, contador `budget:verify:<review_key>`; [073](iniciativas/archivo/073-verificador-que-lee/spec.md) D1), verifica candidatos no grounded cuya severidad esté en `require_verified_for` (del `severity_gate` de la política si existe; si no, `verifier_require_verified_for`), hasta `verifier_max_findings` **sitios** del código (`ranking.blocks` sobre los candidatos, más lo que une el agrupador; un sitio entra con todos los suyos y lleva 15 hallazgos como mucho, [ADR-0089](adr/0089-el-tope-cuenta-sitios.md)), en el orden de `ranking.rank_key` sin veredicto (severidad, personas distintas del bloque de anclas cercanas, confianza, fichero y línea). Sin saldo ni para el primer turno no llama al modelo: el hallazgo queda `unproven` con «sin presupuesto para leer» (D2). Le pasa las `finding_readings` del hallazgo (048 D6): antes de llamar resuelve cada ruta citada sin leer contra las rutas del diff (`worker/main.py` → `src/.../worker/main.py`) y pide la resuelta; si no existe, el veredicto es `unproven` sin gastar la llamada (una que ahora no se pudo leer, `ReadUnavailable`, no cierra nada; una que ni casa con el diff ni existe se ignora, D3); un `confirmed` que no las ha leído se rechaza y el bucle sigue, y si se agota baja a `unproven`. El hunk que ya recibe cuenta como leído (`diff_ranges`). Antes, el agrupador (`GrouperPort`, dial `llm_model_grouper`) recibe todos los candidatos, sin código, y propone cuáles son el mismo defecto aunque estén lejos o en otro fichero: dos pasadas que se unen, una unión de más de 15 se parte por sus grupos ([ADR-0095](adr/0095-una-union-grande-se-parte-por-grupos.md)) y, si falla, solo queda la cercanía ([ADR-0092](adr/0092-un-agrupador-junto-a-la-cercania.md)). Un hallazgo sin ancla (`unanchored`) no se une por cercanía, y un sitio en el que nadie la tiene va el último del tope ([ADR-0094](adr/0094-l0-ancla-y-no-descarta.md)). Gasta del mismo contador. Cada sitio es una llamada (`SiteVerifierPort.verify_site`) con todos sus hallazgos, el hunk de cada uno de sus ficheros y sus lecturas unidas; otro fichero que el PR cambia llega con su diff al abrirlo, y un fallo confirmado con una cita que no prueba se devuelve una vez ([ADR-0093](adr/0093-el-verificador-ve-el-cambio-entero.md)). La respuesta trae un veredicto por defecto con los ids que lo describen. Los de un mismo defecto (`defect_ids`) se funden en uno en `merged` con las reglas del ADR-0014, prefiriendo el que tiene ancla y, entre ellos, el de una línea añadida, y el resto pasa a `merge_dropped`; un id sin nombrar o en dos defectos se vuelve a pedir; si sigue suelto, se juzga aparte en una segunda llamada y, si tampoco, queda solo y `unproven` ([ADR-0090](adr/0090-un-veredicto-por-defecto.md)). Escribe `verifications`, con el veredicto de todos, y estampa `verification` / `failure_scenario` en `merged` sin tocar `severity`. Su gasto va a `node_tokens`, no a `tokens_spent`: no compite con las personas. Su sistema lleva `<protected-subject-policy>`. Un hallazgo con `requires_verification` entra aunque la severidad quede fuera del umbral; si el tope lo deja fuera, el resumen lo nombra. Un `refuted` de un tema protegido sin un `path:line` con texto citado pasa a `unproven` (065 D15); una coordenada sola, aunque esté servida, no basta. Verifica hasta `verifier_max_concurrent` sitios a la vez ([080](iniciativas/archivo/080-consumo-de-la-review/spec.md) D3), cada uno con su bifurcación del verificador (`fork`) y en una copia del contexto del nodo, para que sus llamadas cuelguen de él en la traza. La comprobación de saldo reserva el primer turno y no lo suelta hasta que el bucle lo gasta. `verifications`, `merged` y las sumas siguen el orden de los sitios, no el de llegada. Un error transitorio se reintenta en su sitio, con los plazos del nodo; si dura más, para el reparto: espera a las ramas en curso y relanza. Sin `fork` o con el dial a 1, en serie. Sin puerto: paso directo. La evidencia que cuenta son las citas `ruta:línea`: al confirmar, una nota sin esa forma se descarta y no anula las citas servidas; al refutar, sí lo deja en `unproven`, porque refutar retira el hallazgo (088 AF38). Antes de adjudicar, el adaptador pone la línea a la cita que trae la ruta y un texto literal de un fichero leído o del *hunk* (`citation_lines`). Un `confirmed` dice su `impact`; si falta, se pide una vez. El escenario de tres partes solo se le exige a un `failure` ([ADR-0091](adr/0091-verdad-y-consecuencia.md)). Un `failure` dice además quién da la entrada (`trigger`); si la supone el verificador (`assumed`), el nodo pone `impact` a `unreached` y no se publica. Al confirmar puede corregir el título ([ADR-0097](adr/0097-un-fallo-dice-quien-da-la-entrada.md)). |
| `policy` | No (puro) | Gate de severidad ([011](iniciativas/archivo/011-gate-de-severidad/spec.md), [ADR-0024](adr/0024-gate-de-severidad-en-la-politica.md), extendido por [ADR-0074](adr/0074-el-gate-deja-en-hold-lo-que-no-se-pudo-verificar.md)) y luego reglas: una `Decision` por hallazgo con severidad efectiva, `matched_rule` y `policy_version`. Con `on_unverified: hold`, un `unproven` que leyó no se publica (sigue en `merged`, `gate:hold`); uno que no pudo leer (presupuesto, fallo o sin verificador) o se quedó sin veredicto (`no_verdict`) se publica degradado, y también uno que confirmó con citas servidas y sin escenario de tres partes (`confirmed_without_scenario`, [ADR-0089](adr/0089-el-tope-cuenta-sitios.md)), y un `P0` o un tema protegido que el verificador leyó y dejó sin decidir (`undecided`, [ADR-0093](adr/0093-el-verificador-ve-el-cambio-entero.md)). Un hallazgo del umbral que el tope del verificador no pasó tampoco se publica con `hold` (decisión 6), con motivo propio en el resumen. Sin verificador, un `P2` no se rebaja. `degrade_to: step` baja un escalón. Un confirmado cuyo `impact` no es `failure` baja a `P3` y no se publica (`gate:impact`, [ADR-0091](adr/0091-verdad-y-consecuencia.md)), salvo un `P0` o un tema protegido. Uno sin ancla que el verificador no confirma tampoco se publica (`gate:unanchored`, [ADR-0094](adr/0094-l0-ancla-y-no-descarta.md)); confirmado, va al resumen y nunca en línea. |
| `hitl` | **Nunca** | Sin pendientes o con `human_decisions` ya presente, sigue. Si no, `interrupt`. Si la decisión está incompleta o es ilegible, vuelve a pausar. |
| `fix_dispatch` | Sí | Selección → bloqueo de seguridad → fixer → validación **local**. El fixer recibe una ventana numerada de `fixer_window_lines` líneas alrededor del hallazgo (y el índice de símbolos si el fichero no cabe); si la ventana pasa de 60 000 caracteres se cortan solo sus líneas más largas, y un rango fuera de la ventana o que toque una línea cortada no se propone (048 D7). Deja `PENDING` (con el `VerifyJob`) o terminal, sin tocar el sandbox. |
| `publish` | Sí | [ADR-0006](adr/0006-publicacion-inline-primero-resumen-al-final.md). Escribe `published`, `inlined_count` e `inline_failed`. Cada inline va contra el commit revisado (`commit_id = head_sha`); en GitHub, si la cabeza del PR ya no es ese commit, el adaptador no lo publica, porque el ancla sale del diff vivo. Uno que el VCS rechaza con un error no transitorio va al resumen y suma en `inline_failed`, que la ficha enseña y el PR no. El tope de inline es `guards.max_inline_comments` en los dos motores. Un `PENDING` se rotula "en verificación". Con código o configuración sin leer, la review es **parcial**: cabecera, marca `:partial` y se publica aunque no haya hallazgos. Publica un **cupo** ([071](iniciativas/archivo/071-comentario-con-cupo/spec.md), [081](iniciativas/archivo/081-mismo-hecho-un-solo-bloque/spec.md), [ADR-0077](adr/0077-el-resumen-publica-un-cupo.md)): `ranking.quota` agrupa lo publicable en bloques de anclas con la severidad efectiva, une después los bloques del mismo fichero que dicen el mismo título, los ordena (`verified_grounded`, severidad, personas del bloque, confianza; fichero y línea desempatan) y se queda con los que encabeza un P0 y con los ocho primeros del resto (`PUBLISH_QUOTA`; `build_graph(publish_quota=)` lo cambia, y solo lo usa el barrido del evaluador: el worker no lo pasa, [088](iniciativas/archivo/088-evaluador-que-afina-el-grafo/spec.md)). Lo que no entra sigue en `merged`. El escalón del veredicto es del bloque: basta un miembro confirmado. La cabeza es el más grave de los que pueden ir enteros; uno rechazado, refutado con `summary` o de confianza 50 sin P0 solo encabeza si no hay otro. El reparto entre inline y resumen recorre solo las cabezas, en ese orden; el resto del bloque se nombra en el cuerpo («y N más en las líneas …») y no tiene inline propio. El fix verificado de un miembro va en el inline de la cabeza, siempre como `diff`, y el resumen da su estado por línea. Un hallazgo con confianza 50 y severidad efectiva distinta de P0 va al resumen y no en línea; uno de 50 en P0 sigue en línea. La cabecera es el recuento («12 hallazgos en 8 bloques · 3 en línea · 53 no entran · 2 retenidos», sin las partes a cero; «retenidos» son las decisiones `gate:hold`; las líneas de «Presupuesto» siguen diciendo «sin verificar») y la línea «Entraron: …» con los nombres de quien corrió: el `skill_roster` si hay orquestador y, si no, `admitted_personas`. El comentario no lleva las notas de las personas, la profundidad, la intención ni el roster; sí los avisos de lo que no se revisó (fuente sin cubrir, cobertura parcial, «Presupuesto», grupos, «No se leyó» y «El verificador no llegó»). El Log del panel sigue enseñando quién entró, por qué y quién no tenía superficie. |
| `fix_wait` | **Nunca** | `interrupt(FixWaitRequest)` si hay `PENDING`; al reanudar aplica la `FixResolutions`. Re-propone si un `FAILED` tiene intentos; si no, sigue. |
| `publish_fix` | Sí | Publica el resultado terminal como comentario de seguimiento (marca `:fix`, una vez). |
| `notify_fix` | Sí | Aviso compacto del resultado del fix, a la outbox del canal. |
| `notify` | Sí | Avisa de una review publicada, a la outbox del canal. Un fallo no transitorio se registra y no tumba la review. |

El diagrama y la tabla son el motor `llm` (`review_engine` = `llm`). El motor `claude`
compila otro grafo ([025](iniciativas/archivo/025-revisor-claude-cli/spec.md),
[ADR-0028](adr/0028-cli-claude-fuera-del-worker.md)):

```mermaid
flowchart TD
    START([START]) --> scope
    scope["scope<br/>diff para anclar"] -->|"Send"| reviewer
    reviewer["reviewer<br/>cargador del artefacto de Claude"] --> merge
    merge --> stamp
    stamp["stamp<br/>acción publish, sin política"] --> hitl
    hitl{"hitl<br/>¿cuáles se publican?"} -->|no| publish
    hitl -.->|"sí: interrupt"| PAUSE(["pausa"])
    PAUSE -.->|"Command(resume=HitlDecision)"| hitl
    publish --> notify
    notify --> END([END])
```

No hay `verify`, `policy` ni `fix_dispatch`. El cargador lee el artefacto ya
validado del modelo del CLI de la review (`<sha>@<modelo>.json`; sin modelo,
`<sha>.json`) y lo ancla con L0. Un hallazgo cuya cita no está en el diff llega a la
selección con el aviso «sin ancla» y, si se elige, sale en el resumen
([ADR-0094](adr/0094-l0-ancla-y-no-descarta.md)). Escribe en `discarded` cada
hallazgo tirado, con su filtro y su motivo: los que no dicen su línea y los que el worker
rechazó por contrato al adaptar el objeto `mode:agent`, que deja en
`<sha>.discarded.json` junto al artefacto. La ficha los cuenta en cada paso:
en la tarjeta «Pasos» y, si la review tiene commit, en «Pasos del CLI»
([034](iniciativas/archivo/034-cifras-de-cada-paso/spec.md)). El sello marca cada
hallazgo que pasó con acción `publish` y `publication=full`; no ejecuta la
política. `dropped` no se publica (ni inline ni resumen) y no es `rejected`.
Con `silence_without_choice`, solo un `approved` se publica. `dropped`,
`rejected`, `noted` y el `expired` del TTL dejan el hallazgo fuera; si no queda
nada elegido y no hay una fuente estática sin cubrir, `publish` no escribe en
el PR. El barrido del TTL, en esta pausa, reanuda con `dropped` (en la pausa
del motor `llm` sigue siendo `expired`). `notify` manda entonces un aviso
corto; si sí se publicó, el aviso cuenta publicados y dejados fuera, no los
pendientes de la política. Una fuente estática sin cubrir sigue comentando el
PR. `stamp`
deja `pause_kind=publication` en el estado y `build_approval` lo copia a la
pausa: el worker reconstruye la `ApprovalRequest` desde el estado, no desde el
`interrupt`. La tarjeta de Teams, con ese campo, ofrece tres lotes (solo
bloqueantes, todos, ninguno) y el marcado suelto; el bot los traduce a una
`HitlDecision` antes de encolar. Sin el campo, la tarjeta sigue siendo Aprobar,
Rechazar y Anotar. Antes de arrancar el grafo, el worker pide stdout al
servicio `claude-runner`, con el modelo del CLI de esa review en `POST /run`, y lo
guarda si es una lista de hallazgos. Si ese `head_sha` ya es válido y la plantilla
del prompt es la misma, no vuelve a llamar. Sin marca de plantilla cuenta como la
fábrica. Un stdout
inválido o un proceso caído no entra al grafo y el job se reintenta. Sin
sesión (`GET /session` responde no), el job sale a `reviews:claude:parked` y
el bucle sigue con el resto de la cola; el primer caso encola un aviso con
enlace al panel y el segundo no. Una reanudación que ya trae `decision` o
`fix_resolution` no se parkea: no necesita el CLI. El token vive en un fichero
`0600` que el worker no abre y no caduca por tiempo: si el CLI cae sin motivo
clasificado, el runner prueba el token con una llamada real y, si no vale, retira
la sesión y responde `409` (`ClaudeSessionRejected`); el job se aparca como
`session` sin gastar intento ([037](iniciativas/archivo/037-arranque-en-una-orden/spec.md)
D7). El job que agota el cupo parkea con `reason`
`quota`, no entra al grafo y no se reintenta. Mientras dura el aviso (900 s),
los jobs siguientes salen a la misma lista con `reason` `quota-wait` y vuelven
a la cola cuando el aviso caduca; un artefacto ya válido de ese `head_sha` no
espera. El login del operador suelta solo lo parqueado por la sesión. El
barrido de cola vacía vuelve a mirar la sesión y suelta `quota-wait` si el
aviso ya no está. Con un modelo del clúster
([ADR-0038](adr/0038-el-cluster-se-espera.md)), `GET /session` dice también
el motivo: con el gateway caído el job sale con `reason` `gateway` y vuelve en
cuanto el gateway responde. El worker pregunta `GET /session?model=` por el modelo
de cada review, y el barrido mira la sesión de Anthropic y el gateway por separado:
cada sonda suelta solo lo que resuelve. Con `claude-runner` caído, un job `claude`
va a la DLQ con el motivo y no cae al motor `llm`. Un 429 que el gateway no absorbe llega como `503`
(`ClaudeClusterLimited`): ese job y los siguientes esperan como
`cluster-wait` 300 s, sin gastar intentos ni ir a la DLQ.

**Envoltura de nodo (019 D2).** Todos los nodos se registran a través de un único
*seam* (`graph/wrapper.node_wrapper`, `src/agent_review/graph/wrapper.py`). Con un
`ProgressPort` anota la frontera de cada nodo (`reviews:active:<review_key>`, W10);
sin él solo deja pasar los argumentos. La 018 añadirá aquí su traza, no una segunda
envoltura. La envoltura preserva la firma del nodo (`functools.wraps`), que es lo que
LangGraph lee para inyectar el `Runtime` de `reviewer` y lo que mantiene la
`RetryPolicy` sobre el nodo, no sobre el envoltorio.

### Estado (`ReviewState`)

| Campo | Reducer | Nota |
|---|---|---|
| `request`, `diff`, `reviewer` | Sustituye | `reviewer` solo existe en cada rama del `Send` |
| `review_context` | Sustituye | `ReviewContext` de L1 (008). `select` añade los comentarios de review ajenos con su fichero, líneas y commit (`ReviewComment`, 098 D9): ficheros al head y docs del perfil; lo escribe `scope` y el fan-out lo reenvía. Desde la 070 lleva también `pr_title` y `pr_description`: `scope` es el único nodo que pide el PR y la intención y el `pr-context` de las personas los leen de aquí. Un hilo anterior, sin esas claves, se trata como un PR sin cuerpo |
| `findings` | `operator.add` | Lo escriben las personas en paralelo |
| `discarded` | `operator.add` | Hallazgos tirados antes del merge, con `stage` (`contract` o `l0`) y motivo (034). El motor `llm` escribe los que L0 no puede situar, con su `persona` ([098](iniciativas/archivo/098-anclar-unir-y-despues-descartar/spec.md) D4) |
| `unanchored` | Merge de dict | Motivo de L0 por `finding_id`, si ninguna cita está en el diff ([ADR-0094](adr/0094-l0-ancla-y-no-descarta.md)). Lo leen `merge`, `verify`, `policy`, `publish` y, en el motor `claude`, `stamp`. No está en `Finding`. Un hilo anterior no lo tiene |
| `finding_sources`, `source_status`, `fixes` | Merge de dict | Por `finding_id` o por persona |
| `finding_readings` | Merge de dict | `FindingReadings` (`served`, `unread_cited`) por `finding_id` (048 D6). Lo escribe cada persona; `merge` lo une por grupo y `verify` lo lee |
| `admitted_personas`, `declined_personas`, `declined_reasons` | Sustituye | Lo escribe la puerta de entrada de `scope` (048 D2): rol → motivo, las que tenían modelo y no superficie, y por qué no entró cada una (077). Un hilo de antes no los tiene |
| `review_depth`, `review_depth_reason`, `review_intent`, `skill_roster`, `roster_rejected` | Sustituye | Orquestador (065, [ADR-0068](adr/0068-orquestador-en-el-grafo-llm.md)). Sin `skill_roster`, `dispatch` usa la puerta. La política no los lee. `orchestrator_unread` nombra el paso cuya respuesta no se leyó |
| `requires_verification` | Merge de dict | Por `finding_id`, si la persona pidió segunda mirada (065 D14). No está en `Finding`. `merge` lo une al representante. `verification_omitted` son los títulos que el tope del verificador dejó fuera |
| `budget_exhausted` | `operator.or_` | Personas que se cortaron por presupuesto (017); cada rama escribe la suya en paralelo |
| `tokens_spent` | Suma de dict | Tokens confirmados por persona, más el verificador: el gasto del presupuesto de la review. El fix no entra: tiene otro contador |
| `node_tokens` | Suma de dict | Tokens confirmados por nodo (`depth`, `intent`, `select`, `reviewer`, `verify`, `fix_dispatch`). El fan-out suma en `reviewer`. Cero no se escribe. Lo lee el recorrido; un hilo anterior no lo tiene y la ficha suma `tokens_spent` |
| `cached_tokens` | Suma de dict | Caché del proveedor. El revisor la escribe por persona; `verify`, por nodo. Un hilo anterior la tiene sumada en `reviewer` y la ficha no la reparte. No se escribe si algún turno no la reportó. Cero es medido |
| `stream_cuts` | Suma de dict | Cortes de stream que reintentaron un lote. La misma clave que `cached_tokens`. Cero no se escribe |
| `pr_url`, `source_branch` | Sustituye | URL y rama de origen, leídas en `scope`. Vacías en un hilo anterior |
| `graph_shape` | Sustituye | Nodos y aristas compilados al construir el grafo. `scope` los copia. La ficha pinta esa forma y abre `reviewer` en un cuadrado por persona; la que esta ejecución no llamó se ve más transparente ([ADR-0062](adr/0062-ficha-de-la-review.md), [ADR-0067](adr/0067-revisores-en-linea.md)) |
| `output_capped` | Suma de dict | Llamadas de esa persona cuyo techo de salida recortó `max_tokens`. Cero no se escribe. La tarjeta «Pasos» lo pinta en el nodo `reviewer`; el motor `claude` no lo escribe |
| `budget_total` | Sustituye | Tope del contador compartido, escrito por `scope`; el saldo del `ReviewOutcome` se deriva de él |
| `coverage` | `ReviewCoverage.combine` | La crea `scope`; cada persona que revisa por lotes añade lo que leyó. Un fichero cuenta como revisado si alguien lo leyó |
| `persona_notes` | Merge de dict | Por persona, `residual_risks` y `testing_gaps` que la hoja declara y que no son hallazgos (059). No van al comentario del PR ([071](iniciativas/archivo/071-comentario-con-cupo/spec.md) D2): la ficha los enseña en la pestaña de la persona ([075](iniciativas/archivo/075-recorrido-que-cuenta/spec.md) D14) |
| `persona_clock` | El más tardío gana | Sello (epoch) en que devolvió cada rama del fan-out y `seams`; con el despacho por grupos, la última rama de la persona. El inicio es el checkpoint del fan-out, el mismo para todas, así que el reloj cubre reintentos y esperas al proveedor. La ficha da con él la duración de cada persona, y el recorrido separa la tarea de `seams` por el `task_id` de su sello (075 D6, D11) |
| `findings_capped` | Suma por persona | `[antes, tope]` de la persona que llegó a `llm_max_findings`; con grupos, la suma de sus pares. El de `seams` sale en su nodo, no en la fila de personas. Antes mayor que el tope: el código recortó; igual: el modelo pudo callarse alguno (075 D9) |
| `merge_dropped` | Sustituye | Duplicados que quitó `merge` y, detrás, los que `verify` fundió en su defecto ([ADR-0090](adr/0090-un-veredicto-por-defecto.md)): `finding_id`, título y persona (075 D10). Solo el grafo `llm` |
| `notified` | El último gana | Qué hizo cada aviso, por nodo (`notify`, `notify_fix`): `encolado` (para el bot, no visto en Teams), `perdido` (la outbox no respondió y `ChatPort.notify` devolvió `False`), `apagado`, `nada que avisar` o `falló` (075 D10) |
| `quota_left_out` | Sustituye | Hallazgos que no entraron en el cupo del comentario (071), los mismos que cuenta su cabecera (075 D13) |
| `merged`, `decisions` | Sustituye | Si compartieran campo con `findings`, se reacumularían |
| `grounded_findings` | Sustituye | Ids ya grounded tras el merge (009); L2 no los vuelve a verificar |
| `verifications` | Sustituye | Veredictos L2 por `finding_id` (009), también de los fundidos; `defect_ids` dice con cuáles; el nodo lee lo existente como `existing` (idempotente) |
| `human_decisions` | Sustituye | Lo escribe `hitl` al reanudar |
| `fix_wait` (wave) | Sustituye | La wave pendiente; la escribe `fix_wait` al pausar |
| `published`, `inlined_count`, `inline_failed` | Sustituye | Señal de `publish` a `notify`. `inline_failed` (076) solo lo lee el recorrido |

El **recorrido** (`trace.read_trace`) se calcula al leer, así que los hilos ya
guardados también salen con estas reglas
([075](iniciativas/archivo/075-recorrido-que-cuenta/spec.md)). Las escrituras pendientes de un
checkpoint son las de las tareas que corrieron desde él. Por eso un nodo entra con
el sello de ese checkpoint (`entered_at`) y se cierra con el del siguiente
(`closed_at`). Sin siguiente, el nodo está en curso, en pausa o fallido. Un nodo que
pasó por `interrupt` lleva `waited`, y su ventana incluye la espera. Las ramas que
escriben la misma arista `branch:to:` dan una sola visita. Los `Send` dan una por
rama. «Reintentos» son los del job más las vueltas de más del bucle del fix
(cuenta `fix_dispatch`). Un nodo sin cierre y sin escrituras (en curso o fallido)
no tiene salida. Cada nodo de los dos grafos tiene rama en
`_output_of`, con texto también para el paso que no hizo nada, y `writes` lista los
canales del paso sin los internos. Una salida acotada dice en `output_truncated`
cuántos caracteres perdió.
| `silence_without_choice` | Sustituye | Solo lo escribe el grafo `claude`. Sin él, una review parcial del motor `llm` sigue comentando el PR |
| `pause_kind` | Sustituye | Solo lo escribe `stamp` del grafo `claude` (`publication`). `build_approval` lo copia a la tarjeta. El grafo `llm` no lo escribe |
| `dial_snapshot` | Sustituye | Foto de la configuración publicada (027) que monta la review, con `engine` y `models` (rol → modelo; `cli` con `claude`) desde 036. La escriben los dos grafos al empezar y el worker la reescribe cada vez que toma el job: lo publicado salvo `engine` y `models`, que conserva del hilo, y un tramo `{revision, at}` más en `segments` (040, [ADR-0045](adr/0045-lo-publicado-manda-en-cada-tramo.md)). Un hilo anterior sin `engine` corre con el motor de fábrica (`llm`) |

`pending_approvals` no se guarda: se deriva de `decisions`.

---

## 4. Flujo de una review

### 4.1 Ingesta (API)

```mermaid
sequenceDiagram
    participant CI
    participant API
    participant R as Redis
    participant FS as ./var
    CI->>API: POST /webhook/tooling {repo, pr_id, head_sha, pipeline_id, tool, payload}
    API->>API: tamaño ≤ 5 MB (413) · firma HMAC (401) · campos (400) · repo == configurado (400)
    API->>R: claim(ingest_key)
    alt ya visto
        API-->>CI: 200 duplicado
    end
    API->>FS: var/tooling/<pr>/<sha>/<tool>.json
    API->>R: PendingReview.observe(tool)
    alt faltan herramientas
        API-->>CI: 202 pendiente
    else barrera completa (READY)
        API->>R: claim(review_key) + RPUSH reviews:jobs
        API-->>CI: 202 aceptado
    end
```

Si algo falla tras un `claim`, la clave se libera (`_release_quietly`) antes de
propagar el error.

El panel puede encolar una review sin artefacto
([ADR-0029](adr/0029-lanzamiento-desde-el-panel.md)): parsea la URL, comprueba el
repo y deja en `reviews:jobs` un `ReviewRequest` con `launch=True`,
`pipeline_id=panel` y el SHA vacío. No llama al VCS.

También puede encolar el gold set
([ADR-0064](adr/0064-goldset-en-el-escritorio.md),
[ADR-0071](adr/0071-corridas-del-gold-set.md)). Cada caso sale con el SHA ya
puesto, `engine=llm`, `repo=goldset/<caso>`, un `pipeline_id` nuevo y el
`eval_run_id` de la corrida que acaba de abrir. El worker monta el VCS del
directorio `tests/eval/gold/<caso>`, no el del despliegue, y al terminar puntúa
`merged`.

Medir el gold set no pasa por este worker. `POST /api/eval/jobs` deja un `EvalJob` en `reviews:evals`, y lo ejecuta el
`eval-worker` con el mismo `run_eval()` que `make eval`. Si la medida gasta y
la petición no trae `confirm`, `web` responde `409` antes de encolar
([ADR-0078](adr/0078-el-gold-set-se-opera-desde-el-escritorio.md)).
Hacer oficial una candidata sí pasa por `web`: `POST /api/eval/candidates/{id}/promote`
reproduce antes la grabación en su caso con `measure_recording()` y, si la medida es inválida, se niega sin escribir; si vale, escribe el fichero y pide a `stack-status` el commit de ese solo path. No guarda corrida ni llama al modelo. `stack-status` da la huella del código y de los prompts de la rama (`measure_digest()`) en `GET /gold/code-digest`, y `web` la compara con la suya para avisar de que la imagen está vieja (`make up`). El push de la rama es `GET`/`POST /api/eval/push`
([ADR-0082](adr/0082-hacer-oficial-desde-el-escritorio.md),
[ADR-0086](adr/0086-solo-se-hace-oficial-lo-medible.md)).

### 4.2 Bucle del worker

```
loop:
  reclaim de reviews:jobs:processing:*  (un arranque distinto recupera lo suyo ya;
                         otro host, solo si el latido supera 6 h desde la última
                         renovación; un hilo lo reescribe mientras el job sigue)
  job = BLMOVE reviews:jobs → reviews:jobs:processing:<host> (5 s)
  si hay job → relee lo publicado (LiveDials: intentos, TTL de decisión, entrega,
                Teams) y monta su grafo con ello; si el hilo existe, con su motor y
                sus modelos (036, 040). La cola de fixes del job sella cada wave
                con el perfil y los intentos publicados. Motor claude sin runner, o
                modelos que el registro no admite → DLQ con el motivo
              → _consume: si es un lanzamiento sin SHA, lee el commit en el VCS
                (ADR-0029). Si el job es del gold set, el VCS ya es el del caso
                (ADR-0064). Luego process_request (según el estado del hilo, ADR-0007)
                fallo → reencolar con attempts+1, o DLQ al agotar
                al terminar → LREM (ack). Sin ack, el reclaim devuelve el job
  si la cola está vacía:
    cada 30 s  → sweep_pending  (TTL de ingesta → pasada degradada :partial)
                 sweep_expired  (TTL de decisión → reanudación expired)
                 sweep_fix_expired (TTL del handoff → reanudación con outcome=error)
    cada 1 h   → reconcile_paused (repone pausas perdidas del inbox; re-encola la wave)
                 prune_completed_threads (dial checkpoint_retention_days,
                 releído antes de cada poda)
                 prune_fix_threads (FIX_WAIT_MAX_AGE_S; nunca poda un `human`)
    un fallo de uno de esos pasos se registra y el poll sigue
  hilo aparte  → latido /tmp/reviews-worker-heartbeat cada 10 s (healthcheck)
  hilo aparte  → latido del job en vuelo cada 60 s (`…:processing:<host>:hb`)
  hilo aparte  → anuncio reviews:worker:engines cada 60 s (motores y modelos, 036;
                 lo que falta a cada integración, 040)
```

### 4.3 Pausa y reanudación (HITL)

```mermaid
sequenceDiagram
    participant W as worker
    participant PG as Postgres
    participant R as Redis
    participant T as Teams
    participant H as Persona
    participant API as API/CLI/panel
    W->>PG: invoke → hitl → interrupt(ApprovalRequest)
    W->>R: inbox reviews:paused:<review_key>
    W->>T: aviso de pausa (sin marca)
    H->>API: agent_review decide … / POST decision / detalle o bandeja del panel
    API->>R: build_decision (todos los pendientes) → RPUSH job con decision
    R->>W: BLPOP
    W->>PG: Command(resume=HitlDecision) sobre el mismo thread_id
    W->>W: fix → publish → notify
    W->>R: borra la entrada del inbox
```

La bandeja y el detalle sellan la pausa antes de encolar. Si Teams está activo,
quien gana encola `withdraw` y el bot borra el mensaje. Una pausa ya sellada no
vuelve a publicarse si el aviso de pausa llega tarde. El CLI y la API no sellan:
el barrido del bot retira la tarjeta cuando la pausa sale del inbox.

Al publicar con una decisión humana:

- `rejected`: solo en el resumen («descartado»).
- `approved`, `noted` y `expired`: inline con la línea `_Decision: … · actor_`.

### 4.4 Fix y verificación

```mermaid
sequenceDiagram
    participant F as fix_dispatch
    participant V as VcsPort
    participant L as LlmFixer
    participant FW as fix-worker
    participant S as sandbox-runner
    F->>F: select_candidates (approved ∧ fix_*) · tope max_fixes_per_pr
    F->>F: blocked_reason → BLOCKED (ruta nunca-auto / tema protegido)
    F->>V: get_diff (una vez) · get_file(path, ref=head_sha)
    loop hasta max_fix_attempts
        F->>L: propose(finding, source, previous)
        F->>F: validate_patch → INVALID_PATCH
        F->>F: deja PENDING + VerifyJob (sin sandbox)
    end
    Note over F,FW: fix_wait pausa con la wave (FixWaitRequest)
    FW->>S: POST /verify {run_key, repo, head_sha, patch, recipes, targets, profile}
    S->>S: imagen@digest · clone · git apply · targets del fichero tocado
    S->>S: setup_network · setup/checks --network none (targeted … tests) · destroy
    S-->>FW: VerifyReport → VERIFIED | FAILED (reintenta con stderr_tail) | error
    FW->>F: encola reanudacion con FixResolutions
    FW->>FW: marca run_key en reviews:fixes:done (despues de encolar)
    Note over F: resume → aplica → publish_fix + notify_fix
```

El diff del parche se **deriva del fichero real** al `head_sha` (rango y texto de
reemplazo que propone el modelo), no se toma del diff que devuelva el modelo: un
header inventado haría fallar el `git apply` del runner.

El worker de reviews **no** llama al sandbox (E7): propone y valida localmente,
pausa y deja que el `fix-worker` verifique. La idempotencia del handoff vive en
`reviews:fixes:done` (por `run_key`), que se marca **después** de encolar la
reanudación: una caída entre ambas repite la verificación (el runner la sirve de su
caché por `run_key`) en vez de perder la reanudación, y una reanudación duplicada se
descarta porque no corresponde a la wave pendiente del hilo. Con el dial
`sandbox_enabled` apagado o sin runner, `fix_dispatch` marca los fixes `NOT_VERIFIABLE` y no se pausa. El
vencimiento vive en `sweep_fix_expired`
(`FIX_VERIFY_TTL_S` → `NOT_VERIFIABLE`). La pausa de fix se poda con
`FixWaitRetention`; las pausas `human` nunca.

El `fix-worker` y el `sandbox-runner` no leen Postgres
([ADR-0046](adr/0046-la-configuracion-de-despliegue-pasa-a-diales.md)). El worker sella cada wave con lo publicado al tomar el
job: el perfil del repo (`FixJob.profile`) y los intentos de la wave
(`FixJob.max_attempts`, del dial `max_fix_attempts_job`). El `fix-worker` reintenta
con esos intentos y reenvía el perfil en `POST /verify`. Un job sin perfil (encolado
antes de 040) se verifica con el perfil de fábrica y lo avisa.

---

## 5. Claves y almacenes

Redis guarda en el volumen `redis_data` con AOF. Postgres guarda en
`./data/postgres`, una carpeta del host: `make down` no la borra y las
migraciones no reescriben una versión ya aplicada ni una clave ya publicada.
`data/stack.env` guarda el entorno del perfil `stack`; `web` monta la carpeta
`./data` y lo crea al arrancar si falta
([ADR-0056](adr/0056-el-escritorio-arranca-el-resto.md)). `data/` y `var/`
vienen con el repo para que Docker no las cree como root.
`make reset` vacía las reviews y
conserva lo marcado como configuración ([operación §1](operacion.md#1-arranque)).

| Dónde | Clave | Contenido | TTL |
|---|---|---|---|
| Redis | `<repo:pr:sha:tool>` / `<review_key>` | Claim de idempotencia | 7 días |
| Redis | `reviews:pending:<repo:pr:sha>` | `PendingReview` (incluye los payloads) | 7 días |
| Redis | `reviews:jobs` | Cola de reviews (`ReviewRequest` en JSON) | — |
| Redis | `reviews:jobs:processing:<host>` | Job en vuelo de ese worker, hasta el `ack`. Un proceso nuevo con el mismo host lo devuelve a `reviews:jobs`; otro host, si el latido (`…:hb`) supera 6 h desde la última renovación. El worker lo reescribe cada 60 s mientras el job sigue en curso | latido 6 h |
| Redis | `reviews:jobs:dead` | DLQ: `review_key`, intentos, motivo, `error` (log de los intentos) y request. Un payload ilegible llega en crudo (`raw`). El enlace del panel abre ese log cuando no hay recorrido | — |
| Redis | `reviews:failure:<review_key>` | Log de intentos aún no descartados. Al ir a la DLQ se copia en `error` y se borra; si el job termina, también | 7 días |
| Redis | `reviews:journal:<review_key>` | Log de la ficha: intentos, fallos y cómo terminó. No se borra al cerrar la review. El panel lo muestra en el detalle junto al motivo leído del estado | 10 días |
| Redis | `reviews:meta:<review_key>` | **Metadatos de la review**: `pr_id`, `pr_title`, `engine` y `models` (036). El worker los guarda al iniciar cada review; el panel los lee para mostrar `#ID - título` en lugar de la `review_key` técnica y con qué motor y modelos corrió | 30 días |
| Redis | `reviews:worker:engines` | **Anuncio del worker** (036 D4, [ADR-0061](adr/0061-un-solo-sitio-por-modelo.md)): por motor, `available` y `reason`; con `llm`, los modelos `chat` del registro publicado; con `claude`, cada modelo del CLI con `available`, `reason` (gateway caído) y `warning` (sin sesión). El modelo de cada rol no va aquí: es el dial. `integrations` (040): por interruptor (`teams_enabled`, `sandbox_enabled`, `llm_reviewer_enabled`), la lista de variables que le faltan al worker; vacía, se puede encender. Se reescribe cada 60 s. Nodos ofrece los modelos de chat del registro aunque falte este anuncio; el motor Claude y una integración incompleta siguen dependiendo de él | 180 s |
| Redis | `reviews:worker:deployment` | Foto de las variables que siguen en el entorno, para el menú Despliegue. El worker la reescribe cada 60 s. Un secreto no va en el JSON: solo si está puesto. Las URL con contraseña salen sin ella. Sin esta clave el panel no inventa los defaults, porque no tiene el `.env` | 180 s |
| Redis | `reviews:claude:parked` | Jobs del motor `claude` en espera (`reason` `session`, `quota`, `quota-wait`, `ceiling`, `gateway` o `cluster-wait` + `ReviewRequest`). Fuera del `BLPOP`. `quota-wait` y `cluster-wait` vuelven al caducar su aviso; `gateway`, cuando el gateway responde; `quota` y `ceiling` no. El panel lo lee y lo pinta en el cuadro de mando con su motivo ([030](iniciativas/archivo/030-panel-ensena-los-aparcados/spec.md)) | — |
| Redis | `reviews:claude:notice:session` | Aviso único de falta de sesión. La borra el login; no lleva el token | — |
| Redis | `reviews:claude:notice:quota` | Aviso único de cupo, y enfriamiento para no relanzar el CLI | 900 s |
| Redis | `reviews:claude:notice:session`, `reviews:claude:notice:ceiling` | Aviso único de cada motivo. `session` además se borra al iniciar sesión. El de `ceiling` no se desbloquea solo: su fecha es lo que permite volver a avisar al chocar de nuevo el techo | 86400 s |
| Redis | `reviews:fixes` | Cola de fixes (`FixJob`: wave + request) | — |
| Redis | `reviews:fixes:processing:<host>` | Fix en vuelo, misma regla que `reviews:jobs:processing` | latido 6 h |
| Redis | `reviews:fixes:dead` | DLQ de fixes. Un payload ilegible llega en crudo (`raw`) | — |
| Redis | `reviews:fixes:done` | Set de `run_key` ya verificados (idempotencia) | — |
| Redis | `reviews:paused:<review_key>` | `PausedReview` (inbox; `kind` `human`/`fix`) | 8 días |
| Redis | `reviews:active:<review_key>` | Hash de **progreso del worker** (019 W10): un campo por nodo en curso con `{node, started_at, branches}`. El panel lee de aquí qué corre ahora y pinta el tiempo de ejecución a partir de `started_at` (cierra D16). Sin `PROGRESS_ENABLED` no se escribe | `PROGRESS_TTL_S` (1 h) |
| Redis | `reviews:reasoning:<review_key>` | *Stream* del **razonamiento de los revisores** (021): un evento por inicio, trozo de texto (agrupado), fin o fallo de cada lote, con persona, lote *i/N*, ficheros y `usage`. Lo escribe el worker con `REASONING_STREAM_ENABLED` y lo lee el panel por SSE. `MAXLEN ~` por `REASONING_MAX_BYTES` | `REASONING_TTL_S` (10 días) |
| Redis | `reviews:history` / `reviews:history:data` | **Histórico de reviews terminadas** (021): *sorted set* `review_key` → instante de cierre y hash `review_key` → `ReviewSummary` en JSON, con el motor y los modelos con los que corrió (036). Lo escribe el worker al cerrar cada review (una reentrega actualiza la entrada) y lo lee el panel | Poda por fecha con el dial `checkpoint_retention_days` (30 días), al escribir y en el barrido |
| Postgres | `eval_runs` / `eval_run_cases` | Corridas del gold set (069, migraciones 23 y 30, [ADR-0071](adr/0071-corridas-del-gold-set.md)): la foto y la conclusión en la primera, una celda por caso y configuración en la segunda. `ON DELETE CASCADE`. Se conservan las 100 cerradas más recientes; una abierta no entra en esa poda. No usa `checkpoint_retention_days`. `config.recording` dice si el *replay* usó la grabación `versionada` o una `candidata:<id>`; la guardia solo toma como base las versionadas | — |
| Postgres | `eval_recordings` | Grabaciones candidatas (083, migración 27, [ADR-0078](adr/0078-el-gold-set-se-opera-desde-el-escritorio.md)): las que graba el `eval-worker`, con caso, nombre de la grabación, huella del caso, configuración, modelo, corrida y contenido (`jsonb`). Hacerla oficial (el escritorio o `make eval-promover`) la escribe en el caso, solo si se puede medir con el código de la rama ([ADR-0086](adr/0086-solo-se-hace-oficial-lo-medible.md)), y pone `promoted_at`; el escritorio además commitea ese fichero ([ADR-0082](adr/0082-hacer-oficial-desde-el-escritorio.md)). La que quedó promovida y ya no coincide con el fichero oficial se muestra como «fue oficial». De cada caso se guardan las 20 sin promover más recientes; una promovida no se poda | — |
| Postgres | `eval_heldout_cases` | Casos apartados del gold set ([088](iniciativas/archivo/088-evaluador-que-afina-el-grafo/spec.md) D7 y D11, migración 29): una fila por nombre y versión, con el caso entero en `content` (`jsonb`: cada fichero de `labels.yaml`, `diff.patch`, `fixtures/` y sus grabaciones, en texto o en base64), su huella, número de ficheros, tamaño y fecha. Lo carga `make eval-apartar` y nunca se escribe en el repo. `eval_heldout.py` es la frontera: `list` da solo nombre, versión, ficheros, tamaño y fechas, y el contenido solo sale con `materialize`, a un directorio temporal fuera del repo, para la medida de los apartados en el `eval-worker` y para el `juez`. Ninguna API del escritorio lo lee. No se poda | — |
| Redis | `reviews:evals` | Cola de medidas del gold set (`EvalJob`: petición, estimación, actor) | — |
| Redis | `reviews:evals:processing` | Medida en vuelo, hasta el `ack`. Al arrancar, el `eval-worker` manda lo que encuentra aquí a la DLQ: reentregarla gastaría sin confirmar | — |
| Redis | `reviews:evals:dead` | DLQ de medidas: trabajo, motivo y error. Se guardan las 100 últimas | — |
| Redis | `reviews:evals:progress:<job_id>` | Estado de una medida para el escritorio: `en cola`, `corriendo`, `hecho` o `fallido`, el caso en curso, `run_id` y el final del log. La verdad es la corrida | 7 días |
| Postgres | `analyst_sessions` | Sesiones del analista (090, migraciones 31, 32, 40 y 41): petición, estado, gasto, rama, informe, hipótesis probadas, PR, veredicto y lo que se aplicó solo. Un índice único parcial deja una sola abierta. Es la verdad de la sesión; Redis solo lleva el turno y el directo | — |
| Postgres | `analyst_judgements` | El encargo al `juez` y su respuesta (090, migración 32), uno por sesión. Es lo único que comparten los dos contenedores: ni claves ni casos, solo dos commits a la ida y agregados a la vuelta. Se borra con su sesión | — |
| Postgres | `analyst_factory_passes` | Recuentos de las pasadas de referencia del `juez`, sin la propuesta, por versión del grafo, ajustes publicados que lee, versión del código que puntúa (el de la imagen) y caso (con su huella, sin su nombre). Mientras nada de eso cambie no se pagan otra vez | 7 días |
| Redis | `reviews:analyses` | Cola de ids de sesión del analista | — |
| Redis | `reviews:analyses:processing` | Sesión en curso. Al arrancar, `analista` cierra como `fallida` la que encuentra: repetirla gastaría sin confirmar | — |
| Redis | `reviews:analyses:cancel:<id>` | Marca de cancelación, que el servicio mira mientras trabaja Claude | 2 días |
| Redis | `reviews:analyses:events:<id>` (y `:total`) | Los últimos 1000 pasos de la sesión y cuántos se han escrito en total, que es el cursor de la API | 7 días |
| Volumen | `analista_data` | Clon, HOME de Claude con sus cachés, entrada y entrega de cada sesión | — |
| Postgres | `group_reviews` | Resultado de un par persona × grupo (060 D10, migración 21): clave `(repo, pr_id, diff_hash, persona, prompt_fingerprint, model)`. El JSON guarda los hallazgos y, si el par dejó ficheros sin leer, esos saltos y si agotó el presupuesto. Una fila antigua que solo es una lista de hallazgos se lee como par completo. El push siguiente no llama al modelo si la clave está; L0 vuelve a anclar y tira el que no ancla, y restaura los saltos en la cobertura. `seams` usa el hash de los hunks de interfaz. La conexión espera como mucho 10 s | — |
| Redis | `reviews:cancel:<review_key>` | Marca de **cancelación** (019 §5.4): la escribe el panel y la leen la frontera de nodo y `_consume` al desencolar, que abortan la review. Tras abortar queda como *tombstone* para abortar los jobs rezagados (sin hilo arrancarían desde `START`); solo «Reintentar» la retira. Una pausa de fix no se marca | `CANCEL_TTL_S` (7 días) |
| Redis | `reviews:notices` | Cola de avisos al canal (`ChatNotice` en JSON): outbox del egress (C10). `kind` `published`, `pause` o `withdraw` (retirar la tarjeta ya respondida) | — |
| Redis | `reviews:notices:dead` | DLQ de la outbox de avisos (p. ej. pausa ya vencida: C13). Un aviso ilegible llega **en crudo** (`raw`) | — |
| Redis | `reviews:teams:card:<review_key>` | Hash `user_id\|finding_id → outcome`: estado de la tarjeta, por usuario (C8) | 8 días |
| Redis | `reviews:teams:card:<review_key>:final:<pause_id>` | Actor de la primera decisión de **esa pausa** (`SETNX`, C11). `pause_id` = `thread_id@created_at`: la pasada degradada y la completa comparten `review_key` y no se cierran entre sí | 8 días |
| Redis | `reviews:teams:channel` | `conversation_id` (id base, sin `;messageid=`) + `service_url` del canal dedicado (C14, [ADR-0043](adr/0043-canal-de-teams-fijado.md)). Sin `TEAMS_CHANNEL_ID`, gana la primera captura de tipo `channel` y mover el canal es borrar la clave. Con el id fijado, solo ese se guarda y una captura distinta se sustituye al llegar una actividad suya | — |
| Redis | `reviews:teams:threads` | Hash `sha256(repo:pr)[:12] → {conversation_id, root_message_id, service_url}`: hilo por PR (C6) | — |
| Redis | `reviews:teams:cards` | Hash `sha256(review_key)[:12] → {conversation_id, message_id, service_url, review_key}`: mensaje de la tarjeta (C7). El bot lo borra al sellarse la pausa o al salir del inbox. Una entrada antigua sin `review_key` solo se borra con un `withdraw` que traiga la clave | — |
| Redis | `budget:<review_key>` / `budget:reserved:<review_key>` | Gasto confirmado y reservado sin confirmar del presupuesto de tokens de la review (017). Contador compartido por el fan-out; el script Lua reserva y confirma de forma atómica | 8 días |
| Redis | `budget:fix:<review_key>` / `budget:fix:reserved:<review_key>` | Mismo contador para el fix (017 B11): clave aparte para que una review cara no deje sin presupuesto lo aprobado | 8 días |
| Redis | `budget:verify:<review_key>` / `budget:verify:reserved:<review_key>` | Mismo contador para el verificador ([073](iniciativas/archivo/073-verificador-que-lee/spec.md) D1): las personas no pueden gastarlo. Su tope es `verifier_budget_tokens` | 8 días |
| Postgres | `thread_id` | Checkpoints de LangGraph | Completados: `checkpoint_retention_days` (30 días); `fix_wait`: `FIX_WAIT_MAX_AGE_S` |
| Postgres | `panel_config` / `panel_config_history` | Documento vigente de diales (027, 039, [ADR-0044](adr/0044-los-diales-viven-en-la-base-de-datos.md)): todos los diales con su valor, revisión y actor; los diales documento (`autonomy_policy`, `models_registry`, `repo_profile`, `node_prompts`) se guardan como objetos ([ADR-0046](adr/0046-la-configuracion-de-despliegue-pasa-a-diales.md)). Un `UPDATE` conserva las claves que no trae ([ADR-0049](adr/0049-lo-publicado-no-redirige-un-secreto.md)). El historial guarda cada foto. Es la única fuente de un dial: el entorno y los ficheros no lo dan. Un dial que falte usa el valor de fábrica. Si la lectura falla y no hay una anterior, el worker no monta la review | — |
| Postgres | `schema_migrations` | Versión y nombre de cada migración aplicada (`agent_review.migrations`). `web` y `worker` aplican las pendientes al arrancar, con un cerrojo consultivo | — |
| Disco | `var/tooling/<pr>/<sha>/<tool>.json` | Artefacto del CI | — |
| Disco | `CLAUDE_ARTIFACT_ROOT/<repo>/<pr>/<sha>.json` y `<sha>.discarded.json` | Artefacto del motor `claude`: hallazgos validados y, al lado, los que el contrato rechazó (034). `forget` borra los dos | — |
| PR | `<!-- reviews:<hash>:ok\|:partial -->`, `:i:<id>`, `:fix` | Marcas de publicación | Lo que viva el PR |

### Workspaces de lectura (memoria del `sandbox-runner`)

El runner sirve lecturas del repo ([016](iniciativas/archivo/016-lector-de-contexto/spec.md),
[ADR-0018](adr/0018-workspace-de-lectura-en-el-runner.md)) desde clones *bare* que
viven en su memoria de proceso: `ReadWorkspaceManager` con
`dict[workspace_id → (ReadWorkspace, expires_at)]` y un índice por `(repo,
head_sha)`. **No viajan en Redis ni en Postgres**: un reinicio del runner los pierde.
Un workspace desconocido responde `410` (y un fichero ausente, `404`): solo el `410`
hace que el adaptador reabra, una vez, o degrade al VCS. `GET .../file` devuelve además
`total_bytes` (tamaño real del blob antes del rango y del recorte), `truncated` y
`served_range`; `grep` y `tree` devuelven `total` y `truncated`
([ADR-0026](adr/0026-contrato-de-lectura-con-tamano-real.md)). `grep` acepta
`mode="regex"` cuando el runner anuncia la capacidad `grep.mode`; el patrón viaja
**ya normalizado** al dialecto portable ([ADR-0027](adr/0027-dialecto-portable-de-grep.md)),
así que `git grep -E` y el `re` del fixture y del VCS interpretan la misma cadena, y
un patrón no portable o inválido es `400`, nunca una lista vacía. `tree` acepta
`glob` (relativo al directorio pedido) y `depth`: un directorio **vacío** es `200`
con `entries` vacío; una ruta que no existe o que es un fichero es `400`, para que
`list_dir` no confunda «no hay nada» con «no está» (L1 de 023). `GET .../blame`,
`GET .../log` y `GET .../commit` leen la historia hasta el merge-base
([066](iniciativas/archivo/066-herramientas-de-lectura-git/spec.md)): el runner construye
el argv, una línea del borde sale como «anterior a este cambio» sin autor ni
fecha, y un sha de fuera del rango es `400` sin el commit. Sin merge-base las
tres responden `no hay base`. El clon corre **fuera** del
lock del gestor, con una marca por `(repo, head_sha)` para que dos aperturas del mismo
par clonen una sola vez; un clon lento no bloquea las lecturas de otros workspaces. Un TTL (`SANDBOX_WORKSPACE_TTL_S`,
1800 s) y un tope de abiertos (`SANDBOX_MAX_WORKSPACES`, 4) con *reaper* perezoso
acotan el disco; el desalojo borra el más antiguo. Cada clon vive en un directorio
temporal, **fuera** de lo que se monta en los contenedores de `/verify`.

### Consola en vivo (memoria del `sandbox-runner`)

El runner guarda en su memoria de proceso un **buffer circular por `run_key`** con las
últimas líneas de `stdout`/`stderr` de cada verificación (019 W5): `ConsoleBuffer`, con
`dict[run_key → (líneas, suscriptores, cerrado)]`. Lo alimenta `on_line` de
`ContainerRuntime.start` y lo sirve `GET /verify/{run_key}/console` como SSE. Igual que
los workspaces, **no viaja en Redis ni en Postgres**: un reinicio del runner lo pierde y
un `run_key` desconocido da `404`. Es *best-effort*: no se copia al `VerifyReport` (el
canal fiable) y perder la consola no afecta a la verificación (019 W8). El buffer
desaloja antes las verificaciones terminadas y sin lectores que las que tienen un
suscriptor vivo.

---

## 6. Estado por fase

| Fase | Estado | Qué falta |
|---|---|---|
| 1 — Report-only | Implementada y probada contra el PR 430 de `emotivoo-v2` | El visto bueno del formato y el `POST` del CI se retiraron con la 015 |
| 2 — HITL | Implementada (CLI + HTTP, inbox, TTL, poda, reconciliación). Canal Teams: bot + outbox ([013](iniciativas/archivo/013-canal-teams-bidireccional/spec.md), [ADR-0016](adr/0016-bot-de-teams-para-el-canal-de-decision.md)) | Se activa subiendo el dial `max_autonomy` (parámetro de uso; por defecto `report`). El smoke contra un tenant se retiró con la 015 |
| 3 — Fix + verificación | Base pura (F1–F6), runner (F7–F10), **desacople E7** (F14–F28), **L2 adversarial** ([009](iniciativas/archivo/009-verificador-adversarial/spec.md)) y **gate de severidad** ([011](iniciativas/archivo/011-gate-de-severidad/spec.md), [ADR-0024](adr/0024-gate-de-severidad-en-la-politica.md)) hechos | El spike de `suggestion`, el smoke real y la revisión de la heurística de tema protegido se retiraron con la 015 |
| 4 — Autonomía por política | No empezada | `fix_auto`, Jira, memoria de aceptados, métricas, mutation testing |

El estado vivo de cada iniciativa y sus tareas están en
[`iniciativas/README.md`](iniciativas/README.md). Archivada el 2026-12-12:
[074](iniciativas/archivo/074-defectos-del-pr-107/spec.md) (los defectos reales del
PR 107): el panel no borra una review en vuelo, un caso del gold set roto da `409`
y Cancelar vuelve en pausa. Implementada el 2026-12-21 y archivada el mismo día:
[073](iniciativas/archivo/073-verificador-que-lee/spec.md) (el verificador lee antes
de juzgar), con los bloques A–E en el código y el bloque H (la política del
despliegue) publicado desde la ficha. Implementada con el PR #123 y archivada el 2026-12-23:
[071](iniciativas/archivo/071-comentario-con-cupo/spec.md) (el comentario publica un cupo,
[ADR-0077](adr/0077-el-resumen-publica-un-cupo.md)); el tope de inline del
despliegue se queda en 3. Implementada con el PR #121 y
archivada el 2026-12-23: [076](iniciativas/archivo/076-inline-con-commit/spec.md)
(el inline llega a GitHub). Implementada con el PR #125 y archivada el 2026-12-23:
[075](iniciativas/archivo/075-recorrido-que-cuenta/spec.md) (el recorrido
cuenta lo que pasó). Implementada con el PR #129 y archivada el 2026-12-24
([ADR-0079](adr/0079-la-puerta-acota-el-roster.md)):
[077](iniciativas/archivo/077-puerta-y-orquestador/spec.md) (la puerta y el orquestador
dicen lo mismo). Implementada con el PR #130 y archivada el 2026-12-24:
[084](iniciativas/archivo/084-ayuda-del-escritorio/spec.md) (la ayuda del escritorio:
botón y `F1`, panel de ayuda, glosario, pantallas, guías y tooltips de
Evaluaciones). Implementada con el PR #134 y archivada el 2026-12-24:
[081](iniciativas/archivo/081-mismo-hecho-un-solo-bloque/spec.md) (el mismo hecho ocupa un
solo sitio del cupo: el mismo título, en sitios lejanos del mismo fichero, y la
cabecera dice «retenidos»). Sustituida por la 088 y archivada el 2026-12-24, sin código:
[082](iniciativas/archivo/082-evaluador-que-propone/spec.md) (el evaluador propone
mejoras). Implementada con el PR #138 y archivada el 2026-12-27: [088](iniciativas/archivo/088-evaluador-que-afina-el-grafo/spec.md) (el
evaluador afina el grafo entero: grabación completa, barrido sin coste, un
examen por nodo y Claude Code como analista,
[ADR-0081](adr/0081-barrido-y-examen-del-grafo.md)). Implementada con el PR #137 y archivada el 2026-12-27:
[089](iniciativas/archivo/089-promover-desde-el-escritorio/spec.md) (las candidatas se
hacen oficiales desde el escritorio: el botón escribe, commitea ese fichero y,
aparte, puede subir la rama,
[ADR-0082](adr/0082-hacer-oficial-desde-el-escritorio.md)). Implementada con el PR #143 y archivada el 2026-12-28:
[092](iniciativas/archivo/092-repetidos-no-son-falsos/spec.md) (un hallazgo repetido no
es una falsa alarma: el evaluador lo cuenta aparte,
[ADR-0083](adr/0083-un-repetido-no-es-un-falso.md)). Implementada con el PR #152 y archivada el 2026-12-31:
[093](iniciativas/archivo/093-grabacion-oficial-medible/spec.md) (solo se hace oficial una
grabación que se puede medir: `promote()` reproduce antes de escribir, `web` mide en la
petición, la ficha avisa y el CI reproduce todas las oficiales,
[ADR-0086](adr/0086-solo-se-hace-oficial-lo-medible.md)). Implementada con el PR #132 y archivada el 2026-12-24:
[085](iniciativas/archivo/085-corrida-sin-equivocos/spec.md) (la corrida no se equivoca al
contar lo que pasó: un caso sin grabación sale en gris, «Fallar si falla un
control» solo viaja con Repetición, un *replay* mide todos los casos y el control
de señuelo dice su motivo). Implementada con el PR #131 y archivada el 2026-12-24:
[086](iniciativas/archivo/086-evaluaciones-en-claro/spec.md) (Evaluaciones en claro: cada
medición con nombre y en español). Implementada con el PR #127 y archivada el 2026-12-24
([ADR-0078](adr/0078-el-gold-set-se-opera-desde-el-escritorio.md)):
[083](iniciativas/archivo/083-gold-set-desde-el-escritorio/spec.md) (el gold set se
maneja entero desde el escritorio). Retiradas el 2026-12-22, sin código: la 072 (el
informe de lo que se publica) y la 078 (cada nodo deja su registro). Implementadas y archivadas el 2026-12-22:
[080](iniciativas/archivo/080-consumo-de-la-review/spec.md) (la review gasta menos,
[ADR-0076](adr/0076-lo-comun-primero-y-la-guia-al-final.md), PR #119) y
[079](iniciativas/archivo/079-trazas-en-langsmith/spec.md) (trazas de la review en
LangSmith, [ADR-0075](adr/0075-trazas-por-contexto-sin-puerto-propio.md)). El motor `claude` de
[025](iniciativas/archivo/025-revisor-claude-cli/spec.md) está implementado: grafo,
tarjeta de lote, `claude-runner` y sesión en el panel.
[028](iniciativas/archivo/028-claude-revisa-con-la-skill/spec.md) también: la skill revisa
fuera del núcleo, el sandbox cierra `Bash` y el techo no se reintenta
([ADR-0033](adr/0033-skill-fuera-del-nucleo.md)).
[059](iniciativas/archivo/059-capas-del-prompt/spec.md) está implementada: cada persona
del motor `llm` recibe la hoja de la skill por capas y la ficha edita la guía
([ADR-0065](adr/0065-la-hoja-por-capas.md)). La medida del 2026-12-08 sobre el
*gold set* de la [064](iniciativas/archivo/064-gold-set-sintetico/spec.md) no
baja el recall ni sube los descartes, y los cinco casos tienen grabación de
esa hoja.
[065](iniciativas/archivo/065-orquestador-de-la-skill/spec.md) está implementada: con
`llm_model_orchestrator` el grafo decide profundidad, intención y revisores, y
sin ese dial el roster sigue siendo el de la puerta
([ADR-0068](adr/0068-orquestador-en-el-grafo-llm.md)).
[066](iniciativas/archivo/066-herramientas-de-lectura-git/spec.md) está implementada:
`git_blame`, `git_log` y `git_show` leen el clon hasta el merge-base, y sin
runner el protocolo no las nombra.
[060](iniciativas/archivo/060-revision-por-grupos/spec.md) está implementada:
publicar `auto` reduce el diff y, si no cabe en un lote, lo parte en grupos.
La fábrica de `llm_diff_strategy` sigue en `entero`. Las cifras 8, 4 y 8 000
se quedaron: no se midieron tres PR. El replay del 2026-12-12 (`make eval`,
solo `correctness`) acierta 12 de 13. Entra `token-en-bitacora`.
`transferencia-no-rastreada` se publica en `politica.py:5` y no casa el ancla
de `transferencia.py:30`
([ADR-0070](adr/0070-el-defecto-anclado-es-hallazgo.md),
[068](iniciativas/archivo/068-el-defecto-anclado-es-hallazgo/spec.md)). `auto` no parte
ningún caso de la hoja; no mueve la fábrica. `l-nomina` supera un lote a propósito, para que ese
reparto llegue a ejecutarse; parte de sus defectos están en ficheros que el
diff no toca ([ADR-0069](adr/0069-el-fichero-que-el-diff-no-toca.md)).
La [067](iniciativas/archivo/067-banco-del-gold-set/spec.md) está implementada: cada
configuración tiene su grabación y el hash de la guía, una medida inválida no
es un recall, y `auto` sin grupos se anota como el mismo camino. La celda con
informe que no es la fábrica trae el veredicto de `compare()` contra ella.
`l-nomina` sí arma grupos.
[061](iniciativas/archivo/061-ficha-de-la-review/spec.md) está implementada: la ficha
enseña el gasto y la salida, y el grafo es el del arranque
([ADR-0062](adr/0062-ficha-de-la-review.md)).
[062](iniciativas/archivo/062-acceso-del-nodo/spec.md) está implementada: el nodo elegido
enseña las herramientas a las que tenía acceso y si tenía el sandbox; Nodos
enseña el mismo acceso de cada rol
([ADR-0063](adr/0063-acceso-del-nodo.md)).
[063](iniciativas/archivo/063-goldset-en-el-escritorio/spec.md) también: el escritorio
encola el gold set y cada caso se abre con esa misma ficha
([ADR-0064](adr/0064-goldset-en-el-escritorio.md)). Desde
[ADR-0071](adr/0071-corridas-del-gold-set.md) ese clic también abre una corrida
y el panel Evaluaciones la lista. La guardia es `make eval` y, desde
[ADR-0078](adr/0078-el-gold-set-se-opera-desde-el-escritorio.md), el escritorio
la corre con el mismo código.
[032](iniciativas/archivo/032-skill-con-modelo-de-la-cluster/spec.md) está implementada:
el CLI corre con `claude`, `deepseek-v4-flash` o `glm5.3-flash`, y
`claude-runner` aplica en cada `POST /run` el modelo que manda el worker (desde
[036](iniciativas/archivo/036-motor-elegido-desde-el-panel/spec.md), el dial `claude_model`
de `/config`). El gateway (`nan-gateway`)
traduce los dos modelos del clúster; su egress solo llega a
`api.nan.builders` y un 429, agotados tres reintentos, espera como
`cluster-wait` en vez de parquearse como cupo
([ADR-0038](adr/0038-el-cluster-se-espera.md))
([ADR-0037](adr/0037-la-skill-con-un-backend-ajeno.md)). El *gold
set* no entra: sigue midiendo solo el motor `llm`.
[036](iniciativas/archivo/036-motor-elegido-desde-el-panel/spec.md) está implementada: el
motor y el modelo de cada rol son diales de `/config`, cada review fija los suyos al
empezar y el worker anuncia lo que puede montar
([ADR-0042](adr/0042-motor-y-modelo-por-review.md)).
[037](iniciativas/archivo/037-arranque-en-una-orden/spec.md) está implementada. El arranque
entero de aquel Compose lo sustituye
[050](iniciativas/archivo/050-escritorio-arranca-el-stack/spec.md): `make up` levanta el
escritorio y el perfil `stack` se arranca desde él
([ADR-0056](adr/0056-el-escritorio-arranca-el-resto.md)).
[051](iniciativas/archivo/051-arranque-sin-sudo/spec.md) quita el sudo: el perfil
AppArmor se carga desde un contenedor
([ADR-0057](adr/0057-apparmor-sin-sudo.md)) y `make permisos` devuelve lo que
es de root en `var/` y `data/`. La sesión de Claude
vale hasta que su token falla
([ADR-0041](adr/0041-el-sistema-arranca-entero.md)).
El escritorio (`escritorio/`) es la interfaz: publica los diales y opera las
reviews (Lanzar, Reviews, Evaluaciones, Bandeja y el grafo). En Reviews la vista es un
desplegable. En una review, el panel derecho
enseña el gasto, la hora, la URL, la rama, la duración y las cifras de la
ejecución; con un nodo elegido, lo de ese nodo, su salida, las herramientas a
las que tenía acceso y si tenía el sandbox. Debajo del grafo, la ficha tiene
una barra de pestañas con el mismo cromo que las del puesto: el diario entra
abierto y se puede cerrar; a la derecha de la barra, unos iconos abren el
diario, el razonamiento y, si el detalle los anuncia, la consola y la
transcripción de Claude. El grafo es el
que `scope` guardó en `graph_shape`. Al abrir la ficha el grafo queda centrado.
Los controles son iconos (acercar, alejar, encajar) y, cuando hay recorrido, un
interruptor que deja solo los nodos que se ejecutaron y cierra el hueco. En el motor `llm`, el nodo `reviewer` de
esa forma se dibuja como un cuadrado por persona con modelo, en fila: al
elegirlo, el panel derecho y el razonamiento son solo los suyos. La que esta
ejecución no llamó se ve más transparente
([ADR-0067](adr/0067-revisores-en-linea.md)). El botón derecho sobre un nodo abre
**Ver log**: una pestaña de esa misma barra, con la visita, los textos de la
foto del arranque, los pasos, el razonamiento y la salida, cada bloque cerrado
hasta que se abre. Con una pestaña abierta, el panel inferior se arrastra en vertical; al cerrarlas vuelve a la altura de la barra.
`web` sirve la API y no un build
de interfaz. Se abre en desarrollo con `make escritorio-dev`.
[058](iniciativas/archivo/058-panel-de-control/spec.md) está implementada: la SPA
se retiró y el escritorio cubre ese puesto.
[045](iniciativas/archivo/045-estado-de-los-contenedores/spec.md) está implementada: Servidores
enseña el estado de cada contenedor. Lo lee `stack-status`, no el panel
([ADR-0051](adr/0051-el-panel-no-monta-el-socket.md)).
[046](iniciativas/archivo/046-reinicio-de-un-servicio/spec.md) añade Reiniciar en las
filas de la lista blanca ([ADR-0052](adr/0052-reinicio-de-un-servicio.md)).
[052](iniciativas/archivo/052-log-del-arranque/spec.md) añade el log del arranque del
perfil `stack`, en un panel debajo de la ficha
([ADR-0058](adr/0058-log-del-arranque.md)).
[057](iniciativas/archivo/057-log-de-cada-contenedor/spec.md) está implementada: añade **Logs** en las filas de la lista, una pestaña por servicio en ese mismo grupo, con el volcado redactado
([ADR-0060](adr/0060-log-de-cada-contenedor.md)).
[053](iniciativas/archivo/053-selector-de-proveedor-vcs/spec.md) está implementada: añade el selector de
proveedor en Repositorio y el aviso de reinicio del panel de cambios, que calcula
`web` con `GET /api/stack/pending` ([ADR-0059](adr/0059-reinicio-pendiente-calculado.md)).
[043](iniciativas/archivo/043-usuarios-del-panel/spec.md) está implementada: la entrada es
usuario y contraseña, y la cookie es un id de sesión
([ADR-0053](adr/0053-usuarios-del-panel.md)).
[039](iniciativas/archivo/039-diales-solo-en-base-de-datos/spec.md) está implementada: los
diales solo viven en Postgres, el documento es completo y lo sembró la migración
`0002` ([ADR-0044](adr/0044-los-diales-viven-en-la-base-de-datos.md)).
[040](iniciativas/archivo/040-la-interfaz-manda/spec.md) está implementada: no hay candado
del despliegue, cada tramo de una review monta lo publicado salvo motor y modelos
([ADR-0045](adr/0045-lo-publicado-manda-en-cada-tramo.md)), y el techo de autonomía,
la política, el registro de modelos, el perfil del repo y los ajustes de «Operación»
(interruptores incluidos) son diales sembrados por las migraciones `0003`–`0007`
([ADR-0046](adr/0046-la-configuracion-de-despliegue-pasa-a-diales.md)).
[054](iniciativas/archivo/054-catalogo-de-capacidades/spec.md) está implementada: el panel
sirve las capacidades de models.dev en `GET /api/models/catalog`. No entran en
una review.
[055](iniciativas/archivo/055-un-solo-sitio-por-modelo/spec.md) está implementada: el
modelo de cada rol es el dial `llm_model_<rol>` y el registro ya no tiene
`bindings`. La migración `0017` copió cada binding al dial vacío
([ADR-0061](adr/0061-un-solo-sitio-por-modelo.md)).
[056](iniciativas/archivo/056-registro-de-modelos-con-formulario/spec.md) está implementada: el escritorio edita el registro con fichas. `POST /api/models/catalog` sugiere contexto y salida máxima sobre el borrador, y `GET /api/config` trae los `output_budgets` de los adaptadores.
[041](iniciativas/archivo/041-instrucciones-por-nodo/spec.md) está implementada: el sistema y
el prefijo del prompt de cada rol son el dial `node_prompts`, sembrado por `0008`, y
el escritorio los edita en Nodos junto con el modelo, y la ayuda de cada rol se abre en una pestaña del mismo grupo
([ADR-0047](adr/0047-instrucciones-por-nodo.md)). Queda la comprobación humana.
[044](iniciativas/archivo/044-persona-en-la-ficha/spec.md) está implementada y
[ADR-0065](adr/0065-la-hoja-por-capas.md) sustituye el documento `persona`: el
verificador, el corrector y `cli` ya no lo tienen en el dial, y su markdown está
en la ayuda.
[048](iniciativas/archivo/048-lente-sobre-el-cambio-entero/spec.md) está implementada:
la puerta de entrada de `scope` elige qué personas con modelo entran, el
verificador recibe lo que el revisor leyó y citó, y el corrector, una ventana
numerada. La lente que aquella ficha editaba la sustituye la guía
([ADR-0065](adr/0065-la-hoja-por-capas.md)).
[047](iniciativas/archivo/047-credenciales-que-caducan/spec.md) está implementada: la sesión
de Claude y el token de twg se rotan desde el escritorio, fuera de lo publicado.
El de twg vive en un fichero que el worker y el runner releen
([ADR-0054](adr/0054-el-token-de-twg-se-sustituye-en-caliente.md)).

---

## 7. Deuda y discrepancias conocidas

Lo que el código hace distinto de lo que dice una spec, o lo que está a medias:

| # | Tema | Situación |
|---|---|---|
| D1 | **Targets heurísticos** | El runner deriva los tests dirigidos por nombre de clase (`ClaseTest.php`). Un test con otro nombre no se encuentra y la receta se salta; la suite completa sigue cubriéndolo. |
| D2 | **`APP_ENV=test` en todo el sandbox** | El perfil fija `APP_ENV=test` para todos los comandos, pero el CI de `emotivoo-v2` hace `cache:clear` en entorno `dev`, porque PHPStan lee `var/cache/dev/…Container.xml`. Sin verificar contra un fix real: es candidato a fallar en `typecheck` (F12). |
| D3 | **`importmap:install` con red** | Arranca el kernel (código del PR) con red. Es un riesgo asumido ([ADR-0011](adr/0011-sandbox-runner-aislado.md)). |
| D4 | **Guardas declarativas sin efecto** | `dedupe_by` y `require_tests_pass` no los lee ningún código. |
| D5 | **Orden de recetas por defecto** | `FIX_RECIPES` (fallback sin perfil) es `typecheck,arch,lint,targeted,tests`; el perfil dice `targeted` primero. |
| D6 | **Fallbacks a memoria abiertos** | Si Redis no responde al arrancar, la cola de reviews, la de fixes y el inbox de pausas siguen en memoria (API, CLI y worker). El registro de ingesta ya no: con `redis_url` puesta, un ping fallido no escribe en el proceso. Sigue abierto, sin iniciativa. |
| D7 | **Firma y tokens desactivados por defecto** | Fuera de `production`, `change-me` desactiva el HMAC y los bearer de decisión y runner (R2). En producción el `sandbox-runner` no arranca con el token de ejemplo, aunque el sandbox no esté encendido. No hay evidencia de un arranque real en `production`. |
| D8 | **`observe` atómico** | **Resuelta.** `RedisPendingStore.observe` escribe con `WATCH`/`MULTI` y, tras cinco `WatchError`, el error sube. El tope de 5 MB del payload es el del webhook (`MAX_TOOLING_PAYLOAD_BYTES`). |
| D9 | **Una sola fuente de tooling** | `ToolingReviewer` solo entiende PHPStan; añadir `deptrac` exige tocarlo (P3 de la revisión). |
| D10 | **Raíces de composición duplicadas** | `build_queue`/`build_paused`/`build_pending` existen en `api`, `worker` y `cli`, con diferencias (por ejemplo, el TTL del inbox). |
| D11 | **Worker secuencial** | La verificación de ~20 min ya no bloquea la cola: E7 desacopla por el `fix-worker` y un `interrupt`. Queda secuencial solo el resto del grafo (LLM, publicación). |
| D12 | **Detalles de la API** | `/profile/{repo_name}` ignora el nombre; un `pr_id` no numérico da 500; los handlers `async` hacen I/O bloqueante. |
| D13 | **Marcas en PRs largos** | `twg prs comment query -n 200`: a partir del comentario 200 el dedupe no ve marcas antiguas. |
| D14 | **Observabilidad** | **Parcial:** con el dial `langsmith_enabled`, cada review deja en LangSmith sus nodos, cada llamada al modelo con su prompt, su respuesta, sus tokens y su latencia, las lecturas del bucle y la llamada al runner ([079](iniciativas/archivo/079-trazas-en-langsmith/spec.md), [ADR-0075](adr/0075-trazas-por-contexto-sin-puerto-propio.md)). El **recorrido** se lee además del checkpointer con `trace.read_trace`, y el **panel** de operación ([019](iniciativas/archivo/019-panel-de-operacion/spec.md)) muestra cola, en vuelo, pausas, descartes y gasto. Falta: el interior del CLI de Claude (solo se ve la llamada al runner, sin tokens), el `fix-worker` y el `sandbox-runner`, y métricas agregadas sobre tráfico real. |
| D15 | **Pausa degradada huérfana** | Si la pasada degradada pausa y después también pausa la completa, la completa ocupa la entrada del inbox (misma `review_key`). La reconciliación borra el hilo `:partial` superado. Vigilar que no queden hilos `:partial` pausados sin entrada. |
| D16 | **Heartbeat sin progreso** | **Resuelta (019).** El latido de compose sigue midiendo solo que el proceso vive, pero el worker deja en `reviews:active:<review_key>` el nodo en curso y su `started_at` (hash de progreso, W10) y el **panel** muestra ese nodo con su tiempo de ejecución: se distingue «vivo» de «avanzando». El latido se queda como healthcheck a propósito ([ADR-0020](adr/0020-panel-como-servicio-aparte.md)): no debe depender de Redis. |
| D19 | **Anclaje por cercanía** | **Resuelto (008 L0):** el `LlmReviewer` ya no recoloca por cercanía; cita de contexto/borrada va al resumen y cita inventada queda sin ancla ([ADR-0094](adr/0094-l0-ancla-y-no-descarta.md)). `ToolingReviewer` sigue con `best_line` (grounded). |
| D20 | **El log de `LlmReviewer` dice `correctness`** | Cada persona tiene su sistema y su prompt ([ADR-0048](adr/0048-personas-de-ce-code-review.md)) y el merge atribuye la fuente por `finding_sources`. El `id` del hallazgo ya lleva la persona, también cuando el modelo trae el suyo ([088](iniciativas/archivo/088-evaluador-que-afina-el-grafo/spec.md) AF5). Algunos logs siguen diciendo `correctness` para todas. |
| D22 | **Contrato de secretos a mano** | **Resuelta (020, [ADR-0022](adr/0022-contrato-de-secretos-declarado.md)).** El contrato se deriva de `Settings`: cada campo secreto declara un `Secret` en su `metadata` (procesos donde aplica, condición de activación y qué se espera del valor) y `secrets_for(settings, process)` es la única vía de lectura. Se borran las listas a mano y los cuatro sets de placeholders: `PLACEHOLDER_VALUES` es la única definición, y API, web y el `sandbox_runner` comparten el predicado `is_missing` que la encapsula. La causa del fallo de `92dea1e` (dos listas para el mismo secreto) ya no puede repetirse. |
| D23 | **Una grabación caducada se lee como un resultado malo** | **Resuelta (023 T0, T0c).** `FingerprintMismatch` vive en `ports/llm.py` (hereda de `LlmError`, así que `is_transient` la clasifica como permanente) y el harness la importa de ahí. `LlmReviewer` la deja subir en los **tres** sitios (`_call_once`, `_call_with_tools` y `_call_with_retries`); un error permanente que escape de `_call_with_retries` deja el lote `FAILED` y la review parcial, sin tumbar el resto (si subiera, `reviewer` lo relanzaría). El verificador y `complete_step` del orquestador también la dejan subir: tragarla dejaría el hallazgo `unverified` o el `depth` en `full`, y la medida seguiría. En el borde de la medida, `evaluate` lanza `IncompleteMeasurement` si un replay deja algún lote en `FAILED` (`BUDGET` no aborta) y `scripts/eval.py` sale con código 2: una grabación caducada termina en error ruidoso, no en un informe de recall 0. |
| D25 | **`served` por lote y `files_read` por review** | **Resuelta (023 S1).** El registro (`ReadingRegistry` en `ports/context.py`) vive en el `LlmReviewer`, se comparte entre lotes con `run_tool_loop` y se vacía al empezar cada review: una cita a un fichero del lote 1 vale en el 3. `Reading` distingue `full`/`range`/`outline`/`grep` y la `ref`; solo `full`/`range` de la misma `ref` prueban una cita, y `files_read` (cobertura) cuenta solo cuerpos. |
| D26 | **El `usage` agregado del bucle está mal atribuido** | **Resuelta (024 S1/S4).** `LoopResult` acumula `prompt_tokens`, `completion_tokens`, `reasoning_tokens` y `cached_tokens` (este último por turno, `None` si alguno no lo reporta) además de `usage`, que sigue siendo la suma para el presupuesto. `_call_with_tools` devuelve un `LlmReply` con esos contadores separados, no el total metido en *completion*; `LlmReply.cached_tokens` es `None` cuando el proveedor no lo reporta (tres dialectos normalizados en `openai_llm`), la grabación lo guarda y devuelve, y el informe de 006 publica `cache` (`cached_tokens / prompt_tokens`) por review y por lote. |
| D27 | **La conversación no lleva la respuesta del modelo** | `run_tool_loop` acumula en `conversation` solo los bloques `<tool_result>`: en el turno siguiente el modelo ve los resultados sin su propia petición. No hay evidencia de que le haga repetir lecturas (22 rutas se piden en más de una llamada, `domain/models.py` en 5), pero la conversación está mal formada. La 024 se cerró el 2026-12-07 sin el eco del *assistant*. La [042](iniciativas/archivo/042-revision-en-profundidad/spec.md), reescrita el mismo día, no se hace cargo de la lista de mensajes. Sigue abierto, sin iniciativa. |
| D28 | **La grabación pierde el orden de ejecución** | **Resuelta (023 T3).** `Recording` guarda `order`: la lista de llamadas en el orden en que ocurrieron, cada una con `seq`, `call_id`, `batch_index` y `turn`; `calls` queda como índice por *fingerprint* (la primera ocurrencia) y el *replay* consume una llamada por vez, así que dos turnos con el mismo *prompt* ya no se colapsan. `batch_index`/`turn` los aporta `BatchTracker`, que escucha el `start` que el revisor ya emite por lote. Una grabación anterior al formato (sin `order`) se reproduce por *fingerprint* y `measurable_by_batch` es `False`: no se le inventa el orden. |
| D32 | **`cancel_ttl_s` puede quedarse por debajo de `decision_ttl_s`** | La marca de cancelación (`CANCEL_TTL_S`, entorno) debe vivir más que el plazo más largo en que llega un job rezagado, que es el TTL de decisión. Ese TTL es ahora un dial (`decision_ttl_s`) y nada impide publicarlo por encima de `CANCEL_TTL_S` (7 días): la marca caducaría antes y una decisión tardía de una review cancelada la volvería a ejecutar. Sin tarea. |
| D33 | **Interruptor publicado `true` sin su integración** | El `400` de `POST /config` solo mira un interruptor que **cambia**. Uno que ya estaba en `true` se conserva aunque el despliegue no tenga la integración: lo sembró así una migración (`0004` deja `llm_reviewer_enabled=true`, el valor de `secrets/dev.env`) o se quitaron los secretos después de publicarlo. La pantalla lo enseña encendido. El worker no monta Teams ni el sandbox sin integración, así que esos se comportan como apagados; con el LLM sin clave, las personas llaman al proveedor sin credencial y sus lotes fallan. Sin tarea. |
| D30 | **La grabación perdía los intentos fallidos** | **Resuelta (023 C0c).** Una llamada que el puerto lanzaba (`LlmTruncatedError` por agotar `max_tokens`, `LlmTransientError` por un corte) no dejaba entrada, así que el *replay* se saltaba un turno que en vivo ocurrió y abortaba por *fingerprint*: una corrida con un solo reintento era irreproducible. `record_call` acepta ahora `error`, `RecordedCall` lo guarda (`tipo: mensaje`) y `ReplayLlm` levanta el mismo tipo con el mismo mensaje. Los tokens de un intento fallido no se graban porque el puerto no los reporta. |
| D34 | **`twg_site` y `twg_user` no llegan a `twg`** | Son diales (migración `0012`), pero `TwgVcs` pasa al subproceso el entorno del worker, donde ya no están: `twg` usa lo que tenga su propia configuración. Solo la prueba del token de Credenciales lee `twg_user`. Tampoco `web` aplica el dial `log_level`: configura el log con el de fábrica. Descubierto en 053; sin iniciativa. |
| D35 | **Un PR de más de 20 000 líneas no se revisa en GitHub** | **Resuelta (060 B0).** Un 406 cuyo cuerpo dice que el diff no cabe abre el clon (`GET /workspaces/{id}/diff`). Otro 406 no lo abre. Un 200 con cuerpo vacío es un diff, no «esta fuente no sirve»: no se sustituye por los parches. El `git diff` se lee a trozos y, si pasa de 32 MiB, se mata y la fuente falla. Una ruta vetada no entra en el texto, tampoco cuando el bloque es un renombre cuyo origen está vetado; esas rutas quedan ignoradas. Sin clon, valen los parches de la lista, ya sin las vetadas, y sus anclas salen de ese texto, no de otra llamada a la API. Sin ninguna fuente, el PR recibe un comentario y la review termina sin reintento. `scope`, el anclaje y el fix leen el mismo texto, por PR y `head`. |
| D37 | **Los lotes separan al llamador del llamado** | `llm_batch_max_chars` parte el diff por tamaño, sin mirar qué fichero llama a cuál. En el PR 107, `ReviewCard.tsx` y `ReviewLog.tsx` cayeron en lotes distintos, y «no pude leer X en este lote» se repite decenas de veces en las notas. Unos 55 de los 65 hallazgos se zanjaban con código del propio PR. Sin iniciativa. |
| D42 | **El gasto de la review pasa del total** | En el PR 107 las personas gastaron 3,19 M con `llm_budget_tokens_per_pr` en 2 M. El `False` de `reserve` es vinculante, pero el turno final de salvamento se hace sin reserva (`tool_loop.py`, B4). Con 11 personas y 9 lotes cada una, esos turnos bastan para explicar el exceso; no está medido. Sin iniciativa. |
| D46 | **El gold set no mide el grafo de producción** | **Resuelta ([088](iniciativas/archivo/088-evaluador-que-afina-el-grafo/spec.md) AF1–AF11, [ADR-0081](adr/0081-barrido-y-examen-del-grafo.md)).** `make eval` mide por defecto el grafo de producción (`CONFIG=grafo`) con `review_assembly`, lo mismo que el worker, y los siete casos tienen `recorded_grafo.json`. El informe parte por rol y por los tres puntos de medida (`merged`, `policy`, publicado) y atribuye `verificador`, `politica` y `cupo`. El barrido y el examen por nodo miden sobre la grabación completa. La configuración `correctness` sigue montando un revisor a mano, a propósito: es la medida de siempre. |
| D47 | **Un cambio de modelo no caduca la grabación** | La huella de cada llamada (`harness.prompt_fingerprint`) cubre el rol, el prompt, `max_tokens` y el contrato de salida, no el modelo. Tras cambiar un `llm_model_<rol>` de fábrica, el *replay* sale idéntico, con las respuestas del modelo anterior, y nada avisa. Las siete `recorded_grafo.json` son del 2026-12-31, con el reparto del [ADR-0087](adr/0087-modelos-baratos-en-todos-los-roles.md); `recorded.json` y `recorded_completa.json` son anteriores, con otro verificador y otro orquestador. Solo lo dice la ayuda («Cuándo grabar»). La aborda la [094](iniciativas/094-oficial-por-sustituir/spec.md), aprobada y sin empezar. |
| D48 | **El examen del orquestador no mide `depth`** | `make eval-examen NODO=orchestrator` parte de la grabación completa y fija `depth` a `full` ([088](iniciativas/archivo/088-evaluador-que-afina-el-grafo/spec.md) D18), así que siempre corre `select`. En producción, `l-despensa`, `s-reembolso` y `s-reintento` salen `focused`: solo entran 2 o 3 personas y `select` no se ejecuta. El `roster_recall` del examen no dice lo que se pierde ahí, y una candidata con la guía de `depth` cambiada no se puede medir con él. Sin iniciativa. |
| D49 | **La marca de red de `nan-gateway` vive en disco** | `gateway_egress` es un volumen normal y guarda el número del netns, que el núcleo reutiliza. Tras reiniciar el host, la marca vieja puede coincidir con el netns nuevo antes de que `nan-gateway-egress` la borre. El analista usa un tmpfs, que no sobrevive (090) |
| D50 | **El analista y el `juez` no tienen límite de memoria ni de procesos** | Claude corre `make ci` y lo que quiera en su contenedor, y puede dejar sin recursos al host. Tampoco se le corta la IP pública del host, solo las privadas (090) |
| D51 | **La guía de `depth` cita un suelo que nadie calcula** | La guía de la skill manda revisar entero todo cambio con `hard_block_full` o `size_band` `large`. Lo calcula `review-scope.py`, que el grafo `llm` no ejecuta, así que el modelo lo estima: el mismo diff de 743 líneas salió `full` en una pasada y `focused` en otra. Lo propone resolver la [099](iniciativas/099-profundidad-y-verificador/spec.md) |
| D52 | **El analista no se ha visto entero en real** | El `juez` nunca ha completado una medida: en la primera sesión real cayó por un 429 tras 44 llamadas y en la segunda no llegó a correr, porque acabó sin mejora. La espera y los reintentos ante un 429 solo están probados con tests. Publicar solo y «Deshacer», con un veredicto simulado. El auto-merge está activado en el repo, pero no se le ha visto aceptar un PR ([090](iniciativas/archivo/090-analista-desde-el-escritorio/todo.md)). Hasta entonces conviene el nivel `propone` |

---

## 8. Registro de fallos corregidos (revisión de `main`, 2026-10-11)

Los códigos B1–B10 aparecen en comentarios, tests y ADRs. Todos están corregidos y
cada uno tiene su test de regresión en `tests/test_revision_main.py` o
`tests/test_api.py`.

| Id | Fallo | Arreglo |
|---|---|---|
| B1 | Mandar a la DLQ una reanudación tumbaba el worker (`datetime` no serializable) | `model_dump(mode="json")`. Si la propia DLQ falla, el error sale de `_consume`: el bucle no confirma el job y el proceso sigue |
| B2 | Un reintento re-ejecutaba el grafo desde `START` (LLM pagado dos veces, `findings` acumulados, hallazgos nuevos sin decidir) | Hilo a medias → `invoke(None)`; `RetryPolicy` por nodo ([ADR-0007](adr/0007-reintento-en-dos-capas.md)) |
| B3 | Una pausa vencida cuyo resume fallaba esquivaba la DLQ para siempre | `expired_enqueued_at` y tope de 3 encolados; limpieza del inbox también en la rama «completada» |
| B4 | Un artefacto tardío nunca publicaba la review completa | Hilo `:partial` para la pasada degradada ([ADR-0005](adr/0005-identidad-de-la-ejecucion.md)) |
| B5 | El merge por `(fichero, título)` se comía hallazgos | Clave `(fichero, línea, título)` + fusión entre personas ([ADR-0014](adr/0014-criterio-de-merge-entre-personas.md)) |
| B6 | El webhook aceptaba cualquier `repo` y comentaba el PR del repo configurado | `400` si `repo` ≠ configurado |
| B7 | La idempotencia se reclamaba antes de hacer el trabajo | Liberar la clave si falla el paso que protege |
| B8 | `twg` sin `timeout` bloqueaba el worker | `TWG_TIMEOUT_S` → `TwgError` transitorio |
| B9 | Un fallo de Teams contaba como fallo de la review y la notificación se perdía | Nodo `notify` propio |
| B10 | El aviso de pausa nunca llevaba enlace al PR | El worker pasa el `VcsPort` al aviso |

Las propuestas de esa revisión que siguen abiertas (fallbacks a memoria, firma por
defecto, raíz de composición única, parsers por herramienta, configuración tipada,
DTOs en la API, separar el render del grafo) están en la §7. El `observe` atómico
quedó cerrado (D8).
