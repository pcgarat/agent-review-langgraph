Última modificación: 2026-12-07 | Creado: 2026-12-07

# Plan: log de cada contenedor desde Servidores

## Overview

`stack-status` ya tiene el socket y ya sabe qué contenedor de este proyecto
corresponde a cada servicio (`choose_container`). Publica
`GET /stack/{service}/logs`, que vuelca las últimas `tail` líneas del
contenedor elegido, separa stdout de stderr y redacta antes de contestar.
La llamada al demonio es `GET /containers/{id}/logs`. `web` lo reenvía como
`GET /api/stack/{servicio}/logs` solo al operador, sin tocar el socket, y
espera 15 s. El escritorio añade **Logs** junto a **Reiniciar** y una pestaña
`containerLog` por servicio en el grupo del log del arranque. [Spec](spec.md),
[ADR-0060](../../../adr/0060-log-de-cada-contenedor.md) (nuevo).

## Decisiones de implementación

- **El redactor se extrae del arranque, con dos usos.** Hoy `LaunchLog` mezcla
  almacén y redacción (`redact`, `reveal`, `add`). Se extrae un value object
  `Redactor`. `LaunchLog` delega en él y conserva su contrato: `reveal` sigue
  quitando de la lista el secreto que forma parte de un texto público, y sus
  tests no cambian de resultado. El log de un contenedor no usa ese `reveal`.
  En cada línea tapa toda aparición del secreto salvo la que cae dentro del
  nombre del contenedor, del servicio o del proyecto. `reviews-worker-1`
  sigue legible y `postgresql://reviews:reviews@…` no deja la contraseña
  cuando el secreto es `reviews`.
- **Un lector acotado en `docker.py`.** El `http_exchange` de hoy lee hasta EOF
  y no tiene tope. Se añade `http_get_limited(sock, path, *, timeout, max_bytes)`
  → `(body, truncated)`: plazo global comprobado en cada `recv` (no solo el
  `settimeout` por llamada) y una ventana de los últimos 2 MiB, sin acumular
  el cuerpo entero. HTTP/1.0 sin `Content-Length` obliga a consumir hasta EOF;
  tirar el principio y no el final deja en pantalla la caída.
  `truncated: true` significa «faltan las primeras líneas». En el trozo
  conservado se descarta lo anterior a la primera cabecera de 8 bytes válida
  y también una trama final que no esté completa. Ese descarte del principio
  solo ocurre con `truncated`: si el cuerpo entero no empieza por cabecera,
  es texto de TTY y no se busca una cabecera más adelante.
- **`follow=0` explícito.** `tail` ya no hace *follow*, pero se manda el
  parámetro para no depender de un default del demonio: el cuelgue aquí sería
  un socket abierto 10 s.
- **TTY sin segunda llamada.** No se pide `GET /containers/{id}/json` solo por
  `Config.Tty`. Se autodetecta por la primera trama (byte de stream 0–2 y tres
  ceros); si no encaja, el cuerpo es texto plano. `tail=0`/vacío y la primera
  trama son los dos casos que cubren los tests.
- **Nombres legibles, secreto tapado fuera de ellos.** El `Redactor` del
  contenedor recibe el nombre del contenedor, el del servicio y el del
  proyecto. Solo esos tramos se dejan en claro. No se llama a `reveal`.
- **Contrato tipado en `web`, con 15 s.** `web` no reenvía `response.json()` tal cual
  (hoy `fetch_up_log` sí lo hace, por historia). Se añade
  `ContainerLogReport` en `stack_status/report.py` y `web` valida con
  `model_validate` y devuelve `model_dump(mode="json")`, como `fetch_stack`.
  El cliente espera 15 s. El de `fetch_stack` (2 s) devolvería `502` con el
  socket, que tiene 10 s, todavía leyendo.
- **Recargar sin almacén.** Si la pestaña `container-log:<service>` ya existe,
  `openContainerLog` la activa y sube `params.nonce`. El panel lee al montar
  y cuando `nonce` cambia, y no aplica una respuesta cuyo `nonce` ya no es el
  actual. Al crear la pestaña el montaje ya lee. **Recargar**, dentro del
  panel, vuelve a pedir con el mismo `nonce`. El almacén de `stackLog` no se
  copia: allí hay un solo log, sondeo y varios lectores.
- **Reutilizar las clases del log del arranque.** El cuerpo es el mismo
  (`.stack-log`, `.stack-log__body`, `.stack-log__line`). Se añade
  `.stack-log__line--stderr` y no se duplica CSS.
- **Grupo de destino.** Si `stack-log` no está abierto: el panel activo si es
  `container-log:*`; si no, el primero de `api.panels` con ese prefijo; si no
  hay ninguno, `below` de la ficha, como `openStackLog`.

## Orden y dependencias

1. **`stack-status`, el lector.** `Redactor` extraído, parser de tramas y de
   horas, `http_get_limited`, `read_logs` y el `GET` del servicio. Sin red
   externa: los tests usan un socket UNIX de mentira, como `test_stack_status`.
2. **`web`.** `ask_container_log` (cliente a 15 s) + `GET /api/stack/{service}/logs`
   con `require_operador` y validación tipada.
3. **Escritorio.** `openContainerLog` en `workspace/containerLog.ts` (abre o
   sube `nonce`), componente `containerLog` en el registro, botón en
   `ServersSection`. Sin almacén.
4. **Documentos.** ADR-0060, `operacion.md` §1, §5 y §7, `arquitectura.md`,
   `desarrollo.md` §2, `CONTEXT.md`, índices de ADR e iniciativas, y la
   enmienda de la spec.

Depende de la 052 (patrón de panel y de ruta) y de la 045/046 (la lista blanca).
No depende de las 049–056.

## Checkpoints

- Tras 1: `uv run pytest tests/test_stack_logs.py tests/test_stack_status.py`
  (tramas bien separadas, también partidas entre dos lecturas; secreto sembrado
  sale como `•••` incluso si es subcadena del nombre del contenedor y se
  repite fuera; el nombre se queda; TTY plano; corte en 2 MiB a mitad de trama
  marca `truncated` y el resto sigue alineado).
- Tras 2: `uv run pytest tests/test_stack_status.py` (operador, `403` del
  lector, `404` fuera de la lista sin tocar el socket, `502` sin
  `stack-status`, cliente a 15 s).
- Tras 3: `npm test` y `npm run typecheck` en `escritorio/` (el botón solo con
  operador, `openContainerLog` reutiliza grupo y no duplica, la segunda pulsación
  sube `nonce` y el panel relee, el ejemplo no llama).
- Al final: `make ci` y un arranque real con **Logs** en `worker` y en `api`.

## Riesgos

- **Redacción y legibilidad.** Un secreto que coincide con el nombre del
  contenedor, del servicio o del proyecto se deja en claro solo en ese tramo.
  Fuera, se tapa. `LaunchLog.reveal` no se usa aquí y no cambia de
  comportamiento. Un secreto que un servicio genera y no está en los dos
  ficheros no se tapa: por eso la lista y el `403` del lector.
- **Socket y tiempo.** HTTP/1.0 sin `Content-Length` se lee hasta EOF: el
  plazo de 10 s y la ventana de 2 MiB acotan el peor caso, sin guardar el
  cuerpo entero. La ventana conserva el final. Un `tail` fuera de 1–5000 es
  `422` de FastAPI y no llega al demonio. `web` espera 15 s.
- **Tramas partidas.** El parser guarda el resto entre lecturas; un test corta
  una trama por la mitad. Otro test deja la ventana empezando a mitad de
  cabecera: se descarta hasta la siguiente cabecera válida. Una cabecera de
  tamaño imposible no se intenta interpretar: se trata el cuerpo como texto.
- **Pestañas huérfanas.** Una disposición restaurada con un servicio que ya no
  está en la lista: la pestaña lo dice y no llama (D9).
- **Más superficie.** Un verbo más en el proceso que tiene el socket. Ruta
  fija, un `id` que sale de la lista del propio proyecto, y `tail` validado.
