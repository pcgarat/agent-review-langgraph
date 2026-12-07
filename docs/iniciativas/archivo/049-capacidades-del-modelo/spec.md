Última modificación: 2026-12-07 | Creado: 2026-12-07

# Capacidades del modelo, respetadas por el adaptador

> **Estado:** implementada
>
> **Implementada:** 2026-12-07. El estimador único está en `agent_review/tokens.py`
> y el margen, en el dial `llm_context_safety_margin`. `OpenAiCompatibleLlm`
> recorta a `max_output_tokens`, comprueba la ventana y manda
> `output_budget_param`. La `0016` rellena los modelos de la siembra; el recorte
> queda en `LlmReply.capped_from` y en la tarjeta del paso. PR #79.
>
> **Aprobación 2026-12-07.** El plan y las tareas están en [plan.md](plan.md)
> y [todo.md](todo.md). La tabla de variables de entorno de `operacion.md` §2
> no cambia; la de diales sí, porque el margen es un dial y vive con los demás.

> **Enmienda de alcance (2026-12-07).** La spec aprobada el 2026-12-07 se
> parte en cuatro para que cada corte tenga un principio de verificación
> propio. Esta iniciativa se queda con lo que protege una llamada ya existente:
> el techo de salida, la ventana de contexto, el parámetro del presupuesto y el
> estimador. El catálogo externo pasa a
> [054](../../054-catalogo-de-capacidades/spec.md), la retirada de `bindings` a
> [055](../../055-un-solo-sitio-por-modelo/spec.md) y el formulario del registro a
> [056](../../056-registro-de-modelos-con-formulario/spec.md). Las decisiones que
> se fueron conservan su número de origen entre paréntesis. Al cambiar el
> contenido de una spec aprobada, el estado vuelve a `borrador`.

> **Revisión (2026-12-07).** Se cierran tres huecos que dejaba la primera
> redacción: `estimate_tokens` mide solo texto y el tope de salida se suma
> fuera (D3), `OpenAiCompatibleLlm` recibe las capacidades y el margen por
> constructor (D10), y el truncado con contenido parcial se decide después de
> la respuesta (D11). La tabla de criterios de hecho gana el test de coherencia
> entre «Restaurar valores» y la `0016`.

El registro de modelos (dial `models_registry`,
[ADR-0015](../../../adr/0015-registro-declarativo-de-modelos.md) y
[ADR-0046](../../../adr/0046-la-configuracion-de-despliegue-pasa-a-diales.md))
declara las capacidades de cada modelo porque el proveedor no las publica. Hoy
tiene cinco huecos, todos dentro de la llamada:

- `context_window` se declara en cada modelo y ningún código lo lee.
  `ModelRegistry._build` no lo pasa al adaptador.
- No hay techo de salida por modelo. Cada adaptador fija `max_tokens` en el
  código (4096 en revisor, verificador y bucle de herramientas; 2048 en el
  corrector) y `reasoning_min_max_tokens` lo sube sin mirar lo que el modelo
  admite.
- Algunos proveedores (los Qwen de nan) gastan el razonamiento fuera del
  presupuesto de respuesta, y no se puede declarar.
- **Hay tres copias del estimador de tokens**, las tres a 4 caracteres por
  token (`llm_reviewer`, `llm_fixer`, `tool_loop`). Una comprobación de ventana
  que use otro número deja dos cifras distintas para el mismo prompt: la que se
  reserva al presupuesto y la que se compara con la ventana.
- El recorte de `max_tokens` a un techo, si solo se aplica, **trunca respuestas
  en silencio**: la review empeora sin que nadie lo vea.

## Objetivo

1. El adaptador respeta el contexto y la salida máxima cuando el modelo los
   declara. Una petición que no cabe en la ventana declarada no sale del
   proceso. Una que pide más salida que `max_output_tokens` se recorta a ese
   techo, se envía y deja rastro. Sin `context_window` no hay comprobación de
   ventana.
2. Se puede declarar que el presupuesto de salida de un modelo incluye el
   razonamiento, y el adaptador manda el parámetro que corresponde.
3. Un solo estimador de tokens en todo el proceso, y un margen de ventana
   declarado como dial, no escondido en un ratio.
4. Un recorte de `max_tokens` deja rastro: qué se pidió, qué se mandó y por qué.
5. Los modelos de la siembra reciben su techo y su parámetro por una migración
   aditiva, sin editar la `0006`.

## No-objetivos

- **No se carga nada de un catálogo externo.** El puerto `ModelCatalog` y el
  adaptador de models.dev son la [054](../../054-catalogo-de-capacidades/spec.md).
  Aquí el registro publicado es la única fuente.
- **No hay formulario ni editor.** El escritorio sigue enseñando el registro
  en solo lectura hasta la
  [056](../../056-registro-de-modelos-con-formulario/spec.md). Hasta entonces, un
  modelo nuevo se publica con `POST /config` del panel web, y los de la siembra
  ya vienen rellenos por la migración nueva (D5).
- **No se retiran los `bindings`.** Es la
  [055](../../055-un-solo-sitio-por-modelo/spec.md); aquí el registro sigue
  declarando el modelo de cada rol.
- **No se consultan capacidades en cada review.** El registro publicado sigue
  siendo la única fuente: una review no cambia porque cambie un catálogo
  externo, y el *replay* del
  [ADR-0017](../../../adr/0017-replay-determinista-con-fingerprint.md) no depende
  de la red.
- **No se derivan del contexto los diales de tamaño** (`llm_batch_max_chars`,
  `llm_context_max_chars`, `verifier_max_context_bytes`,
  `review_tools_max_bytes`). Su valor lo fijan la latencia, el corte del
  stream y el coste, no la ventana (ver el comentario de `llm_batch_max_chars`
  en `settings.py`).
- **No se derivan `json_mode` ni `params`.**
- **No se adivina el ratio con un tokenizador.** `tiktoken` no es el
  tokenizador de nan: añadiría una dependencia y una mentira nueva. El ratio se
  **mide** (D9), no se importa.
- No entran precios ni coste por modelo.

## Decisiones

| | Decisión | Por qué |
|---|---|---|
| D1 | Las capacidades viven en el registro publicado. Ninguna se consulta al montar una review ni al llamar. | Lo publicado manda ([ADR-0045](../../../adr/0045-lo-publicado-manda-en-cada-tramo.md)), el *replay* sigue siendo determinista y una caída de un servicio externo no afecta a ninguna review. *(Origen: D1 de la 049 aprobada.)* |
| D2 | `ModelSpec` gana `max_output_tokens: int \| None`. El adaptador recorta el `max_tokens` efectivo, **incluido** el que sube `reasoning_min_max_tokens`, a ese techo. Publicar falla si `reasoning_min_max_tokens` supera `max_output_tokens`. | Un `max_tokens` por encima del máximo hoy depende de que el proveedor lo baje en silencio, y no todos lo hacen. El fallo al publicar sigue la línea del registro: lo roto no llega a una review. El recorte en el adaptador es defensa en profundidad para un `ModelSpec` construido sin pasar por la validación. *(Origen: D4.)* |
| D3 | **Un solo estimador y un margen declarado.** Se extrae `agent_review/tokens.py` con `CHARS_PER_TOKEN = 4` y `estimate_tokens(*parts)`; las tres copias se borran y todos los llamadores usan ese módulo. Antes del `POST`, el adaptador compara con la ventana `estimate_tokens(...) * (1 + llm_context_safety_margin) + max_tokens_efectivo`. El margen es un dial nuevo (`llm_context_safety_margin`, `0.10`), en «Presupuesto y lotes». Sin `context_window` declarado no hay comprobación. | Tener dos ratios para el mismo concepto es peor que cualquiera de los dos: el número del presupuesto (`reserve_tokens`) y el de la ventana deben ser el mismo. La prudencia va en un dial con nombre, que se ve, se ajusta y se pone a cero para diagnosticar; no en un 3 escondido en un adaptador. Se reutiliza la estimación que ya se calcula para el presupuesto: una cifra por llamada. El margen se aplica solo a la ventana, no al presupuesto: el primero es protección, el segundo es dinero. *(Sustituye a la D5 de origen, que fijaba 3 caracteres por token.)* |
| D4 | `ModelSpec` gana `output_budget_param: "max_tokens" \| "max_completion_tokens"`. Con `max_completion_tokens`, el adaptador manda ese parámetro en lugar de `max_tokens` y `max_output_tokens` es su techo. Sin declararlo, se envía `max_tokens`. | En los Qwen 3.8 de nan (en la siembra, `qwen3.8-flash`), `max_tokens` limita solo la respuesta visible y el razonamiento va aparte; el tope real del total es `max_completion_tokens`. Es un hecho de la API del proveedor, no una preferencia: se declara. *(Origen: D6.)* |
| D5 | **Una migración nueva y aditiva** (`0016`) añade `max_output_tokens` y `output_budget_param` a los modelos del `models_registry` publicado cuyo `api_model` está en la tabla de valores de fábrica, y solo donde la clave falta. No pisa un valor declarado ni toca otros modelos. Si el relleno deja de cargar un registro que antes cargaba, ese modelo se deja como estaba y se anota su nombre; el resto del documento sigue. Los valores van escritos en la migración, no leídos de `MODELS_REGISTRY_SEED`. La `0006` no se edita. | Una migración publicada no se edita ([desarrollo.md](../../../desarrollo.md) §4). Hoy `MODELS_REGISTRY_SEED` es a la vez la carga de la `0006` y el default de `_seed`; por eso «Restaurar valores» no sigue siendo esa constante, sino la siembra más la tabla de la `0016`, como `node_prompts` separa la fábrica de la semilla histórica. La migración aditiva da los campos a los despliegues nuevos y a los existentes sin reescribir lo que un operador cambió a mano. Cubre `output_budget_param`, que ningún botón puede rellenar. El salto atrás evita que un alias que ayer razonaba mande la review a la DLQ: el contrato de D2 y D6 se comprueba con el validador vivo, el mismo que usa «Restaurar valores». *(Origen: D11. Enmienda 2026-12-07.)* |
| D6 | Publicar falla, además de por D2, si un modelo declara `output_budget_param: max_completion_tokens`, su `reasoning_effort` efectivo (`defaults` del proveedor con `params` encima) es distinto de `none` y no declara `reasoning_min_max_tokens`. | Con `max_completion_tokens` el razonamiento sale del mismo tope que la respuesta: con los 4096 del revisor, un modelo que razona agota el presupuesto y devuelve `LlmTruncatedError`. Hoy no ocurre porque el proveedor de la siembra fija `reasoning_effort: none`; la regla evita que deje de ser verdad en silencio. *(Origen: D14.)* |
| D7 | **El preflight lanza `LlmContextWindowError(LlmError)`**, permanente, que nombra el modelo, el estimado, la ventana, el déficit y la palanca que lo arregla (`llm_batch_max_chars`, `llm_context_max_chars` o elegir un modelo con más ventana). No se llama al proveedor. El lote sale `failed` y la review sigue, como con cualquier error permanente de una llamada. | Un 400 del proveedor por contexto llega como error genérico, gasta una llamada y no dice qué hacer. Un error que nombra la palanca se resuelve sin leer código. *(Amplía la D5 de origen, que solo pedía nombrar modelo, estimación y ventana.)* |
| D8 | **El recorte deja rastro.** `LlmReply` gana `capped_from: int \| None`: el `max_tokens` que pidió el llamador cuando el techo lo recortó. Se graba y el *replay* lo devuelve. El adaptador escribe una línea de log por recorte con modelo, pedido, efectivo y techo. La ficha del paso muestra cuántas llamadas de ese paso se recortaron: la tarjeta resume el nodo, no una llamada. | «El adaptador lo respeta» no puede significar «el modelo contesta menos y la review empeora en silencio». Con los 4096 de hoy y 32 768 de `gemma4` no se recorta nada; el día que un modelo tenga menos salida que el presupuesto del adaptador, hay que verlo. |
| D9 | **Se mide el ratio, no se discute.** Cada llamada deja en el log el modelo, el estimado y el `prompt_tokens` real que ya llega en `usage` (`include_usage` está activo), con el cociente. Un informe de `tests/eval` resume la dispersión sobre el `pr_3`. Si la dispersión es alta, el paso siguiente es un ratio por proveedor en el registro, en otra iniciativa. | Convierte una corazonada en un dato y no cuesta una llamada extra: el `usage` ya viaja. Fija con evidencia si 4 es correcto para código y si el margen de D3 debe subir. |
| D10 | `OpenAiCompatibleLlm` gana `context_window`, `max_output_tokens`, `output_budget_param` y `safety_margin` en el `__init__`. `ModelRegistry._build` los lee de `ModelSpec` y de `settings.llm_context_safety_margin`. El preflight compara `estimated * (1 + safety_margin) + max_tokens_efectivo` contra `context_window`. | El adaptador tiene todo lo que necesita para el preflight; no lee de `Settings` ni de un objeto de configuración externo. El margen vive en `settings.py` como nuevo dial en «Presupuesto y lotes» (D3) y se lee desde `ModelRegistry._build`, no desde el adaptador. |
| D11 | Si `max_output_tokens` recorta, `LlmReply.capped_from` lleva el `max_tokens` pedido (D8). Tras la respuesta, `finish_reason == "length"` con `content: null` lanza `LlmTruncatedError` con el mismo `capped_from`; si hay `content`, el lote se parsea. Quien llama suma ese recorte aunque la respuesta no vuelva, y la grabación lo guarda en la entrada de error. | Con `max_tokens=4096` y `max_output_tokens=32768` no se recorta nada; el día que un modelo tenga menos salida que el presupuesto del adaptador, hay que decidir el comportamiento. Si hay contenido, el lote se procesa; si no, es un error de llamada (como la `LlmTruncatedError` actual). El rastro del recorte no espera al cuerpo de la respuesta: un corte vacío no construye `LlmReply`, así que el error es el único sitio donde cabe. *(Enmienda 2026-12-07.)* |

## Diseño

### Contrato del registro

```yaml
models:
  qwen3.8-flash:
    provider: nan
    kind: chat
    context_window: 1048576
    max_output_tokens: 131072          # nuevo (D2)
    output_budget_param: max_completion_tokens   # nuevo (D4)
    json_mode: null
    reasoning_min_max_tokens: null
    params: {}
```

`ModelsConfig` valida, para cada modelo, que `reasoning_min_max_tokens <=
max_output_tokens` si declara los dos (D2) y la regla de D6.
`ModelRegistry._build` pasa `context_window`, `max_output_tokens`,
`output_budget_param` y el margen `settings.llm_context_safety_margin` a
`OpenAiCompatibleLlm` (D10).

`llm_context_safety_margin` es un campo nuevo de `Settings` con su `Dial` en la
sección «Presupuesto y lotes» (D3). No se lee del entorno ni del `.env`
(039 D1): vive en Postgres como el resto de diales, y su valor de fábrica es
`0.10`. El panel lo enseña y se puede poner a `0` para diagnosticar.

### Adaptador

```mermaid
flowchart TD
  p[max_tokens pedido] --> r{reasoning_min_max_tokens?}
  r -->|sí, mayor| up[max_tokens realzado]
  r -->|no| same[sin cambio]
  up --> cap{max_output_tokens?}
  same --> cap
  cap -->|recorta| capped[max_tokens efectivo + capped_from]
  cap -->|no| eff[max_tokens efectivo]
  capped --> est["estimado × (1 + margen) + efectivo"]
  eff --> est
  est --> fits{cabe en context_window?}
  fits -->|no| err[LlmContextWindowError]
  fits -->|sí| post[POST con max_tokens o max_completion_tokens]
```

El orden es fijo: realce de `reasoning_min_max_tokens`, techo
`max_output_tokens`, comprobación de ventana, `POST`. El nombre del parámetro
con el que viaja el número lo decide `output_budget_param`.

La comprobación de ventana es el preflight (D7) y **no** se hace cuando el
modelo no declara `context_window`. Después de la respuesta, si
`finish_reason == "length"` y `content` es `null`, se lanza
`LlmTruncatedError` con el mismo `capped_from` del recorte; si hay contenido,
el lote se parsea. `capped_from` se marca en todo recorte de
`max_output_tokens`, con el valor pedido (D8), también cuando la respuesta
no llega a construirse.

El recorte no toca el *replay*
([ADR-0017](../../../adr/0017-replay-determinista-con-fingerprint.md)):
`ReplayLlm` y `RecordingLlm` (`tests/eval/harness.py`) calculan la huella con
el `max_tokens` que pide el llamador y sustituyen o envuelven el puerto, no el
adaptador HTTP. Por la misma razón, la comprobación de ventana no corre en el
*replay*: la prueban tests unitarios de `OpenAiCompatibleLlm`.

### Estimador único

`agent_review/tokens.py`:

```python
CHARS_PER_TOKEN = 4

def estimate_tokens(*parts: str) -> int: ...
```

Solo mide texto: la longitud de cada cadena, partida por `CHARS_PER_TOKEN`.
El presupuesto suma `max_tokens` como entero fuera de la función, igual que
hoy. El preflight queda en `estimate_tokens(texto) * (1 +
llm_context_safety_margin) + max_tokens_efectivo`.

Lo usan el presupuesto (`reserve_tokens`) y el preflight de D3. Las tres
copias de `_estimate_tokens` de los adaptadores desaparecen en el mismo
commit que su último llamador.

### Valores de fábrica (D5)

De la documentación de nan, consultada el 2026-12-07. Donde nan no publica la
salida máxima, se toma la de models.dev y se indica. Es la tabla que la
migración `0016` lleva escrita, por `api_model`.

| `api_model` | `max_output_tokens` | `output_budget_param` | Fuente de la salida |
|---|---|---|---|
| `deepseek-v4-flash` (también `deepseek-v4-flash-revisor`) | 393 216 | `max_tokens` | nan |
| `glm5.3` | 131 072 | `max_tokens` | models.dev |
| `glm5.3-flash` | 131 072 | `max_tokens` | nan |
| `qwen3.8-flash` | 131 072 | `max_completion_tokens` | nan |
| `mimo-v2.6-flash` | 131 072 | `max_tokens` | models.dev |
| `qwen3.6` | 65 536 | `max_tokens` | models.dev |
| `gemma4` | 32 768 | `max_tokens` | models.dev |

El valor de fábrica de `models_registry` («Restaurar valores») pasa a ser la
siembra de la `0006` con la transformación de la `0016` aplicada, igual que el
de `node_prompts` incorpora la `0015`. `MODELS_REGISTRY_SEED` no gana
`max_output_tokens` ni `output_budget_param`: la `0006` escribe esa constante
en caliente y la `0016` solo rellena la clave que falta. Los números de
restaurar valores son los de la tabla, no otros.

### Medición (D9)

Una línea por llamada, en el log estructurado que ya usa el worker:

```text
llm.tokens chars_por_token=4.0 modelo=deepseek-v4-flash estimado=4200 prompt_tokens=4187
```

`tests/eval` ya guarda `prompt_tokens` por llamada; el informe de la 006 gana
una fila con la mediana y la cola del cociente `caracteres/token` del `pr_3`.

## Riesgos

- **Hasta la 056 no hay formulario.** Un modelo nuevo se publica por
  `POST /config` del panel web. Los siete modelos de la siembra no necesitan
  nada: la `0016` les da el techo. La ficha del escritorio sigue en solo
  lectura y no enseña los dos campos nuevos hasta la 056.
- **`output_budget_param` cambia el nombre del parámetro** en modelos Qwen ya
  en uso. Si la API rechaza `max_completion_tokens` en un despliegue, el primer
  lote falla. La prueba real del 2026-12-07 con `qwen3.8-flash` quedó bien: nan
  aceptó `max_completion_tokens`.
- **El preflight puede rechazar una petición que cabría.** Por eso el margen
  es un dial y por eso el ratio se mide (D9). Con los modelos de nan (262 144
  tokens o más) y los diales actuales (unos 17 000 tokens por llamada) no
  salta; protege modelos pequeños o diales que crezcan.
- **El recorte puede empobrecer una review** sin que se note si los 4096 de un
  adaptador superan el techo de un modelo pequeño. Se ve en `capped_from` y en
  el log (D8); no se evita.
- **La migración toca un documento publicado.** Solo añade claves ausentes en
  modelos de la tabla; un despliegue que renombró o cambió un modelo conserva
  lo suyo. Se prueba con un registro modificado a mano.
- **Dos cifras distintas si alguien vuelve a escribir un estimador local.** El
  factor de 4 vive en un solo sitio; un test comprueba que ningún adaptador
  define su propio `_CHARS_PER_TOKEN`.

## Criterios de hecho

- Un modelo con `max_output_tokens` nunca recibe un `max_tokens` mayor; un
  test del adaptador lo comprueba también con `reasoning_min_max_tokens` por
  encima (D2, defensa en profundidad).
- Con `output_budget_param: max_completion_tokens`, la petición lleva ese
  parámetro y no `max_tokens`.
- Publicar un registro con `reasoning_min_max_tokens > max_output_tokens`
  responde 400 con el modelo y los dos valores.
- Publicar un modelo con `max_completion_tokens`, `reasoning_effort` efectivo
  distinto de `none` y sin `reasoning_min_max_tokens` responde 400 (D6).
- Una petición cuya estimación con margen supera `context_window` falla sin
  llamar al proveedor, con `LlmContextWindowError` que nombra modelo, estimado,
  ventana, déficit y palanca. Sin `context_window`, no hay comprobación.
- `llm_context_safety_margin` es un dial de «Presupuesto y lotes» y a `0` el
  preflight compara el estimado crudo. El adaptador lo recibe por su
  constructor (D10), no lo lee de `Settings`.
- Existe un solo `CHARS_PER_TOKEN` en el código y ningún adaptador define el
  suyo. `estimate_tokens` solo acepta cadenas. El presupuesto suma `max_tokens`
  como entero fuera de la función.
- Un recorte de `max_tokens` devuelve `LlmReply.capped_from` con el valor
  pedido, deja una línea de log con modelo, pedido, efectivo y techo, y
  sobrevive al *replay*. Con `finish_reason == "length"` y `content: null`
  lanza `LlmTruncatedError` con ese `capped_from`; quien llama lo cuenta y
  la grabación lo guarda. Con contenido, el lote se procesa (D11).
- Toda llamada deja la línea `llm.tokens` con el cociente caracteres/token.
- La migración `0016` añade `max_output_tokens` y `output_budget_param` a los
  modelos de la tabla donde faltan, no pisa un valor declarado y la `0006` no
  cambia. Si el relleno deja de cargar el registro, ese modelo se deja como
  estaba. «Restaurar valores» devuelve la siembra más la tabla, no la constante
  de la `0006` sola.
- **Test de coherencia fábrica/migración:** «Restaurar valores» de
  `models_registry` es la siembra de la `0006` con la tabla de la `0016`
  aplicada, y lleva `max_output_tokens` y `output_budget_param` con los mismos
  números que escribe la migración. `MODELS_REGISTRY_SEED` no gana esas claves.
- Las grabaciones del *gold set* se reproducen sin regrabar.
- `CONTEXT.md` (**Modelo**, **Registro de modelos**) y `docs/arquitectura.md`
  describen el techo de salida y la comprobación de ventana. La tabla de
  variables de entorno de `docs/operacion.md` §2 no cambia. La tabla de diales
  de esa sección gana `llm_context_safety_margin`.
- `make ci` en verde.

## Preguntas abiertas

Ninguna.
