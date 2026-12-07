Última modificación: 2026-12-07 | Creado: 2026-12-07

# Todo: log del arranque del perfil `stack`

[Spec](spec.md) · [Plan](plan.md)

## Bloque L: el log

Checkpoint: los tests de `stack-status` y del escritorio pasan, y `make ci` está en verde.

- [x] **L1** `Dockerfile`: `docker-cli` en vez de `docker.io` en `stack-status` y `sandbox-runner`, y el build falla sin cliente
- [x] **L2** `LaunchLog` con la redacción, y `launch_profile` narra cada paso y cada línea de `compose up`
- [x] **L3** `stack-status`: `GET /stack/up/log`, `409` con un arranque en curso, fallo inesperado anotado
- [x] **L4** `web`: `GET /api/stack/up/log` solo para el operador, y reenvía el `409`
- [x] **L5** Escritorio: almacén del log, panel `stackLog` debajo de la ficha, botón **Log** en la barra del buscador, casilla «Seguir el final» y **Copiar**
- [x] **L6** «Arrancar el resto» abre el panel y anota la petición y la respuesta
- [x] **L8** `stack-status` con `cap_add: DAC_READ_SEARCH`: sin ella no lee `.env` ni `data/stack.env`
- [x] **L9** Redactar solo las claves secretas, no todos los valores
- [x] **L10** Quitar los contenedores parados del perfil antes del `up` (red recreada)
- [x] **L11** Revisión: un secreto que sale en la ruta o el nombre del proyecto no se tapa y se avisa; se tapa la contraseña de una URL; el `.env` sin comentarios al final
- [x] **L12** Revisión: `boot` y `now` en el log; el escritorio oculta el arranque anterior, enseña entero el del `409` y ordena con el reloj de `stack-status`
- [x] **L13** Revisión: el modal se cierra al confirmar y «Seguir el final» sigue con el log lleno
- [x] **L14** Revisión: `rm -f` solo si `up` falla por la red, y el plazo mata el grupo de procesos
- [x] **L7** ADR-0058, `operacion.md` §1, §5 y §7, `arquitectura.md`, `desarrollo.md` §2 y `CONTEXT.md`

## Bloque H: humano

- [x] **H1** Reconstruir `stack-status` y arrancar el resto con el log: 200, código 0 y los 9 servicios del perfil sanos (2026-12-07)
