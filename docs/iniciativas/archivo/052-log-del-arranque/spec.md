Última modificación: 2026-12-07 | Creado: 2026-12-07

# Log del arranque del perfil `stack`

> **Estado:** implementada
>
> **Aprobada:** 2026-12-07. **Implementada:** 2026-12-07, con [ADR-0058](../../../adr/0058-log-del-arranque.md).

«Arrancar el resto» ([ADR-0056](../../../adr/0056-el-escritorio-arranca-el-resto.md))
solo devuelve `502 no se pudo arrancar el resto`. `stack-status` descarta la
salida de Compose y deja una línea en su log del contenedor
(`no se pudo arrancar el perfil stack: FileNotFoundError`), que el operador no ve
desde el escritorio. Con eso no se puede diagnosticar nada. El caso que lo
destapó: en Debian 13 `docker.io` no trae el cliente `docker`, y la imagen de
`stack-status` se construía sin él (corregido aparte en el `Dockerfile`).

## Objetivo

Un botón **Log** en la barra de la ficha principal, a la derecha y en la misma
fila que el buscador, abre un panel debajo de la ficha y del mismo ancho. El
panel vuelca, paso a paso y con todo detalle, lo que hace el arranque: qué
comprueba, qué orden lanza, cada línea que escribe Compose, el código de salida,
la duración y cualquier excepción con su tipo y su mensaje. Una casilla
**Seguir el final**, marcada al abrir, mantiene el scroll en la última línea.

## No-objetivos

- No es un visor de `docker logs` de los servicios ya arrancados.
- No cambia qué se arranca ni cómo: mismo argv, mismo entorno mínimo.
- No reenvía la API de Docker ni deja lanzar otra orden.
- No guarda el log entre reinicios de `stack-status`.

## Decisiones

| # | Decisión | Por qué |
|---|---|---|
| D1 | `stack-status` guarda en memoria el log del **último** arranque: hasta 5000 líneas, cada una con `seq`, hora, tipo (`paso`, `salida`, `error`) y texto. Un arranque nuevo lo vacía. | El arranque ya corre en ese proceso y es el único que ve Compose. |
| D2 | Pasos que se narran: directorio del proyecto, `.env` y `data/stack.env` (si existen y se pueden leer), los **nombres** de las variables del entorno mínimo, `docker --version` y `docker compose version`, el argv de cada orden (solo rutas y flags), los servicios del perfil, cada línea de `up` (stdout y stderr juntos, en orden), el código de salida, la duración, el tiempo agotado y las excepciones (`FileNotFoundError: … 'docker'`). | Es lo que hace falta para saber en qué paso se para. |
| D3 | El stdout de `config --format json` **no** entra en el log: lleva los valores interpolados. Solo su stderr y la lista de servicios. | Son secretos de `data/stack.env`. |
| D4 | Antes de guardar cada línea, se sustituye por `•••` el valor de cada clave secreta de `data/stack.env` o `.env` con 6 caracteres o más (enmienda del 2026-12-07). | Un mensaje de Compose podría citar un valor. Es la red debajo de D3. |
| D5 | `POST /stack/up` sigue siendo síncrono y con el mismo contrato. Se añade `GET /stack/up/log?after=N` → `{running, lines, next}`, y `web` lo reenvía como `GET /api/stack/up/log` (operador). | El escritorio lee mientras el `POST` espera. No hace falta WebSocket ni SSE detrás del nginx. |
| D6 | El 502 de `POST /api/stack/up` sigue sin el stderr. El detalle vive en el log. | Un solo sitio para la salida, con la redacción de D4. |
| D7 | El escritorio añade sus propias líneas al panel: cuándo pide el arranque, la respuesta (código y `detail`) y los fallos de red o de lectura del log. | Si `web` o `stack-status` no contestan, el log del servidor no lo cuenta. |
| D8 | El panel es una pestaña de Dockview (`stackLog`) que se abre `below` de la ficha `settings`. Si ya existe, se activa. Mientras está abierto, pide el log cada segundo si `running` es verdadero y cada 5 s si no. | Mismo ancho que la ficha y entra en la disposición que se guarda. |
| D9 | Un ADR nuevo ([0058](../../../adr/0058-log-del-arranque.md)) acota el «sin el stderr» de [ADR-0056](../../../adr/0056-el-escritorio-arranca-el-resto.md) y [ADR-0051](../../../adr/0051-el-panel-no-monta-el-socket.md) 1: la salida de `compose up` sale, redactada, por esta ruta y solo para el operador. | Cambia una decisión aceptada. |

## Diseño o contrato

```mermaid
sequenceDiagram
    participant E as escritorio
    participant W as web
    participant S as stack-status
    participant C as docker compose
    E->>W: POST /api/stack/up
    W->>S: POST /stack/up
    S->>C: version, config, up (Popen, línea a línea)
    loop cada segundo mientras running
        E->>W: GET /api/stack/up/log?after=N
        W->>S: GET /stack/up/log?after=N
        S-->>E: {running, lines[], next}
    end
    C-->>S: código de salida
    S-->>E: 200 started o 502
```

`GET /stack/up/log?after=N`:

```json
{
  "boot": "9f2c4a1e07b3d815",
  "run": 3,
  "now": "2026-12-07T05:40:02.310Z",
  "running": true,
  "next": 42,
  "lines": [
    {"seq": 41, "at": "2026-12-07T05:40:01.120Z", "kind": "paso", "text": "Ejecuto: docker compose --project-directory /home/… --profile stack up -d --no-build api worker …"},
    {"seq": 42, "at": "2026-12-07T05:40:02.004Z", "kind": "salida", "text": " Container reviews-api-1  Creating"}
  ]
}
```

`after` ausente devuelve todo el log. Un arranque nuevo cambia `run` y vuelve a
numerar desde 1. `boot` cambia cada vez que arranca `stack-status`, que empieza
otra vez en `run` 1. Si el escritorio ve otro `boot` u otro `run`, vuelve a
pedir desde 0. `now` es la hora de `stack-status`: el escritorio pone sus
propias líneas en ese reloj para ordenarlas con las del servidor.

El panel: barra con la casilla **Seguir el final** (marcada), y debajo el texto
en monoespaciada, una línea por entrada con la hora y un color por tipo. Al
desmarcar la casilla, el scroll se queda donde lo deja el usuario.

## Riesgos

- **Un secreto en el log.** Lo cubren D3 y D4. Un valor de menos de 6
  caracteres no se redacta, porque sustituirlo rompería el texto normal.
- **Popen y el tiempo agotado.** Leer línea a línea bloquea. Un temporizador
  mata el proceso a los 300 s y lo anota.
- **Dos arranques a la vez.** Un `POST` mientras otro corre devuelve 409 y lo
  anota en el log.

## Criterios de hecho

- Con la imagen sin el cliente, el panel muestra el `FileNotFoundError` y la
  orden que lo provocó.
- Con un arranque normal, el panel muestra cada línea de `compose up` mientras
  ocurre, y el código 0 al final.
- Ninguna línea contiene un valor de `data/stack.env` (test con un valor
  sembrado en la salida simulada).
- La casilla está marcada al abrir; desmarcada, una línea nueva no mueve el
  scroll.
- Un lector recibe 403 en `GET /api/stack/up/log`.
- `docs/operacion.md` §5 documenta la ruta y §1 el log. `make ci` pasa.

## Preguntas abiertas

Ninguna. Resueltas al aprobar (2026-12-07):

1. Solo el operador ve el log (D5).
2. «Arrancar el resto» abre el panel de log solo.
3. El panel lleva un botón **Copiar**.

## Enmiendas

- **2026-12-07, al implementar.** La respuesta lleva `run`, que cambia con cada
  arranque, en vez de dejar retroceder `next`. Un fallo inesperado (no de
  Compose) también se anota y da `502`. La imagen de `sandbox-runner` tenía el
  mismo fallo que `stack-status` (`docker.io` sin cliente) y se corrige con él.
  El log destapó un segundo fallo: `stack-status` corre como root con
  `cap_drop: ALL` y no podía leer `.env` ni `data/stack.env` (`0600` del usuario
  del host). Recibe `cap_add: DAC_READ_SEARCH`, como ya suponía ADR-0056.
- **2026-12-07, en la prueba real.** Redactar todos los valores tapaba
  `COMPOSE_PROJECT_NAME` en cada línea: ahora solo se redactan las claves
  secretas (D4). El log enseñó un tercer fallo: `nan-gateway` y
  `nan-gateway-token` estaban parados sobre una red que ya no existía, y `up`
  no los recreaba. El arranque quita antes los contenedores parados del perfil
  (`compose rm -f`, [ADR-0056](../../../adr/0056-el-escritorio-arranca-el-resto.md)).
- **2026-12-07, en la revisión.**
  - Un secreto que también sale en la ruta o en el nombre del proyecto, o en
    el de un servicio, no se tapa: con `POSTGRES_PASSWORD=reviews` el log
    perdía la ruta y el nombre de cada contenedor. El log avisa por el nombre
    de la clave. También se tapa la contraseña de cualquier URL con
    credenciales (`DATABASE_URL`).
  - El lector de `.env` quita los comentarios del final, como Compose.
  - La respuesta lleva `boot` y `now`.
  - El escritorio ya no enseña el arranque anterior como si fuera el que acaba
    de pedir, y con un `409` enseña entero el que ya estaba en curso.
  - El modal de confirmación se cierra al pulsar.
  - `compose rm -f` solo corre si `up` falla porque la red ya no existe. Antes
    corría siempre y se llevaba la salida de un contenedor caído.
  - Al vencer el plazo se mata el grupo de procesos entero, no solo `docker`.
