Última modificación: 2026-12-05 | Creado: 2026-12-05

# Plan: credenciales que caducan

## Overview

Dos cortes. El primero lleva al escritorio la sesión de Claude que el panel ya
guarda. El segundo añade un fichero que sustituye a `TWG_BBC_TOKEN` en caliente.
Ninguno entra en `POST /config`.

## Decisiones de implementación

- `GET /api/claude/session` exige sesión y responde `{active}` con
  `session_active` sobre el fichero que `web` ya monta. No lee el token a la
  respuesta. El `POST` no se toca.
- El fichero de twg es `/var/vcs-token/twg-bbc-token`. La ruta llega por
  `TWG_BBC_TOKEN_FILE`. Vacía: no hay sustitución y vale el entorno. No es un
  `Dial` ni un `Secret`. El volumen `vcs_token` lo montan `web` (escritura) y
  `worker` y `claude-runner` (lectura). `api` no lo monta.
- Leer y escribir vive en un módulo propio, con temporal y `replace`, modo
  `0600`. `TwgVcsAdapter._run` copia el entorno del hijo y, si el fichero
  existe, pone ahí `TWG_BBC_TOKEN`. `clone_token` lo usa solo en el hueco donde
  hoy leería ese secreto: `CLAUDE_GIT_TOKEN` sigue ganando.
- La prueba es un `GET` con `httpx` a
  `https://api.bitbucket.org/2.0/repositories/{workspace}/{repo}`, con el
  workspace y el repo publicados. Sin ellos, o si Bitbucket rechaza el token,
  `400` y el fichero no se crea. Un fallo de red es `503`. El cuerpo de error
  no puede incluir el token. `web` no ejecuta `twg`.
- `GET /api/credentials/twg` responde `{override}` a cualquier sesión. `POST` y
  `DELETE` exigen operador. `DELETE` solo borra el fichero.
- La sección es `credenciales`, al final de Parámetros, con componente propio.
  No entra en el borrador ni en Publicar. La nota al pie no dice que Publicar
  guarde esa sección. Con `vcs_provider` github, leído del anuncio de
  despliegue, la fila de twg no se pinta. `?ejemplo=1` no llama.
- El espacio y el repo publicados sirven para la prueba. Que el worker los
  aplique sigue siendo «al volver a arrancar», como ya dice su dial. Esta
  iniciativa no cambia eso.
- ADR-0054 se escribe con el código, no después. Enmienda de una línea en la
  spec de 038.

## Orden y dependencias

```
CR1 GET de la sesión
  └── CR2 sección y formulario de Claude
CR3 fichero 0600
  ├── CR4 el hijo de twg y el fetch lo releen
  └── CR5 POST, GET y DELETE
        ├── CR6 volumen en Compose
        └── CR7 fila de twg
CR8 ADR y documentos vivos
```

CR1–CR2 se pueden cerrar y usar sin CR3. CR4 y CR5 salen de CR3 y no se
necesitan entre sí. CR7 necesita CR5 y el anuncio que ya existe.

## Checkpoints

- **S1.** Guardar la sesión desde el escritorio. Un token rechazado no sustituye
  al guardado. El ejemplo no llama al servidor.
- **S2.** Un token de twg aceptado está en el entorno del siguiente `twg` y en
  el fetch, sin recrear el proceso. Uno rechazado no crea el fichero. Volver
  al arranque borra solo el fichero. El anuncio de despliegue sigue sin el
  valor.
- **S3.** ADR-0054, operación y la enmienda de 038. `make test` de la zona y
  `make escritorio-check`.

## Riesgos

El fichero y `secrets/dev.env` divergen a propósito. La fila tiene que decir
cuál manda. Montar el volumen en lectura para el worker y el runner evita que
un proceso que solo debe usarlo lo reescriba. Si el usuario del contenedor no
fuera el mismo, el `0600` no se leería: hoy los tres corren sin `USER` y son
root.
