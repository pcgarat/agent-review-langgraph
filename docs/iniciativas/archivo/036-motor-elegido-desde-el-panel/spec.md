Última modificación: 2026-12-07 | Creado: 2026-12-03

# El motor y el modelo de la review se eligen desde el panel

> **Estado:** implementada ([ADR-0042](../../../adr/0042-motor-y-modelo-por-review.md))
>
> **Implementada:** 2026-12-07. El motor y los modelos de cada rol son diales de `/config` y cada review
> fija los suyos al empezar
> ([ADR-0042](../../../adr/0042-motor-y-modelo-por-review.md)). ME21 se
> comprobó con `make up` y los dos motores.
>
> **Entrega objetivo:** un operador elige en `/config` el **motor** de las reviews
> siguientes (`llm`, el grafo de personas, o `claude`, la skill en `claude-runner`)
> y los **modelos** con los que corre: con `llm`, uno por cada nodo que llama a un
> modelo; con `claude`, el del CLI. Sin editar el entorno ni reiniciar el worker.
> Cada review conserva el motor y los modelos con los que empezó, y la ficha, el
> cuadro de mando y el historial los muestran.
>
> **Enmienda 2026-12-03:** con [037](../037-arranque-en-una-orden/spec.md), `make up`
> levanta siempre `claude-runner` y no hay perfiles de Compose. D3, D4, D6, D10 y
> §4.2–4.4 se ajustan a eso; el motor de una review se lee del checkpoint antes que
> de la meta; la bandeja ya elige la carta por `pause_kind` y no cambia.
>
> **Enmienda 2026-12-04:** la spec pasa a cubrir también los modelos (D11–D17). El
> 2026-12-03 se eligió `deepseek-v4-flash` en `/claude` esperando que la review
> corriera con el grafo de personas, y corrió con Claude Code llamando a deepseek
> (lo que decide [ADR-0037](../../../adr/0037-la-skill-con-un-backend-ajeno.md)). Motor
> y modelo se eligen juntos en un mismo sitio; el selector de destino de `/claude`
> se retira (D15). `plan.md` y `todo.md` se rehicieron al aprobarla.

---

## 1. Objetivo

Hoy el motor es `REVIEW_ENGINE`, leído al arrancar
([ADR-0028](../../../adr/0028-cli-claude-fuera-del-worker.md) §4: «No hay interruptor
por PR»). Para pasar de un motor a otro hay que editar el entorno y reiniciar el
worker, y el panel usa ese mismo valor del proceso para decidir cómo pinta todas
las reviews, también las que corrieron con el otro motor.

El modelo está repartido en dos sitios que no se ven entre sí:

- Motor `llm`: los `bindings` de `config/models.yaml`, leídos al arrancar
  (`build_registry` en `worker/main.py`). Cambiarlo es editar el YAML y reiniciar.
- Motor `claude`: el destino del CLI que guarda `/claude` en `backend.json`, junto a
  la sesión, y que el runner lee en cada `POST /run`. Solo cuenta con
  `REVIEW_ENGINE=claude`, y la página no lo dice.

Ninguna review guarda con qué modelo corrió.

Desde que existe el catálogo de diales
([ADR-0031](../../../adr/0031-configuracion-desde-el-panel.md)), el worker ya monta el
grafo de cada review con una foto de la configuración publicada
(`prepare_review` → `build_runtime(effective, …)` en `worker/main.py`). Motor y
modelo son los únicos valores de ese grafo que siguen fuera de esa foto.

Se quiere:

1. Elegir motor y modelo desde el panel, en la misma página y con el mismo ciclo
   que cualquier dial (guardar, historial, bloqueo por despliegue).
2. Que el cambio afecte a la **siguiente** review, no a la que está en curso ni a
   la que está en pausa.
3. Que el panel pinte cada review según el motor con el que corrió y diga con qué
   modelo.

## 2. No-objetivos

- **No se edita el catálogo de modelos desde el panel.** Los modelos y proveedores
  siguen en `config/models.yaml`; los del clúster que acepta el gateway, en
  `config/nan-gateway.yaml` y `CLUSTER_MODELS`. El panel elige entre lo que hay.
- **No se añaden roles.** Los nodos que se pueden configurar son los roles de
  `models_config.ROLES`; uno nuevo sigue entrando por el código y el YAML.
- **No se arranca `claude-runner` desde el panel.** El panel no recibe el socket de
  Docker. Lo levanta `make up` siempre ([037](../037-arranque-en-una-orden/spec.md));
  si no responde, el motor `claude` no se ofrece (D4).
- **No hay tercer motor** ni se generaliza el runner (ADR-0037 §1).
- **No se cambia el *gold set*.** Sigue midiendo el motor `llm` con los `bindings`
  del YAML, no con el dial.
- **No se migra una review de un motor ni de un modelo a otro.** Una review en
  pausa termina con los suyos.

## 3. Decisiones

| # | Decisión | Por qué |
|---|---|---|
| D1 | `review_engine` pasa a ser un `Dial` de la sección nueva «Motor», con valores `llm` y `claude` (`Literal`). `REVIEW_ENGINE` del entorno sigue siendo el valor inicial. | Reutiliza el almacén, el historial, el compare-and-swap y `PANEL_CONFIG_LOCK` de ADR-0031. El catálogo ya admite `Literal` (`panel_config._coerce`). |
| D2 | Motor y modelo se fijan en el hilo al empezar la review. Reanudar una pausa y **Reintentar** usan los del checkpoint, no los publicados. | Los dos grafos tienen estado y pausa distintos (`pause_kind=publication`, `silence_without_choice`, `discarded`). Reanudar un hilo de `claude` con el grafo `llm` lo rompería, y cambiar de modelo a mitad mezclaría hallazgos de dos modelos. Es la única excepción a «Reintentar vuelve a leer lo publicado» de ADR-0031. |
| D3 | El worker monta siempre los dos motores al arrancar: registro de modelos, cliente del runner y almacén de artefactos. Elige grafo por review. `CLAUDE_RUNNER_URL` y `CLAUDE_RUNNER_TOKEN` pasan a ser obligatorios en el worker, sea cual sea `REVIEW_ENGINE` (§4.3). | Hoy `run_worker` solo crea el runner con `REVIEW_ENGINE=claude`. Construirlo por job abriría clientes en cada review. Con 037 el runner está siempre levantado y el token interno se genera solo. |
| D4 | El worker anuncia en Redis qué motores puede montar y, por cada uno, qué modelos (D13). El panel solo ofrece lo que el worker anuncia y muestra lo demás deshabilitado con el motivo. | El panel no ve el entorno del worker, ni `config/models.yaml`, ni el token del runner. Sin esto, un operador podría elegir `claude` con el runner caído o un modelo que el worker no tiene, y las reviews fallarían. |
| D5 | Si una review empieza con un motor o un modelo que el worker no puede montar, el job falla de forma visible (DLQ con motivo). No cae a otro motor ni a otro modelo. | Una caída silenciosa publicaría una review que nadie pidió con ese motor o ese modelo. |
| D6 | Motor y modelos de cada review viajan en la foto (`dial_snapshot.engine` y `dial_snapshot.models`, rol → modelo ya resuelto) de los dos grafos, en Postgres, y se copian en sus metadatos (`ReviewMetaStore`, Redis, 30 días) para las listas. La ficha los lee del checkpoint y, si no están, de la meta; nunca de `Settings`. | Hoy `_claude_availability` (`web/review_detail.py`) y la ficha miran el proceso del `web`. Con dos motores y varios modelos conviviendo, eso pinta mal las reviews ajenas. |
| D7 | Un ADR nuevo sustituye el punto 4 de ADR-0028 y la consecuencia de ADR-0037 «la página `/claude` ofrece los dos destinos». ADR-0028 y ADR-0037 se marcan como parcialmente sustituidos. | ADR-0028 decidió que el motor se lee al arrancar; ADR-0037, que el destino del CLI se elige en `/claude`. Los dos cambian. |
| D8 | La elección es global: unos diales que valen para las reviews del CI y para las del panel. No hay selector por lanzamiento (Q1). | Es lo mínimo que cubre el caso. Un selector en «Lanzar review» se puede añadir encima sin cambiar nada de esto. |
| D9 | Un lanzamiento del panel lleva el motor en su `pipeline_id`: `panel` con `llm`, `panel-claude` con `claude` (Q2). El `web` lee el motor publicado al encolar y lo escribe en el `ReviewRequest` (`engine`). El worker lo usa para un hilo nuevo; un job del CI, sin él, usa el publicado. Los modelos se leen siempre al montar. *Enmienda 2026-12-04: los modelos no viajan en la petición.* | Así el mismo commit se puede revisar con los dos motores. Fijarlo al encolar evita que un cambio del dial entre el encolado y el desencolado deje un hilo `panel-claude` corriendo con `llm`. Los modelos no entran en el `pipeline_id` (Q4), y leerlos al montar deja que un job aparcado por falta de sesión corra con el modelo del clúster si el operador cambia a él. |
| D10 | El anuncio comprueba cada minuto el `GET /healthz` del runner (Q3), el health del gateway para los modelos del clúster y, para el modelo `claude` (Anthropic), si hay sesión (`GET /session`). Sin sesión, `claude` se puede elegir pero sale con aviso: sus reviews esperarán aparcadas como `session`. | Un runner o un gateway caídos no se ven sin preguntarles. Bloquear Anthropic por falta de sesión impediría elegirlo antes de pegar el token. |
| D11 | Con `llm` hay un dial de modelo por rol, en la sección «Motor»: `llm_model_correctness`, `llm_model_security`, `llm_model_arch` (las personas), `llm_model_verifier` (nodo `verify`) y `llm_model_fixer` (nodo `fix`). Con `claude`, un dial: `claude_model`. El formulario solo muestra los del motor elegido. | Cada nodo que llama a un modelo se elige por separado (Q6). Con diales por motor, cambiar de motor no deja modelos que el otro no tiene y cada motor conserva su elección. |
| D12 | Cada dial de rol vale «el del YAML» (vacío, el valor inicial), «sin modelo» o un modelo `kind: chat` del registro. «Sin modelo» hace lo mismo que un rol sin `binding` hoy: la persona no revisa, `verify` es paso directo y `fix` marca `NOT_VERIFIABLE`. Elegir modelo para un rol sin `binding` lo enciende. | Es la semántica que ya tienen los `bindings` (`llm_roles`, `build_verifier`, `build_fixer`). Así una persona apagada en el YAML, como `security` o `arch` hoy, se enciende desde el panel. |
| D13 | El verificador no puede usar el modelo de una persona encendida. Es la misma regla de 009 V2 que hoy aplica `models_config` al arrancar, comprobada sobre los modelos ya resueltos (dial o YAML). El `web` rechaza el guardado y el worker la vuelve a comprobar al empezar (D5). Tiene que quedar al menos una persona encendida. | Un verificador con el modelo del revisor haría de sello de goma. Una review sin personas no revisa nada. |
| D14 | `claude_model` vale `claude` (Anthropic, con la sesión) o un modelo de `CLUSTER_MODELS` (vía `nan-gateway`). Su valor inicial sale de `CLAUDE_UPSTREAM` y `CLAUDE_GATEWAY_MODEL`. El anuncio de D4 lista los modelos de cada motor con su estado: `llm`, los del registro y el `binding` del YAML de cada rol; `claude`, `claude` más los del clúster si el gateway responde. El `web` valida contra el anuncio al guardar y el worker vuelve a validar al empezar (D5). | El `web` no puede leer el YAML ni el entorno del worker. El anuncio ya existe para el motor; añadirle los modelos no abre otra vía. |
| D15 | El destino del CLI deja de elegirse en `/claude`. Se retiran `backend.json`, `GET`/`POST /api/claude/backend` y el selector de la página. El worker manda `model` en `POST /run`, como ya manda `max_turns` y `timeout_s`; el runner sin `model` usa `CLAUDE_UPSTREAM`. `/claude` se queda con la sesión. | Una sola fuente para el modelo, que además queda en la foto de la review (D6). Dos sitios que deciden el modelo fueron la causa de la confusión del 2026-12-03. |
| D16 | La ficha muestra el motor y el modelo de cada nodo: con `llm`, junto a cada paso que llama a un modelo; con `claude`, en el título, que deja de llamar «Claude» a lo que hizo deepseek. El cuadro de mando y el historial muestran el motor y los modelos distintos de la review. | Hoy no hay forma de saber desde el panel con qué modelo corrió una review. |
| D17 | Un `backend.json` que ya exista se ignora y se borra al arrancar el `web`. Las notas de la versión dicen que hay que volver a elegir el modelo en `/config` (Q5). | Solo hay un despliegue. Traducirlo a un override publicado es código que solo se ejecuta una vez. |

## 4. Diseño o contrato

### 4.1 Elección y vigencia

```mermaid
sequenceDiagram
    participant Op as Operador
    participant Web as web (/config)
    participant PG as panel_config
    participant W as worker
    participant R as Redis
    participant CR as claude-runner
    W->>R: reviews:worker:engines = {llm: {modelos}, claude: {modelos}}
    Op->>Web: abre /config
    Web->>R: lee motores y modelos disponibles
    Web-->>Op: Motor y modelos (lo no disponible, deshabilitado con motivo)
    Op->>Web: Guardar review_engine=llm, llm_model_correctness=qwen3.6
    Web->>PG: publica (compare-and-swap)
    W->>PG: siguiente job: prepare_review
    W->>W: motor y modelos del checkpoint si el hilo existe, si no los publicados
    W->>R: meta de la review: engine, models
    opt motor claude
        W->>CR: POST /run {model, max_turns, timeout_s}
    end
```

- Los selectores viven en `/config`, sección «Motor»: primero el motor y, debajo,
  los modelos de ese motor. Con `llm`, una fila por rol con el nombre del nodo
  (persona `correctness`, verificador, fixer…) y, al lado, el modelo del YAML para
  ese rol.
- `PANEL_CONFIG_LOCK` acepta cualquiera de esos diales.
- `/claude` muestra la sesión y, si el motor publicado no es `claude` o el modelo
  no es `claude`, dice que la sesión no se está usando.

### 4.2 Anuncio de motores y modelos (D4, D14)

- Clave `reviews:worker:engines`, escrita al arrancar y refrescada con el latido.
  Valor: por motor, `available`, `reason` si no lo está (`runner sin respuesta`) y
  la lista de modelos; por modelo, `available`, `reason` (`gateway sin respuesta`) y
  `warning` (`sin sesión de Claude`). Con TTL: si el worker muere, el panel lo
  muestra como desconocido.
- `llm` está disponible si el registro de modelos se construyó. Su entrada lleva los
  modelos `kind: chat` del registro y, por rol, su `binding` del YAML (o ninguno),
  para que el panel pinte «el del YAML» y aplique D13 sin leer el fichero.

### 4.3 Contrato de secretos

La condición `claude_engine` de `settings._FEATURES` deja de mirar `review_engine`:
el worker exige siempre `CLAUDE_RUNNER_URL` y `CLAUDE_RUNNER_TOKEN`, igual que
`claude-runner`. El token es interno y `make up` lo genera si falta
([037](../037-arranque-en-una-orden/spec.md) D5).

### 4.4 Contrato del runner (D15)

`POST /run` acepta `model` opcional: `claude` o uno de `CLUSTER_MODELS`. Otro valor
es `422`. Sin `model`, el destino es el de `CLAUDE_UPSTREAM` y
`CLAUDE_GATEWAY_MODEL`, como hoy sin `backend.json`. La jaula y las variables del
hijo salen del modelo recibido (`resolve_backend`), no de un fichero. `GET /session`
recibe el modelo (`?model=`, mismo valor y mismo defecto) y responde por ese
destino: la sesión para `claude`, el health del gateway para un modelo del clúster.

### 4.5 Panel

- Ficha (`GET /api/reviews/{review_key}`): `claude` deja de depender del proceso.
  Se añaden `engine` (`llm` | `claude`) y `models` (rol → modelo; con `claude`, un
  único rol `cli`), leídos como dice D6.
- Bandeja: no cambia. Ya elige la carta por el `pause_kind` de la solicitud
  (`web/bandeja.py`), que escribe el grafo de cada motor.
- Cuadro de mando e historial: una etiqueta con el motor y los modelos distintos de
  la review en cada fila.

## 5. Riesgos

| Riesgo | Mitigación |
|---|---|
| Una review anterior a 036, sin `engine` ni `models` en su foto ni en su meta | Motor: se asume el `REVIEW_ENGINE` del entorno, que es con el que corrió. Modelos: se muestra «—»; no se adivinan. |
| El operador cambia a `claude` y el runner cae después | D5: el job va a la DLQ con motivo. Los aparcamientos de hoy (`session`, `gateway`, `cluster-wait`…) no cambian. |
| Un modelo publicado desaparece del YAML o del gateway tras un despliegue | El anuncio lo marca no disponible y `/config` lo señala. Las reviews nuevas van a la DLQ con motivo (D5) hasta que se elija otro. |
| Un modelo del registro no aguanta el bucle de herramientas de un nodo (sin `json_mode`, contexto corto) | Es una elección del operador y la ficha dice qué modelo usó cada nodo. El *gold set* sigue fijando la referencia con el YAML. |
| Encender `security` o `arch` desde el panel multiplica el gasto por review | Comparten el presupuesto de la review (017): al agotarse, la review se degrada como hoy. |
| Mismo commit revisado con los dos motores | D9: son dos ejecuciones (`panel` y `panel-claude`) y el PR recibe dos resúmenes, como ya pasa con el CI y el panel sobre el mismo commit (ADR-0029). |
| Coste: el worker siempre construye el registro de modelos | Ya lo hace en `llm`. En un despliegue que arranca en `claude` se añade el sondeo de modelos al arranque. |

## 6. Criterios de hecho

- En `/config`, guardar `Motor = claude, Modelo = deepseek-v4-flash` hace que la
  siguiente review corra en `claude-runner` contra el gateway. Guardar `Motor = llm`
  con `correctness = qwen3.6`, `security = deepseek-v4-flash` y `verifier = gemma4`
  hace que corra el grafo de personas con esos modelos en esos nodos, con `security`
  encendida aunque el YAML no la tenga. Sin reiniciar nada.
- Guardar un verificador con el modelo de una persona encendida, o todas las
  personas «sin modelo», se rechaza con el motivo.
- Una review en pausa termina con su motor y sus modelos aunque se cambien los diales
  entre medias; **Reintentar** también los conserva.
- Con `claude-runner` parado, `claude` aparece deshabilitado con su motivo; con el
  gateway caído, sus modelos; sin sesión de Claude, el modelo `claude` aparece con
  aviso.
- La ficha, la bandeja, el cuadro de mando y el historial pintan cada review según
  su motor y dicen sus modelos, con reviews de los dos motores conviviendo.
- `/claude` ya no tiene selector de destino y `backend.json` no existe.
- `PANEL_CONFIG_LOCK=review_engine,claude_model` bloquea esos selectores.
- Tests en `tests/test_engines.py`, `tests/test_engines_worker.py`,
  `tests/test_web_engines.py`, `tests/test_worker.py`,
  `tests/test_claude_runner.py`, `tests/test_claude_backend.py`,
  `tests/test_web_review_detail.py` y el frontend (`ConfigPage`, `ReviewPage`,
  `ClaudePage`). *Enmienda 2026-12-04: los tests de motor viven en
  `test_engines*.py` y `test_web_engines.py`, no en `test_review_engine.py`.*
- Documentación: ADR nuevo (D7), ADR-0028 y ADR-0037 marcados, `CONTEXT.md`
  (**Motor** y **Modelo**: «elegidos en el panel, por rol con `llm`; cada review
  conserva los suyos»),
  `docs/operacion.md` §2 (filas de `REVIEW_ENGINE`, `CLAUDE_UPSTREAM` y
  `CLAUDE_GATEWAY_MODEL`), §3 (contrato de `CLAUDE_RUNNER_*` en el worker) y §5
  (`engine` y `models` en la ficha, `model` en `POST /run`, `/api/claude/backend`
  retirado), `docs/arquitectura.md` §3 y §5 (clave `reviews:worker:engines`,
  `backend.json` retirado), `docs/desarrollo.md` §3 (un rol nuevo aparece en el
  panel). `make ci` en verde.

## 7. Preguntas abiertas

Resueltas el 2026-12-03 con las propuestas de la spec:

- **Q1. ¿Elección global o en cada lanzamiento?** Global (D8).
- **Q2. ¿Un commit ya revisado se puede volver a revisar con el otro motor?** Sí:
  el `pipeline_id` del lanzamiento lleva el motor (D9).
- **Q3. ¿Comprobar la salud del runner en el anuncio?** Sí, configuración más
  `healthz` cada minuto (D10).

Resueltas el 2026-12-04:

- **Q4. ¿El modelo también va en el `pipeline_id`?** No. Revisar el mismo commit con
  otros modelos del mismo motor es «Olvidar» y volver a lanzar (D9).
- **Q5. ¿Qué pasa con la elección que ya está en `backend.json`?** Se ignora y se
  borra; el operador la repite en `/config` (D17).
- **Q6. ¿Qué modelo se elige con `llm`?** Uno por cada nodo que llama a un modelo:
  las tres personas, el verificador y el fixer (D11–D13).
