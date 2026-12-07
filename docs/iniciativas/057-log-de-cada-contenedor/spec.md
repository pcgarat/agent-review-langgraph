Última modificación: 2026-12-07 | Creado: 2026-12-07

# Log de cada contenedor desde Servidores

> **Estado:** aprobada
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
| D1 | **Logs** sale en las mismas filas que **Reiniciar**: la lista blanca de ADR-0052 (`api`, `worker`, `fix-worker`, `sandbox-runner`, `claude-runner`, `teams-bot`), y solo si Docker enseña ese contenedor en este proyecto. Ampliar la lista es la pregunta abierta 1. | Es lo pedido, y no abre el log de procesos que ven secretos fuera de los dos ficheros que se redactan (el gateway y su token, Postgres). |
| D2 | Solo el operador ve el botón y lee el log. Un lector recibe `403` en la API. | Igual que el log del arranque (ADR-0058 4): el log enseña rutas, URL internas y mensajes de error. |
| D3 | `stack-status` añade un verbo: `GET /containers/{id}/logs?stdout=1&stderr=1&timestamps=1&tail=N` sobre el contenedor que `choose_container` elige para ese servicio. Un nombre fuera de la lista es `404` sin hablar con el demonio. Separa las tramas de stdout y stderr (cabecera de 8 bytes) y, si el contenedor tiene TTY, lee el texto tal cual. | Es el mismo contenedor que la fila enseña y que **Reiniciar** reinicia. Es un `GET` y no crea ni para nada. |
| D4 | `N` vale 2000 por defecto. La API acepta de 1 a 5000, y la respuesta se corta en 2 MiB. Si se corta, `truncated: true`. | Acota el tiempo del socket y el tamaño de la respuesta. 5000 es el tope del log del arranque. |
| D5 | Cada línea se redacta antes de salir de `stack-status`, con la regla de ADR-0058 3: el valor de cada clave secreta de `.env` y `data/stack.env` con 6 caracteres o más pasa a `•••`, y también la contraseña de cualquier URL con credenciales (`secret_values` de `stack_launch.py`). | Un servicio que escribe su configuración o un error con la URL de Postgres no debe sacar el secreto al navegador. |
| D6 | `GET /stack/{service}/logs?tail=N` en la red interna, y `web` lo reenvía como `GET /api/stack/{service}/logs?tail=N` solo al operador. Sin `stack-status`, la respuesta es `502`. Si el servicio no está en la lista o no tiene contenedor, es `404`. El cuerpo de Docker no se reenvía tal cual. | Mismo camino que el reinicio (ADR-0052 3) y el log del arranque. `web` sigue sin socket (ADR-0051). |
| D7 | El escritorio registra un componente nuevo, `containerLog`, con `params: { panel: 'containerLog', service }` e id `container-log:<service>`. Al pulsar **Logs**: si esa pestaña ya existe, se activa y se recarga. Si no existe, se añade dentro (`within`) del grupo de `stack-log`. Si el log del arranque no está abierto, se añade al grupo de otra pestaña `container-log:*`. Si no hay ninguna, se abre debajo de la ficha, como `openStackLog`. | «En el panel de log que ya usamos»: mismo grupo. Una pestaña por servicio evita copias del mismo log. Añadir dentro del grupo no toca las otras pestañas. |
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
    S->>D: GET /containers/{id}/logs?stdout=1&stderr=1&timestamps=1&tail=2000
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
  D2 limita el log al operador, que ya tiene `make logs`. El ADR lo dirá.
- **El socket y el tiempo.** Un log grande tarda en leerse por HTTP/1.0. El
  `tail`, el corte en 2 MiB y un plazo propio, de 10 s, lo acotan.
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
  (test de `stack-status`). Las tramas de stdout y stderr se separan bien, también
  con una línea partida entre dos tramas.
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
