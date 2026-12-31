# ADR-0085 — Modelos por nodo según coste y capacidad

- **Estado:** Sustituido por [ADR-0087](0087-modelos-baratos-en-todos-los-roles.md)
- **Fecha:** 2026-12-30

## Contexto

El revisor asigna un modelo por rol (el dial `llm_model_<rol>`), pero hasta ahora
todos los roles compartían el mismo peso barato: `deepseek-v4-flash` en las
personas, con una variante que razona (`deepseek-v4-flash-revisor`) para el
verificador. Los resultados de la review eran pobres: un modelo *flash*
revisando código difícil y un verificador que compartía familia (y casi modelo)
con las personas, de modo que repetía sus errores en vez de corregirlos.

La cuota de NaN incluye modelos mejores consumiendo créditos (`qwen4-max`,
`glm5.4`, `glm5.3-flash`, `deepseek-v4-pro`). La pregunta es cuál asignar a cada
rol sin disparar el coste.

## Decisión

Se asignan los modelos por nodo según el tipo de trabajo, en tres niveles:

1. **Razonamiento profundo → `qwen4-max`** en las personas núcleo
   (`correctness`, `security`, `arch`, `testing`, `performance`, `reliability`,
   `adversarial`). Es el insignia de Qwen 4: `json_schema`, herramientas, caché
   barata y salida larga; la mejor relación capacidad/precio para razonar sobre
   un diff. En él `max_tokens` incluye el razonamiento: se declara
   `reasoning_effort: medium` y `reasoning_min_max_tokens: 32768` para que el
   razonamiento quepa sin que la contabilidad de coste mienta.

2. **Patrón, comentario y ruteo → flash.** El orquestador (`depth`, `intent`,
   `select`) pasa a `glm5.3-flash` (barato, 1M de contexto, con `json_object`).
   Siempre razona, así que declara `reasoning_min_max_tokens: 16384`: sus pasos
   piden 1024 y 200 tokens;
   las personas de checklist (`project_standards`, `maintainability`,
   `api_contract`, `data_migration`, `previous_comments`, `learnings`,
   `deployment_verification`, `julik_frontend_races`, `swift_ios`,
   `agent_native`) mantienen `deepseek-v4-flash`: comprueban normas y
   comentarios, no razonan sobre código. No se paga flagship por una checklist.

3. **Verificación adversarial → `glm5.4`**, de otra familia (GLM) y con
   `json_schema` y herramientas. Cambiar de familia importa más que subir una
   talla: un verificador del mismo peso que las personas es un sello de goma.
   Tampoco puede apagar el razonamiento: va en `low`, el más corto, con
   `reasoning_min_max_tokens: 32768`, porque el verificador pide 4096 y un turno
   gastado en razonar dejaría el hallazgo sin veredicto.

El `fixer` sigue `off` y `seams` sigue vacío.

La asignación se refleja en dos sitios, por el contrato de diales
([ADR-0061](0061-un-solo-sitio-por-modelo.md)):

- **Fábrica** («Restaurar valores»): los defaults de `Settings` y
  `models_registry_factory()`, que suma `ROLE_MODELS_0033` a la siembra de la
  `0006` y a la tabla de la `0016`. Esas dos están publicadas y no se editan.
- **Base de datos, nueva o ya desplegada**: la migración `0033` añade al registro
  publicado los modelos que faltan, sin pisar ninguno, y después cambia el dial de
  cada rol que aún guarda su modelo de fábrica anterior. Un rol en `off`, vacío o
  con otro modelo se conserva. Una base no distingue un `deepseek-v4-flash` de
  fábrica de uno elegido a propósito: los dos suben, y volver atrás es elegirlo
  otra vez en Nodos. Un dial tampoco cambia si su modelo nuevo no está declarado o
  si el verificador acabaría con el modelo de una persona.

## Consecuencias

- Las personas núcleo cuestan unas 13 veces más por token (1,1 → 14,3
  créditos/1M) y el verificador unas 7,5 veces (1,1 → 8,3). La columna que
  manda es la de entrada con caché, no la de salida.
- `qwen4-max` puede tardar minutos si no se limita la respuesta; el techo de
  salida (`max_output_tokens: 131072`) y el suelo de razonamiento acotan ese
  riesgo.
- El verificador ya no comparte familia con las personas: la regla «el
  verificador no comparte modelo con una persona encendida» se cumple por
  construcción.
- La `0033` no enciende un rol vacío: tampoco activa el orquestador donde nadie lo
  había activado.
- **La mejora no está medida.** Las grabaciones del gold set son de los modelos
  anteriores y el *replay* no lo detecta (D47 en
  [arquitectura](../arquitectura.md) §7). Hasta regrabar, la nota de `make eval`
  no dice nada de esta asignación.

## Alternativas descartadas

- **Todo a `qwen4-max`.** Dispara el coste sin ganancia en las personas de
  checklist, que no razonan.
- **`deepseek-v4-pro` en las personas.** Caché barata, pero no declara
  `json_mode` y las personas exigen salida JSON estricta; además no lee
  imágenes.
- **Verificador con `qwen4-max`.** Misma familia que las personas: corrige
  menos los errores correlacionados que un GLM.
- **Subir solo el verificador.** La calidad de los hallazgos la ponen las
  personas; sin subirlas, el verificador solo confirma hallazgos flojos.
