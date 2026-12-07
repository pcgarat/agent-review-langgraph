Última modificación: 2026-12-07 | Creado: 2026-12-05

# Reinicio de un servicio

> **Estado:** implementada
>
> **Implementada:** 2026-12-07. El reinicio lo hace `stack-status` con una lista blanca
> ([ADR-0052](../../../adr/0052-reinicio-de-un-servicio.md)). R4 se comprobó
> con `make up`.

Servidores muestra el estado y no deja hacer nada con él. Un proceso colgado
obliga a salir a Docker. Reiniciar el stack entero tumba el panel y los datos.

## Objetivo

Un operador, en Despliegue → Servidores, reinicia un proceso que vuelve solo:
API, worker, worker de arreglos, sandbox, runner de Claude o bot de Teams.
Confirma antes. El contenedor se para y arranca otra vez. La página sigue.

## No-objetivos

- No se reinicia `web`, Postgres, Redis, el gateway, su egress, la clave de
  un solo uso ni `stack-status`.
- No se arranca un contenedor que no existe ni se para el stack.
- No se monta el socket de Docker en `web`.
- No se reenvía al demonio la petición del navegador.

## Decisiones

| | Decisión | Por qué |
|---|---|---|
| D1 | Un botón por fila, solo en la lista blanca, solo el operador, con confirmación | Un botón de todo el stack mata la sesión y las colas. [ADR-0052](../../../adr/0052-reinicio-de-un-servicio.md) |
| D2 | Lo ejecuta `stack-status`. El socket deja de ser de solo lectura y el proceso solo añade `POST .../restart` del contenedor de ese servicio en este proyecto | El panel sigue sin el demonio. [ADR-0051](../../../adr/0051-el-panel-no-monta-el-socket.md) queda acotado, no sustituido |
| D3 | `POST /api/stack/{servicio}/restart` usa la guarda de un comando. Fuera de la lista, `404`. Sin el proceso, `502`. Un lector, `403` | Es un efecto, no una lectura |

## Diseño

La fila que ya pinta el estado gana **Reiniciar** cuando el rol es operador,
Docker respondió y el servicio está en la lista. El ejemplo enseña el botón
y no llama. El diálogo dice que lo que esté a medias espera.

`stack-status` busca el contenedor que la lista enseña (en marcha gana a
parado) y le pide a Docker que lo reinicie. El cuerpo de Docker no sale.

## Riesgos

- El socket ya puede más de lo que el código usa. Un cambio que reenvíe el
  `POST` del cliente rompe D2.
- Reiniciar el worker corta la revisión que tenga entre manos. La cola sigue
  en Redis y el proceso vuelve por `unless-stopped`.

## Criterios de hecho

- El operador ve Reiniciar en las seis filas y no en el resto. Un lector no.
- `web` no monta el socket. `postgres` y `web` responden `404` sin hablar
  con el demonio.
- El reinicio elige el contenedor que corre si hay otro parado del mismo
  servicio.
- `make test` de esta zona y el test del escritorio pasan.

## Preguntas abiertas

Ninguna. La lista blanca quedó cerrada el 2026-12-05.
