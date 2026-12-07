Última modificación: 2026-12-07 | Creado: 2026-12-07

# Plan: registro de modelos con formulario

## Overview

Revisión → Registro de modelos deja el YAML y pasa a fichas. Cada ficha escribe
el dial documento `models_registry` en el borrador que ya publica el escritorio.
Un botón trae del catálogo el contexto y la salida máxima del modelo que se está
editando, aunque todavía no esté publicado. La ficha nombra los roles que usan
el modelo y señala un `chat` sin ventana. El 2026-12-07 quedaron confirmadas
la lectura del catálogo sobre el borrador, el aviso de techo con
`output_budgets` y las dos salidas al renombrar. La spec quedó aprobada el
2026-12-07.

## Decisiones de implementación

- **Un solo borrador.** La sección llama a `workspace.update('models_registry', …)`
  con el JSON del documento, igual que Nodos hace con `node_prompts`. No hay un
  segundo estado. `models_registry` pasa a `composite: true` y desaparece el
  `YamlField`. Publicar sigue siendo el `POST /config` de todo el formulario.
  Restaurar lo publicado y restaurar la fábrica se quedan en la cabecera de la
  sección: quitar el YAML no puede llevarse esos dos botones.
- **El catálogo se pide sobre el borrador.** `GET /api/models/catalog` solo
  conoce el registro ya publicado, así que no puede rellenar un modelo que se
  acaba de dar de alta ni un `base_url` o un `api_model` que aún no se ha
  publicado. Se añade `POST /api/models/catalog` con el objeto del borrador y la
  misma respuesta. No valida nada nuevo: usa `load_models_config`. Si el
  borrador no carga, responde `400` con el mensaje de siempre y no escribe. El
  `GET` se queda para el registro publicado. En el ejemplo del escritorio no hay
  servidor: los botones salen deshabilitados.
- **Los botones no publican y no tocan `kind`.** Rellenan `context_window` y
  `max_output_tokens`. **Cargar lo que falte** recorre todos los modelos y solo
  escribe los vacíos. **Cargar del catálogo** hace eso en una ficha y, si el
  valor declarado difiere, enseña los dos y espera confirmación. El `kind` del
  catálogo se muestra como texto, con la fuente y `read_at`. Un alias recibe la
  sugerencia de su `api_model`, que es lo que ya hace `catalog_document`. Con
  `available: false` los dos botones se deshabilitan y enseñan el motivo. Un
  modelo que el catálogo no conoce no deshabilita el resto: esa ficha enseña
  `reason` y no se rellena.
- **El recorte de la ficha no es el histórico.** `capped_from` nace en una
  llamada y ya se ve en la tarjeta del paso. Aquí se compara `max_output_tokens`
  con lo que piden los adaptadores (4096 personas, verificador y bucle; 2048 el
  corrector). Esos literales pasan a un solo sitio que importan los adaptadores
  y `GET /api/config` (`output_budgets`). El escritorio no los copia: si la
  respuesta no trae el campo, no hay aviso. Solo en un modelo `chat` con techo
  declarado y menor que algún pedido. No bloquea publicar.
- **Un `chat` sin `context_window` se marca en su ficha** y la cabecera cuenta
  cuántos hay. Publicar sigue. Los otros `kind` no entran en la cuenta.
- **El `400` sigue nombrando el dial.** El de contrato llega con
  `field: models_registry` y el modelo entre comillas en el texto que ya
  escribe el cargador. La ficha lo coloca bajo el control cuyo nombre aparece en
  el mensaje (`reasoning_min_max_tokens`, `api_key`, …). Si no casa, queda el
  aviso de la sección. Renombrar o borrar un modelo que un dial usa no pide una
  comprobación nueva: `check_choice` ya responde `400` en `llm_model_<rol>`
  (`'nombre' no está en el registro`) cuando cambia el registro y el dial sigue
  apuntando al nombre viejo. El escritorio ya salta a esa fila.
- **La confirmación de un renombrado tiene dos salidas.** Nombra los roles. Una
  actualiza también esos `llm_model_<rol>` en el mismo borrador, que es el mismo
  dial que edita Nodos. La otra deja los diales quietos y el `400` de arriba es
  el que cumple el criterio. Borrar un modelo usado pide la misma confirmación
  y no reescribe los diales: o se cancela, o se publica y responde `400`.
- **El nombre de un proveedor queda fijo al crearlo.** Renombrarlo sería otro
  documento; los modelos que lo citan dejarían de cargar. Para cambiarlo se borra
  y se crea. La clave de un modelo sí se edita, con la confirmación de arriba.
- **Alta.** «Añadir proveedor» pide el nombre y crea la ficha. «Añadir modelo»
  pide la clave y un proveedor ya declarado; sin proveedores, no se ofrece. Un
  nombre repetido no se escribe.
- **Pares clave-valor.** `defaults` y `params`. Un valor que es un entero o un
  decimal, con signo opcional y sin exponente ni ceros a la izquierda, se guarda
  como número. El resto, como texto. Una clave o un valor vacíos no se publican.
- **`api_key`.** Vacío o `${VAR}`. El patrón se enseña bajo el campo; el servidor
  sigue rechazando un literal y una referencia que no sea clave de proveedor.
- **Un `409` sustituye el borrador por lo publicado.** Hoy `setEdited(null)`
  vuelve a la foto con la que se abrió la pantalla, que es la vieja. En el
  `409`, `publish` pide `GET /api/config`, deja ese documento como borrador y
  conserva el aviso. Si la relectura falla, el aviso sigue y el botón Recargar
  hace el mismo viaje. Vale para todos los diales: el registro no es un caso
  aparte.
- **Nodos no cambia de control.** La ficha lista los roles cuyo dial, en el
  mismo borrador, es esa clave, y un enlace llama a `setSection('nodos')`. El
  desplegable de Nodos sigue saliendo del anuncio del worker
  (`ANNOUNCE_INTERVAL_S`, 60 s). La nota de la sección lo dice. No hay sondeo
  nuevo.
- **Textos.** El resumen de la sección, la ayuda de `models_registry` en
  `escritorio/src/config/catalog.ts` y la de
  `frontend/src/pages/config/catalog.ts` dejan de decir que el registro da el
  modelo de cada rol. Dicen que el registro son proveedores y modelos, y que el
  modelo del rol es el dial de Nodos. La SPA sigue en solo lectura.

## Orden y dependencias

1. Funciones puras del documento y de las sugerencias, sin pintar nada.
2. `POST /api/models/catalog` y `output_budgets` en `/api/config`. El segundo no
   depende del primero.
3. Fichas de proveedor y de modelo sobre el borrador único.
4. Botones del catálogo, marcas y el `409` que recarga. El `409` puede ir en
   paralelo con las fichas: no comparte código con ellas.
5. Textos de ayuda y documentos vivos.

```mermaid
flowchart TD
  puras[RM1 y RM2 documento]
  catalogo[RM3 POST del borrador]
  fichas[RM4 y RM5 fichas]
  botones[RM6 botones]
  avisos[RM7 marcas y presupuestos]
  stale[RM8 el 409 recarga]
  textos[RM9 textos]
  docs[RM10 documentos vivos]
  puras --> fichas
  puras --> botones
  catalogo --> botones
  fichas --> botones
  fichas --> avisos
  fichas --> textos
  botones --> docs
  avisos --> docs
  stale --> docs
  textos --> docs
```

## Checkpoints

- Tras RM1 y RM2: `npm test` del módulo del registro en el escritorio.
- Tras RM3: `pytest` de `test_web_model_catalog` y de `test_web_config_api`.
- Tras RM5: `npm test` de `RegistrySection` y `make escritorio-check`.
- Tras RM8: el test del espacio de trabajo cubre el `409` que pinta lo recién
  leído, no la foto vieja.
- Tras RM10: `make ci`.

## Riesgos

| Riesgo | Qué se hace |
|---|---|
| El `POST` del catálogo parece validación nueva | Responde con el cargador que ya tiene el `POST /config`. No añade reglas. No escribe |
| Un borrador a medias no puede pedir sugerencias | El `400` se enseña y los botones del resto esperan a que el documento cargue. No se rellena a medias un registro inválido |
| Comparar con 4096 y 2048 copia números que luego cambian | Los adaptadores importan el mismo sitio que sirve `/api/config`. Sin el campo, la ficha no inventa el aviso |
| El texto del `400` cambia y la ficha no acierta el control | El aviso de la sección sigue mostrando el mensaje entero |
| Dos operadores publican a la vez | El `409` tira el borrador local y pinta lo publicado. No hay fusión de modelos |
| El catálogo no está | Botones deshabilitados con el motivo. El formulario publica igual |
| Un modelo nuevo tarda en salir en Nodos | La nota dice los 60 s del anuncio. No se acorta el intervalo |
| `params` guarda una clave que el servidor no conoce | Igual que el YAML de hoy. El número sí viaja como número |
