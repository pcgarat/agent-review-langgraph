Última modificación: 2026-12-07 | Creado: 2026-12-07

# Plan: capacidades del modelo, respetadas por el adaptador

El *qué y por qué* vive en [`spec.md`](spec.md); las tareas, en [`todo.md`](todo.md).

## Overview

Cuatro cortes, en este orden: el estimador y el dial del margen, el contrato
del registro con el adaptador que lo cumple, la migración `0016` con el valor
de fábrica, y el rastro (respuesta, *replay* y ficha). El catálogo, los
`bindings` y el formulario no se tocan: son la 054, la 055 y la 056.

`0016` es de esta iniciativa, `0017` queda para la 055 y `0018` para la 042.
No se reutilizan.

Cada corte deja sus tests. `CONTEXT.md` y `docs/arquitectura.md` se actualizan
cuando el comportamiento ya está en el código, no antes.

## Decisiones de implementación

- **El estimador mide texto.** `agent_review/tokens.py` exporta
  `CHARS_PER_TOKEN = 4` y `estimate_tokens(*parts: str) -> int`, la suma de
  `len(part) // 4`. No acepta enteros. El presupuesto sigue sumando
  `max_tokens` fuera, como hoy hacen el revisor, el corrector y el bucle. Las
  tres copias `_CHARS_PER_TOKEN` / `_estimate_tokens` se borran en el mismo
  corte que su último llamador.

- **El margen no entra en el adaptador por `Settings`.** El dial
  `llm_context_safety_margin` (`0.10`, «Presupuesto y lotes») lo lee
  `ModelRegistry._build` y lo pasa al constructor, junto con `context_window`,
  `max_output_tokens` y `output_budget_param`. No va a `.env` ni a
  `.env.example`. La tabla de variables de entorno de `operacion.md` §2 no
  cambia; la tabla de diales de esa sección gana la fila.

- **Un solo sitio calcula el tope efectivo.** En `OpenAiCompatibleLlm`, el
  orden es el de la spec: realce de `reasoning_min_max_tokens`, techo
  `max_output_tokens`, comprobación de ventana, `POST`. `capped_from` es el
  `max_tokens` pedido cuando el techo recortó, y se fija ahí, antes de la
  respuesta. Si el parámetro es `max_completion_tokens`, el payload lleva esa
  clave y no `max_tokens`. El bucle que copia `defaults` no puede volver a
  meter `max_tokens`: si lo hace, el proveedor recibe los dos nombres.

- **La ventana no llama.** Si hay `context_window`, se compara
  `estimate_tokens(system, prompt) * (1 + margen) + tope_efectivo`. Si no cabe,
  `LlmContextWindowError` (permanente, subclase de `LlmError`) y no hay `POST`.
  El lote sale `failed` por el camino que ya tiene un error permanente de
  llamada; no se añade otro. Sin `context_window`, no hay comprobación. Con el
  margen a `0`, se compara el estimado crudo.

- **La línea del cociente solo existe si hubo respuesta.** `llm.tokens` lleva
  modelo, estimado, `prompt_tokens` y `chars_por_token` (caracteres del prompt
  partido por `prompt_tokens`). Un rechazo de ventana no tiene `usage` y no
  escribe esa línea. El recorte escribe otra, `llm.output_capped`, con modelo,
  pedido, efectivo y techo.

- **`content: null` ya es el caso de hoy.** El adaptador trata
  `finish_reason == "length"` con texto vacío como `LlmTruncatedError`. Se
  mantiene, y el error lleva `capped_from` cuando el techo recortó: no hay
  `LlmReply` que lo transporte. Quien llama lo suma igual, y la grabación lo
  guarda en la entrada de error. Si hay texto, se devuelve `LlmReply` con
  `capped_from` y el lote se parsea. No se amplía el error a un `content`
  que sea cadena vacía distinta de la que ya se mira con `not text.strip()`.

- **La siembra histórica no gana las claves.** `MODELS_REGISTRY_SEED` sigue
  como la carga de la `0006`. «Restaurar valores» deja de ser esa constante:
  una función, el mismo patrón que `node_prompts.factory_document`, copia la
  siembra y aplica la tabla de la `0016`. La migración lleva los números
  escritos, casa por `api_model` (o la clave, si no hay `api_model`) y solo
  rellena la clave que falta. El revisor `deepseek-v4-flash-revisor` casa por
  su `api_model` y recibe `max_tokens`, no `max_completion_tokens`. Con el
  `reasoning_effort: none` del proveedor, la `0016` no dispara la regla de
  publicar de D6. Si el relleno tumba un registro que antes cargaba, ese
  modelo se deja como estaba y se anota su nombre: la comprobación es el
  validador vivo, no una copia de sus reglas.

- **La ficha no reutiliza las cifras de la 034.** Esas claves (`returned`,
  `contract`, `l0`, `kept`) significan hallazgos y, en el revisor del motor
  `llm`, el resumen es `null` a propósito. Un `capped` metido ahí haría decir
  «la skill no devolvió hallazgos». El recuento viaja como `tokens_spent`: el
  resultado de quien llamó suma las respuestas con `capped_from`, el nodo lo
  escribe solo si es mayor que cero, y la tarjeta lo pinta solo entonces. Cero
  deja el texto de hoy. El revisor de Claude no lo escribe.

- **El *replay* no pasa por el adaptador HTTP.** La huella sigue siendo el
  `max_tokens` que pide el llamador. `capped_from` se graba si no es `None` y
  el *replay* lo devuelve si la entrada lo trae. Una grabación vieja no tiene
  la clave y sale `None`. El *gold set* no se regraba.

## Orden y dependencias

```mermaid
flowchart TD
  est[estimador y dial] --> contrato[contrato del registro]
  contrato --> adaptador[adaptador y tests]
  contrato --> migracion[migración 0016 y fábrica]
  adaptador --> rastro[respuesta, replay y ficha]
  migracion --> docs[documentos vivos]
  rastro --> docs
```

El estimador y el dial no dependen entre sí. El adaptador necesita los dos y
el contrato. La migración necesita el contrato, no el adaptador. El rastro
necesita la respuesta que el adaptador ya marca.

## Checkpoints

- **C1**, tras el estimador y el dial. Un llamador que pase el tope como
  entero no cabe en la firma. El dial está en los dos catálogos y en la tabla
  de diales.
- **C2**, tras el adaptador. Un techo menor que el realce no sale en el
  `POST`. Una ventana que no cabe no abre HTTP. `max_completion_tokens` viaja
  solo.
- **C3**, tras la migración. Una base nueva y una que ya tenía el registro
  reciben los mismos números. Una clave escrita a mano no se pisa. La `0006`
  no cambia de bytes.
- **C4**, tras el rastro y los documentos. El *gold set* reproduce sin
  regrabar. La tarjeta del motor `llm` dice el recuento solo cuando hubo
  recorte. `make ci` y `make docs-check` en verde.

## Riesgos

- **`max_completion_tokens` puede rechazarlo un despliegue.** El test del
  adaptador solo prueba el payload. La prueba real con `qwen3.8-flash` quedó
  bien el 2026-12-07 (CM11).
- **El preflight puede rechazar una petición que cabría.** El margen es el
  dial y se puede poner a `0`. Con los modelos de la siembra y los diales de
  hoy no salta.
- **La ficha y el estado.** El recuento es un canal nuevo, el mismo patrón que
  `tokens_spent`. Si se cuelga del resumen de hallazgos, la tarjeta de Claude
  miente. El corte C4 lo mira.
- **Dos migraciones con el mismo número.** `0016` es esta. Si otra iniciativa
  la toma, las dos fallan al aplicar.
