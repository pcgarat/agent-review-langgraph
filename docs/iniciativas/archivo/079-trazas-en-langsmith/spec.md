Última modificación: 2026-12-22 | Creado: 2026-12-21

# Trazas de la review en LangSmith

> **Estado:** implementada (2026-12-22)
>
> **Implementada:** 2026-12-22, PR #116 (código) y #117 (cierre). Vive en `src/agent_review/tracing.py` (cliente, contexto del job, redacción y enlace), las fronteras (`TracedLlm` en `models_registry.py`, `tool_loop.py`, `claude_client.py`), `worker/main.py` y la ficha (`web/review_detail.py`). Decisión en [ADR-0075](../../../adr/0075-trazas-por-contexto-sin-puerto-propio.md); diales y secreto en `docs/operacion.md` §2 y §3, tests en `docs/desarrollo.md` §2.

## Objetivo

Abrir una review y ver su recorrido entero en LangSmith: cada nodo con su duración
real, cada llamada al modelo con su prompt, su respuesta, sus tokens y su latencia,
y las reanudaciones tras una pausa bajo la misma review. Es la parte de la deuda
D14 ([`arquitectura.md`](../../../arquitectura.md) §7) que el escritorio no cubre: hoy
no hay trazas de prompt, ni `usage` ni latencia por llamada.

La ficha del escritorio sigue siendo la vista de operación. LangSmith es la vista
de análisis: por qué una persona dio un falso positivo, qué turno del bucle de
herramientas se comió el presupuesto, qué nodo tardó.

### Por qué ahora, y por qué no es la 018 otra vez

La [018](https://github.com/pcgarat/agent-review-langgraph/blob/130c25475ac3638fb5e6255f6d87f58694b797a8/docs/iniciativas/018-trazas-de-la-review/spec.md)
proponía Langfuse v3 self-hosted. Se quedó en borrador y se retiró el 2026-12-06.
Pesaba cuatro servicios más en el compose (Postgres, ClickHouse, Redis y MinIO) y
tenía cinco preguntas abiertas. Con LangSmith cambian dos cosas:

1. **No hay infraestructura nueva** si se usa el servicio gestionado, y el SDK ya
   está en `uv.lock` (`langsmith` 0.14.7, dependencia de `langchain-core`). Pasa a
   dependencia directa con mínimo `0.14.7`, la versión comprobada en la sonda. Las
   trazas van a un proyecto, no a un «agente» (Q6), así que no hace falta la 0.14.9.
2. **Los nodos se trazan solos.** LangGraph emite un *run* por nodo a LangSmith sin
   tocar `build.py`. Solo hay que instrumentar a mano lo que LangGraph no ve: el
   modelo, que se llama por `httpx` en `adapters/openai_llm.py`.

El precio es el que la 018 descartó de raíz (su R3): el diff y los prompts salen de
la infraestructura del despliegue. Se acepta (Q1, 2026-12-21): LangSmith gestionado
en la región UE, en el plan gratuito y sin método de pago (Q4).

## No-objetivos

- **El gold set en LangSmith.** Datasets y *experiments* solaparían las corridas de
  la [069](../069-corridas-del-gold-set/spec.md), que viven en Postgres y
  tienen su pantalla. Si interesa, es otra iniciativa, después de esta.
- **Sustituir el recorrido del escritorio.** `trace.py`, la ficha y lo que arreglan
  la [075](../../075-recorrido-que-cuenta/spec.md) y la
  [078](../../078-registro-de-nodo/spec.md) siguen funcionando sin LangSmith. El
  sistema no depende de la traza para operar.
- **El interior del CLI de Claude.** El `claude-runner` corre el CLI con entorno
  cerrado, perfil de AppArmor y salida por la pasarela
  ([ADR-0028](../../../adr/0028-cli-claude-fuera-del-worker.md),
  [ADR-0040](../../../adr/0040-perfil-apparmor-del-runner.md)). Abrirle salida a
  LangSmith es otra decisión de seguridad. Aquí el motor `claude` deja un *run* por
  llamada al runner, con su duración y sin tokens: ni el artefacto ni
  `claude_client.py` reportan `usage` hoy, y contarlo es otro cambio. El
  camino para después existe: el *plugin* de LangSmith para Claude Code se cuelga
  del *run* del worker con `CC_LANGSMITH_PARENT_DOTTED_ORDER`. Pero pide Node 20 en
  el runner y abrir otra salida a internet, y no está documentado instalarlo sin
  interacción en la imagen.
- **El `fix-worker` y el `sandbox-runner`.** No llaman a ningún modelo. La espera del
  fix se ve en el nodo `fix_wait`. Enlazar sus *spans* a la traza de la review
  queda para después. Es viable sin HTTP: el `dotted_order` del *run* padre viaja en
  el job de Redis y `tracing_context(parent=…)` lo acepta.
- **Prompt Hub, LangGraph Studio y LangGraph Platform.** Ni prompts gestionados
  fuera del repo ni desplegar el grafo en otro sitio.
- **Alertas y paneles de SLO.**

## Decisiones

1. **El SDK de LangSmith, sin puerto propio.** La 018 proponía un `TracingPort`. Aquí
   no hace falta: LangGraph ya emite por su sistema de *callbacks* y el SDK se activa
   por contexto. Un puerto envolvería otro puerto. `agent_review/tracing.py` concentra
   el cliente, la activación y la redacción. Fuera de él solo importan `langsmith`
   las fronteras que LangGraph no ve: el decorador del modelo (decisión 4), el
   `@traceable` de las lecturas en `tool_loop.py` y el *run* de la llamada al runner
   en `claude_client.py`. El worker solo llama a `tracing.py`. Ningún nodo importa
   `langsmith`. Si un día se cambia de plataforma, se cambian esas fronteras o se
   exporta por OpenTelemetry.

   *Enmienda (2026-12-21, LS8–LS10):* las fronteras tampoco importan `langsmith`.
   Las tres abren su *run* con `tracing.boundary_run`, que no lanza por la traza y
   relanza tal cual el error de la llamada. Así solo `tracing.py` conoce el SDK.
   Un `@traceable` en `_serve_one` no podía nombrar el *run* con la herramienta,
   que se conoce dentro. El *run* del modelo escribe `system` y `prompt` como
   `messages` y la respuesta como `choices`, el formato de chat que LangSmith
   pinta. Esas dos rutas pasan enteras, sin el tope de 256 KiB del estado: la
   ventana del modelo ya las acota. La llamada al runner va antes del grafo, así
   que es una traza raíz propia con el mismo `thread_id`: cae en el mismo hilo.
2. **Se enciende con un dial, no con el entorno.** `LANGSMITH_TRACING=true` en el
   entorno se lee al arrancar y obligaría a reiniciar. Los diales viven en la base de
   datos y se aplican al siguiente job
   ([ADR-0044](../../../adr/0044-los-diales-viven-en-la-base-de-datos.md),
   [ADR-0046](../../../adr/0046-la-configuracion-de-despliegue-pasa-a-diales.md)). El
   worker envuelve cada `graph.invoke` en
   `langsmith.tracing_context(enabled=…, client=…, project_name=…, metadata=…)` con lo
   publicado en ese job. Comprobado el 2026-12-21 con una sonda sobre `langsmith`
   0.14.7 y `langchain-core` 1.6.9: `langchain_core` mira primero el `enabled` del
   contexto y después el entorno, así que el grafo entero, sus nodos y los
   `@traceable` anidados van al cliente y al proyecto del contexto, sin variables de
   entorno. Diales nuevos:
   - `langsmith_enabled` (bool, `false`): interruptor de integración. Entra en
     `INTEGRATION_SWITCHES`: publicarlo en `true` sin la clave responde `400`, como
     Teams o el sandbox ([040 D9](../040-la-interfaz-manda/spec.md)).
   - `langsmith_project` (str, `agent-review`): dónde caen las trazas. Desde
     noviembre de 2026 LangSmith organiza las trazas por «agente» y entorno, y
     `project_name` sigue valiendo. Se usa el proyecto (Q6).
   - `langsmith_endpoint` (str, `https://eu.api.smith.langchain.com`): la API de la
     región UE (Q1).

     *Enmienda (2026-12-22, LS17):* el endpoint recibe la clave y los prompts. Solo
     vale la API `https` de LangSmith (`api.smith.langchain.com` o una regional,
     `*.api.smith.langchain.com`) sin usuario ni puerto. Otro valor, vacío incluido,
     responde `400` al publicar. Vacío, el SDK caería en la API de EE. UU. Un valor
     guardado de antes deja el job sin traza.
   - `langsmith_payloads` (`completo` | `metadatos`, `completo`): cuánto contenido
     sale (Q2).
   - `langsmith_project_url` (str, vacío): la URL del proyecto en la interfaz de
     LangSmith, con los UUID de la organización y del proyecto. La publica una
     persona después de la primera traza (decisión 9).
3. **Un secreto nuevo, `LANGSMITH_API_KEY`**, con `Secret(origin="tercero",
   required_in=frozenset({"worker"}), feature="langsmith")`. La condición
   `"langsmith"` se añade a `_FEATURES` y el interruptor a `INTEGRATION_SWITCHES`
   (`"langsmith_enabled": ("langsmith",)`). Entra en el contrato *fail-closed*
   ([ADR-0022](../../../adr/0022-contrato-de-secretos-declarado.md)), en el fichero
   cifrado con SOPS ([ADR-0039](../../../adr/0039-secretos-versionados-con-sops.md)) y en
   las pruebas de `scripts/credenciales.py` (`make status`, `make up`).
   **La clave es de tipo «Tracing Only»** (decidido el 2026-12-21): pertenece a la
   organización y solo escribe trazas. Si se filtra, no sirve para leer el código
   de los PR que guardan. Por eso la prueba no puede leer: valida la clave con un
   lote vacío en `POST /runs/batch`, que con una clave buena responde `422` («empty
   batch») sin crear nada y con una mala o de otra región, `403` (comprobado el
   2026-12-21). Tampoco puede depender del
   dial `langsmith_endpoint`: `credenciales.py` lee `Settings`, no la base de datos,
   y una clave de una región da 401 en la otra. Prueba la clave contra las dos APIs
   regionales y dice cuál la acepta. Así detecta además un dial que apunta a la
   región equivocada.
4. **El modelo se traza con un decorador sobre `LlmPort`.** `TracedLlm` envuelve el
   puerto que construye `ModelRegistry._build` (`models_registry.py`), el único
   sitio donde nace un `OpenAiCompatibleLlm`. Abre un *run* de tipo `llm` con
   `system` y `prompt` de entrada y cierra con el texto y el `usage` de `LlmReply`:
   `prompt_tokens`, `completion_tokens`, `reasoning_tokens` y `cached_tokens`. Lleva
   `ls_provider` y `ls_model_name`. El `usage` se traduce a mano al
   `usage_metadata` de LangSmith (`input_tokens`, `output_tokens`,
   `input_token_details.cache_read`, `output_token_details.reasoning`): el SDK no
   convierte el bloque `usage` de OpenAI. **No hay coste por *run*** (decidido el
   2026-12-21): `nan.builders` cobra una tarifa plana de 70 €, no por token. Un
   precio por token en el *workspace* daría un coste inventado. LangSmith enseña
   tokens y latencia, que es lo que sirve para ver qué turno se comió el
   presupuesto. Si un día un proveedor del registro cobra por token, se le da de
   alta su precio en el *workspace* sin tocar el código. Un
   `LlmError` cierra el *run* con error y se relanza tal cual. El adaptador HTTP no
   sabe nada de LangSmith. Las grabaciones del gold set
   ([ADR-0017](../../../adr/0017-replay-determinista-con-fingerprint.md)) no cambian: el
   decorador no toca el prompt.
5. **Cada hilo del checkpointer es un hilo de LangSmith.** Cada `graph.invoke` (primera pasada, reanudación tras
   `interrupt`, reintento) es una traza raíz distinta. LangGraph pone su
   `configurable.thread_id` en los metadatos de todos los *runs*, y LangSmith agrupa
   en un hilo las trazas con el mismo `thread_id` (comprobado en la sonda). No hace
   falta un `trace_id` determinista como en la 018. El hilo del checkpointer es la
   `review_key` ([ADR-0005](../../../adr/0005-identidad-de-la-ejecucion.md)). La pasada
   degradada lleva el sufijo `:partial` y sale como hilo aparte. Por eso cada traza
   lleva además `review_key` en los metadatos, para que las dos pasadas se
   encuentren con un filtro. Juntarlas en un solo hilo sería pasar
   `metadata={"thread_id": review_key}` en el `RunnableConfig` del `invoke`: LangGraph
   solo copia `configurable.thread_id` si `metadata` no lo trae ya. Se descarta: el
   hilo de LangSmith tiene que ser el mismo hilo del checkpointer, y la pasada
   degradada es otro. «Hilo de LangSmith» se nombra así en `CONTEXT.md`, junto a
   **Hilo**.

   *Enmienda (2026-12-21, LS13):* la interfaz de LangSmith lista un hilo cuyo
   identificador lleva `/`, pero no lo abre («An unexpected error occurred while
   loading this thread»). Se comprobó con dos trazas de prueba iguales salvo el
   hilo: la de `prueba-sin-barra-079` abre y la de `prueba/con-barra-079` no. Toda
   `review_key` empieza por `owner/repo`. Por eso el hilo de LangSmith es el del
   checkpointer con `~` en vez de `/` (`tracing.langsmith_thread`), y el worker lo
   pasa como `metadata={"thread_id": …}` en el `RunnableConfig` del `invoke`. Es
   justo lo que antes se descartaba, ahora por otro motivo. La correspondencia
   sigue siendo uno a uno, porque `~` no cabe en un nombre de repositorio de
   GitHub ni de Bitbucket. El checkpointer conserva su hilo. La pasada degradada
   sigue siendo otro hilo. Otros metadatos: `repo`, `pr_id`, `head_sha`, motor,
   modelo de cada rol y versión de la política. Etiquetas: el motor y `degradada`
   si lo es.
6. **La traza nunca tumba una review.** El SDK envía por lotes en un hilo de fondo,
   que captura cualquier excepción y la registra. Con LangSmith inalcanzable, la
   sonda terminó el `graph.invoke` con solo avisos en el log. El envío por lotes no
   se apaga: el camino síncrono (`auto_batch_tracing=False`) sí puede lanzar. Cada
   `Client` arranca su propio hilo de envío, así que `tracing.py` guarda uno por par
   (endpoint, clave) y lo reutiliza entre jobs; un cambio de dial crea otro y cierra
   el anterior. El worker hace `flush` con tope de tiempo al terminar cada job y al
   apagarse. Un test lo fija con un *endpoint* inalcanzable. Lo mismo vale para el
   tope del plan (Q4): pasadas las 5.000 trazas del mes, LangSmith las rechaza y la
   review sigue sin ellas.
7. **Redacción antes de enviar.** El cliente lleva un anonimizador
   (`langsmith.anonymizer.create_anonymizer`), que corre en el proceso antes del
   envío. Sustituye los secretos que el proceso conoce (los mismos valores que ya
   tapa `redact_text`, que pasa de `adapters/claude_cli.py` a `adapters/text_utils.py`
   para que `tracing.py` no dependa del adaptador del CLI) y los patrones de
   credenciales habituales. Con `langsmith_payloads = metadatos`, las entradas y
   salidas de nodos y modelos se cambian por su tamaño y su *hash*: queda el árbol,
   los tiempos y los tokens, sin código. El filtro de salidas deja pasar
   `usage_metadata` tal cual: sin él, el *run* del modelo pierde los tokens, que es
   justo lo que este modo promete conservar.

   *Enmienda (2026-12-22, LS17):* los patrones solo casan al principio de una
   palabra: `sk-` dentro de `desk-booking` tapaba el nombre del repo, también en el
   `thread_id` de los metadatos. Los secretos conocidos suman el token de twg
   sustituido desde el panel (`TWG_BBC_TOKEN_FILE`), que es el que usa el worker.

   *Enmienda (2026-12-21, LS5):* el SDK no puede hacer las dos cosas a la vez. Con
   `anonymizer`, `Client` no llama a `hide_inputs` ni a `hide_outputs` como
   funciones (`_hide_run_inputs`). Por eso el anonimizador hace también el recorte
   de la decisión 8, por la ruta de cada texto. En modo `metadatos` el cliente
   lleva `hide_inputs=True` y `hide_outputs=True`: las entradas y salidas salen
   vacías, sin tamaño ni huella. Los tokens no se pierden, porque
   `run.set(usage_metadata=…)` los guarda en los metadatos del *run*, que solo
   pasan por la redacción.
8. **El estado del grafo no viaja entero.** LangGraph registra como entrada y salida
   de cada nodo el estado que recibe y lo que escribe. En esta review el estado lleva
   el diff y los hallazgos, y el fan-out lo repite por persona. Un filtro de entradas
   y salidas de nodo recorta los campos grandes (`diff`, contenidos de fichero) a un
   resumen con tamaño (`hide_inputs` y `hide_outputs` del cliente, como funciones).
   Los prompts completos ya están en el *run* del modelo. No es solo higiene. No hay
   un límite por *run* documentado, pero hay informes de *runs* de más de 20 MB que
   se descartan enteros, no recortados. Un nodo que no aparece en el árbol hace
   que la traza mienta.

   *Enmienda (2026-12-21, LS7):* el *router* del fan-out devuelve `Send`, que el SDK
   serializa con su `repr`: el estado de la rama, con el diff, en un solo texto que
   ninguna clave nombra. El anonimizador lo reconoce y deja el nodo de destino con
   el tamaño y la huella. Un texto de más de 256 KiB bajo cualquier clave sale
   también como resumen, como red para un campo grande con otro nombre.
9. **La ficha enlaza a la traza.** Con el dial encendido, la ficha de la review
   ([ADR-0062](../../../adr/0062-ficha-de-la-review.md)) muestra «Abrir en LangSmith»,
   que lleva al hilo de esa `review_key`. Sin dial, no aparece. La URL de un hilo
   lleva los UUID de la organización y del proyecto, no su nombre. La clave de solo
   escritura (decisión 3) no puede pedirlos a la API. Por eso la base de la URL es el
   dial `langsmith_project_url`, y la ficha le añade el hilo. Si ese dial está
   vacío, no hay enlace. Ni la API ni el escritorio tocan la clave.

   *Enmienda (2026-12-22, LS17):* sin pasada completa en el checkpointer y con la
   degradada, el enlace va al hilo `:partial`, que es donde está la traza. Compose
   deja `LANGSMITH_API_KEY` vacía en `api` y `sandbox-runner`, que la recibían de
   `data/stack.env` sin usarla.

## Diseño o contrato

```mermaid
flowchart LR
    subgraph worker
        J["job de la cola"] --> TC["tracing_context<br/>(diales del job)"]
        TC --> G["graph.invoke"]
        G --> N["nodos<br/>(run por nodo, automático)"]
        N --> TL["TracedLlm"]
        TL --> L["OpenAiCompatibleLlm"]
        N --> CR["HTTP al claude-runner<br/>(run por llamada)"]
    end
    TC -.->|"anonimizador<br/>+ filtro de estado"| LS[("LangSmith<br/>hilo = review_key")]
    TL -.-> LS
    F["ficha del escritorio"] -->|"Abrir en LangSmith"| LS
```

Qué se ve en el hilo de una review del motor `llm`:

| Nivel | *Run* | Lo pone |
|---|---|---|
| Traza | `graph.invoke` de una pasada | LangGraph |
| Nodo | `scope`, `depth`, `intent`, `select`, `reviewer` (una por persona), `merge`, `verify`, `policy`, `hitl`, `publish`… | LangGraph |
| Modelo | cada turno del bucle de herramientas, del verificador y del fixer | `TracedLlm` |
| Herramienta | lecturas del bucle (`read_file`, `read_diff`, `grep`, `list_dir`, `git_*`) | `tracing.boundary_run` en `_serve_one` de `tool_loop.py`, con la ruta y el tamaño |

Sin el dial encendido, `tracing_context(enabled=False)` y el comportamiento es el de
hoy: ni un byte sale y no hay coste.

## Riesgos

| Riesgo | Mitigación |
|---|---|
| **R1. El código del PR sale de la infraestructura.** Es lo que la 018 descartó. | Aceptado en la Q1 (2026-12-21). Región UE, dial apagado por defecto, redacción (decisión 7) y modo `metadatos` si hiciera falta. El modelo ya ve ese código: `nan.builders` y Anthropic son terceros. La diferencia es que LangSmith lo guarda durante la retención. |
| **R2. Trazas enormes.** El estado con el diff, repetido en cada nodo y en cada rama del fan-out. | Decisión 8. Se mide el tamaño de la traza del PR 107 antes de cerrar. |
| **R3. Un *run* del modelo fuera de su nodo.** Si el contexto no se propaga a un hilo, el *run* sale suelto. | Las personas corren en paralelo por `Send`, en los hilos de LangGraph, que propagan el contexto. No hay pools propios (`llm_reviewer.py`, `tool_loop.py`). Un test comprueba el anidamiento. |
| **R4. Límites del plan y de la traza.** Trazas incluidas al mes (5.000 en Developer, 10.000 en Plus) y un tope de 25.000 *runs* por traza. | Un solo repositorio: decenas de reviews al día. Una pasada son decenas de nodos más los turnos del modelo y las lecturas: del orden de cientos de *runs*. Se mide con el PR 107. Cuenta la traza raíz, no sus *runs*: una o dos por review, del orden de 1.000–2.000 al mes, dentro del cupo de Developer. Sin método de pago, pasar el tope no cobra: pierde trazas (decisión 6). Se traza el 100 % (Q3). Si un día hiciera falta muestrear, va por `trace_id` y guarda o tira el árbol entero. |
| **R5. LangSmith caído o lento.** | Decisión 6: envío en fondo, sin excepción hacia la review, `flush` con tope. |
| **R6. Versiones.** No hay una versión mínima documentada de `langchain-core` que respete `tracing_context`. Funciona con la de hoy (1.6.9). | `langsmith>=0.14.7` como dependencia directa. Un test con un cliente falso fija que `graph.invoke` dentro del contexto emite el árbol esperado, y que fuera del contexto no emite nada. Así una subida que lo rompa falla en CI. |
| **R7. Secretos en el diff.** El anonimizador solo tapa lo que reconoce. | Mismo riesgo que en la 018 (R4). El proyecto de LangSmith se trata con la sensibilidad del repo revisado. Con el plan gratuito hay un solo asiento: solo lo ve su titular. |
| **R8. LangSmith cambia de modelo.** El paso a «agentes» de noviembre de 2026 deja `address` como beta por *workspace*. | Todo lo que sabe de LangSmith vive en `tracing.py`. Se usa un proyecto (Q6). Si la organización nueva solo admitiera agentes, se pasa a `address` en `tracing.py`, con `langsmith>=0.14.9`, y se anota aquí. |

*Medida (2026-12-22, LS14):* la review del PR 107 del 2026-12-21 (head `2b0ecb4`,
motor `llm`, diez personas, `langsmith_payloads = completo`) dejó la traza
`01a29ae6-3238-70a9-b282-498052728d0b`, la única de su hilo. Tiene 550 *runs*: 30 de
nodo, 280 del modelo (204 de `deepseek-v4-flash` y 76 del verificador) y 240 de
lecturas (138 `read_file`, 98 `grep`, 4 `list_dir`). Los 58 *runs* con error son los
`429` del proveedor, que también llegan. El árbol está entero: la raíz cierra y
están todos los nodos hasta `notify`. Entradas, salidas y metadatos ocupan unos
31 MB tal como los guarda LangSmith, ya redactados. El *run* mayor es la raíz, con
636 KB. R2: la decisión 8 basta, porque ningún *run* se acerca a los 20 MB de los
informes. R4: 550 *runs* quedan muy por debajo del tope de 25.000 por traza. Cada
*run* del modelo lleva su prompt, su respuesta y su `usage`, con la caché y el
razonamiento, y sin coste (criterio 1).

## Criterios de hecho

1. Con `langsmith_enabled = true`, una review real del motor `llm` deja en LangSmith
   un hilo con su `review_key`: los nodos con su duración, cada llamada al modelo
   con su prompt, su respuesta y su `usage` (tokens; sin coste, decisión 4).
2. Una review que pausa y se reanuda tiene sus dos pasadas en el mismo hilo.
   *Enmienda (2026-12-22, LS14):* queda cubierto por
   `test_pausa_y_reanudacion_comparten_el_hilo` (`tests/test_tracing.py`). La review
   del PR 107 no pausó (`max_autonomy = report`) y su hilo tiene una sola traza.
3. Una review del motor `claude` deja sus nodos y un *run* por llamada al runner,
   con su duración.
4. Con el dial apagado no sale ninguna petición a LangSmith, tampoco con
   `LANGSMITH_TRACING=true` en el entorno (test), y `make ci` pasa sin red.
5. Con LangSmith inalcanzable, la review termina igual (test).
6. Publicar `langsmith_enabled = true` sin `LANGSMITH_API_KEY` responde `400`.
7. Ningún secreto del proceso aparece en una traza (test con el anonimizador).
8. La traza del PR 107 llega entera (ningún *run* descartado) y su tamaño y su
   número de *runs* quedan anotados en la spec.
9. La ficha enlaza al hilo cuando el dial está encendido.
10. Documentos al día: [`operacion.md`](../../../operacion.md) §2 y §3 (diales, secreto
    y rotación), [`arquitectura.md`](../../../arquitectura.md) §7 (D14 se acota),
    [`desarrollo.md`](../../../desarrollo.md) §3 (cómo trazar una frontera nueva),
    `CONTEXT.md` si «traza» o «hilo» se usan con otro sentido, un ADR para «trazas por
    contexto, sin puerto propio», [`edu/09`](../../../edu/09-streaming-y-observabilidad.md)
    §4.5, que hoy dice que LangSmith se activa por variables de entorno, y
    [`edu/12`](../../../edu/12-recorrido-con-todas-las-iniciativas.md), que cuenta un
    Langfuse con `TRACING_ENABLED` que no existe.
11. `make docs-check` en verde.

## Preguntas abiertas

- **Q1. ¿Pueden salir el diff y los prompts a LangSmith?** *Resuelta (2026-12-21):*
  **sí, a LangSmith gestionado en la región UE.** Cero infraestructura y se puede
  empezar hoy. La región UE está también en el plan gratuito. La organización no se
  puede mover de región después. Se abandona la R3 de la 018: el código del PR se
  guarda en un tercero durante la retención (14 días). Alternativas descartadas:
  - **LangSmith self-hosted y BYOC.** Solo con Enterprise y su licencia.
  - **Langfuse self-hosted.** Licencia gratuita, pero suma ClickHouse, MinIO y dos
    servicios al compose: el peso que tumbó la 018.
  - **Langfuse Cloud (Hobby).** Gratis, pero su cupo (50.000 unidades al mes) cuenta
    cada observación, no cada traza. Con cientos de *runs* por pasada da para unas
    cinco reviews al día. Y no resuelve la salida del código mejor que LangSmith.
  - **SaaS en modo `metadatos`.** Queda como valor del dial (Q2), no como límite
    de la integración.
- **Q2. ¿`langsmith_payloads` arranca en `completo` o en `metadatos`?** *Resuelta
  (2026-12-21):* **`completo`, con redacción** (decisión 7). Sin el prompt y la
  respuesta no se puede ver por qué una persona dio un falso positivo, que es el
  objetivo. `metadatos` queda como valor del dial.
- **Q3. ¿Muestreo?** *Resuelta (2026-12-21):* **se traza el 100 %, sin dial.** Una o
  dos trazas por review caben en el cupo de Developer (R4). El dial
  `langsmith_sampling_rate` solo se añade si un día el cupo se queda corto.
- **Q4. ¿Qué plan y cuántos asientos?** *Resuelta (2026-12-21):* **Developer, sin
  método de pago.** No se paga nada. Es gratuito, con un asiento y 5.000 trazas al
  mes. Sin tarjeta, el cupo es un tope duro: lo que pasa de ahí se rechaza, no se
  factura (R4). Por eso no se añade nunca un método de pago a la organización. La
  retención extendida se cobra, así que no hay: una traza de la que se quiere
  aprender se analiza dentro de los 14 días. Developer no se convierte en Plus: si
  un día hiciera falta, sería otra organización y se perdería lo trazado.
- **Q5. ¿Qué queda de la 075 y la 078?** *Resuelta (2026-12-21).* LangSmith da la duración real de cada nodo
  y de cada persona, que la 075 arregla en sus decisiones 4 y 6. La ficha tiene que
  seguir diciendo la verdad sin LangSmith, así que la 075 no se retira. La 078
  (cada nodo escribe su registro) se puede reconsiderar cuando se vea qué cuenta
  LangSmith de cada nodo.
- **Q6. ¿Proyecto o «agente»?** *Resuelta (2026-12-21):* **un proyecto,
  `agent-review`**, en el dial `langsmith_project`. Desde noviembre de 2026
  LangSmith ordena las trazas por agente y entorno (`address`, `langsmith>=0.14.9`),
  pero en beta por *workspace*, y `project_name` sigue funcionando. No se puede
  mandar con los dos a la vez. Si la organización nueva solo admitiera agentes, se
  pasa a `address` (R8).
