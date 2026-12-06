Última modificación: 2026-12-06 | Creado: 2026-12-04

# Tareas: los diales viven solo en la base de datos

## B1 — Servidor

Checkpoint: `make test` en verde.

- [x] **DB1** `Settings` ignora los diales del entorno y del `.env`, y avisa en el log.
- [x] **DB2** `claude_model` vale `claude` por defecto y `CLAUDE_UPSTREAM` se retira.
- [x] **DB3** Migraciones numeradas con `schema_migrations` y cerrojo; `0001` es el
  esquema de hoy.
- [x] **DB4** Migración `0002_diales_iniciales`: documento completo con lo publicado,
  o si no los valores escritos del `.env`.
- [x] **DB5** `/api/config` con `initial` publicado y `factory`; `POST /config`
  guarda el documento entero.
- [x] **DB6** Tests: filtro del entorno, migraciones, siembra y contrato.

## B2 — Entorno

Checkpoint: `make env-check` y `tests/test_compose.py` en verde.

- [x] **DB7** Retirar los diales y `CLAUDE_UPSTREAM` de `secrets/dev.env` y de
  `docker-compose.yml`.

## B3 — Escritorio

Checkpoint: `make escritorio-check` en verde.

- [x] **DB8** «Restaurar» vuelve a lo publicado, la fila dice «Publicado» y hay un
  botón «Valor de fábrica».

## B4 — Documentación

Checkpoint: `make ci` en verde.

- [x] **DB9** ADR nuevo que sustituye esa parte de ADR-0031; `CONTEXT.md`,
  `docs/operacion.md`, `docs/arquitectura.md` y `docs/desarrollo.md` al día.
- [x] **DB10** *(humana)* `make up` contra el Postgres de desarrollo: `panel_config`
  pasa a la revisión 3 con las 32 claves, conserva lo publicado (`review_engine=llm`,
  `llm_model_fixer`, los techos de Claude) y trae `review_tools_roles=correctness`;
  el escritorio lo pinta así. Hecho el 2026-12-05: el `web` aplicó `[1, 2]`, el
  worker no repitió ninguna y `/api/config` devuelve la revisión 3 con 32 diales.
