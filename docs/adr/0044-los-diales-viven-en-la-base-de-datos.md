# ADR-0044 — Los diales viven solo en la base de datos

- **Estado:** Aceptado (§5, el candado, sustituido por [ADR-0045](0045-lo-publicado-manda-en-cada-tramo.md))
- **Fecha:** 2026-12-04
- **Corrección:** 2026-12-06 — el enlace de la spec apunta a `archivo/` tras el cierre.

Sustituye dos puntos de [ADR-0031](0031-configuracion-desde-el-panel.md): «el valor
inicial de un control es el que `Settings` ya resolvió» y «el documento guardado solo
contiene las claves que se apartan de ese valor». El resto de ADR-0031 (catálogo en el
`metadata`, compare-and-swap, foto por review, techo de autonomía) sigue vigente.
Spec: [039](../iniciativas/archivo/039-diales-solo-en-base-de-datos/spec.md).

## Contexto

Un dial tenía dos fuentes. El valor de partida salía del `.env`, o del default del
código si faltaba ahí. `panel_config` solo guardaba lo que se apartaba de ese valor.
Cambiar el `.env` cambiaba en silencio lo que usaba cualquier dial que nadie había
tocado y el valor al que volvía «Restaurar». El `web` además tenía que interpolar los
32 diales en Compose para resolver el mismo valor de partida que el worker.

El esquema se creaba con `CREATE TABLE IF NOT EXISTS`. No había forma de escribir
datos una sola vez al desplegar.

## Decisión

1. **Un dial no se lee del entorno.** `Settings` sigue declarando el campo (tipo,
   `Dial` y default del código), pero sus fuentes de entorno y de `.env` descartan las
   claves con `Dial`. Una variable de dial que siga en el entorno se ignora y deja un
   aviso en el log. `make env-check` rechaza un dial en un fichero de entorno.
2. **El documento es completo.** `panel_config.overrides` lleva todos los diales con su
   valor. El valor publicado es el documento sobre los defaults del código. Un dial que
   falte en el documento toma su default hasta la siguiente publicación. Uno que ya no
   exista se ignora.
3. **Migraciones numeradas.** `agent_review.migrations` aplica, en orden y una sola
   vez, las migraciones pendientes, y anota cada una en `schema_migrations`. Lo hace
   `ensure_schema()` dentro de una transacción con un cerrojo consultivo, así que `web`
   y `worker` pueden arrancar a la vez. `0001` crea el esquema de 027. `0002` siembra el
   documento completo: lo ya publicado y, si no, los valores del `.env` de desarrollo
   del 2026-12-04, escritos en la propia migración.
4. **Publicado y de fábrica.** `GET /api/config` devuelve `initial` (lo publicado) y
   `factory` (los defaults del código). «Restaurar» vuelve a lo publicado y «Valor de
   fábrica» pone el default. `POST /config` guarda el formulario entero.
5. **El candado no fija un valor del entorno.** `PANEL_CONFIG_LOCK` sigue en el entorno.
   Un dial bloqueado no se cambia desde el panel y vale lo publicado.
6. **El destino del CLI es el dial `claude_model`.** `CLAUDE_UPSTREAM` se retira. Vacío
   se lee como `claude`. `CLAUDE_GATEWAY_MODEL` solo dice con qué modelo sondea el
   worker el gateway.

## Consecuencias

- Al desplegar, una review usa los mismos valores que antes: la siembra conserva lo
  publicado y, si no, los del `.env`.
- El `.env` ya no cambia el comportamiento de una review. Para cambiar un dial hay que
  publicarlo. Sin Postgres, en desarrollo, valen los defaults del código.
- `make eval` activa el bucle de lectura con `--tools`, no con `REVIEW_TOOLS_ROLES`.
- Un hilo anterior a 036 sin motor en su foto se reanuda con el motor por defecto del
  código, no con el del entorno.
- `make reset` conserva `schema_migrations` junto con las tablas de diales. Si la
  borrara sola, `0002` volvería a sembrar.

## Alternativas descartadas

- **Leer el entorno al ejecutar la migración.** Respetaría otro despliegue con otros
  valores, pero obliga a mantener las variables durante una versión más. No hay otro
  despliegue con diales propios.
- **Seguir guardando solo las diferencias contra los defaults del código.** Un cambio de
  default en el código cambiaría reviews en silencio, que es el problema que se quita.
- **Abortar el arranque si queda un dial en el entorno.** Rompería un `.env` viejo de
  otra máquina por algo que ya no tiene efecto. Basta con el aviso y con `env-check`.
- **Alembic.** Dos tablas y una siembra no justifican otra dependencia ni otro comando
  de despliegue.
