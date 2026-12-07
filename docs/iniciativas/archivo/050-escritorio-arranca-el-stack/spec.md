Última modificación: 2026-12-07 | Creado: 2026-12-06

# El escritorio arranca el resto del stack

> **Estado:** implementada
>
> **Implementada:** 2026-12-07. El arranque vive en `/api/stack/env` y
> `POST /stack/up` ([ADR-0056](../../../adr/0056-el-escritorio-arranca-el-resto.md)),
> los secretos del perfil en `data/stack.env` y los datos de Postgres en
> `data/postgres`. La PR #64 entró en `main` y el smoke se hizo con `make up`.

`make up` levantaba todo el Compose y el `.env` salía de `secrets/dev.env`.
Quien abre el escritorio para configurar no necesita el worker ni el gateway
en marcha, y los datos de Postgres tienen que seguir en una carpeta del host
cuando se para y se vuelve a levantar.

## Objetivo

`make up` levanta el escritorio y lo que necesita (Postgres, Redis, `web`,
`stack-status`). `.env` queda con `POSTGRES_PASSWORD`. El resto se configura
en Despliegue → Arranque y se arranca desde ahí. Los datos de Postgres viven
en `data/postgres` y una migración no pisa lo que ya está publicado.

## No-objetivos

- No se guardan secretos en `panel_config`.
- No se monta el socket de Docker en `web`.
- No se reescribe `secrets/dev.env`.
- Redis sigue en su volumen con nombre.

## Decisiones

| # | Decisión | Por qué |
|---|---|---|
| D1 | Sin perfil solo arranca el plano de control. El perfil `stack` lo arranca `stack-status` con un argv fijo. | El socket no entra en el proceso del navegador ([ADR-0051](../../../adr/0051-el-panel-no-monta-el-socket.md)). |
| D2 | Los secretos del perfil viven en `data/stack.env`. La pantalla dice si están puestos y no devuelve el valor. | Un secreto en el historial no se puede retirar ([ADR-0056](../../../adr/0056-el-escritorio-arranca-el-resto.md)). |
| D3 | Postgres usa `./data/postgres`. Si el volumen `pg_data` tiene datos y la carpeta no, se copian. | `./var` entra en `api` y `worker`. |
| D4 | `apply_migrations` no reaplica una versión, y las semillas no sustituyen una clave publicada. | La carpeta y `schema_migrations` van juntas. |

## Diseño

`escritorio` es nginx con el build de Vite y reenvía `/api`, `/config` y
`/healthz` a `web`. `make up` construye las imágenes del perfil y no las
arranca. Los bearers internos se generan al crear o al guardar el fichero si
faltan.

## Riesgos

- `stack-status` puede leer el fichero porque monta el repo. Quien entra en
  ese contenedor ya tiene el demonio.
- Una carpeta `data/postgres` vacía, sin el volumen antiguo, es una base
  nueva. La copia solo ocurre cuando el volumen existe y la carpeta no tiene
  `PG_VERSION`.

## Criterios de hecho

- `make up` no materializa `secrets/dev.env` ni levanta el perfil `stack`.
- `GET /api/stack/env` no incluye valores. `POST /api/stack/up` exige operador.
- Una segunda `apply_migrations` no cambia `panel_config` ni `panel_users`.
- `make docs-check` pasa.

## Enmiendas

- **2026-12-07, tras la revisión.** `.env` conserva lo que no está en
  `data/stack.env` (`COMPOSE_PROJECT_NAME`, `PANEL_PORT`): reducirlo a una
  clave cambiaba el proyecto de Compose y sus volúmenes. `web` escucha en 8090
  dentro de la red. El arranque del perfil nombra sus servicios y corre con un
  entorno mínimo. La copia de `pg_data` para antes `postgres`. Detalle en
  [ADR-0056](../../../adr/0056-el-escritorio-arranca-el-resto.md).

## Preguntas abiertas

Ninguna.
