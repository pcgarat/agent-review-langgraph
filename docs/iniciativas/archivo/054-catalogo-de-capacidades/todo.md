Última modificación: 2026-12-07 | Creado: 2026-12-07

# Todo: catálogo de capacidades

## Bloque 1: puerto y adaptador

- [x] **C1** `ModelCatalog`, `CatalogEntry` y `ModelsDevCatalog` con caché de 24 h y TTL de error de 60 s
- [x] **C2** Fixture congelado de `api.json` y tests sin red (barra final, URL desconocida, tipos, fallo)

Checkpoint: `pytest tests/test_model_catalog.py`.

## Bloque 2: la ruta

- [x] **C3** `GET /api/models/catalog` con sesión, alias, motivos y `available: false`
- [x] **C4** El worker no importa el catálogo

Checkpoint: `pytest tests/test_web_model_catalog.py`.

## Bloque 3: documentos vivos

- [x] **C5** Arquitectura §2, operación §5, desarrollo, `CONTEXT.md` y el índice

Checkpoint: `make ci`.
