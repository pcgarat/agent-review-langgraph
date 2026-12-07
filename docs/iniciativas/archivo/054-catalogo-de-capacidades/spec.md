Última modificación: 2026-12-07 | Creado: 2026-12-07

# Catálogo de capacidades de modelos

> **Estado:** implementada
>
> **Implementada:** 2026-12-07. El puerto `ModelCatalog` y `ModelsDevCatalog`
> están en `agent_review/catalog/`. `GET /api/models/catalog` vive en
> `web/catalog_api.py`. No escribe el registro y el worker no importa el
> catálogo. PR #80.

> **Origen.** Sale de la spec de la 049 aprobada el 2026-12-07 (D2, D3, D10,
> D12). Aquella iniciativa mezclaba cómo se construye una petición con de dónde
> salen los datos; el catálogo es un proveedor de datos, no un cambio en la
> llamada. Se separa para poder probarlo solo, sin UI y sin tocar reviews.

> **Revisión (2026-12-07).** `kind` deja de ser una sugerencia editable (D2):
> la 056 no tiene campo para él. La caché gana un TTL de error de 60 s (D3):
> una fuente caída no se reintenta en cada petición.
>
> **Enmienda (2026-12-07, implementación).** El puerto gana `knows(base_url)`:
> `suggestions` sigue devolviendo lista vacía si la URL no casa, y `knows`
> distingue ese caso de un modelo ausente. `kind` es `ModelKind | None`: salida
> con texto → `chat` (entrada solo audio → `stt`), salida solo audio → `tts`,
> y `null` si no encaja. models.dev no separa un embedding de un chat. Una fila
> con `catalog: null` lleva `reason`. La normalización también quita el puerto
> por defecto del esquema (`:443`, `:80`). El puerto se documenta en
> arquitectura §2: el §3 es el grafo, y el catálogo no forma parte de una review.
>
> **Enmienda (2026-12-07, revisión).** Un puerto ilegible (`:99999`, `:abc`) no
> es un fallo de la fuente ni un `500`: esa `api` se omite y un `base_url` del
> registro que no se puede normalizar sale como URL desconocida, con el resto
> del documento intacto. Si dos proveedores de la fuente comparten `api`, se
> unen los modelos; en un `model_id` repetido se queda el primero.

El proveedor de la siembra (`nan.builders`) no publica las capacidades de sus
modelos donde el sistema pueda leerlas:

- `GET https://api.nan.builders/v1/models` devuelve solo los ids que la clave
  puede llamar. No trae contexto, salida máxima ni modalidades. El dashboard
  (`cloud.nan.builders`) exige sesión y JavaScript.
- La documentación de nan ([modelos](https://nan.builders/docs/models),
  [elige modelo](https://nan.builders/docs/choose-a-model)) publica, por
  modelo, el contexto, la salida máxima, las modalidades, los niveles de
  razonamiento y el soporte de `json_object` y `json_schema`. Es HTML escrito a
  mano, sin formato que se pueda leer con fiabilidad.
- [models.dev](https://models.dev/providers/nan/) es un catálogo abierto, sin
  clave, con el proveedor `nan` (`api: https://api.nan.builders/v1`).
  `GET https://models.dev/api.json` da por modelo `limit.context`,
  `limit.output`, `modalities`, `reasoning`, `tool_call` y
  `structured_output`. Va por detrás de nan: lista 11 modelos (le faltan
  `hy4-flash`, `qwen4-max` y `qwen4-35b-a3b`) y en algún caso discrepa
  (`deepseek-v4-flash`: 1 000 000 de contexto y 384 000 de salida frente a
  1 048 576 y 393 216 en la documentación de nan).

## Objetivo

1. Un puerto `ModelCatalog` con un adaptador contra models.dev que, dado el
   `base_url` de un proveedor del registro, devuelve las capacidades de sus
   modelos.
2. `GET /api/models/catalog` sirve esas sugerencias junto a lo que el registro
   ya declara, para que una interfaz pueda enseñar las dos cosas y el operador
   decida.
3. La fuente y la fecha de la lectura viajan en la respuesta.
4. Si la fuente falla o el despliegue no tiene salida a internet, la respuesta
   dice `available: false` y nada más se rompe.

## No-objetivos

- **No hay botón ni ficha en el escritorio.** **Cargar del catálogo** y **Cargar
  lo que falte** son de la
  [056](../../056-registro-de-modelos-con-formulario/spec.md). Aquí se prueba con
  `curl`.
- **No se escribe en el registro.** Esta iniciativa solo lee y sugiere. La única
  escritura la hace el operador al publicar.
- **No se consulta al montar una review.** El catálogo vive en `web`, en la
  ruta de configuración; el worker no gana ninguna dependencia nueva.
- **No se lee el HTML de la documentación de nan.** Es la referencia humana, no
  una API.
- **No se sugieren `output_budget_param`, `json_mode` ni `params`.** El
  catálogo no los publica, y `structured_output: true` no distingue
  `json_object` de `json_schema`.
- **No se corrige solo lo que discrepa.** Quien publica es el operador (D4).

## Decisiones

| | Decisión | Por qué |
|---|---|---|
| D1 | La fuente de sugerencias es `models.dev/api.json`, detrás de un puerto `ModelCatalog` con un adaptador. Un proveedor del registro se empareja con el del catálogo por `base_url`, sin barra final ni diferencias de mayúsculas en el host. Dentro del proveedor, un modelo se empareja por su nombre en la API (`ModelsConfig.api_model_of`), no por su clave: `deepseek-v4-flash-revisor` recibe la sugerencia de `deepseek-v4-flash`. | Es abierta, sin clave y estructurada. El puerto permite añadir otra fuente (OpenRouter, la de un gateway propio) sin tocar quien la usa. Emparejar por `base_url` evita una tabla de nombres; emparejar por `api_model` cubre los alias del registro (021 R10). La sugerencia no entra en ninguna review: lo publicado manda ([ADR-0045](../../../adr/0045-lo-publicado-manda-en-cada-tramo.md)). *(Origen: D2.)* |
| D2 | Se sugieren `context_window` y `max_output_tokens`. `kind` (de las modalidades), `reasoning` y `structured_output` se muestran como dato informativo, sin traducirlos a campos editables. **`kind` no se edita con los botones de la 056.** La 056 rellena `kind` con su valor de fábrica (`chat`) y nunca lo toca; solo se puede cambiar a mano. | Son hechos numéricos o binarios. Lo demás tiene matices que el catálogo no recoge. |
| D3 | `web` es quien consulta models.dev, con caché en memoria de 24 h y corte a los 5 s. La respuesta es un 200 con `available` y `read_at`; si la fuente falla, `available: false` y el editor sigue editable. Publicar nunca depende de esta llamada. Cuando falla, el adaptador espera 60 s antes de volver a intentar (`last_attempt`, TTL de error). Sin fallo, no hay reintentos salvo por expiración de 24 h. | `web` es quien sirve la API de configuración al escritorio: la sugerencia vive junto al editor y no obliga a un ida y vuelta por Redis con el worker. Un 200 con `available: false` evita que un fallo de red se confunda con un error del panel. El TTL de error de 60 s evita saturar la fuente cuando cae; la fecha de lectura lo dice, no se necesita invalidar a mano. |
| D4 | Si la documentación de nan y el catálogo discrepan, gana la documentación de nan. La interfaz lo dice junto a la sugerencia; no hay corrección automática. | El propio catálogo se reconoce como espejo que actualiza una persona; ya se sabe que va por detrás. *(Origen: D10.)* |
| D5 | El módulo vive en `src/agent_review/catalog/`: `ports.py` con el protocolo y `models_dev.py` con el adaptador. `models.dev` devuelve un `dict` por proveedor y el adaptador es el único sitio que conoce su forma. | Mismo patrón que el resto de puertos del repo. Si cambia el esquema de models.dev, se toca un fichero. |

## Diseño

### Puerto

```python
class CatalogEntry(BaseModel):
    model_id: str
    context_window: int | None
    max_output_tokens: int | None
    kind: ModelKind | None
    reasoning: bool | None
    structured_output: bool | None


class ModelCatalog(Protocol):
    source: str
    read_at: datetime | None

    def suggestions(self, base_url: str) -> list[CatalogEntry]: ...

    def knows(self, base_url: str) -> bool: ...
```

`available` es `read_at is not None`: no hay un estado aparte que se pueda
desincronizar.

### Adaptador

`ModelsDevCatalog(base_url="https://models.dev/api.json")`:

1. Si la caché tiene menos de 24 h, no hay petición.
2. `GET` con `httpx`, `timeout=5`.
3. Localiza el proveedor por `providers[*].api` normalizado (sin barra final,
   con el host en minúsculas y sin el puerto por defecto del esquema) contra el
   `base_url` recibido. Una `api` con puerto ilegible se omite. Si dos
   proveedores comparten la URL, se unen los modelos y, en un id repetido, se
   queda el primero. El documento es un objeto por proveedor, no una lista.
4. Traduce cada modelo a `CatalogEntry`; un modelo sin `limit.context` ni
   `limit.output` se omite.
5. Un fallo (timeout, 5xx, JSON inválido) deja `read_at` en `None`; no se
   propaga. Se guarda `last_attempt` con la hora del fallo: dentro de los
   siguientes 60 s no se vuelve a llamar (TTL de error), y la respuesta sigue
   `available: false`.

La trampa que hay que cubrir con test: models.dev declara el proveedor `nan`
con `api: https://api.nan.builders/v1`, y la siembra tiene
`base_url: https://api.nan.builders/v1`. Basta una barra final de diferencia
para que el emparejamiento falle y todos los modelos salgan «no conocido».

### Respuesta

`GET /api/models/catalog`, detrás de la sesión del panel como el resto de
`/api`, con los modelos del `models_registry` publicado:

```json
{
  "available": true,
  "source": "https://models.dev/api.json",
  "read_at": "2026-12-07T10:00:00Z",
  "providers": {
    "nan": [
      {
        "model": "deepseek-v4-flash-revisor",
        "api_model": "deepseek-v4-flash",
        "declared": {"context_window": 1048576, "max_output_tokens": 393216},
        "catalog": {"context_window": 1000000, "max_output_tokens": 384000,
                    "kind": "chat", "reasoning": true, "structured_output": true}
      }
    ]
  }
}
```

Un modelo del registro que el catálogo no conoce sale con `catalog: null` y
`reason`: «el catálogo no conoce este modelo». Un proveedor cuyo `base_url` no
casa con ninguno del catálogo (por ejemplo, uno que apunta a un gateway propio)
sale con todos sus modelos en `catalog: null` y `reason` «el catálogo no conoce
este base_url». Si la fuente no respondió, el motivo de cada uno es «el
catálogo no está disponible»: no se afirma que la URL sea desconocida.

## Riesgos

- **El catálogo va por detrás o discrepa.** La respuesta enseña la fuente y la
  fecha, y nada se publica solo (D1, D4). Ya se sabe que faltan tres modelos.
- **`web` sale a internet.** Si el despliegue corta la salida, la respuesta es
  `available: false`, los botones de la 056 quedan deshabilitados y el editor
  sigue funcionando. Hay que decidir si `web` necesita salida en el
  `docker-compose`; hoy tiene red, pero ningún código la usaba para esto.
- **Una caché de 24 h puede servir un dato caducado** justo cuando el operador
  acaba de dar de alta un modelo. La fecha lo dice; no se invalida a mano.
- **El esquema de models.dev cambia.** Es lo único que el adaptador conoce, y un
  test con un fixture congelado lo fija.

## Criterios de hecho

- `ModelsDevCatalog.suggestions("https://api.nan.builders/v1")` devuelve los
  modelos de nan con su contexto y su salida máxima, y funciona con y sin barra
  final.
- Un proveedor con `base_url` desconocido devuelve lista vacía sin llamar dos
  veces a la red ni lanzar.
- Con la fuente caída, la respuesta es 200 con `available: false` y el detalle
  de los modelos con `catalog: null`.
- Dos peticiones seguidas hacen una sola descarga (caché de 24 h). Si la
  fuente falló, las peticiones dentro de los 60 s siguientes no vuelven a
  llamar (TTL de error).
- `GET /api/models/catalog` exige sesión, como el resto de `/api`.
- El adaptador se prueba contra un fixture congelado de `api.json`; ningún test
  de la suite hace red.
- `kind` viaja en la respuesta como dato informativo, pero no lo consume
  ningún botón de la 056 (solo se puede editar a mano).
- `docs/arquitectura.md` §2 lista el puerto y el adaptador (el §3 es el grafo;
  el catálogo no entra en una review), y `docs/operacion.md` §5 documenta el
  endpoint con sus dos respuestas.
- `make ci` en verde.

## Preguntas abiertas

1. **¿El botón vive en la ficha del modelo o en una sección aparte?** Se
   resuelve en la [056](../../056-registro-de-modelos-con-formulario/spec.md), no
   aquí.
2. **¿Se ofrece una acción «refrescar» que ignore la caché?** Hoy no: la fecha
   permite saber si es viejo y el operador puede esperar. Si molesta con uso
   real, se añade un `?refresh=1`.
