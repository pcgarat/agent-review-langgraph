Última modificación: 2026-12-07 | Creado: 2026-12-07

# Un solo sitio para el modelo de cada rol

> **Estado:** implementada
>
> **Implementada:** 2026-12-07. El modelo de cada rol es el dial `llm_model_<rol>`
> (`resolve_roles`, `ModelRegistry.for_review`). La migración `0017` copia el
> binding al dial vacío y quita la clave; el registro de fábrica ya no la trae.
> ADR-0061. PR #81.
>
> **Aprobación 2026-12-07.** El plan y las tareas están en [plan.md](plan.md)
> y [todo.md](todo.md). Al aprobarla se corrige D6: `with_bindings` no puede
> seguir en `src/` si ningún fichero puede mencionar `bindings`, y devolver un
> `dict` no construye el registro de la review. El método pasa a
> `ModelRegistry.for_review` y sigue devolviendo un `ModelRegistry`. `model_for`
> lee el mapa de **esa** instancia: el registro base lo llena con los diales
> publicados y el de la review, con la foto del hilo (ADR-0042). La siembra de
> `0006` conserva `bindings` porque una migración publicada no se edita;
> «Restaurar valores» usa `models_registry_factory()`, sin la clave. La copia
> y el borrado van en **una** revisión: la transacción ya impide ver el estado
> intermedio, y una segunda revisión solo inflaría `panel_config.revision`.
> La pregunta abierta se cierra: **Binding** se queda en `CONTEXT.md` con la
> nota «retirado en 055».
>
> **Enmienda 2026-12-07.** Un hilo anterior a 036 no reanuda con el dial
> publicado. Corría con el binding, y la `0017` no pisa un dial que ya tenía
> valor. Reanuda con el último `bindings` del historial; si esa fila ya no
> está, con los diales.

> **Origen.** Sale de la spec de la 049 aprobada el 2026-12-07 (D8, D15). Se
> separa porque el eje es distinto: la 049 cambia cómo se construye una
> petición; esta cambia cómo se elige el modelo. Y se hace **antes** del
> formulario de la [056](../../056-registro-de-modelos-con-formulario/spec.md),
> porque si no el formulario nace con una ficha de `bindings` que se borra al
> corte siguiente.

Hoy el modelo de un rol se puede escribir en dos sitios: el `binding` del
registro de modelos y el dial `llm_model_<rol>` de Nodos. El del panel gana en
silencio (`resolve_bindings`), así que Nodos parece heredar del registro cuando
el registro no manda. Y el registro no tiene editor: un operador ve «hereda:
gemma4» sin poder cambiarlo. Es el escritor doble que
[ADR-0045](../../../adr/0045-lo-publicado-manda-en-cada-tramo.md) prohíbe.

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
- **No cambia el mecanismo de la review.** Cada review sigue montando una
  vista del registro con sus modelos y la misma caché de puertos. El método
  pasa a llamarse `for_review`: cambia de dónde salen los modelos (diales, no
  `bindings` del YAML), no cómo se inyectan en la review (D6).
- **No toca las capacidades del modelo.** Son la
  [049](../049-capacidades-del-modelo/spec.md).
- **No se toca el motor.** Elegir motor (`review_engine`) sigue como está.

## Decisiones

| | Decisión | Por qué |
|---|---|---|
| D1 | **Se retira `bindings` del registro.** Una migración nueva (la siguiente versión libre tras la [049](../049-capacidades-del-modelo/spec.md), hoy `0017`; la `0018` ya está) copia cada `bindings[rol]` del `models_registry` publicado a su dial `llm_model_<rol>` si el dial está vacío, y después quita `bindings` del documento, en **una** revisión y la misma transacción. Un dial con valor (un modelo u `off`) se conserva: ya mandaba. Desde entonces, un dial vacío es **rol sin modelo**; `off` se sigue aceptando con el mismo significado, porque lo escriben los *pins* de una review (`panel_config`) y está en revisiones anteriores. `ModelsConfig` rechaza un documento con `bindings`, con un mensaje que nombra la migración `0017` y manda a Nodos. El valor de fábrica de `llm_model_correctness`, `llm_model_fixer` y `llm_model_verifier` pasa a ser el binding que tenía la siembra (`deepseek-v4-flash-revisor`, `deepseek-v4-flash` y `gemma4`). `MODELS_REGISTRY_SEED` no se toca: la `0006` ya está publicada. `models_registry_factory()` devuelve esa siembra con la tabla de la `0016` y sin `bindings`. | Es la única forma de que exista un solo sitio. Copiar a los diales vacíos conserva exactamente el modelo con el que corre hoy cada rol, y respetar los diales con valor no cambia ninguna review. Sin mover la fábrica de Nodos, «Restaurar valores» dejaría la review sin personas. Editar la siembra de `0006` dejaría una base nueva sin `bindings` que copiar y con los diales vacíos de la `0002`. *(Origen: D15.)* |
| D2 | **Una sola clave por dato.** Los modelos, sus capacidades, los proveedores y los `params` se editan en el registro porque no tienen otro sitio. El modelo de cada rol solo existe en el dial. La ficha de un modelo (056) enseña qué roles lo usan y enlaza a Nodos. Se recoge en un ADR nuevo. | Hoy hay dos escritores para el mismo dato y el del panel gana en silencio. Un binding sin editor seguiría siendo un segundo sitio: un operador vería «hereda: gemma4» sin poder cambiarlo. *(Origen: D8.)* |
| D3 | **La migración va antes que el rechazo.** El cargador estricto se activa en el mismo commit que la migración, y la migración se aplica antes de que el worker lea el registro. Si un despliegue actualiza solo el worker (sin migrar), el arranque falla con un mensaje que nombra la migración. | Un documento viejo que el cargador nuevo rechaza deja el worker sin arrancar sin decir por qué. El orden importa más que la velocidad. |
| D4 | El aviso de deriva de `review_detail` compara **siempre con el dial**. Un dial vacío es «sin modelo», no «hereda». Un rol que la review usó y hoy está vacío sale como deriva; un rol que hoy tiene un modelo distinto, también. | Es lo único que el operador puede accionar: cambiar el dial. Comparar con un binding inexistente no se puede arreglar. |
| D5 | El worker sondea (`probe`) los modelos que nombran los diales publicados, no los de `bindings`. Sin diales con `llm`, no sondea nada, y el arranque lo dice. | `probe` existe para pillar un typo antes de la primera review; con `bindings` desaparece la única lista que tenía. |
| D6 | **`with_bindings` desaparece.** `resolve_roles(dials)` devuelve el mapa `{rol: modelo o None}`: vacío y `off` son `None`, y no consulta el registro. `ModelRegistry.for_review(roles)` devuelve otra instancia con esos roles, los mismos proveedores y modelos y la misma caché de puertos. Ahí se comprueba que el modelo existe, que es `chat` y que el verificador no comparte modelo con una persona. `engines.check_choice` lo repite al publicar, sobre los diales, y exige al menos una persona cuando el motor es `llm`. | El criterio «ningún fichero menciona `bindings`» es incompatible con el identificador `with_bindings` y con `ModelsConfig(bindings=...)`. Devolver un `dict` dejaría la review sin registro. El método nuevo conserva el mecanismo y pierde la palabra. |
| D7 | `model_for` y `probe` leen el mapa de roles de **esa** instancia. El registro base lo llena `from_settings` con los diales publicados; la clave de caché de `RegistryProvider` incluye esos diales. El registro de una review lo llena `for_review` con la foto del hilo, así que reanudar no sigue un dial publicado después (ADR-0042). El anuncio deja de llevar `bindings`. | Si `model_for` leyera siempre los diales publicados, una review en curso cambiaría de modelo al publicar. El anuncio no necesita el mapa: el panel ya tiene los diales. |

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
| `ModelsConfig` valida que cada binding existe, es `chat` y que el verificador es independiente | Lo valida `engines.check_choice` al publicar, sobre los diales; `for_review` lo repite al montar la review |
| `with_bindings` instancia `ModelsConfig(bindings=chosen)` | `for_review(roles)` devuelve un `ModelRegistry` con ese mapa; no hay `bindings` que instanciar (D6) |
| `model_for`, `probe` y el anuncio leen `config.bindings` | `model_for` y `probe` leen el mapa de la instancia; el anuncio no lleva `bindings` (D7) |
| Anuncio de motores: `llm.bindings` | Sale del anuncio; el panel ya tiene los diales |
| `pinned_drift` compara un dial vacío con el binding anunciado | Compara con el dial: vacío es «sin modelo» (D4) |
| El worker sondea los modelos de `bindings` al arrancar | Sondea los modelos que nombran los diales publicados (D5) |
| El log de arranque lista `rol=modelo` del documento | Lista lo resuelto de los diales |

### Orden de la migración `0017`

1. Lee el `models_registry` vigente. Si no trae `bindings`, no escribe nada.
2. En la misma revisión (actor `migracion-0017`) y dentro de la transacción de
   las migraciones: para cada `bindings[rol]`, si el dial `llm_model_<rol>`
   está vacío, copia el modelo; después quita `bindings`.
3. Nunca al revés dentro de esa función: quitar antes de copiar dejaría los
   roles sin modelo si alguien parte la función.

Una segunda revisión no sobrevive a un fallo que la primera no sobreviva: las
dos quedarían en la misma transacción. El orden se guarda en el código, no en
dos números de revisión.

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
  cargador rechace. `models_registry_factory()` no trae la clave.
  `MODELS_REGISTRY_SEED` sí la conserva: es el pasado de la `0006`.
- `for_review(roles)` construye el registro de la review y no instancia
  `ModelsConfig` con `bindings` (D6). `model_for` y `probe` leen el mapa de la
  instancia; el anuncio no lleva `bindings` (D7).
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
  ([ADR-0015](../../../adr/0015-registro-declarativo-de-modelos.md),
  [ADR-0042](../../../adr/0042-motor-y-modelo-por-review.md) y
  [ADR-0046](../../../adr/0046-la-configuracion-de-despliegue-pasa-a-diales.md))
  llevan la nota de la parte que sustituye, con fecha.
- `CONTEXT.md` (**Registro de modelos**, **Binding**, **Anuncio de motores**,
  **Rol**) y `docs/arquitectura.md` describen el registro sin `bindings` y el
  dial vacío como rol sin modelo.
- `make ci` en verde y el *gold set* se reproduce sin regrabar.

## Preguntas abiertas

Ninguna. **Binding** se queda en `CONTEXT.md` con la nota «retirado en 055».
