Última modificación: 2026-12-12 | Creado: 2026-12-12

# Tareas — Los defectos reales del PR 107 (074)

> Lista de la [spec](spec.md) y el [plan](plan.md). Marcar `[x]` en el commit que
> cierra cada tarea.

## Bloque A — el servidor

- [x] **DF1** `ReviewQueue.in_flight(review_key)`: Redis recorre
      `{cola}:processing:*` sin los `:hb`; la cola en memoria recuerda el job
      entre `dequeue` y `ack`. Tests de las dos.
- [x] **DF2** H42: `forget` y `relaunch` responden `409` si la review está en
      vuelo, antes de `bump_generation`. La que solo está en cola se sigue
      retirando. Tests del servicio y del endpoint.
- [x] **DF3** H29: `load_case` trata un `diff.patch` ausente como
      `GoldsetError`; `relaunch` carga el caso antes de borrar y responde `409`
      si no carga; `_enqueue_fresh_launch` deja el motivo en el diario.
- [x] **DF4** `docs/operacion.md` §5: los `409` nuevos de `forget` y
      `relaunch`.

**Checkpoint A.** Los criterios de H42 (servidor) y H29. `make test` en verde.

## Bloque B — el escritorio

- [x] **DF5** H43: en pausa sale Cancelar («Cancelar lo pendiente» en una pausa
      de fix, «Cancelar la review» en una humana) junto a Eliminar y Relanzar.
      Mientras corre, solo Cancelar. Se cambia el test que fijaba lo contrario.
- [x] **DF6** H42 (cliente): el `onOk` del modal vuelve a mirar `running` y no
      envía si la review se puso en marcha.
- [x] **DF7** H34: el `PanelErrorBoundary` de la barra lleva `key={active}` y
      «Cerrar panel» cierra el `panelId` que falló.
- [x] **DF8** H45: los iconos de canal no llevan `aria-pressed`.
- [x] **DF9** H6: el menú contextual del nodo se recoloca si se sale por la
      derecha o por abajo, también al abrirlo por teclado.
- [x] **DF10** `docs/operacion.md` §5: la barra de la ficha en pausa.

**Checkpoint B.** Los criterios de H43, H34, H45, H6 y la guarda del modal.
`make escritorio-check` en verde.

## Cierre

- [x] **DF11** Fila D38 fuera de `docs/arquitectura.md` §7, spec
      `implementada`, índice de iniciativas al día. `make ci` en verde.

## Bloque C — la revisión del PR 110

- [x] **DF12** `in_flight` ve un lanzamiento del panel sin SHA (cuenta para
      su PR y pipeline) y el worker reescribe el job en vuelo con el SHA
      resuelto (`rekey_inflight`).
- [x] **DF13** `forget` y `relaunch` vuelven a mirar `in_flight` después de
      subir la generación y retirar la cola: un worker que la toma en medio da
      `409`.
- [x] **DF14** `in_flight` devuelve `InFlight`: con el borrado en vuelo, el
      `409` dice que ya se está eliminando.
- [x] **DF15** `load_case`: un `labels.yaml` que no es YAML o un fichero que
      no es UTF-8 son `GoldsetError`.
- [x] **DF16** La ficha solo ofrece Cancelar en pausa si la pausa sigue
      guardada.
- [x] **DF17** Enmienda en la spec, `docs/operacion.md` §5 y
      `docs/desarrollo.md` §3.

**Checkpoint C.** `make ci` en verde.
