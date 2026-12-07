# ADR-0052 — Reinicio de un servicio desde Servidores

- **Estado:** Aceptado (arrancar el perfil `stack`, en [ADR-0056](0056-el-escritorio-arranca-el-resto.md); esta lista de reinicio no cambia)
- **Fecha:** 2026-12-05

## Contexto

Servidores enseña el estado y no toca el ciclo de vida
([ADR-0051](0051-el-panel-no-monta-el-socket.md), punto 4). Un operador que ve
un worker colgado tiene que salir a `make` o a Docker. Un botón que reinicie
todo el stack tumba el panel, Postgres y Redis, y el par del gateway comparte
red. El socket, montado en solo lectura, tampoco puede hacer `POST`.

## Decisión

1. En cada fila de la lista blanca hay **Reiniciar**, solo para el operador, y
   pide confirmación. La lista es `api`, `worker`, `fix-worker`,
   `sandbox-runner`, `claude-runner` y `teams-bot`. No entran `web`,
   `postgres`, `redis`, el gateway y su egress, `nan-gateway-token` ni
   `stack-status`.
2. Lo ejecuta `stack-status`, no `web`. El socket deja de ser de solo lectura.
   El proceso solo añade `POST /containers/{id}/restart` sobre el contenedor
   de ese servicio en **este** proyecto Compose: el que la lista ya enseña.
   Un nombre fuera de la lista es `404` y no se habla con el demonio.
3. `web` reenvía `POST /api/stack/{servicio}/restart` con la misma guarda de
   un comando (operador y CSRF). No monta el socket y no devuelve el cuerpo
   de Docker. Sin `stack-status`, la respuesta es `502`.
4. Esto acota el punto 4 de ADR-0051 y su alternativa «Botones de arrancar y
   parar». El resto de aquel ADR sigue vigente: el socket no entra en `web`,
   la lista sigue siendo un `GET` reducido, y no se arranca ni se para el
   stack desde la pantalla.

## Consecuencias

- Reiniciar el worker o el de arreglos corta lo que tengan a medias. El
   proceso vuelve por `restart: unless-stopped` y la cola sigue en Redis.
- El socket de `stack-status` ya puede crear contenedores. La guarda sigue
   siendo el código: un verbo, una lista y el proyecto propio. Quien entre
   en ese contenedor tiene el demonio.
- **Matiz (2026-12-06):** `stack-status` no está en la red `reviews`. Solo
   comparte la red `stack` con `web`. `api`, el worker o `nan-gateway` no
   pueden llamar a `POST /stack/{servicio}/restart`.
- Un lector ve el estado y no el botón. La API responde `403`.
- El ejemplo del escritorio enseña el botón y no llama al servidor.

## Alternativas descartadas

- **Un botón para todo el stack.** Reinicia `web` (la página muere), Postgres
  y Redis (se pierde el estado en vuelo) y el gateway.
- **Montar el socket en `web`.** El proceso del navegador volvería a tener
  el demonio. Es la alternativa que ADR-0051 ya descartó.
- **Reenviar el `POST` del cliente al demonio.** Un fallo de ruta sería la
  API entera de Docker.
