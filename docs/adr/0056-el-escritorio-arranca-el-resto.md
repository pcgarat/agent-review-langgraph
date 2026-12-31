# ADR-0056 — El escritorio arranca el resto del stack

- **Estado:** Aceptado
- **Fecha:** 2026-12-06

Sustituye el arranque de todo el Compose de
[ADR-0041](0041-el-sistema-arranca-entero.md) (puntos 1 y 2) y acota el «no se
arranca el stack desde la pantalla» de
[ADR-0052](0052-reinicio-de-un-servicio.md). El socket sigue fuera de `web`
([ADR-0051](0051-el-panel-no-monta-el-socket.md)). Los secretos siguen sin
entrar en `panel_config` ([ADR-0031](0031-configuracion-desde-el-panel.md),
[ADR-0054](0054-el-token-de-twg-se-sustituye-en-caliente.md)).

## Contexto

`make up` levantaba los quince servicios y exigía la llave de age y las
credenciales de terceros antes de que hubiera una pantalla. El operador que
solo quiere configurar no necesita el worker ni el gateway. Los diales ya
viven en Postgres. Lo que seguía en el entorno era el cableado y los secretos
de esos servicios, y meterlos en el historial de `panel_config` los dejaría
guardados para siempre.

`make down` no borra volúmenes. Un directorio nuevo de Postgres, en cambio, se
inicializa vacío y las migraciones siembran diales de fábrica. El volumen
`pg_data` no se ve en el host.

## Decisión

1. **Sin perfil, Compose levanta el plano de control:** `postgres`, `redis`,
   `web`, `stack-status` y `escritorio` (nginx en el puerto 5174, que reenvía
   el API a `web`). `make up` construye también las imágenes del perfil
   `stack` y no las arranca. No pide credenciales ni la llave de age.
2. **El perfil `stack`** agrupa `api`, `worker`, `fix-worker`,
   `sandbox-runner`, `claude-runner`, el gateway (token, proceso y egress) y
   `teams-bot`. Lo arranca `stack-status` con un argv fijo:
   `docker compose --profile stack up -d --no-build`, usando `.env` y
   `data/stack.env`. `web` reenvía `POST /api/stack/up` (operador y CSRF) y no
   monta el socket. Un `make up` posterior no revive el perfil.
   *Precisión (2026-12-07):* el detalle del fallo sigue fuera del `502`, pero
   queda en el log del arranque ([ADR-0058](0058-log-del-arranque.md)).
   Antes del `up`, un `compose rm -f` (sin `-s`) de esos mismos servicios
   quita los contenedores **parados**: guardan el id de la red con la que se
   crearon y, si la red se recreó, `up` fallaba con «network … not found».
   *Precisión (2026-12-07, [052](../iniciativas/archivo/052-log-del-arranque/spec.md)):*
   el `rm -f` ya no va antes de cada `up`. Solo corre si `up` falla con
   «network … not found», y después se repite el `up`. Borrar siempre perdía
   la salida de un contenedor caído.
   *Precisión (2026-12-07):* el `up` nombra los servicios del perfil, para no
   reconciliar el plano de control ni recrear `stack-status`, y Compose corre
   con un entorno mínimo y `PWD` igual al repo: el entorno del proceso gana a
   `--env-file`.
3. **Los secretos salen de `.env`.** `make up` conserva o genera
   `POSTGRES_PASSWORD` y quita las claves que ya guarda `data/stack.env`.
   *Precisión (2026-12-07):* el resto de `.env` se conserva; Compose lee de ahí
   `COMPOSE_PROJECT_NAME` y `PANEL_PORT`. `data/stack.env` (0600, fuera de git) lleva el resto. El escritorio
   dice si cada clave está puesta y no devuelve el valor. Los bearers internos
   se generan al guardar si faltan. La primera vez, si el fichero no existe,
   se importa lo que se pueda descifrar de `secrets/dev.env`. `web` lee de ese
   fichero, en cada uso, `CLAUDE_CHECK_TOKEN` y `SANDBOX_CONSOLE_TOKEN`.
   *Matiz del 2026-12-31:* de un secreto guardado, un operador ve los cuatro últimos
   caracteres, para saber cuál es. El resto no sale del servidor, y de uno con menos de
   16 no sale nada. Los bearers internos también se pueden escribir a mano.
   *Precisión (2026-12-07, [051](../iniciativas/archivo/051-arranque-sin-sudo/spec.md)):*
   `web` monta la carpeta `./data`, no el fichero, y al arrancar crea
   `stack.env` si falta, con los valores de fábrica, en 0600 y del dueño de la
   carpeta. Así un `docker compose up` sin `make up` no deja una carpeta de root
   en su lugar. `make up` lo sigue creando antes, con lo que pueda importar; si
   lo creó `web`, lleva una marca de fábrica y `make up` importa encima hasta
   que alguien guarde desde Arranque.
4. **Postgres usa `./data/postgres`.** No va dentro de `./var`, porque ese
   bind entra en `api` y `worker`. Si la carpeta no tiene `PG_VERSION` y el
   volumen `pg_data` sí, `make up` copia el volumen y no lo borra.
   *Precisión (2026-12-07):* antes para `postgres` y no copia si otro
   contenedor monta el volumen o si la carpeta tiene algo. Las
   migraciones no se reaplican: `schema_migrations` vive en esa carpeta, y las
   semillas dejan ganar lo ya publicado.

## Consecuencias

- AppArmor se sigue cargando en `make up`, y `claude-runner` lo necesita cuando
  el perfil arranque. *Precisión (2026-12-07):* ya sin `sudo`, desde un
  contenedor ([ADR-0057](0057-apparmor-sin-sudo.md)).
- Quien entre en `stack-status` tiene el socket y, por el montaje del repo,
  puede leer `data/stack.env`. La guarda sigue siendo el código: un argv, sin
  reenviar la API de Docker.
- `secrets/dev.env` deja de ser lo que Compose lee en cada arranque. Sigue
  siendo el inventario cifrado y el origen de la primera importación.
- Reiniciar un servicio de la lista blanca no cambia.
- *Precisión (2026-12-07):* `make down` pasa `--profile stack`. Sin ese perfil,
  Compose no incluye esos servicios y el `down` los deja en marcha. Sigue sin
  `-v`.

## Alternativas descartadas

- **Guardar los secretos en `panel_config`.** El historial los conservaría.
  Las imágenes que no leen Postgres (el gateway) solo aceptan entorno al
  crear el contenedor.
- **Montar el socket en `web`.** Es la alternativa que ADR-0051 descartó.
- **Poner `PGDATA` en `./var`.** Ese directorio entra en `api` y `worker`.
- **Seguir materializando `secrets/dev.env` en `.env`.** Dos fuentes, el
  fichero cifrado y la pantalla, se desviarían.
