# ADR-0075 — Trazas en LangSmith por contexto, sin puerto propio

- **Estado:** Aceptado
- **Fecha:** 2026-12-21

## Contexto

El escritorio cuenta qué nodos corrieron y cuánto gastó cada uno, pero no guarda
el prompt, la respuesta, los tokens ni la latencia de cada llamada al modelo. Sin
eso no se puede explicar un falso positivo ni ver qué turno del bucle de
herramientas se comió el presupuesto (deuda D14 de
[`arquitectura.md`](../arquitectura.md) §7).

La [018](https://github.com/pcgarat/agent-review-langgraph/blob/130c25475ac3638fb5e6255f6d87f58694b797a8/docs/iniciativas/018-trazas-de-la-review/spec.md)
proponía Langfuse v3 self-hosted detrás de un `TracingPort`, con cuatro servicios
más en el compose. Se retiró el 2026-12-06. La
[079](../iniciativas/archivo/079-trazas-en-langsmith/spec.md) lo resuelve con LangSmith
gestionado, en la región UE y en el plan gratuito.

## Decisión

- **Sin puerto propio.** LangGraph emite un *run* por nodo a LangSmith sin tocar
  el grafo, y el SDK se activa por contexto. Un `TracingPort` envolvería otro
  puerto. `agent_review/tracing.py` es el único módulo que importa `langsmith`:
  cliente, activación, redacción y la puerta de las fronteras.
- **Por contexto y por dial, no por entorno.** El worker abre
  `tracing.job_context` alrededor de `process_request` con los diales del job
  (`langsmith_enabled`, `langsmith_project`, `langsmith_endpoint`,
  `langsmith_payloads`). Con el dial apagado, el contexto es
  `tracing_context(enabled=False)`, que manda sobre un `LANGSMITH_TRACING=true`
  heredado. Un cambio de dial se aplica al siguiente job, sin reiniciar.
- **Las fronteras que LangGraph no ve** pasan por `tracing.boundary_run`: el
  modelo (`TracedLlm`, con el que `ModelRegistry._build` envuelve siempre cada
  puerto), cada lectura del bucle de herramientas y la llamada al
  `claude-runner`. Ninguna lanza por la traza, y todas relanzan tal cual el error
  de la llamada.
- **La traza nunca tumba una review.** El SDK envía por lotes en un hilo de fondo.
  Hay un cliente por par (endpoint, clave), reutilizado entre jobs, y un `flush`
  con tope al terminar cada job y al apagarse.
- **Redacción antes de enviar.** El anonimizador del cliente tapa los secretos
  del contrato ([ADR-0022](0022-contrato-de-secretos-declarado.md)) y los
  patrones de credenciales. Recorta el estado grande del grafo a tamaño y huella:
  el diff, los ficheros de contexto, el `repr` de un `Send` y cualquier texto de
  más de 256 KiB. El prompt y la respuesta del modelo pasan enteros. Con
  `langsmith_payloads = metadatos` no salen entradas ni salidas: quedan el árbol,
  los tiempos y los tokens.
- **El hilo de LangSmith es el del checkpointer con `~` en vez de `/`.** Agrupa
  la primera pasada y sus reanudaciones. La interfaz de LangSmith no abre un hilo
  con `/`, y toda `review_key` empieza por `owner/repo`. El checkpointer conserva
  su hilo.
- **Clave de solo escritura** («Tracing Only»). La ficha compone el enlace al
  hilo con el dial `langsmith_project_url`, porque la clave no puede pedir los
  UUID a la API.

## Consecuencias

- El diff y los prompts salen de la infraestructura del despliegue y LangSmith
  los guarda durante la retención. Se aceptó en la Q1 de la 079: región UE, dial
  apagado de fábrica, redacción y modo `metadatos` si hiciera falta.
- Cambiar de plataforma toca solo `tracing.py`. LangGraph seguiría emitiendo a
  LangSmith por su cuenta, así que otra plataforma pasaría por OpenTelemetry.
- Con el plan gratuito y sin método de pago, pasado el cupo de 5.000 trazas al
  mes LangSmith las rechaza y la review sigue sin ellas. Las corridas del gold
  set llevan la etiqueta `goldset` para medir cuánto gastan.
- No se ve el interior del CLI de Claude (motor `claude`): solo la llamada al
  runner, con su duración. Tampoco el `fix-worker` ni el `sandbox-runner`.
- La pasada degradada (`:partial`) es otro hilo de LangSmith. Las dos pasadas se
  encuentran por `review_key` en los metadatos.

## Alternativas descartadas

- **Langfuse v3 self-hosted** (018). Cuatro servicios más en el compose
  (Postgres, ClickHouse, Redis y MinIO) y una operación que no compensa con un
  solo repositorio.
- **Un `TracingPort` propio.** Envolvería el sistema de *callbacks* de LangGraph y
  obligaría a instrumentar cada nodo a mano.
- **Activar por `LANGSMITH_TRACING` en el entorno.** Se lee al arrancar y
  obligaría a reiniciar el worker. Contradice que la configuración viva en la base
  ([ADR-0044](0044-los-diales-viven-en-la-base-de-datos.md)).
- **`@traceable` en cada frontera.** No podía nombrar el *run* de una lectura con
  su herramienta, y repartía `langsmith` por varios módulos.
- **El mismo hilo que el checkpointer, con `/`.** LangSmith lo lista pero no lo
  abre.
