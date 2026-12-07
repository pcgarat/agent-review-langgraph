Última modificación: 2026-12-07 | Creado: 2026-12-07

# Todo: registro de modelos con formulario

Spec aprobada el 2026-12-07.

## Bloque 1 — documento

- [x] **RM1** Módulo del registro en el escritorio: lee y escribe el documento conservando `version` y `protocol`, omite un número vacío, convierte el par clave-valor que es un número y rechaza un nombre repetido.
- [x] **RM2** Aplicar sugerencias: **Cargar lo que falte** solo rellena `context_window` y `max_output_tokens` vacíos; **Cargar del catálogo** pide confirmación si el declarado difiere; ninguno escribe `kind`. Cuenta los `chat` sin ventana y lista los roles cuyo dial es esa clave.

Checkpoint: `npm test` del módulo.

## Bloque 2 — lectura para el formulario

- [x] **RM3** `POST /api/models/catalog` con el `models_registry` del borrador, la misma forma que el `GET`, sesión, y `400` si el borrador no carga. Los presupuestos de salida de personas, bucle, verificador y corrector viven en un solo sitio; los adaptadores lo importan y `GET /api/config` lo devuelve como `output_budgets`.

Checkpoint: `pytest tests/test_web_model_catalog.py tests/test_web_config_api.py`.

## Bloque 3 — fichas

- [x] **RM4** Sección Registro de modelos: una ficha por proveedor y una por modelo, un control por campo, sin YAML. Escribe el borrador de `models_registry`. Alta de proveedor y de modelo. El nombre del proveedor queda fijo. Restaurar lo publicado y la fábrica siguen en la cabecera.
- [x] **RM5** Confirmar al renombrar un modelo que algún rol usa, con la salida que también actualiza esos diales y la que los deja. Borrar uno usado pide confirmación y no los reescribe. El `400` de `models_registry` sale bajo el campo que el mensaje nombra. La ficha enlaza a Nodos.

Checkpoint: `npm test` de `RegistrySection` y `make escritorio-check`.

## Bloque 4 — catálogo, marcas y conflicto

- [x] **RM6** **Cargar del catálogo** y **Cargar lo que falte** sobre el `POST` del borrador. Enseñan fuente y fecha. Con `available: false`, o en el ejemplo, salen deshabilitados con el motivo. No publican.
- [x] **RM7** Un `chat` sin `context_window` se marca y la cabecera dice cuántos hay. Si `output_budgets` trae un pedido mayor que el techo, la ficha lo dice junto al techo y publicar sigue.
- [x] **RM8** Un `409` al publicar lee `GET /api/config` y el borrador pasa a ser ese documento, con el aviso visible. Si la lectura falla, queda Recargar.

Checkpoint: `npm test` del espacio de trabajo y de la sección.

## Bloque 5 — textos y documentos vivos

- [x] **RM9** La ayuda de `models_registry` en el escritorio y en la SPA, y el resumen de la sección, dejan de decir que el registro da el modelo de cada rol. La nota de la sección dice que Nodos tarda hasta 60 s en enseñar un modelo recién publicado.
- [x] **RM10** `docs/operacion.md` (el registro ya no se edita como YAML en el escritorio; el `POST` del catálogo y `output_budgets`), `docs/arquitectura.md`, `docs/desarrollo.md`, `CONTEXT.md` si entra un término, y el índice.

Checkpoint: `make ci`.
