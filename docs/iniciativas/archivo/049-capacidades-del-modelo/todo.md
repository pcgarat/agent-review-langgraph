Última modificación: 2026-12-07 | Creado: 2026-12-07

# Todo: capacidades del modelo, respetadas por el adaptador

El diseño está en [`spec.md`](spec.md); el orden, en [`plan.md`](plan.md).
La 054, la 055 y la 056 no tienen tarea aquí.

## Bloque 1 — Estimador y margen (checkpoint C1)

- [x] **CM1** `agent_review/tokens.py` con `CHARS_PER_TOKEN` y `estimate_tokens(*parts: str)`. Borrar las tres copias de `llm_reviewer`, `llm_fixer` y `tool_loop`. El presupuesto suma `max_tokens` fuera. Un test falla si algún adaptador define `_CHARS_PER_TOKEN` o si la firma acepta un entero
- [x] **CM2** Dial `llm_context_safety_margin` (`0.10`, «Presupuesto y lotes») en `settings.py`, en los catálogos del escritorio y de la SPA, y en la tabla de diales de `docs/operacion.md` §2. No entra en `.env` ni en `.env.example`

Checkpoint C1: `pytest` del estimador y de los catálogos de diales en verde.

## Bloque 2 — Contrato y adaptador (checkpoint C2)

- [x] **CM3** `ModelSpec` gana `max_output_tokens` y `output_budget_param`. Publicar responde 400 si `reasoning_min_max_tokens` supera el techo, y si `max_completion_tokens` va con un `reasoning_effort` efectivo distinto de `none` y sin `reasoning_min_max_tokens`. El mensaje nombra el modelo y los valores
- [x] **CM4** `OpenAiCompatibleLlm` recibe ventana, techo, parámetro y margen por el constructor. `ModelRegistry._build` los pasa. Orden: realce, techo, ventana, `POST`. `capped_from` se fija al recortar. Con `max_completion_tokens` el payload no lleva `max_tokens`, tampoco desde `defaults`. `LlmContextWindowError` no abre HTTP y el lote sale `failed` por el camino permanente que ya existe
- [x] **CM5** Tests del adaptador: el realce también se recorta; el parámetro viaja solo; sin ventana no hay comprobación; el margen a `0` compara el estimado crudo; `finish_reason == "length"` sin texto lanza `LlmTruncatedError` y con texto devuelve la respuesta y `capped_from`

Checkpoint C2: `pytest` de `test_openai_llm`, `test_models_config` y del registro en verde.

## Bloque 3 — Migración y fábrica (checkpoint C3)

- [x] **CM6** Migración `0016`: añade `max_output_tokens` y `output_budget_param` solo donde falta la clave y solo si el `api_model` (o la clave) está en la tabla de la spec. Los números van escritos en la migración. `MODELS_REGISTRY_SEED` no gana esas claves. «Restaurar valores» es la siembra más esa tabla, con los mismos números
- [x] **CM7** Tests: una base nueva y una ya migrada coinciden; un valor escrito a mano no se pisa; un modelo fuera de la tabla no se toca; la `0006` no cambia; el revisor `deepseek-v4-flash-revisor` recibe `max_tokens`

Checkpoint C3: `pytest` de `test_migrations` en verde.

## Bloque 4 — Rastro y documentos (checkpoint C4)

- [x] **CM8** `LlmReply.capped_from`. Cada llamada con `usage` deja `llm.tokens` con `chars_por_token`. Cada recorte deja `llm.output_capped` con modelo, pedido, efectivo y techo. El *replay* devuelve `capped_from` si la grabación lo trae y no cambia la huella. El *gold set* no se regraba
- [x] **CM9** Quien llama cuenta las respuestas con `capped_from` y el nodo lo escribe como escribe `tokens_spent`, solo si es mayor que cero. La tarjeta lo pinta aparte de las cifras de hallazgos. Cero deja el texto de hoy. El revisor de Claude no lo escribe
- [x] **CM10** `CONTEXT.md` (**Modelo**, **Registro de modelos**) y `docs/arquitectura.md` describen el techo, la ventana y el recuento de la ficha. `docs/desarrollo.md` §2 gana la fila del test nuevo si el fichero existe. La tabla de diales de `operacion.md` §2 ya trae el margen desde CM2

Checkpoint C4: `make ci` y `make docs-check` en verde.

## Bloque 5 — Prueba real

- [x] **CM11** Prueba real con `qwen3.8-flash`: nan acepta `max_completion_tokens`. Quedó bien el 2026-12-07.
