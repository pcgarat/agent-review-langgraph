# ADR-0051 — El panel no monta el socket de Docker

- **Estado:** Aceptado
- **Fecha:** 2026-12-05
- **Matiz (2026-12-06):** Servidores pasó a la pestaña Despliegue. La decisión no cambia.

## Contexto

La sección Servidores tiene que enseñar el estado de cada contenedor
del stack y, al lado, qué hace. `docker ps` es la fuente: un `GET /healthz` no
ve al worker ni al `fix-worker` (no escuchan), ni al sidecar de egress, ni al
contenedor de un solo uso que ya terminó.

El socket del demonio que levanta este Compose es el del host. Montarlo en
`web` pondría el demonio detrás del proceso que habla con el navegador. El
sandbox ya tiene otro socket, el rootless, y no ve estos contenedores
([ADR-0011](0011-sandbox-runner-aislado.md)).

## Decisión

1. Un proceso aparte, `stack-status`, monta `/var/run/docker.sock` en solo
   lectura. Solo hace `GET`: se inspecciona para saber su proyecto Compose y
   lista los contenedores de ese proyecto. La respuesta es el nombre del
   servicio, el estado, la salud y el código de salida. No salen el comando,
   los montajes ni el entorno. *Precisión (2026-12-07):* el log del arranque
   del perfil sí enseña al operador las órdenes y los nombres de las variables,
   sin sus valores ([ADR-0058](0058-log-del-arranque.md)).
2. `web` no monta el socket. Pregunta `GET /stack` en la red interna
   (`STACK_STATUS_URL`, vacío si no hay a quién preguntar) y publica
   `GET /api/stack` con la sesión del panel. Un lector puede leerlo. Si el
   proceso no contesta, la respuesta es 200 con `available: false`.
3. El texto de cada contenedor vive en el escritorio
   (`escritorio/src/config/servers.ts`), no en esa respuesta. Sin lectura, la
   sección sigue explicando los servicios y dice «Sin lectura».
4. La sección no arranca ni para contenedores. Un `POST` al demonio no entra
   en este proceso. **Enmienda 2026-12-05:** [ADR-0052](0052-reinicio-de-un-servicio.md)
   acota este punto. Reiniciar un servicio de una lista blanca sí entra, y lo
   hace este mismo proceso. Sigue sin arrancar, parar ni reenviar la API.
5. `nan-gateway-token` termina a propósito. Salir con 0 se enseña como hecho,
   no como caída.

## Consecuencias

- Un fallo del socket deja el panel en marcha. Servidores enseña los textos y
  avisa que no pudo leer el estado.
- El socket sigue siendo la API entera del demonio. La guarda es el proceso:
  no reenvía la petición y no tiene otro verbo. Quien entre en ese contenedor
  tiene el socket. Por eso no lleva `env_file`, no publica puertos y tira las
  capacidades.
- Si Compose corre en un demonio cuya socket no es `/var/run/docker.sock`, hay
  que cambiar el montaje. El del sandbox (`/run/user/1000/docker.sock`) es otro
  demonio y no sirve para esta lista.
- Añadir un servicio a `docker-compose.yml` obliga a explicarlo en
  `servers.ts`. El test del escritorio compara los dos.

## Alternativas descartadas

- **Montar el socket en `web`.** Menos piezas, y el proceso que ya habla con el
  navegador podría crear contenedores con un fallo nuevo.
- **Sondear `/healthz` desde `web`.** No hace falta socket, y no dice si el
  contenedor existe. El worker, el de arreglos, el egress y el de un solo uso
  no tienen un puerto que el panel pueda mirar.
- **Botones de arrancar y parar.** Sería un `POST` al demonio desde una
  pantalla. El estado se mira; el ciclo de vida sigue siendo `make up` y
  `make down`. El reinicio acotado de
  [ADR-0052](0052-reinicio-de-un-servicio.md) no es este botón: no crea un
  contenedor que no existe ni para el stack.
