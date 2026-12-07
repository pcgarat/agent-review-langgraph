# ADR-0058 — El arranque del perfil `stack` deja un log que ve el operador

- **Estado:** Aceptado
- **Fecha:** 2026-12-07

Acota el «sin el stderr» de [ADR-0056](0056-el-escritorio-arranca-el-resto.md)
y el «no salen el comando, los montajes ni el entorno» de
[ADR-0051](0051-el-panel-no-monta-el-socket.md) 1 para el arranque del perfil.
Iniciativa [052](../iniciativas/archivo/052-log-del-arranque/spec.md).

## Contexto

«Arrancar el resto» respondía `502 no se pudo arrancar el resto` y nada más.
`stack-status` descartaba la salida de Compose y solo dejaba en su log de
contenedor el tipo de la excepción. Cuando la imagen se construyó sin el cliente
`docker` (en Debian 13, `docker.io` es solo el demonio), el operador no tenía
forma de saberlo desde el escritorio.

## Decisión

1. `stack-status` guarda en memoria el log del **último** arranque: hasta 5000
   líneas con `seq`, hora, tipo (`paso`, `salida`, `error`) y texto. Un arranque
   nuevo lo vacía y cambia `run`. Un segundo `POST /stack/up` mientras otro corre
   recibe `409`.
2. El log narra los ficheros (si existen y los **nombres** de sus claves), el
   `PATH` y el ejecutable, `docker compose version`, cada argv, la lista de
   servicios, cada línea de `compose up` (stdout y stderr juntos), el código de
   salida, la duración y las excepciones con su tipo y su mensaje.
3. El stdout de `config --format json` no entra en el log, porque lleva los
   valores interpolados. Antes de guardar cada línea, el valor de cada clave
   secreta de `.env` o de `data/stack.env` con 6 caracteres o más se sustituye
   por `•••`. Es secreta la que `stack_file` marca así o, si no está ahí, la
   que lleva TOKEN, KEY, SECRET, PASSWORD… en el nombre. Redactar todos los
   valores tapaba `COMPOSE_PROJECT_NAME` en cada línea de Compose.
4. `GET /stack/up/log?after=N` lo sirve en la red interna, y `web` lo reenvía
   como `GET /api/stack/up/log` solo al operador. El `502` del `POST` sigue sin
   el detalle.
5. El escritorio lo enseña en un panel de Dockview debajo de la ficha, con la
   casilla «Seguir el final» marcada al abrirlo. Añade sus propias líneas: la
   petición, la respuesta y los fallos de red.

## Consecuencias

- El operador ve rutas del host, nombres de variables, valores no secretos
  (el nombre del proyecto, puertos, URL internas) y mensajes de Compose. No ve
  secretos de los dos ficheros, salvo los de menos de 6 caracteres. Un texto
  normal que coincida con un secreto también sale como `•••`.
- El log se pierde al reiniciar `stack-status`. Para la historia sigue
  `make logs S=stack-status`.
- `POST /stack/up` conserva el contrato. Lo único nuevo es el `409`.

*Precisión (2026-12-07, en la revisión):*

- Un secreto que también forma parte de la ruta o del nombre del proyecto,
  o del nombre de un servicio, no se tapa. Taparlo borraba esos textos de
  cada línea, y el hueco señalaba el secreto. El log avisa con el nombre de
  la clave, nunca con el valor.
- Se tapa también la contraseña de cualquier URL con credenciales, aunque el
  nombre de la clave no parezca secreto (`DATABASE_URL`).
- La respuesta lleva `boot`, que cambia con cada proceso de `stack-status`, y
  `now`, su hora. Con `boot`, el escritorio distingue un arranque nuevo tras
  reiniciar `stack-status`. Con `now`, pone sus propias líneas en el reloj
  del servidor.

## Alternativas descartadas

- **Devolver la salida en el cuerpo del `502`.** Solo llega al final, tras
  hasta 300 s, y se pierde si la petición se corta en nginx.
- **SSE o WebSocket.** Habría que abrir el streaming en nginx y en `web` para
  algo que dura unos segundos. Leer cada segundo basta.
- **Leer `docker logs stack-status` desde `web`.** Pondría el socket en `web`,
  que es lo que ADR-0051 descarta.
