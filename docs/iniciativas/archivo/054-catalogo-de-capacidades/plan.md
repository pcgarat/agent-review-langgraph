Última modificación: 2026-12-07 | Creado: 2026-12-07

# Plan: catálogo de capacidades

## Overview

Un puerto `ModelCatalog` y un adaptador de `models.dev/api.json` que `web`
consulta al servir `GET /api/models/catalog`. La sugerencia viaja junto a lo
que el registro ya declara. No hay escritura, ni botón, ni lectura al montar
una review.

## Decisiones de implementación

- **Módulo.** `catalog/ports.py` (protocolo y `CatalogEntry`) y
  `catalog/models_dev.py` (el único que parsea el JSON). La respuesta HTTP
  vive en `web/catalog_api.py`: junta el registro publicado con el puerto.
- **`knows`.** `suggestions` devuelve lista vacía tanto si la fuente falló como
  si el `base_url` no está. Sin un segundo dato, la API no puede decir el
  motivo. `knows` es verdadero solo cuando la lectura llegó y la URL está. La
  API mira `read_at` antes: una fuente caída no se presenta como URL desconocida.
- **`kind`.** Salida con texto → `chat`, salvo entrada solo audio → `stt`.
  Salida solo audio → `tts`. El resto, `null`. No se infiere embedding ni
  rerank: models.dev los declara como texto.
- **Caché.** Un `ModelsDevCatalog` por proceso, en `app.state.model_catalog`,
  con un candado durante la descarga. 24 h si hubo lectura; 60 s si falló. El
  reloj se inyecta en los tests. El cliente HTTP también: la suite no sale a
  la red. La normalización quita la barra final, pasa el host a minúsculas y
  descarta `:443` / `:80`.
- **Registro.** Se lee lo publicado (`published_settings`). Postgres caído es
  `503`, igual que `/api/config`. Un registro que no carga también: no es un
  fallo de la fuente.
- **Worker.** No importa `agent_review.catalog`. Un test recorre `src` y lo fija.

## Orden y dependencias

1. Puerto y adaptador, con el fixture congelado.
2. Respuesta HTTP y la sesión.
3. Documentos vivos.

El botón y el formulario esperan a la 056. No hay dependencia de la 055.

## Checkpoints

- El adaptador casa `https://api.nan.builders/v1` con y sin barra final, cachea
  24 h y no reintenta un fallo antes de 60 s.
- `GET /api/models/catalog` exige sesión, devuelve el alias
  `deepseek-v4-flash-revisor` con la sugerencia de `deepseek-v4-flash` y, con
  la fuente caída, `200` y `available: false`.
- `make ci` en verde.

## Riesgos

| Riesgo | Qué se hizo |
|---|---|
| El catálogo va por detrás de la documentación de nan | La respuesta lleva `source` y `read_at`. Nada se publica solo |
| `web` sin salida a internet | `200` con `available: false`. La red `reviews` ya tiene salida; no se toca Compose |
| Esquema de models.dev | El fixture congelado fija la forma que el adaptador acepta |
| Una caché de 24 h sirve un alta reciente como desconocida | La fecha va en la respuesta. No hay `?refresh=1` (pregunta abierta de la spec) |
