# ADR-0060 — Cada contenedor del stack deja leer su log desde Servidores

- **Estado:** Aceptado
- **Fecha:** 2026-12-07

Acota el punto 1 de [ADR-0051](0051-el-panel-no-monta-el-socket.md) («no salen
el comando, los montajes ni el entorno»), el punto 2 de
[ADR-0052](0052-reinicio-de-un-servicio.md) («solo añade `POST …/restart`») y
el no-objetivo de [ADR-0058](0058-log-del-arranque.md) («no es un visor de
`docker logs`»). Iniciativa [057](../iniciativas/archivo/057-log-de-cada-contenedor/spec.md).

## Contexto

Para saber por qué un worker se cae o por qué `api` no contesta, el operador
sale a una terminal con `make logs S=…`. El escritorio ya tiene un panel de
log, pero solo enseña lo que hace «Arrancar el resto». El socket de Docker
vive en `stack-status` y el panel no lo monta; el log de un contenedor es, sin
embargo, el dato que más se pide al diagnosticar.

## Decisión

1. `stack-status` publica `GET /stack/{service}/logs?tail=N` sobre el contenedor
   que `choose_container` elige para ese servicio en **este** proyecto Compose.
   La llamada al demonio es
   `GET /containers/{id}/logs?stdout=1&stderr=1&timestamps=1&follow=0&tail=N`.
   Un servicio fuera de `LOGGABLE_SERVICES` es `404` sin hablar con el demonio.
   Ese conjunto hoy es el mismo que la lista blanca de
   [ADR-0052](0052-reinicio-de-un-servicio.md) y se nombra aparte: ampliar uno
   no amplía el otro. `N` vale 2000 por defecto y admite 1–5000. La lectura es
   una ventana de los últimos 2 MiB, sin acumular el cuerpo; `truncated: true`
   significa que faltan las primeras. En ese trozo, si el corte partió una
   trama, se descarta hasta la primera cabecera válida y la trama final
   incompleta. Ese descarte del principio solo ocurre cuando hubo corte: un
   cuerpo que no empieza por cabecera es texto de TTY. El plazo del socket es
   de 10 s. `web` espera 15 s.
2. La respuesta es `{service, container, at, truncated, lines}`, con cada línea
   `{at, stream, text}`. Separa stdout de stderr por la cabecera de 8 bytes de
   Docker y, si el contenedor tiene TTY, lee el texto tal cual.
3. Cada línea se redacta antes de salir de `stack-status`. Qué es secreto es
   la regla de [ADR-0058](0058-log-del-arranque.md) 3: el valor de cada clave
   secreta de `.env` y `data/stack.env` con 6 caracteres o más y la contraseña
   de cualquier URL con credenciales. Cada aparición pasa a `•••`, salvo la
   que cae dentro del nombre del contenedor, del servicio o del proyecto. El
   mismo valor, fuera de ese nombre, se tapa. `LaunchLog` no cambia: sigue
   quitando de su lista el secreto que forma parte de un texto público, porque
   allí el secreto va dentro de las rutas que se enseñan.
4. `GET /api/stack/{servicio}/logs?tail=N` en `web` reenvía al operador; el
   lector recibe `403`. Sin `stack-status`, `502`. El cuerpo de Docker no se
   reenvía tal cual: `web` valida el contrato antes de contestar.
5. El escritorio pone **Logs** en las mismas filas que **Reiniciar** y abre una
   pestaña `containerLog` por servicio, en el grupo del log del arranque. La
   pestaña lee al montarse, al subir `nonce` (la segunda pulsación de **Logs**)
   y al pulsar **Recargar**. No sondea y no tiene almacén propio.

## Consecuencias

- El operador ve la salida de `api`, `worker`, `fix-worker`, `sandbox-runner`,
  `claude-runner` y `teams-bot` sin salir del escritorio. No ve la de `web`,
  Postgres, Redis, el gateway ni `stack-status`.
- La guarda sigue siendo el código: un verbo de lectura, una lista blanca, el
  proyecto propio y una ruta fija. Quien entre en `stack-status` tiene el
  demonio, igual que antes.
- Un secreto que un servicio genera o lee fuera de los dos ficheros (el token
  del gateway, una clave que venga de la base de datos) no se redacta. Lo
  limitan `LOGGABLE_SERVICES` y el `403` del lector, que ya tiene `make logs`.
  Un secreto que coincide con un nombre se deja en claro solo en ese tramo.
- **Matiz (2026-12-07, antes de aceptarlo).** La ruta pública es
  `GET /stack/{service}/logs`, no la del demonio. El corte conserva el final
  y realinea las tramas. La redacción es por tramos, no la de `reveal`.
- **Matiz (2026-12-07).** Al realinear un corte, una cabecera de stdin
  (stream 0) no cuenta: un byte de menos la imita y vaciaba el volcado.
  `at` de una línea es `""` cuando el texto no trae marca temporal. Si
  `STACK_DOTENV` y `STACK_ENV_FILE` no nombran un fichero legible, la ruta
  responde `502` y no devuelve líneas.
- La superficie de `stack-status` crece: es el proceso con el socket y ahora
  también vuelca salidas. No se añade `follow` ni elección libre de contenedor.

## Alternativas descartadas

- **`docker logs` desde `web`.** Pondría el socket en el panel, que es lo que
  [ADR-0051](0051-el-panel-no-monta-el-socket.md) descarta.
- **Seguir el log en vivo (SSE o sondeo).** El hilo de `stack-status` se
  quedaría leyendo mientras el operador mira, y una pestaña abierta costaría un
  `GET` al demonio por segundo. Un volcado con **Recargar** basta para
  diagnosticar.
- **Reenviar al navegador el JSON de Docker.** Lleva la ruta del host, el
  entorno y el comando. La respuesta se reduce al servicio, el contenedor, la
  hora y las líneas.
- **Quitar el secreto de la lista, como el arranque.** Con
  `POSTGRES_PASSWORD=reviews` y un contenedor `reviews-worker-1`, la URL de
  Postgres saldría con la contraseña a la vista. Aquí solo se respeta el tramo
  del nombre.
- **Un almacén global, como el del log del arranque.** Allí hay un solo log,
  sondeo y varios lectores. Este volcado lo pide la propia pestaña; recargar
  la que ya está abierta sube `nonce` en sus params.
