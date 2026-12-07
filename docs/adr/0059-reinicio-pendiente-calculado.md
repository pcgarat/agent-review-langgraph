# ADR-0059 — El servidor calcula qué hay que reiniciar

- **Estado:** Aceptado
- **Fecha:** 2026-12-07

Iniciativa [053](../iniciativas/archivo/053-selector-de-proveedor-vcs/spec.md). Amplía
[ADR-0052](0052-reinicio-de-un-servicio.md) (qué se reinicia) y
[ADR-0056](0056-el-escritorio-arranca-el-resto.md) (arrancar el resto) con la
pregunta de **cuándo** hace falta.

## Contexto

Un dial con «Cuenta al volver a arrancar» no cambia el proceso que ya corre, y
una variable de `data/stack.env` tampoco. El escritorio no decía a qué servidor
afectaba ni si ya se había reiniciado. Hay dos casos distintos:

- Un **dial** vive en Postgres: basta con reiniciar el proceso que lo lee.
- Una **variable** de `data/stack.env` entra por `env_file` o por la
  interpolación de Compose: `docker restart` conserva el entorno con el que se
  creó el contenedor. Solo `compose up` la aplica, porque recrea el contenedor.

## Decisión

1. Cada dial que solo cuenta al arrancar declara qué servicios lo leen:
   `Dial(..., restart=frozenset({"worker"}))`. Es la única fuente del reparto.
   `GET /api/config` la manda como `startup`.
2. `stack-status` sirve `GET /stack/pending`. Para cada servicio del proyecto
   da su hora de arranque (`State.StartedAt`) y, para los del perfil `stack`,
   los **nombres** de las variables cuyo valor en el contenedor difiere del que
   daría hoy `compose config` con los mismos ficheros. Los valores no salen del
   proceso ni entran en el log.
3. `web` cruza esa respuesta con el historial de `panel_config`. Un servicio
   tiene reinicio pendiente por un dial si el valor publicado hoy de un dial que
   lee no es el que regía cuando arrancó. *(Matiz 2026-12-07: un cambio deshecho
   antes de reiniciar no avisa, y `web` solo lee el historial desde el arranque
   más antiguo.)* Un `$` literal sale de `compose config` como `$$`; se deshace
   antes de comparar. `GET /api/stack/pending` devuelve, por servicio,
   las razones (`dial` o `env`) y la acción: `recreate` si alguna es de entorno,
   `restart` si no.
4. El escritorio no guarda nada: pregunta. El botón Reiniciar lanza «Arrancar
   el resto» si hay algo que recrear y después reinicia los que solo tienen
   diales. `web` no está en la lista blanca de ADR-0052: el aviso da la orden
   manual.

## Consecuencias

- El aviso sobrevive a recargar, a otro operador y a un reinicio hecho a mano o
  con `make up`: desaparece cuando el contenedor arranca después del cambio.
- Un dial nuevo de arranque sin `restart` no avisará. Un test exige que todo
  servicio declarado exista en la lista blanca o sea `web`.
- `compose config` y una inspección por contenedor cuestan alrededor de un
  segundo. El escritorio lo pide al cargar, tras una acción y cada 30 s
  mientras hay algo pendiente, no en cada sondeo de Servidores.
- La comparación depende de que Docker y Postgres compartan reloj. En un solo
  host es así.

## Alternativas descartadas

- **Recordarlo en el navegador** (localStorage tras publicar). Es sencillo,
  pero se pierde al cambiar de máquina, no ve el reinicio hecho a mano y no ve
  lo que publicó otro operador.
- **Que cada proceso anuncie la revisión con la que arrancó.** Exige tocar
  todos los procesos, y algunos (`claude-runner`, `sandbox-runner`) no leen
  Postgres.
- **`compose up --dry-run`.** Diría qué se recrearía, pero su salida es texto
  para personas y cambia entre versiones de Compose.
- **Reiniciar siempre con `compose up`.** No reinicia un contenedor cuya
  configuración no cambió, así que un dial no se aplicaría.
