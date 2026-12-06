# ADR-0054 — El token de twg se sustituye en un fichero, no en lo publicado

- **Estado:** Aceptado
- **Fecha:** 2026-12-05. Corrección 2026-12-06: la sección vive en Despliegue, no en Parámetros.

## Contexto

`TWG_BBC_TOKEN` caduca. Cambiarlo era editar el entorno y recrear el worker.
Publicarlo con los diales lo dejaría en `panel_config` y en su historial, y el
proceso en marcha no lo vería: `get_settings()` está cacheado y `twg` hereda el
entorno del padre ([ADR-0031](0031-configuracion-desde-el-panel.md),
[ADR-0013](0013-secretos-por-entorno-fail-closed.md)).

La sesión de Claude ya tiene el otro camino: un fichero `0600` que el panel
escribe después de probar el token. Reiniciar el contenedor
([ADR-0052](0052-reinicio-de-un-servicio.md)) vuelve a cargar el mismo entorno
y no rota nada.

## Decisión

1. La sesión de Claude y `TWG_BBC_TOKEN` se cambian desde Despliegue →
   Credenciales. No entran en `POST /config`. La respuesta no lleva el valor.
2. El de twg, si se sustituye, vive en `/var/vcs-token/twg-bbc-token`, modo
   `0600`. Lo escribe `web`. El worker lo pone en el entorno del hijo en cada
   `twg`. `claude-runner` lo usa en el fetch solo donde hoy leería
   `TWG_BBC_TOKEN`. `CLAUDE_GIT_TOKEN` sigue ganando.
3. Sin fichero, vale el entorno. El fichero no dispensa el secreto de arranque.
   Mientras exista, gana también a un `make env-edit`. Quitarlo es «Volver al
   del arranque» y no toca el entorno.
4. Antes de escribir se hace un `GET` al repositorio publicado. Si falta el
   espacio, el repo, o Bitbucket rechaza el token, no se escribe nada. `web`
   no ejecuta `twg`.
5. El volumen lo montan `web` (escritura) y `worker` y `claude-runner`
   (lectura). `api` no lo monta.

## Consecuencias

- Otra máquina, o este host sin el volumen, vuelve al token cifrado.
- El espacio y el repo del repositorio siguen contando al volver a arrancar.
  La prueba usa lo publicado; el worker, lo que tenía al arrancar.
- Un token que Bitbucket acepta y `twg` rechaza por sitio o usuario no se
  corrige desde aquí: sitio y usuario siguen siendo diales de arranque.

## Alternativas descartadas

- **Publicarlo como dial.** Queda en el historial de Postgres y el proceso no
  lo relee.
- **Reescribir `secrets/dev.env` desde el panel.** El contenedor no tiene la
  llave de age, y el proceso ya arrancado no ve el fichero.
- **Reiniciar el worker después de editar el entorno.** El panel no edita el
  entorno, y el reinicio de [ADR-0052](0052-reinicio-de-un-servicio.md) carga
  el que ya tenía.
