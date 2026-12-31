Última modificación: 2026-12-31 | Creado: 2026-10-11

# Registro de decisiones (ADR)

Una decisión por fichero: contexto, decisión, consecuencias y alternativas
descartadas. Un ADR no se reescribe cuando cambia la decisión: se marca como
**Sustituido por ADR-NNNN** y se añade uno nuevo. El vocabulario está en
[`CONTEXT.md`](../../CONTEXT.md).

| # | Decisión | Estado |
|---|---|---|
| [0001](0001-langgraph-con-checkpointer-postgres.md) | LangGraph como motor, con checkpointer durable en Postgres | Aceptado |
| [0002](0002-contrato-de-ce-code-review-sin-su-runtime.md) | Copiar el contrato de hallazgos de `ce-code-review`, no invocar su runtime | Aceptado |
| [0003](0003-autonomia-como-politica-por-hallazgo.md) | La autonomía es una política por hallazgo con un techo global | Aceptado (techo y política del YAML, sustituidos por [ADR-0046](0046-la-configuracion-de-despliegue-pasa-a-diales.md)) |
| [0004](0004-ingesta-diferida-por-artefacto-del-ci.md) | La review se dispara por el artefacto del CI, no por el PR | Aceptado |
| [0005](0005-identidad-de-la-ejecucion.md) | Ejecución, hilo y marca de dedupe comparten identidad | Aceptado |
| [0006](0006-publicacion-inline-primero-resumen-al-final.md) | Inline primero, resumen con marca al final, sin compensación | Aceptado |
| [0007](0007-reintento-en-dos-capas.md) | Reintento en dos capas con clasificación propia de errores | Aceptado |
| [0008](0008-hitl-por-cli-y-http-con-cola-unica.md) | HITL por CLI/HTTP, cola única y reanudación en el worker | Aceptado |
| [0009](0009-la-proteccion-manda-sobre-la-aprobacion.md) | La protección de seguridad manda sobre la aprobación humana | Aceptado (sustituye a D3 de la spec de Fase 2) |
| [0010](0010-fix-entregado-como-sugerencia.md) | El fix se entrega como sugerencia; el agente no escribe en el repo | Aceptado |
| [0011](0011-sandbox-runner-aislado.md) | Verificación en un `sandbox-runner` aislado, rootless y con la imagen por digest | Aceptado |
| [0012](0012-vcs-tras-un-puerto.md) | El VCS vive tras un puerto; `twg` con cuenta de servicio y GitHub como alternativa | Aceptado |
| [0013](0013-secretos-por-entorno-fail-closed.md) | Secretos solo por entorno y arranque *fail-closed* en producción | Aceptado (la condición por interruptor, sustituida por [ADR-0046](0046-la-configuracion-de-despliegue-pasa-a-diales.md)) |
| [0014](0014-criterio-de-merge-entre-personas.md) | Criterio único de dedupe y fusión entre personas | Aceptado |
| [0015](0015-registro-declarativo-de-modelos.md) | Registro declarativo de modelos por rol, con el `LlmPort` negociando capacidades | Aceptado (el fichero y la vía `LLM_*`, sustituidos por [ADR-0046](0046-la-configuracion-de-despliegue-pasa-a-diales.md)) |
| [0016](0016-bot-de-teams-para-el-canal-de-decision.md) | Un bot de Teams es el canal de decisión, con un hilo por PR | Aceptado |
| [0017](0017-replay-determinista-con-fingerprint.md) | Un *gold set* versionado se mide en CI con respuestas grabadas y *fingerprint* | Aceptado |
| [0018](0018-workspace-de-lectura-en-el-runner.md) | El `sandbox-runner` también sirve lecturas del repo desde un clon *bare* | Aceptado |
| [0019](0019-presupuesto-de-tokens-por-review.md) | El presupuesto de tokens es un contador compartido por review, no un entero por llamada | Aceptado |
| [0020](0020-panel-como-servicio-aparte.md) | El panel es un servicio aparte: *read model* + comandos encolados | Aceptado (el *opt-in* por perfil, sustituido por [ADR-0041](0041-el-sistema-arranca-entero.md)) |
| [0021](0021-cascada-de-verificacion-del-hallazgo.md) | La verificación del hallazgo es una cascada barata→cara cuyo estado viaja en el contrato | Aceptado |
| [0022](0022-contrato-de-secretos-declarado.md) | El contrato de secretos se declara en el modelo, no en listas a mano | Aceptado |
| [0023](0023-razonamiento-por-streaming-y-stream-de-redis.md) | El razonamiento de los revisores se captura por *streaming* y viaja por un *stream* de Redis por review | Aceptado |
| [0024](0024-gate-de-severidad-en-la-politica.md) | La severidad publicada la decide un gate de política, no el modelo | Aceptado |
| [0025](0025-matcher-del-gold-set-mide-el-defecto.md) | El matcher del *gold set* mide el defecto (localización + fragmento discriminante), no la redacción | Aceptado |
| [0026](0026-contrato-de-lectura-con-tamano-real.md) | La lectura devuelve un value object con el tamaño real, no un `str` | Aceptado |
| [0027](0027-dialecto-portable-de-grep.md) | `grep` habla un dialecto portable y rechaza lo que cada motor lee distinto | Aceptado |
| [0028](0028-cli-claude-fuera-del-worker.md) | El CLI de Claude corre fuera del worker; el núcleo solo ve hallazgos ya validados | Aceptado (la consecuencia sobre `docker compose up` sin perfil, sustituida por [ADR-0041](0041-el-sistema-arranca-entero.md); §4, por [ADR-0042](0042-motor-y-modelo-por-review.md)) |
| [0029](0029-lanzamiento-desde-el-panel.md) | Una review se lanza desde el panel con la URL del pull request; el worker lee el commit | Aceptado |
| [0030](0030-bandeja-web-de-la-decision.md) | La bandeja del panel es la otra superficie de la misma pregunta; vale la primera respuesta | Aceptado |
| [0031](0031-configuracion-desde-el-panel.md) | Los diales de una review se publican desde el panel; el hilo fija la foto al empezar | Aceptado (documento de solo diferencias, por [ADR-0044](0044-los-diales-viven-en-la-base-de-datos.md); candado y foto fija, por [ADR-0045](0045-lo-publicado-manda-en-cada-tramo.md); techo del YAML y ficheros de `config/`, por [ADR-0046](0046-la-configuracion-de-despliegue-pasa-a-diales.md)) |
| [0032](0032-clonado-claude-con-el-token-de-vcs.md) | El checkout de Claude reutiliza el token de VCS; `CLAUDE_GIT_TOKEN` queda como override | Aceptado |
| [0033](0033-skill-fuera-del-nucleo.md) | La skill revisa fuera del núcleo; el sandbox cierra `Bash` y el techo no se reintenta | Aceptado |
| [0034](0034-olvidar-una-ejecucion.md) | Olvidar una ejecución borra el estado local; los comentarios del PR se quedan | Aceptado |
| [0035](0035-el-hijo-del-runner-no-es-root.md) | El subproceso `claude` corre con un uid sin privilegios; `/proc/1/environ` deja de ser un camino a los tokens | Aceptado |
| [0036](0036-el-stream-de-la-transcripcion-termina.md) | El SSE de la transcripción cierra siempre: `404` sin contenido, `finished_at` o inactividad | Aceptado |
| [0037](0037-la-skill-con-un-backend-ajeno.md) | La skill puede hablar con un gateway del clúster; la jaula deja de ser de un solo dominio en ese destino | Aceptado (punto 5 sustituido por [ADR-0038](0038-el-cluster-se-espera.md); el perfil `claude` del punto 2, por [ADR-0041](0041-el-sistema-arranca-entero.md); la elección del destino en `/claude`, por [ADR-0042](0042-motor-y-modelo-por-review.md)) |
| [0038](0038-el-cluster-se-espera.md) | Un 429 persistente del clúster y un gateway caído aparcan con su motivo y vuelven solos; no van a la DLQ | Aceptado |
| [0039](0039-secretos-versionados-con-sops.md) | Los secretos viven cifrados en el repo (`secrets/<entorno>.env` con SOPS + age); el CI verifica la clasificación sin la llave | Aceptado |
| [0040](0040-perfil-apparmor-del-runner.md) | `claude-runner` lleva un perfil AppArmor propio (`make apparmor`) en vez de `unconfined`: en Ubuntu, el perfil `bwrap` del host quitaba las capacidades al sandbox | Aceptado (el `sudo`, sustituido por [ADR-0057](0057-apparmor-sin-sudo.md)) |
| [0041](0041-el-sistema-arranca-entero.md) | Compose sin perfiles y `make up` como única orden de arranque; cada secreto declara su origen, los internos se generan y los de terceros se prueban y se piden; la sesión de Claude vale hasta que su token falla | Aceptado (el arranque de todo el Compose, por [ADR-0056](0056-el-escritorio-arranca-el-resto.md)) |
| [0042](0042-motor-y-modelo-por-review.md) | El motor y el modelo de cada rol son diales del panel; cada review fija los suyos al empezar y el worker anuncia lo que puede montar | Aceptado |
| [0043](0043-canal-de-teams-fijado.md) | `TEAMS_CHANNEL_ID` fija el canal de decisión; vacío, sigue ganando la primera captura de un canal de equipo | Aceptado |
| [0044](0044-los-diales-viven-en-la-base-de-datos.md) | Los diales no se leen del entorno: Postgres guarda el documento completo y una migración numerada lo siembra; «Restaurar» vuelve a lo publicado y hay «Valor de fábrica» | Aceptado |
| [0045](0045-lo-publicado-manda-en-cada-tramo.md) | Sin `PANEL_CONFIG_LOCK`; cada tramo de una review monta lo publicado, salvo motor y modelos del hilo; se retira `repin_dials` | Aceptado |
| [0046](0046-la-configuracion-de-despliegue-pasa-a-diales.md) | `max_autonomy`, la política, el registro de modelos, el perfil del repo y los ajustes de «Operación» (interruptores incluidos) son diales; se retiran los YAML de `config/` y la vía `LLM_*` | Aceptado |
| [0047](0047-instrucciones-por-nodo.md) | El sistema y el prefijo del prompt de cada rol se publican desde el panel; el código añade el payload, el protocolo de herramientas y la guarda del CLI | Aceptado (en las personas, el dial es la guía, por [ADR-0065](0065-la-hoja-por-capas.md); en `depth`, `intent` y `select`, también, por [ADR-0080](0080-guias-del-orquestador-en-el-repo.md)) |
| [0048](0048-personas-de-ce-code-review.md) | Las personas de `ce-code-review` entran en el fan-out de `reviewer`; «Restaurar valores» vuelve al texto que siembra la migración | Aceptado |
| [0049](0049-lo-publicado-no-redirige-un-secreto.md) | Una clave publicada no elige el destino de un secreto ajeno, y un POST no borra diales que el formulario no envía | Aceptado |
| [0050](0050-la-ficha-edita-la-persona.md) | La ficha edita el documento de la persona; el sistema y el prompt que recibe el modelo no cambian | Sustituido por [ADR-0065](0065-la-hoja-por-capas.md) |
| [0051](0051-el-panel-no-monta-el-socket.md) | El estado de los contenedores lo lee un proceso aparte; el panel no monta el socket de Docker | Aceptado (el punto 4, acotado por [ADR-0052](0052-reinicio-de-un-servicio.md)) |
| [0052](0052-reinicio-de-un-servicio.md) | Servidores reinicia solo una lista blanca de servicios; lo hace `stack-status`, no el panel | Aceptado |
| [0053](0053-usuarios-del-panel.md) | La entrada del panel es una cuenta; la cookie es un id de sesión, no un secreto | Aceptado |
| [0054](0054-el-token-de-twg-se-sustituye-en-caliente.md) | La sesión de Claude y `TWG_BBC_TOKEN` se rotan desde el escritorio; el de twg vive en un fichero que el proceso relee y no entra en Postgres | Aceptado |
| [0055](0055-la-ficha-edita-la-lente.md) | En las personas, la ficha edita la lente (`lens`) y la lente viaja en el sistema; el markdown de la skill queda en la ayuda, de solo lectura | Sustituido por [ADR-0065](0065-la-hoja-por-capas.md) |
| [0056](0056-el-escritorio-arranca-el-resto.md) | `make up` levanta el escritorio; el perfil `stack` se arranca desde él y sus secretos viven en un fichero, no en Postgres | Aceptado |
| [0057](0057-apparmor-sin-sudo.md) | El perfil AppArmor de `claude-runner` se instala y se carga desde un contenedor con solo `MAC_ADMIN`; `make up` no pide sudo | Aceptado |
| [0058](0058-log-del-arranque.md) | El arranque del perfil `stack` deja en `stack-status` un log redactado de cada paso que el operador ve en el escritorio | Aceptado |
| [0059](0059-reinicio-pendiente-calculado.md) | El servidor calcula qué servicio hay que reiniciar o recrear tras publicar un dial de arranque o guardar `data/stack.env` | Aceptado |
| [0060](0060-log-de-cada-contenedor.md) | Cada contenedor de la lista blanca deja leer su log desde Servidores, redactado y solo para el operador | Aceptado |
| [0061](0061-un-solo-sitio-por-modelo.md) | El modelo de cada rol vive solo en el dial `llm_model_<rol>`; el registro ya no tiene `bindings` | Aceptado |
| [0062](0062-ficha-de-la-review.md) | La ficha de una review enseña la ejecución; el gasto es por nodo y el grafo es el del arranque | Aceptado (la lista de herramientas del nodo, enmendada por [ADR-0063](0063-acceso-del-nodo.md); el cuadrado por persona, por [ADR-0067](0067-revisores-en-linea.md)) |
| [0063](0063-acceso-del-nodo.md) | El nodo elegido enseña sus herramientas y si tenía el sandbox; Nodos enseña el mismo acceso | Aceptado |
| [0064](0064-goldset-en-el-escritorio.md) | El gold set se lanza desde el escritorio como reviews del motor `llm`; no publica y el techo es `report` | Aceptado (el recall del lanzamiento, enmendado por [0071](0071-corridas-del-gold-set.md); el punto 4, por [0078](0078-el-gold-set-se-opera-desde-el-escritorio.md)) |
| [0065](0065-la-hoja-por-capas.md) | La persona recibe la hoja de la skill por capas; la ficha edita solo la guía | Sustituido por [ADR-0076](0076-lo-comun-primero-y-la-guia-al-final.md) |
| [0066](0066-gold-set-sintetico.md) | El gold set es sintético, estratificado por tamaño y dificultad, y no congela una medida | Aceptado |
| [0067](0067-revisores-en-linea.md) | Cada persona del revisor es un cuadrado en fila, con sus cifras y su razonamiento | Aceptado |
| [0068](0068-orquestador-en-el-grafo-llm.md) | Un dial enciende el orquestador; `select` propone y la puerta y el filtro deciden | Aceptado |
| [0069](0069-el-fichero-que-el-diff-no-toca.md) | El gold set distingue `ajeno`: el otro dato está en un fichero que el diff no toca | Aceptado |
| [0070](0070-el-defecto-anclado-es-hallazgo.md) | Un defecto anclado (fichero, línea y resultado incorrecto) es un hallazgo; `residual_risks` no lo sustituye | Aceptado |
| [0071](0071-corridas-del-gold-set.md) | Una medición del gold set es una corrida: foto, matcher y conclusión, en Postgres | Aceptado |
| [0072](0072-lienzo-por-capas.md) | El lienzo coloca el grafo por capas: el orden se lee de arriba abajo y un atajo no cruza las cajas | Aceptado |
| [0073](0073-el-defecto-anclado-y-el-supuesto.md) | Extiende el 0070: el defecto cuyas líneas muestran el resultado se emite; el que solo existe al suponer código ausente va a la nota. `context_scope` lo calcula el merge | Aceptado |
| [0074](0074-el-gate-deja-en-hold-lo-que-no-se-pudo-verificar.md) | Extiende el 0024: `on_unverified: hold` esconde lo que el verificador no confirmó leyendo; `degrade_to: step` baja un escalón. Lo que no pudo leer se publica degradado | Aceptado |
| [0075](0075-trazas-por-contexto-sin-puerto-propio.md) | Trazas en LangSmith por contexto y por dial, sin puerto propio: solo `tracing.py` importa el SDK, las fronteras pasan por `boundary_run` y la traza nunca tumba una review | Aceptado |
| [0076](0076-lo-comun-primero-y-la-guia-al-final.md) | La hoja por capas abre con lo común a todas las personas y acaba con la guía, en el mensaje de usuario | Aceptado |
| [0077](0077-el-resumen-publica-un-cupo.md) | Extiende el 0006: el resumen publica como máximo ocho bloques que no son P0, ordenados por veredicto y severidad, y deja las notas de las personas en el estado | Aceptado |
| [0078](0078-el-gold-set-se-opera-desde-el-escritorio.md) | Enmienda el punto 4 del 0064: `make eval` y el escritorio corren el mismo `run_eval()`. La medida va por `reviews:evals` y `eval-worker`, gastar pide `confirm` en la API y lo que se graba desde el escritorio es una candidata en Postgres hasta hacerla oficial | Aceptado |
| [0079](0079-la-puerta-acota-el-roster.md) | Con orquestador, la puerta acota el roster: lo que `select` propone fuera de ella no se despacha (salvo `correctness`, `previous_comments` y `learnings`), queda en `roster_rejected`, y `llm_peers` cuenta las que corren. Matiza el 0068 | Aceptado |
| [0080](0080-guias-del-orquestador-en-el-repo.md) | Las guías de `depth`, `intent` y `select` son documentos de fábrica del repo y entran en `node_prompts`; `build_graph` las recibe y la copia de la skill no se toca | Aceptado |
| [0081](0081-barrido-y-examen-del-grafo.md) | Extiende el 0071: grabación completa, barrido sin coste sobre esa grabación y un examen por nodo con el ruido de *k* pasadas | Aceptado |
| [0082](0082-hacer-oficial-desde-el-escritorio.md) | Enmienda el punto 4 del 0078: hacer oficial desde el escritorio escribe el `recorded*.json` y commitea ese fichero; el push de la rama es otro botón, con el agente SSH | Aceptado |
| [0083](0083-un-repetido-no-es-un-falso.md) | Complementa el 0025: un hallazgo que repite un defecto ya encontrado se cuenta aparte, ni acierto ni falso, y dos medidas con criterios distintos no se comparan | Aceptado |
| [0084](0084-el-analista-en-su-contenedor.md) | El analista corre con `Bash`, escritura y red en su contenedor; una pasarela pone la clave y corta en el tope, otro proceso sube la rama y otro la juzga | Aceptado |
| [0085](0085-modelos-por-nodo.md) | Asigna el modelo de cada rol según el trabajo: `qwen4-max` en las personas de razonamiento, flash en las de checklist y el orquestador, y `glm5.4` en el verificador; la `0033` declara esos modelos en el registro publicado y cambia los diales que aún traen el de fábrica anterior | Sustituido por [ADR-0087](0087-modelos-baratos-en-todos-los-roles.md) |
| [0086](0086-solo-se-hace-oficial-lo-medible.md) | Precisa el 0078 y el 0082: solo se hace oficial una grabación que se puede medir. `promote()` reproduce antes de escribir, `web` mide en la petición sin guardar corrida, la ficha dice si se puede medir y el CI reproduce todas las oficiales | Aceptado |
| [0087](0087-modelos-baratos-en-todos-los-roles.md) | Vuelve a los modelos baratos: `deepseek-v4-flash` en todas las personas y `glm5.3-flash` en el verificador y el orquestador; los caros cuestan diez veces más y no encuentran más en el gold set | Aceptado |
| [0088](0088-la-fabrica-verifica-p2-y-retiene.md) | Cambia la fábrica del 0074: el gate exige veredicto también a los P2 y retiene (`hold`) lo que el verificador no confirma leyendo; la `0035` lo lleva a las bases que sigan con lo sembrado | Aceptado |
| [0089](0089-el-tope-cuenta-sitios.md) | Extiende el 0074: `verifier_max_findings` cuenta sitios del código y no hallazgos, y con `hold` un confirmado con citas servidas y sin escenario completo se publica degradado | Aceptado |
| [0090](0090-un-veredicto-por-defecto.md) | Amplía el 0014: el verificador juzga cada sitio en una llamada, da un veredicto por defecto y `verify` funde los hallazgos del mismo defecto | Aceptado |
| [0091](0091-verdad-y-consecuencia.md) | Amplía el 0074 y precisa el 0089 y el 0090: un confirmado dice qué consecuencia tiene (`impact`), solo un fallo llega al PR y una cita sin línea se completa buscando su texto | Aceptado |
| [0092](0092-un-agrupador-junto-a-la-cercania.md) | Amplía el 0089 y el 0090: un modelo propone los repetidos lejanos o de otro fichero, se suman a los cercanos y el verificador decide | Aceptado |
| [0093](0093-el-verificador-ve-el-cambio-entero.md) | Amplía el 0091 y precisa el 0088: un fichero que el PR cambia se lee con su diff, una cita que no prueba se devuelve una vez y lo grave sin decidir se publica un escalón abajo | Aceptado |
| [0094](0094-l0-ancla-y-no-descarta.md) | Precisa el 0021 y amplía el 0074: L0 ancla a la línea citada y no descarta; lo que queda sin ancla se decide después de la unión y solo se publica si el verificador lo confirma | Aceptado |
| [0095](0095-una-union-grande-se-parte-por-grupos.md) | Precisa el 0092: una unión de más de quince hallazgos se parte por los grupos del agrupador en vez de deshacerse | Aceptado |
| [0096](0096-la-profundidad-tiene-un-suelo-en-codigo.md) | Matiza el 0068: un cambio con 200 líneas de código, una migración o un fichero que no se puede contar es `full` sin preguntar al modelo, y uno de CI no puede ser `lite` | Aceptado |
| [0097](0097-un-fallo-dice-quien-da-la-entrada.md) | Amplía el 0091 y precisa el 0088 y el 0090: un fallo confirmado dice quién da la entrada que lo provoca, y si la supone el verificador no se publica; los `P3` también se verifican | Aceptado |
| [0098](0098-un-tema-protegido-es-una-palabra-entera.md) | Precisa el 0009 y el 0091: el tema protegido que se deduce del texto casa por palabra entera y no mira rutas | Aceptado |

Las especificaciones de fase ([`diseno-agente-code-review`](../iniciativas/archivo/001-diseno-base/spec.md),
[`fase2-hitl`](../iniciativas/archivo/002-fase2-hitl/spec.md), [`fase3-fix-verificacion`](../iniciativas/archivo/003-fase3-fix-verificacion/spec.md))
conservan el razonamiento completo. Estos ADR son el resumen normativo.
