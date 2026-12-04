Última modificación: 2026-12-04 | Creado: 2026-12-04

# Plan: los diales viven solo en la base de datos

## Overview

Primero cambia el servidor: se ignoran los diales del entorno, se crean las
migraciones y el contrato de `/api/config` pasa al documento completo. Después se
retiran las variables de `secrets/dev.env` y de `docker-compose.yml`, se ajusta el
escritorio y, al final, se ponen al día los documentos vivos. Así nunca hay un
momento en que una review use valores distintos de los de hoy.

## Decisiones de implementación

- **Filtro del entorno:** `Settings.settings_customise_sources` envuelve las fuentes
  `env_settings` y `dotenv_settings` y quita las claves con `Dial`. Los argumentos
  de inicio (`Settings(llm_max_findings=…)`, que usan los tests) siguen entrando.
- **Migraciones:** módulo `agent_review.migrations` con una tupla de `Migration`
  (versión, nombre y función que recibe la conexión). Las aplica `apply_migrations`
  en una transacción con `pg_advisory_xact_lock`. `schema_migrations` entra en
  `config_store.TABLES` para que `make reset` la conserve junto a las tablas que
  describe.
- **Contrato:** `GET /api/config` devuelve `values` (el documento guardado),
  `initial` (lo efectivo: defaults del código con el documento encima) y `factory`
  (los defaults del código). `POST /config` guarda todas las claves.
- **`initial_values(settings, document)`** es la única definición de «lo
  publicado efectivo». La usan la API y el diff de `painted`.

## Orden y dependencias

```mermaid
flowchart TD
  A[B1 servidor: filtro, migraciones, contrato] --> B[B2 entorno: dev.env y compose]
  A --> C[B3 escritorio]
  B --> D[B4 documentación y cierre]
  C --> D
```

## Checkpoints

- **B1:** `make test` en verde. Los tests de la migración pasan contra Postgres si
  está disponible y, sin él, contra la lógica pura de la siembra.
- **B2:** `make env-check` y `tests/test_compose.py` en verde. `grep` de los 32
  nombres en `secrets/dev.env` y `docker-compose.yml`: cero resultados.
- **B3:** `make escritorio-check` en verde.
- **B4:** `make ci` y `make docs-check` en verde.

## Riesgos

- `make up` sobre un Postgres con overrides publicados: la siembra los conserva.
  Lo cubre un test.
- Un hilo anterior a 036 sin motor en su foto monta con el motor por defecto del
  código (`llm`) en vez del `REVIEW_ENGINE` del entorno. Ahora mismo no queda
  ninguno en vuelo de esa época. Se acepta.
