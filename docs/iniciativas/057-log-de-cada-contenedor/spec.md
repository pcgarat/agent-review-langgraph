Última modificación: 2026-12-07 | Creado: 2026-12-07

# Log de cada contenedor desde Servidores

> **Estado:** implementada
>
> **Implementada:** 2026-12-07. `GET /stack/{service}/logs` en `stack-status`,
> reenvío de operador en `web` y pestaña `containerLog` en el escritorio. H1 y
> H2 pasaron en el escritorio con el stack en marcha.
>
> **Aprobada:** 2026-12-07.

En Servidores, cada contenedor tiene su estado y, si está en la lista blanca de
[ADR-0052](../../adr/0052-reinicio-de-un-servicio.md), el botón **Reiniciar**.
Para saber por qué un worker se cae o por qué `api` no contesta, el operador
tiene que salir a una terminal con `make logs S=…`. El escritorio ya tiene un
panel de log, el del arranque ([052](../archivo/052-log-del-arranque/spec.md),
[ADR-0058](../../adr/0058-log-del-arranque.md)), pero ese panel solo enseña lo
que hace «Arrancar el resto». La 052 dejó fuera de su alcance un visor de
`docker logs`. Esta iniciativa lo añade.

## Objetivo

Al lado de **Reiniciar**, cada fila de Servidores tiene un botón **Logs**. Al
pulsarlo se abre una pestaña nueva, «Log de \<servicio\>», en el grupo de
Dockview donde está el log del arranque. La pestaña vuelca las últimas líneas
del log de ese contenedor, con su hora, ya redactadas. Las pestañas que ya hubiera
en ese grupo no se cierran, no se sustituyen y no cambian de contenido.

## No-objetivos

- No sigue el log en vivo (`follow`). Es un volcado que se puede recargar.
- No cambia el log del arranque, su panel ni su almacén (`stackLog/store.ts`).
- No reenvía la API de Docker ni deja elegir otro contenedor que el del servicio
  en este proyecto Compose.
- No guarda el log en ningún sitio: cada lectura va al demonio.
- No da acceso al lector.

## Decisiones

| # | Decisión | Por qué |
|---|---|---|
| D1 | **Logs** sale en las mismas filas que **Reiniciar**, y solo si Docker enseña ese contenedor en este proyecto. El conjunto se llama `LOGGABLE_SERVICES` y hoy es el mismo que la lista blanca de ADR-0052 (`api`, `worker`, `fix-worker`, `sandbox-runner`, `claude-runner`, `teams-bot`). Son dos nombres: ampliar uno no amplía el otro. | No abre el log de quien ve secretos fuera de los dos ficheros que se redactan (el gateway y su token, Postgres). Leer y reiniciar no son el mismo permiso. |
| D2 | Solo el operador ve el botón y lee el log. Un lector recibe `403` en la API. | Igual que el log del arranque (ADR-0058 4): el log enseña rutas, URL internas y mensajes de error. |
| D3 | `stack-status` publica `GET /stack/{service}/logs?tail=N`. Fuera de `LOGGABLE_SERVICES` es `404` sin hablar con el demonio. Sobre el contenedor que `choose_container` elige, llama al demonio `GET /containers/{id}/logs?stdout=1&stderr=1&timestamps=1&follow=0&tail=N`. Separa las tramas de stdout y stderr (cabecera de 8 bytes) y, si el cuerpo no es una trama, lo lee como texto de TTY. | Es el mismo contenedor que la fila enseña y que **Reiniciar** reinicia. La ruta pública sigue el patrón de `POST /stack/{service}/restart`. `/containers/{id}/logs` es solo la llamada al demonio. Es un `GET` y no crea ni cambia nada. |
| D4 | `N` vale 2000 por defecto. La API acepta de 1 a 5000. La lectura del socket es una ventana de los últimos 2 MiB y no acumula el cuerpo entero. `truncated: true` significa que faltan las primeras. Si hubo corte, en el trozo conservado se tira lo anterior a la primera cabecera válida y la trama final incompleta. Si el cuerpo no empieza por cabecera, es texto de TTY y no se busca una cabecera más adelante. `web` espera 15 s, por encima de los 10 s del socket. Un `tail` fuera de rango es `422` y no llega al demonio. | Acota el tiempo y la memoria. Conservar el final deja en pantalla la caída. Cortar por bytes a mitad de trama desalinea el parser. Buscar una cabecera en un TTY se comería el texto. 5000 es el tope del log del arranque. |
| D5 | Cada línea se redacta antes de salir de `stack-status`. Qué es secreto sigue la regla de ADR-0058 3: el valor de cada clave secreta de `.env` y `data/stack.env` con 6 caracteres o más, y la contraseña de cualquier URL con credenciales (`secret_values` de `stack_launch.py`). Cada aparición pasa a `•••`, salvo la que cae dentro del nombre del contenedor, del servicio o del proyecto. El mismo valor, fuera de ese nombre, se tapa. `LaunchLog` no cambia: sigue quitando de su lista el secreto que forma parte de un texto público. | Un servicio que escribe su configuración o un error con la URL de Postgres no debe sacar el secreto. Quitar el valor de la lista entera, como hace el arranque, dejaría la contraseña a la vista en esa URL cuando coincide con el nombre del proyecto o del contenedor. |
| D6 | `web` reenvía `GET /api/stack/{service}/logs?tail=N` a `GET /stack/{service}/logs?tail=N`, solo al operador, y espera 15 s. Sin `stack-status`, la respuesta es `502`. Si el servicio no está en la lista o no tiene contenedor, es `404`. El cuerpo de Docker no se reenvía tal cual. | Mismo camino que el reinicio (ADR-0052 3) y el log del arranque. `web` sigue sin socket (ADR-0051). El cliente de 2 s de `fetch_stack` cortaría la lectura antes que el socket. |
| D7 | El escritorio registra un componente nuevo, `containerLog`, con `params: { panel: 'containerLog', service, nonce }` e id `container-log:<service>`. Al pulsar **Logs**: si esa pestaña ya existe, se activa y se sube `nonce`. Si no existe, se añade dentro (`within`) del grupo de `stack-log`. Si el log del arranque no está abierto, se añade al grupo de otra pestaña `container-log:*`. Si no hay ninguna, se abre debajo de la ficha, como `openStackLog`. El panel pide el log al montar y cuando cambia `nonce`, y descarta la respuesta si `nonce` ya es otro. No hay almacén global. | Mismo grupo que el log que ya usamos. Una pestaña por servicio evita copias. Añadir dentro del grupo no toca las otras pestañas. El log del arranque sí necesita almacén, porque se sondea y lo leen varios; este volcado no. |
| D8 | La pestaña lee al montarse y no sondea. La barra lleva **Recargar**, la casilla **Seguir el final** (marcada, lleva el scroll a la última línea al cargar) y **Copiar**. Cada línea lleva la hora local y el texto, y stderr va en otro color. Si la respuesta viene cortada, un aviso lo dice. | Es un volcado. Sondear cada pestaña abierta sería un `GET` al demonio por segundo y por contenedor. |
| D9 | La pestaña entra en la disposición que se guarda. Al restaurarla, vuelve a leer. Si el servicio ya no está en la lista blanca, la pestaña lo dice y no llama. | `usePersistentLayout` ya restaura los paneles por componente. |
| D10 | En el modo ejemplo, el botón sale y la pestaña enseña unas líneas de ejemplo sin llamar al servidor. | Como **Reiniciar** en el ejemplo (ADR-0052). |
| D11 | Un ADR nuevo, el 0060, acota ADR-0051 1 («no salen el comando, los montajes ni el entorno»), ADR-0052 2 («solo añade `POST …/restart`») y el no-objetivo de la 052. | Añade un verbo al proceso que tiene el socket. |

## Diseño o contrato

```mermaid
sequenceDiagram
    participant E as escritorio
    participant W as web
    participant S as stack-status
    participant D as Docker
    E->>W: GET /api/stack/worker/logs?tail=2000
    W->>S: GET /stack/worker/logs?tail=2000
    S->>D: GET /containers/{id}/logs?stdout=1&stderr=1&timestamps=1&follow=0&tail=2000
    D-->>S: tramas stdout/stderr
    S-->>W: líneas separadas y redactadas
    W-->>E: 200 {service, container, at, truncated, lines}
```

`GET /stack/{service}/logs?tail=N`:

```json
{
  "service": "worker",
  "container": "reviews-worker-1",
  "at": "2026-12-07T09:12:03.410Z",
  "truncated": false,
  "lines": [
    {"at": "2026-12-07T09:11:58.004Z", "stream": "stdout", "text": "INFO worker listo, cola reviews:jobs"},
    {"at": "2026-12-07T09:12:01.230Z", "stream": "stderr", "text": "WARNING no se pudo leer DATABASE_URL=postgresql://reviews:•••@postgres/reviews"}
  ]
}
```

| Caso | `stack-status` | `web` |
|---|---|---|
| Servicio fuera de la lista | `404`, sin hablar con el demonio | `404` |
| Servicio sin contenedor en el proyecto | `404` | `404` |
| Docker no contesta | `502` | `502` |
| Sin `STACK_STATUS_URL` o sin respuesta | — | `502` |
| Lector | — | `403` |

El panel, en el mismo grupo que el log del arranque:

```
┌ Log del arranque ┐┌ Log de worker × ┐┌ Log de api × ┐
│ [✓] Seguir el final   reviews-worker-1 · 09:12:03   [Recargar] [Copiar] │
│ 09:11:58.004  INFO worker listo, cola reviews:jobs                      │
│ 09:12:01.230  WARNING no se pudo leer DATABASE_URL=postgresql://…•••@…  │
```

## Riesgos

- **Un secreto que no viene de los dos ficheros.** Un token que un servicio
  genera o lee de otro sitio (el del gateway, el de un proveedor que llega por
  la base de datos) no se redacta. D1 deja fuera los procesos que más los ven, y
  D2 limita el log al operador, que ya tiene `make logs`. El ADR lo dice.
- **Un secreto que coincide con un nombre.** Se deja en claro solo el tramo
  que es el nombre del contenedor, del servicio o del proyecto. Las demás
  apariciones se tapan. El log del arranque sigue quitando el valor de su
  lista y no se toca aquí.
- **El socket y el tiempo.** Un log grande tarda en leerse por HTTP/1.0. El
  `tail`, la ventana de 2 MiB y un plazo propio, de 10 s, lo acotan. `web`
  espera 15 s para no cortar antes que el socket.
- **Más superficie en `stack-status`.** Es un verbo más sobre el socket. La guarda
  sigue siendo el código: lista blanca, este proyecto y una ruta fija, sin
  parámetros que lleguen a Docker salvo `tail`, que se valida.
- **Pestañas huérfanas.** Una pestaña restaurada de un servicio que ya no existe.
  La cubre D9.

## Criterios de hecho

- Con el stack arrancado, **Logs** en `worker` abre «Log de worker» en el grupo
  del log del arranque. Las pestañas que había siguen ahí, con su contenido.
- Pulsar otra vez **Logs** en `worker` activa y recarga esa pestaña, sin crear
  otra. **Logs** en `api` añade una segunda pestaña al mismo grupo.
- Sin el log del arranque abierto, la pestaña sale debajo de la ficha.
- Un valor secreto sembrado en la salida simulada de Docker sale como `•••`
  (test de `stack-status`), también cuando es subcadena del nombre del
  contenedor y la línea lo repite fuera de ese nombre. El nombre se queda.
  Las tramas de stdout y stderr se separan bien con una línea partida entre
  dos lecturas, y con el corte de 2 MiB empezando a mitad de trama.
- Un lector no ve el botón y recibe `403`. Un servicio fuera de la lista da
  `404` y no llega al demonio (test con un doble del socket).
- El ADR-0060, `docs/operacion.md` §5 (la ruta), `docs/arquitectura.md`
  (el verbo nuevo de `stack-status`) y `docs/desarrollo.md` (tests) dicen la
  verdad. `make ci` pasa.

## Preguntas abiertas

Ninguna. Resueltas al aprobar (2026-12-07), con lo que recomendaba la spec:

1. Solo los servicios de la lista blanca (D1).
2. Volcado con **Recargar**, sin sondeo (D8).
3. 2000 líneas por defecto, con tope de 5000 (D4).

## Enmiendas

- **2026-12-07, al escribir el plan.** El corte de 2 MiB de D4 conserva el
  final del volcado y tira las líneas más viejas: HTTP/1.0 sin
  `Content-Length` obliga a leer hasta EOF, y con el tope desde el principio se
  perdía justo la caída. `truncated: true` significa «faltan las primeras».
  El TTY se detecta por la primera trama, sin preguntar antes por
  `Config.Tty` en `GET /containers/{id}/json`.
- **2026-12-07, al revisar el plan.** La ruta de `stack-status` es
  `GET /stack/{service}/logs`. `GET /containers/{id}/logs` es solo la llamada
  al demonio. En el trozo de 2 MiB se descarta lo anterior a la primera
  cabecera válida y la trama final incompleta. La redacción tapa cada
  aparición del secreto salvo la que cae dentro del nombre del contenedor,
  del servicio o del proyecto; dejar ese valor en claro en toda la línea,
  como el arranque, queda fuera de este log. `web` espera 15 s. Recargar una
  pestaña abierta sube `nonce` en sus params y no hay almacén.
  `LOGGABLE_SERVICES` y la lista de reinicio coinciden y se nombran aparte.
  La comprobación humana de la caída usa `docker compose stop`, no `make down`.
- **2026-12-07, al cerrar la revisión.** Una cabecera de stdin no sirve para
  realinear el corte de 2 MiB: un byte de menos la imita y dejaba `lines`
  vacío. `lines[].at` es `""` si la línea no trae marca temporal. Si las
  rutas de `.env` y `data/stack.env` están vacías o no son un fichero, el
  `GET` responde `502` y no devuelve el volcado. Un fallo de lectura en la
  pestaña conserva las líneas que ya había y no dice que el contenedor no
  ha escrito nada.
