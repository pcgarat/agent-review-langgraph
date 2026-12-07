Última modificación: 2026-12-07 | Creado: 2026-12-07

# Un solo sitio para el modelo de cada rol

> **Estado:** borrador

> **Origen.** Sale de la spec de la 049 aprobada el 2026-12-07 (D8, D15). Se
> separa porque el eje es distinto: la 049 cambia cómo se construye una
> petición; esta cambia cómo se elige el modelo. Y se hace **antes** del
> formulario de la [056](../056-registro-de-modelos-con-formulario/spec.md),
> porque si no el formulario nace con una ficha de `bindings` que se borra al
> corte siguiente.

> **Revisión (2026-12-07).** Se cierra la contradicción entre «no mencionar
> `bindings`» y «se sigue construyendo con `with_bindings`»: `with_bindings`
> deja de instanciar `ModelsConfig` y lee los diales (D6), y los lectores
> (`model_for`, `probe`, anuncio) leen los diales publicados (D7). La fábrica
> del registro pierde `bindings` para que «Restaurar valores» no dé 400.

Hoy el modelo de un rol se puede escribir en dos sitios: el `binding` del
registro de modelos y el dial `llm_model_<rol>` de Nodos. El del panel gana en
silencio (`resolve_bindings`), así que Nodos parece heredar del registro cuando
el registro no manda. Y el registro no tiene editor: un operador ve «hereda:
gemma4» sin poder cambiarlo. Es el escritor doble que
[ADR-0045](../../adr/0045-lo-publicado-manda-en-cada-tramo.md) prohíbe.

El alcance, medido en el árbol hoy:

- `bindings` aparece en **11 ficheros de `src/`** (`models_config.py`,
  `models_registry.py`, `engines.py`, `worker/main.py`, `settings.py`,
  `migrations.py`, `web/review_detail.py` y el path de la siembra).
- En **14 ficheros de `tests/`**, con 55 apariciones.

## Objetivo

1. El modelo de cada rol existe solo en el dial `llm_model_<rol>`.
2. Una migración copia cada binding publicado a su dial vacío, para que ningún
   rol cambie de modelo, y después quita `bindings` del documento.
3. El registro publicado con `bindings` se rechaza con un mensaje que manda a
   Nodos.
4. El anuncio de motores y el aviso de deriva del detalle de una review dejan
   de hablar de `bindings`.

## No-objetivos

- **No se añade el editor de Nodos.** El desplegable de cada rol ya existe; solo
  deja de ofrecer «heredar del registro».
- **No cambia el mecanismo de la review.** El registro de una review se sigue
  construyendo con `with_bindings(dials)`: cambia de dónde salen los modelos
  (diales, no `bindings` del YAML), no cómo se inyectan en la review (D6).
- **No toca las capacidades del modelo.** Son la
  [049](../archivo/049-capacidades-del-modelo/spec.md).
- **No se toca el motor.** Elegir motor (`review_engine`) sigue como está.

## Decisiones

| | Decisión | Por qué |
|---|---|---|
| D1 | **Se retira `bindings` del registro.** Una migración nueva (la siguiente versión libre tras la [049](../archivo/049-capacidades-del-modelo/spec.md), hoy `0017`) copia cada `bindings[rol]` del `models_registry` publicado a su dial `llm_model_<rol>` si el dial está vacío, y después quita `bindings` del documento. Un dial con valor (un modelo u `off`) se conserva: ya mandaba. Desde entonces, un dial vacío es **rol sin modelo**; `off` se sigue aceptando con el mismo significado, porque lo escriben los *pins* de una review (`panel_config`) y está en revisiones anteriores. `ModelsConfig` rechaza un documento con `bindings`, con un mensaje que manda a Nodos. El valor de fábrica de `llm_model_correctness`, `llm_model_fixer` y `llm_model_verifier` pasa a ser el binding que tenía la siembra (`deepseek-v4-flash-revisor`, `deepseek-v4-flash` y `gemma4`). | Es la única forma de que exista un solo sitio. Copiar a los diales vacíos conserva exactamente el modelo con el que corre hoy cada rol, y respetar los diales con valor no cambia ninguna review. Sin mover la fábrica, «Restaurar valores» en Nodos dejaría la review sin personas. *(Origen: D15.)* |
| D2 | **Una sola clave por dato.** Los modelos, sus capacidades, los proveedores y los `params` se editan en el registro porque no tienen otro sitio. El modelo de cada rol solo existe en el dial. La ficha de un modelo (056) enseña qué roles lo usan y enlaza a Nodos. Se recoge en un ADR nuevo. | Hoy hay dos escritores para el mismo dato y el del panel gana en silencio. Un binding sin editor seguiría siendo un segundo sitio: un operador vería «hereda: gemma4» sin poder cambiarlo. *(Origen: D8.)* |
| D3 | **La migración va antes que el rechazo.** El cargador estricto se activa en el mismo commit que la migración, y la migración se aplica antes de que el worker lea el registro. Si un despliegue actualiza solo el worker (sin migrar), el arranque falla con un mensaje que nombra la migración. | Un documento viejo que el cargador nuevo rechaza deja el worker sin arrancar sin decir por qué. El orden importa más que la velocidad. |
| D4 | El aviso de deriva de `review_detail` compara **siempre con el dial**. Un dial vacío es «sin modelo», no «hereda». Un rol que la review usó y hoy está vacío sale como deriva; un rol que hoy tiene un modelo distinto, también. | Es lo único que el operador puede accionar: cambiar el dial. Comparar con un binding inexistente no se puede arreglar. |
| D5 | El worker sondea (`probe`) los modelos que nombran los diales publicados, no los de `bindings`. Sin diales con `llm`, no sondea nada, y el arranque lo dice. | `probe` existe para pillar un typo antes de la primera review; con `bindings` desaparece la única lista que tenía. |
| D6 | **`with_bindings` deja de instanciar `ModelsConfig`.** Recibe `dials: Mapping[str, str | None]` y `providers/models: ModelsConfig` (o `dict`), recorre cada rol por `dials` y devuelve un `dict[str, str | None]` con `None` para los roles vacíos. La validación de independencia del verificador pasa a `engines.py` al publicar (ya hace lo mismo con los diales). | El criterio "ningún fichero menciona `bindings` salvo el cargador y la migración" es incompatible con `ModelsConfig(bindings=...)`. `with_bindings` sigue existiendo pero lee los diales, no el YAML: el mecanismo de la review no cambia, el fuente cambia. |
| D7 | `ModelRegistry.model_for` lee de `dials` publicados, no de `config.bindings`. `probe` sondea los modelos de `dials`. `engines.py.announced_integrations` lee `dials`. | Los tres lectores (`model_for`, `probe`, `announced_bindings`) pasan a leer `dials` (que son los diales publicados). No hay `bindings` que leer. |

## Diseño

```mermaid
flowchart LR
  subgraph antes
    y[yaml bindings] --> rb[resolve_bindings]
    d[diales llm_model_rol] --> rb
    rb --> reg[registro de la review]
  end
  subgraph despues
    d2[diales llm_model_rol] --> reg2[registro de la review]
    m[migracion 0017] -.copia binding a dial vacio.-> d2
  end
```

### Qué cambia, lector a lector

| Hoy | Después |
|---|---|
| `resolve_bindings(yaml_bindings, dials)`: un dial vacío hereda del documento | El modelo de cada rol es su dial; vacío u `off` es `None`. La comprobación «queda al menos una persona» se hace siempre con el motor `llm`, no solo si el documento encendía alguna |
| `ModelsConfig` valida que cada binding existe, es `chat` y que el verificador es independiente | Lo valida `engines.py` al publicar, sobre los diales, como ya hace con lo resuelto; `with_bindings(dials)` lo repite al montar la review |
| `with_bindings` instancia `ModelsConfig(bindings=chosen)` | `with_bindings(dials)` recorre los diales y devuelve `{rol: modelo o None}`; no hay `bindings` que instanciar (D6) |
| `model_for`, `probe` y `announced_bindings` leen `config.bindings` | Leen los diales publicados (D7) |
| Anuncio de motores: `llm.bindings` | Sale del anuncio; el panel ya tiene los diales |
| `pinned_drift` compara un dial vacío con el binding anunciado | Compara con el dial: vacío es «sin modelo» (D4) |
| El worker sondea los modelos de `bindings` al arrancar | Sondea los modelos que nombran los diales publicados (D5) |
| El log de arranque lista `rol=modelo` del documento | Lista lo resuelto de los diales |

### Orden de la migración `0017`

1. Lee el `models_registry` vigente.
2. Para cada `bindings[rol]`, si el dial `llm_model_<rol>` está vacío, escribe
   el binding en el documento de diales (una sola revisión, actor
   `migracion-0017`).
3. Quita `bindings` del `models_registry` con una revisión nueva.
4. Nunca al revés: quitar antes de copiar deja los roles sin modelo.

Si el documento vigente ya no tiene `bindings` (un despliegue que viene de una
`0017` previa), la migración no hace nada.

## Riesgos

- **Un dial vacío cambia de significado** (D1). Antes heredaba; después apaga
  el rol. La migración copia el binding a cada dial vacío antes de quitarlo, así
  que ningún rol cambia de modelo. Un rol que no tenía binding ni dial ya
  corría sin modelo y sigue igual.
- **Una revisión antigua de `models_registry` trae `bindings`.** El cargador la
  rechaza con un mensaje que manda a Nodos; volver a ella desde el historial
  exige quitar la clave. Las reviews en curso no se ven afectadas: llevan sus
  modelos fijados en la foto del hilo (ADR-0042).
- **El grafo de dependencias es más ancho de lo que parece.** 11 ficheros de
  `src/` y 14 de `tests/`. El plan hace la retirada en un corte propio, con los
  tests en verde antes de tocarlo, y sin mezclar la 049 ni la 056.
- **El anuncio deja de llevar `bindings`.** Un panel viejo que lo lea no pinta
  nada: es una sección del anuncio, no un dial.

## Criterios de hecho

- Tras la migración, cada rol corre con el **mismo modelo que antes**, tanto en
  un despliegue nuevo como en uno con diales vacíos o con valor.
- Publicar un `models_registry` con `bindings` responde 400 y nombra Nodos.
- Un dial vacío no da modelo al rol; `off` sigue apagándolo.
- «Restaurar valores» en Nodos devuelve los modelos de la siembra.
- «Restaurar valores» **del registro de modelos** devuelve un documento sin
  `bindings`; publicarlo no da 400 y no deja el registro en un estado que el
  cargador rechace. La fábrica (`_seed("MODELS_REGISTRY_SEED")`) ya no trae la
  clave `bindings`.
- `with_bindings(dials)` construye el registro de la review a partir de los
  diales y no de un `ModelsConfig` con `bindings` (D6). `model_for`, `probe` y
  el anuncio leen los diales publicados (D7).
- El anuncio de motores no lleva `bindings`, y el aviso de deriva del detalle
  de una review compara con los diales (D4).
- El worker sondea los modelos de los diales publicados y no arranca con un rol
  activo apuntando a un modelo inexistente (D5). Publicar un registro en el que
  un dial `llm_model_<rol>` apunta a un modelo que ya no existe responde `400`
  (regla obligatoria tras esta iniciativa).
- Ningún fichero de `src/` menciona `bindings` salvo el cargador que lo rechaza
  y la migración que lo quitó.
- Un ADR nuevo recoge D1 y D2, y los ADR que describen `bindings` como parte
  del registro
  ([ADR-0015](../../adr/0015-registro-declarativo-de-modelos.md),
  [ADR-0042](../../adr/0042-motor-y-modelo-por-review.md) y
  [ADR-0046](../../adr/0046-la-configuracion-de-despliegue-pasa-a-diales.md))
  llevan la nota de la parte que sustituye, con fecha.
- `CONTEXT.md` (**Registro de modelos**, **Binding**, **Anuncio de motores**,
  **Rol**) y `docs/arquitectura.md` describen el registro sin `bindings` y el
  dial vacío como rol sin modelo.
- `make ci` en verde y el *gold set* se reproduce sin regrabar.

## Preguntas abiertas

1. **¿Se borra la palabra «Binding» de `CONTEXT.md` o se deja con nota
   histórica?** Propongo dejarla con la nota «retirado en 055» para que el
   término de las specs viejas se entienda; el glosario es de dominio, y la
   historia ya está en los ADR.
