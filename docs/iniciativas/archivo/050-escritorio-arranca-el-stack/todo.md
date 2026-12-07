Última modificación: 2026-12-07 | Creado: 2026-12-06

# Tareas: el escritorio arranca el resto

## Plano de control

- [x] **A1** Perfil `stack`, servicio `escritorio` y `./data/postgres`
- [x] **A2** `make up` solo del plano, con `.env` reducido a `POSTGRES_PASSWORD`
- [x] **A3** Copia de `pg_data` si la carpeta está vacía

## Arranque desde el escritorio

- [x] **A4** `data/stack.env`, `GET`/`POST /api/stack/env` sin devolver valores
- [x] **A5** `POST /stack/up` con argv fijo y sección Arranque

## Revisión

- [x] **A9** nginx manda el `Host` con puerto y espera 360 s en `/api/stack/up`
- [x] **A10** El arranque del perfil nombra sus servicios y no hereda el entorno
- [x] **A11** `make up` mira `PG_VERSION` desde un contenedor, para Postgres antes de copiar y conserva el resto de `.env`
- [x] **A12** `make status` lee `data/stack.env`; `parse_dotenv` deshace el escape de las comillas

## Cierre

- [x] **A6** Las semillas y una segunda migración no pisan datos
- [x] **A7** ADR-0056 y documentos vivos
- [x] **A8** *(humana)* `make up`, guardar una clave en Arranque y arrancar el resto
