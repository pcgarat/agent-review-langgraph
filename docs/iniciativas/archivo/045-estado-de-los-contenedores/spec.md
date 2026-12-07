Última modificación: 2026-12-07 | Creado: 2026-12-05

# Estado de los contenedores en Servidores

> **Estado:** implementada
>
> **Implementada:** 2026-12-07. `stack-status` lee el socket y `web` reenvía su estado
> ([ADR-0051](../../../adr/0051-el-panel-no-monta-el-socket.md)). C6 se comprobó
> con `make up`.

La sección Servidores, en el escritorio, estaba vacía. Tiene que enseñar el
estado de cada contenedor del stack y, a la derecha, qué hace. Desde el
2026-12-06 está en Despliegue, no en la pestaña de la revisión.

## Objetivo

Un operador abre Despliegue → Servidores y ve todos los servicios de
`docker-compose.yml`: el nombre, si están en marcha, arrancando, parados o
hechos, y una frase con la función del contenedor. La frase se lee sin pasar
el ratón. En estrecho baja debajo del estado y sigue visible.

## No-objetivos

- No se arranca ni se para un contenedor desde la sección. Enmienda del
  2026-12-05: [046](../../046-reinicio-de-un-servicio/spec.md) añade reiniciar una
  lista blanca. Crear o parar sigue fuera.
- No se monta el socket de Docker en `web`.
- No se copian al panel el comando, los montajes ni el entorno del contenedor.
- No se mueve esta lista a la SPA de `frontend/`.

## Decisiones

| | Decisión | Por qué |
|---|---|---|
| D1 | El estado sale de Docker, no de un `/healthz` propio. | Varios servicios no escuchan. Un contenedor de un solo uso que ya terminó también tiene que salir. |
| D2 | Quien habla con el socket es `stack-status`, y solo lista el proyecto Compose en el que corre. `web` le pregunta por la red interna. | El proceso del navegador no debe tener el demonio. [ADR-0051](../../../adr/0051-el-panel-no-monta-el-socket.md). |
| D3 | La explicación vive en el escritorio. Si Docker no responde, la lista sigue y el estado es «Sin lectura». | El texto no depende de que el socket esté bien montado. |
| D4 | `nan-gateway-token` con salida 0 se muestra como hecho. | Parado es su estado bueno. Pintarlo en rojo enseña una avería que no existe. |
| D5 | Un lector ve la sección. No hay acción que publicar. | Es el mismo estado para cualquier rol. |

## Diseño

`GET /api/stack` exige sesión y responde `{available, services: [{name, state, health, exit_code}]}`.
`available: false` es un 200. El escritorio junta esa lista con
`escritorio/src/config/servers.ts` y pinta cada fila como un parámetro: nombre,
estado, explicación. Mientras la sección está abierta, vuelve a preguntar cada
15 s. `?ejemplo=1` no llama al servidor: usa un documento de ejemplo en el que
la clave del gateway ya terminó bien y el resto está en marcha.

## Riesgos

- El montaje `/var/run/docker.sock` no es el demonio con el que se levantó
  Compose. La sección dice «Sin lectura» y los textos siguen.
- El código de `stack-status` es la única guarda del socket. Un cambio que
  reenvíe la petición del cliente al demonio rompe D2.

## Criterios de hecho

- Servidores lista cada servicio del Compose, con el estado y la explicación a
  la derecha del estado en una ventana ancha.
- `web` no monta ningún socket de Docker. Solo `stack-status` monta el del host.
- Sin `STACK_STATUS_URL`, o con el proceso caído, la sección no inventa un
  estado sano.
- `make test` de esta zona y `make escritorio-check` pasan.

## Preguntas abiertas

Ninguna. Arrancar y parar desde aquí queda fuera.
