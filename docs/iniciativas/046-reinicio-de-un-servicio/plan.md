Última modificación: 2026-12-05 | Creado: 2026-12-05

# Plan: reinicio de un servicio

## Overview

`stack-status` gana un `POST` acotado. El escritorio pone el botón en las
filas de la lista blanca. El panel solo reenvía, y solo si el rol manda.

## Decisiones de implementación

- La lista vive en `stack_status/report.py` (`RESTARTABLE_SERVICES`) y se
  repite en `escritorio/src/config/servers.ts`. El servidor es quien niega;
  la pantalla solo esconde el botón.
- El contenedor es el mismo que ya elige `choose_container`: en marcha, y
  si no el más nuevo.
- El `POST` de Docker espera a que el proceso vuelva. El socket aguanta 40 s
  y `web` aguanta 45 s. No se reenvía el cuerpo.

## Orden y dependencias

Depende de [045](../archivo/045-estado-de-los-contenedores/spec.md): sin la lista no
hay fila donde poner el botón.

1. El verbo en `stack-status` y el proxy en `web`.
2. El botón y la confirmación.
3. ADR-0052 y los documentos vivos.

## Checkpoints

- **R1.** Un nombre fuera de la lista es `404` y no abre el socket.
- **R2.** El operador reinicia `worker`; un lector recibe `403`.
- **R3.** La fila enseña el botón solo en la lista blanca.

## Riesgos

El montaje del socket pasa de `:ro` a escritura. El test de Compose lo fija
para que no vuelva a solo lectura en silencio, porque entonces el botón
mentiría.
