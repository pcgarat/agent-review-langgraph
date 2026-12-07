Última modificación: 2026-12-07 | Creado: 2026-12-05

# Tareas: credenciales que caducan

## S1 — Sesión de Claude

- [x] **CR1** `GET /api/claude/session` responde `{active}` a cualquier sesión y no incluye el token. El `POST` sigue igual: un rechazo no sustituye el fichero.
- [x] **CR2** Despliegue → Credenciales muestra «Guardada» o «Sin sesión», el operador guarda con el `POST` ya existente y un lector no ve el campo. `?ejemplo=1` no llama. Publicar no manda esta sección.

## S2 — Token de twg

- [x] **CR3** Un módulo lee y escribe `/var/vcs-token/twg-bbc-token` en `0600`, con temporal y `replace`. `TWG_BBC_TOKEN_FILE` vacío no consulta fichero.
- [x] **CR4** El hijo de `twg` recibe el fichero si existe y, si no, el entorno. `clone_token` hace lo mismo solo cuando hoy usaría `TWG_BBC_TOKEN`. `CLAUDE_GIT_TOKEN` gana.
- [x] **CR5** `GET` dice si hay fichero. `POST` prueba contra el workspace y el repo publicados y solo entonces escribe. Un rechazo o un cuerpo vacío no crean fichero. `DELETE` borra solo el fichero. Lector: `403` en `POST` y `DELETE`. Ninguna respuesta lleva el token.
- [x] **CR6** Compose monta `vcs_token` en `web` (escritura) y en `worker` y `claude-runner` (lectura), con la ruta en el entorno. `api` no lo monta.
- [x] **CR7** La fila dice «Sustituido desde el escritorio», «El del arranque» o «Sin configurar». Guardar y «Volver al del arranque» son del operador. Con github la fila no está. El ejemplo no llama.

## S3 — Documentos

- [x] **CR8** ADR-0054, la tabla de Compose y la rotación en `docs/operacion.md`, y una enmienda en la spec de 038. En el mismo cambio que cierra el código, no después.

## S4 — Comprobación humana

- [x] **CR9** *(humana)* Con `make up`, guardar un token de Claude y ver que una sesión rechazada no pisa la anterior. Guardar un `TWG_BBC_TOKEN` válido y comprobar que la siguiente llamada lo usa sin recrear el worker. «Volver al del arranque» deja otra vez el del entorno.
