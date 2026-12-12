Última modificación: 2026-12-12 | Creado: 2026-12-12

# Plan

## Overview

Dos bloques, uno por capa, para que cada uno se revise solo:

1. **El servidor.** `forget` y `relaunch` no borran una review en vuelo (H42) y
   `relaunch` no borra un caso del gold set que no carga (H29). Cambia el
   contrato de la API: dos `409` nuevos.
2. **El escritorio.** Cancelar en pausa (H43), la guarda del modal (lado
   cliente de H42), el error por pestaña (H34), los iconos sin `aria-pressed`
   (H45) y el menú contextual dentro de la ventana (H6). Cambios locales de
   `ReviewCommands.tsx`, `ReviewLog.tsx` y `ReviewCard.tsx`.

Ninguno de los dos toca prompts, el grafo ni la huella del *replay*, así que
no choca con la [070](../archivo/070-admision-sin-adivinar/spec.md) ni necesita
regrabar.

## Decisiones de implementación

- **`in_flight` recorre las listas `processing` sin mirar el latido.** Usa el
  mismo patrón `{cola}:processing:*` que `reclaim` y descarta las claves
  `:hb`. Un job de un worker muerto sigue contando hasta que se reclame: es el
  riesgo que la spec acepta. Lee cada payload con `_review_key_of`, el mismo
  parseo que `withdraw`.
- **La cola en memoria recuerda el job sacado.** `dequeue` lo guarda y `ack`
  lo suelta. Hoy `ack` no hace nada en memoria; con este cambio deja de
  contar como en vuelo.
- **La comprobación va antes de `bump_generation`.** Tanto en `forget` como
  en `relaunch`, y después de validar la clave y el motor: un `409` por clave
  mala sigue teniendo prioridad.
- **El caso se valida en el servicio, no en el endpoint.** `relaunch` llama a
  `load_case` con el nombre que saca de `goldset/<caso>`. Así el `409` sale del
  mismo `CommandError` que el resto, y el test no necesita HTTP.
- **Un `diff.patch` que falta es `GoldsetError`.** Hoy `load_case` lanza
  `FileNotFoundError` y el worker solo captura `GoldsetError`: el job fallaría
  y se reintentaría el borrado. Se corrige en `load_case`, que es donde se
  define qué es un caso roto.
- **El diario del worker usa la clave borrada.** El caso nuevo no tiene clave
  si no carga. La línea va al diario de la review que se pidió relanzar. El
  borrado ya retiró su diario antes de llegar aquí, y la ficha responde con
  solo el diario (`review_detail` no da `404` si hay líneas).
- **La guarda del modal lee una referencia.** `onOk` se crea al abrir el modal
  y vería el `running` de ese render. Una `ref` actualizada en cada render le
  da el valor vigente. Si la review ya corre, no se envía y un aviso lo dice.
- **El rótulo de Cancelar en pausa sale de `pause_kind`.** `fix` es posterior
  a publicar: «Cancelar lo pendiente». `human` (o una pausa sin tipo) es
  anterior: «Cancelar la review». Es el rótulo de antes del PR 107.
- **El menú se coloca con una función pura.** `fitMenu(punto, tamaño,
  ventana)` decide la posición y se prueba sin layout. El componente mide en
  `useLayoutEffect`, antes de pintar, para que el menú no salte.

## Orden y dependencias

```mermaid
flowchart LR
  A["Bloque A · servidor"] --> B["Bloque B · escritorio"]
  B --> C["Cierre"]
```

- El bloque B no necesita el A para compilar, pero el aviso del `409` en el
  escritorio solo tiene sentido con el servidor ya cambiado.
- Cada bloque cierra con su parte de `docs/operacion.md` §5 en el mismo
  commit.

## Checkpoints

- **A.** `forget` y `relaunch` sobre una review en `processing` responden
  `409` y no suben la generación; sobre una que solo está en cola, la retiran
  como hoy. `relaunch` de un caso sin `diff.patch` responde `409`. Si el caso
  desaparece después de encolar, el diario lo dice. `make test` en verde.
- **B.** Los criterios de H43, H34, H45 y H6 y la guarda del modal, con tests
  de `vitest`. `make escritorio-check` en verde.
- **Cierre.** `docs/operacion.md` §5 al día, fila D38 fuera de
  `docs/arquitectura.md` §7, spec `implementada` e índice con su estado.
  `make ci` en verde.

## Riesgos

- **Un worker muerto bloquea Eliminar.** Hasta que otro worker reclame su job
  (al reiniciar o pasada `JOB_VISIBILITY_S`), `forget` responde `409`. Es lo
  que la spec acepta; el mensaje lo explica.
- **`scan_iter` en cada comando.** Recorre las claves `processing`. Son una
  por worker, más su latido; el coste es el de `reclaim`, que ya corre en cada
  arranque.
- **La cola en memoria cambia.** Un test que haga `dequeue` sin `ack` deja la
  review «en vuelo». Solo afecta a quien consulte `in_flight`.
