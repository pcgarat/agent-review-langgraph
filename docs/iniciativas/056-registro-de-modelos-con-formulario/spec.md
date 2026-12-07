Última modificación: 2026-12-07 | Creado: 2026-12-07

# Registro de modelos con formulario

> **Estado:** implementada
>
> **Implementada:** 2026-12-07. El escritorio edita el registro con fichas.
> `POST /api/models/catalog` lee el borrador. `GET /api/config` trae
> `output_budgets`. La SPA no gana el formulario: en `/config` el dial sigue
> siendo YAML.

> **Origen.** Es la parte visible de la spec de la 049 aprobada el 2026-12-07
> (D7, D9, objetivo 1 y 2). Va al final de la partición: nace con las
> capacidades ya respetadas ([049](../archivo/049-capacidades-del-modelo/spec.md)), el
> catálogo ya servido ([054](../archivo/054-catalogo-de-capacidades/spec.md)) y
> `bindings` ya retirado ([055](../archivo/055-un-solo-sitio-por-modelo/spec.md)), así
> que no pinta una ficha que luego se borra.

Revisión → Registro de modelos del escritorio enseña hoy el documento como un
JSON de solo lectura. No hay ningún dial que lo edite, ni forma de rellenar un
modelo nuevo con lo que publica el proveedor. El operador que da de alta un
modelo copia el YAML a mano desde otra terminal.

## Objetivo

1. La sección edita el registro con un formulario: una ficha por proveedor y
   una por modelo, con un dial por campo. Cada campo tiene un solo sitio donde
   se escribe.
2. Al dar de alta o revisar un modelo, un botón carga el contexto y la salida
   máxima que publica el catálogo, con su fuente y su fecha. El tipo se enseña
   y no se escribe. El operador revisa y publica.
3. La ficha de un modelo enseña qué roles lo usan y enlaza a Nodos.

## No-objetivos

- **No se escribe un editor YAML.** El de los otros dos diales documento
  (`autonomy_policy` y `repo_profile`) sigue siendo IM16 de
  [040](../archivo/040-la-interfaz-manda/todo.md).
- **No cambia cómo se elige el modelo en Nodos.** El desplegable de cada rol
  sigue siendo el mismo dial.
- **No se añade el editor al panel web.** La SPA de `frontend/` sigue enseñando
  el registro en solo lectura; solo se corrige su texto de ayuda y el del
  escritorio, que hoy dicen que el registro da «el modelo de cada rol».
- **No se valida nada nuevo en el servidor.** Las reglas son las de la 049 y la
  055; el editor las enseña bajo el campo. El `POST` del catálogo y
  `output_budgets` solo leen.
- No entran precios ni coste por modelo.

## Decisiones

| | Decisión | Por qué |
|---|---|---|
| D1 | La sección deja de enseñar JSON y pasa a ser un formulario: una ficha por proveedor y una por modelo, con un dial por campo. Escribe el dial documento `models_registry` entero, como Nodos hace con `node_prompts`. | Es el mismo patrón que ya funciona en Nodos. Un formulario evita el JSON a mano y da un control por dato, con el error del servidor debajo. *(Origen: D7.)* |
| D2 | Cada ficha de modelo tiene un botón **Cargar del catálogo** y una acción **Cargar lo que falte** que recorre todos los modelos. **Cargar lo que falte** rellena solo `context_window` y `max_output_tokens` vacíos. **Cargar del catálogo** rellena los vacíos y, donde el valor declarado difiere de la sugerencia, enseña los dos y pide confirmar antes de sustituirlo. **Ninguno de los dos botones toca `kind`**: el catálogo lo trae como dato informativo, pero no se sugiere para edición (054 D2); el desplegable de la ficha es manual. La ficha enseña la fuente y la fecha de la sugerencia. La lectura es `POST /api/models/catalog` con el `models_registry` del borrador: el `GET` solo conoce lo ya publicado y no puede rellenar un alta. Misma respuesta, mismo `load_models_config`, y `400` si el borrador no carga. No escribe. | Es el «cargar los datos al dar de alta» pedido, sin sobrescribir en silencio lo que el operador ya decidió (por ejemplo, el 1 048 576 de `deepseek-v4-flash` frente al 1 000 000 del catálogo). *(Origen: D9. Confirmada el 2026-12-07.)* |
| D3 | **Un modelo `chat` sin `context_window` sale marcado en la ficha**, y un aviso en la cabecera de la sección cuenta cuántos hay. No bloquea publicar. | La 049 deja el preflight como opt-in: sin contexto no hay comprobación. Si el editor no lo señala, la protección la tiene solo quien se acuerde de rellenarlo. |
| D4 | Junto al techo de un modelo `chat`, la ficha avisa si `max_output_tokens` es menor que algún presupuesto que piden los adaptadores. Esos números (4096 personas, bucle y verificador; 2048 el corrector) viven en un solo sitio que importan los adaptadores y que `GET /api/config` devuelve como `output_budgets`. El escritorio no los copia: si el campo no viene, no hay aviso. No es el `capped_from` de una llamada, que ya se ve en la tarjeta del paso. No bloquea publicar. | El operador ve que un pedido del adaptador no cabe en el modelo sin abrir un log. *(Confirmada el 2026-12-07.)* |
| D5 | El editor es un formulario controlado por un `draft` en memoria; el botón Publicar hace un `POST /config` con el documento entero y el `400` del servidor vuelve bajo el campo que lo causó, cruzando el mensaje por el nombre del modelo y del campo. **Publicar entero reemplaza el `models_registry` completo**: el trigger `panel_config_keep_absent_keys` conserva claves ausentes de primer nivel (`overrides || nuevo`), pero un `models_registry` nuevo sustituye el objeto entero, no hace mezcla de campos anidados. | Es el patrón de la sección de Nodos. La protección contra pérdida de datos es la detección de `stale` (409 por revisión o por formulario pintado con otros valores): el operador recarga y ve lo que publicó el otro. No hay fusión parcial de campos. |

> **Corrección (2026-12-07).** La redacción anterior decía que «el `UPDATE` de la
> 049 ya conserva claves ausentes». Es falso para campos anidados: el trigger
> fusiona solo claves de primer nivel. Publicar un `models_registry` completo
> reemplaza el objeto, y un modelo que dos operadores editen a la vez se pierde
> si el segundo publica sobre un `draft` viejo. El `409` (`StaleForm` o
> `RevisionConflict`) es la única defensa; por eso la D5 exige que el editor
> recargue al recibirlo.

## Diseño

```mermaid
flowchart LR
  ficha[Ficha de modelo] -->|update models_registry| draft[borrador]
  draft -->|POST /config| web
  web -->|valida con load_models_config| registro[(dial models_registry)]
  ficha -->|Cargar del catálogo| catalog["POST /api/models/catalog"]
  registro --> nodos[Nodos: llm_model_rol]
```

**Proveedor** (una ficha por proveedor del documento): nombre (fijo al
editar), `base_url`, `timeout_s`, `defaults` como pares clave-valor, y
`api_key` como texto que solo admite una referencia `${VAR}`; el servidor ya
rechaza un literal.

**Modelo** (una ficha por modelo):

| Campo | Control |
|---|---|
| clave | texto; renombrar un modelo que algún rol usa pide confirmación. Una salida actualiza también esos `llm_model_<rol>` en el mismo borrador. La otra los deja, y publicar responde `400` |
| `provider` | desplegable de los proveedores declarados |
| `kind` | desplegable `chat` · `embedding` · `rerank` · `tts` · `stt` |
| `api_model` | texto (vacío = la clave) |
| `context_window` | número |
| `max_output_tokens` | número |
| `output_budget_param` | desplegable `max_tokens` · `max_completion_tokens` |
| `json_mode` | desplegable vacío · `json_object` · `json_schema` |
| `reasoning_min_max_tokens` | número (vacío = no se declara) |
| `params` | pares clave-valor; el número se guarda como número |

Debajo de la ficha, la sugerencia del catálogo para ese modelo, la fuente y la
fecha, y los botones de D2. Las invalidaciones del servidor (por ejemplo
`reasoning_min_max_tokens > max_output_tokens`) salen bajo el campo y en el
mensaje del `400`.

No hay ficha de bindings: el registro ya no los tiene (055). Si un modelo se
usa en algún rol, su ficha enseña cuáles y enlaza a Nodos.

## Riesgos

- **`params` es libre.** El formulario de pares clave-valor puede guardar un
  número como texto. El editor convierte lo que parece número a número; el
  servidor no valida las claves y una clave desconocida se publica tal cual,
  como hoy.
- **Renombrar un modelo deja un rol apuntando a nada.** La confirmación nombra
  los roles. Una salida actualiza esos diales en el mismo borrador. La otra los
  deja, y el `400` lo señala si `llm_model_<rol>` apunta a un modelo que ya no
  existe. Tras la 055 ese `400` es **obligatorio**: `engines.py` ya comprueba
  los diales contra el registro que se publica.
- **Publicar entero pisa lo que el borrador no tenga cargado.** El `draft`
  nace del documento publicado y solo se reescribe al publicar. Una pestaña
  abierta mientras otro operador publica pierde sus cambios; el `409`
  (`StaleForm` o `RevisionConflict`) lo detecta y el editor recarga. Con un
  operador por despliegue es aceptable; se dice en la sección.
- **El catálogo no está.** Si `available: false`, los botones salen
  deshabilitados con el motivo y el editor sigue funcionando.

## Criterios de hecho

- Revisión → Registro de modelos edita proveedores y modelos con formulario:
  un control por campo y ningún JSON editable a mano.
- **Cargar lo que falte** rellena solo `context_window` y `max_output_tokens`
  vacíos. **Cargar del catálogo** rellena los vacíos y pide confirmación antes
  de sustituir un valor declarado distinto. Ninguno de los dos toca `kind` (054
  D2). Un alias (`api_model`) recibe la sugerencia de su modelo real. La lectura
  es `POST /api/models/catalog` con el borrador; el `GET` sigue siendo el
  registro publicado. Sin catálogo, los botones están deshabilitados con el
  motivo.
- Un modelo `chat` cuyo `max_output_tokens` es menor que algún valor de
  `output_budgets` lo dice en la ficha, junto al techo. Sin el campo, o sin
  techo, no hay aviso. Publicar sigue (D4).
- Un modelo `chat` sin `context_window` sale marcado y se cuenta en la
  cabecera; publicar sigue funcionando (D3).
- Un `409` (`StaleForm` o `RevisionConflict`) recarga el `draft` del documento
  publicado y avisa al operador; no se queda un formulario que parece
  publicado cuando no lo está (D5).
- Renombrar un modelo que usa algún rol pide confirmación. Una salida actualiza
  esos `llm_model_<rol>` en el mismo borrador. La otra los deja, y publicar
  responde `400` si el dial sigue apuntando al nombre viejo (regla obligatoria
  tras la 055).
- Un modelo publicado desde el editor aparece en el desplegable de Nodos tras
  el reanuncio del worker (hasta 60 s); no es inmediato.
- La ficha de un modelo que algún rol usa nombra los roles y enlaza a Nodos.
- Los textos de ayuda de `models_registry` en
  `escritorio/src/config/catalog.ts` y
  `frontend/src/pages/config/catalog.ts` ya no dicen que el registro da «el
  modelo de cada rol».
- `make escritorio-check` y `make ci` en verde.

## Preguntas abiertas

Ninguna.
