Última modificación: 2026-12-12 | Creado: 2026-12-12

# Los defectos reales del PR 107

> **Estado:** implementada (2026-12-12)
>
> **Implementada:** 2026-12-12. El `409` de una review en vuelo vive en
> `CommandService` y `ReviewQueue.in_flight` (`queue.py`). Un caso que no
> carga lo rechaza `load_case`. La ficha está en `ReviewCommands.tsx`,
> `ReviewLog.tsx` y `ReviewCard.tsx`.

## Objetivo

Arreglar los seis defectos que sobreviven de la review automática del
[PR 107](https://github.com/pcgarat/agent-review-langgraph/pull/107). La
review publicó 65 hallazgos. Contrastados uno a uno con el commit revisado
(`196f918`), estos seis son reales. Siguen en `main` después del merge
(`0d80ea8`): el commit `2b0ecb4` no toca ninguno.

| Id | Dónde | Qué ve quien lo usa |
|---|---|---|
| H43 | `escritorio/src/panels/desk/ReviewCommands.tsx:284` | En una pausa de fix ya no sale «Cancelar lo pendiente». Solo quedan Eliminar y Relanzar, que borran, o esperar al TTL. |
| H42 | `escritorio/src/panels/desk/ReviewCommands.tsx:244`, `src/agent_review/web/commands.py:163,182` | Con el modal de Eliminar o Relanzar abierto, la review se reanuda (otra persona decide la pausa). Al confirmar, el borrado sale igual. Como el worker es secuencial, la review termina, publica y después se borra. |
| H29 | `src/agent_review/web/commands.py:182`, `src/agent_review/worker/main.py:2564` | Relanzar un caso del gold set que ya no carga responde 200 «relanzada», borra la review y no lanza nada. Solo queda una línea en el log del worker. |
| H34 | `escritorio/src/panels/desk/ReviewLog.tsx:222` | Si el contenido de una pestaña falla, el aviso «Este panel ha fallado» se queda al cambiar a otra pestaña sana, y «Cerrar panel» cierra la sana. |
| H45 | `escritorio/src/panels/desk/ReviewLog.tsx:207` | Los iconos de canal se anuncian como botones de alternancia (`aria-pressed`) que no se pueden desactivar. Un lector de pantalla dice «pulsado» y pulsar no cambia nada. |
| H6 | `escritorio/src/panels/desk/ReviewCard.tsx:355` | El menú contextual del nodo se pinta en el punto del clic sin recortar contra la ventana. Cerca del borde derecho o inferior sale cortado. |

Los seis son P3. Ninguno pierde datos sin que alguien lo pida, salvo H42 y
H29, que borran una review por una carrera o por un caso roto.

## No-objetivos

- Los otros 59 hallazgos. Son falsos, condicionales que caen al leer, no son
  defectos o están repetidos. No se arreglan ni se anotan como deuda.
- H32 (`nodeActivity.ts:150`, dos checkpoints en el mismo milisegundo). No se
  pudo zanjar leyendo y es muy improbable. Se queda fuera.
- Revertir los cambios de `2b0ecb4`. Endurecen casos que no ocurrían, pero no
  hacen daño.
- Cambiar qué borra Eliminar o qué encola Relanzar
  ([ADR-0034](../../../adr/0034-olvidar-una-ejecucion.md)).
- Mejorar la review automática que los encontró. Eso es la 070, la 071, la
  072 y la 073.

## Decisiones

1. **H43: Cancelar vuelve en pausa.** La spec 019 §5.4 manda que la UI ofrezca
   «cancelar lo pendiente» cuando la review ya publicó, y que en una pausa de
   fix cancelar resuelva la wave como no verificable sin esperar al TTL. El
   backend lo sigue haciendo (`cancelled_pending`). El PR 107 lo quitó a
   propósito, lo testeó y lo documentó en `docs/operacion.md`, pero no
   enmendó la 019. Decidido el 2026-12-12: manda la 019. En pausa salen
   Cancelar (rotulado según haya publicado o no, como antes), Eliminar y
   Relanzar. Mientras corre, solo Cancelar. El test de `ReviewCommands` que
   fija lo contrario se cambia.
2. **H42: el servidor rechaza borrar una review en vuelo.** `forget` y
   `relaunch` responden `409` si un job de esa `review_key` está en una lista
   `{cola}:processing:{worker}`. Esa lista guarda el payload hasta el `ack` y
   es la que usa `reclaim`, así que es estado, no observabilidad. No se usa el
   hash de progreso (`reviews:active:<review_key>`): se declara *best-effort*
   y entre dos nodos puede estar vacío. Lo que está solo en la cola no se
   rechaza: `forget` ya retira esas copias con `withdraw`, a propósito. El
   escritorio, además, vuelve a mirar `running` en el `onOk` del modal y no
   envía si cambió. La guarda buena es la del servidor; la del cliente evita
   la petición.
3. **H29: el caso se valida antes de borrar.** `commands.relaunch` carga el
   caso del gold set (`load_case`) antes de `bump_generation`. Si no carga,
   `409` con el motivo y no se borra nada. En el worker, si el caso deja de
   cargar entre la petición y el job, la rama de `_enqueue_fresh_launch` deja
   el motivo en el diario de la review (`append_journal`), no solo en el log.
4. **H34: un error por pestaña.** El `PanelErrorBoundary` de la barra lleva
   `key={active}`, así que cambiar de pestaña lo resetea. «Cerrar panel»
   cierra el `panelId` que recibió el boundary, que es la pestaña que falló,
   no la activa en ese momento.
5. **H45: los iconos no son alternancias.** Se quita `aria-pressed`. El icono
   abre el canal o lo trae al frente; se cierra con la «x» de la pestaña. El
   estado abierto se ve en la barra, no en el icono.
6. **H6: el menú cabe en la ventana.** Después de medir el menú, si se sale
   por la derecha o por abajo, se coloca a la izquierda o encima del punto.
   Por teclado sigue saliendo bajo el nodo (`rect.bottom`), con la misma
   corrección.

## Diseño o contrato

Contrato visible que cambia:

- `POST /api/reviews/{review_key}/forget` y `/relaunch`: `409` si la review
  está en vuelo en un worker. `/relaunch` sobre un caso del gold set: `409`
  si el caso no carga. La fila de `docs/operacion.md` §5 se actualiza.
- La barra de comandos de la ficha en pausa vuelve a tener Cancelar. La
  frase de `docs/operacion.md` («Cancelar solo sale entonces») cambia.

`ReviewQueue` gana una consulta de solo lectura, `in_flight(review_key) ->
bool`, que recorre las listas `processing` con el mismo `scan_iter` que
`reclaim`. `CommandService` la llama antes de `bump_generation`. La cola en
memoria la implementa con su job en vuelo.

El resto son cambios locales de un componente: `ReviewCommands.tsx`,
`ReviewLog.tsx` y `ReviewCard.tsx`.

## Riesgos

- **Un worker muerto deja el job en `processing`.** Hasta que otro worker lo
  reclame (al reiniciar, o pasado `JOB_VISIBILITY_S`), Eliminar respondería
  `409`. Es lo correcto: ese job va a volver a correr. El `409` dice que la
  review sigue en un worker.
- **Queda una ventana.** Entre el `409` negativo y el `bump_generation`, un
  worker puede tomar el job. Es la misma ventana que hoy tiene `withdraw` y
  es de milisegundos, frente a los minutos de un modal abierto.
- **Cancelar en pausa vuelve a convivir con Eliminar.** Son tres botones en
  pausa, como antes del PR más uno. El rótulo y el color dicen cuál borra.
- **La decisión 1 deshace algo que el PR hizo a propósito.** El cuerpo del
  PR 107 lo declara. Se deshace porque la 019 §5.4 es una regla de negocio
  marcada como crítica y no se enmendó.

## Criterios de hecho

- H43: con la review en pausa de fix y publicada, la barra ofrece «Cancelar
  lo pendiente», y pulsarlo da `cancelled_pending`. En pausa humana sin
  publicar, «Cancelar la review». Mientras corre, solo Cancelar.
- H42: `forget` y `relaunch` sobre una review cuyo job está en `processing`
  responden `409` y no suben la generación. Sobre una que solo está en la
  cola, siguen retirándola y borrando. Con el modal abierto y la review
  pasando a en curso, confirmar no envía la petición.
- H29: `relaunch` de un caso cuyo `diff.patch` falta responde `409` y la
  review sigue. Si el caso desaparece después de encolar, el diario de la
  review lo dice.
- H34: con una pestaña que lanza durante el render, cambiar a Diario pinta
  Diario. «Cerrar panel» desde el aviso cierra la pestaña que falló.
- H45: ningún botón de la barra lleva `aria-pressed`.
- H6: un clic derecho a 10 px del borde inferior derecho de la ventana deja
  el menú entero dentro.
- `docs/operacion.md` §5 describe los `409` nuevos y la barra en pausa.
- La fila D38 de `docs/arquitectura.md` §7 se quita.

## Enmienda (2026-12-12, revisión del PR 110)

La revisión del PR encontró cuatro huecos en lo implementado. Se cierran en el
mismo PR:

- **Un lanzamiento del panel no se veía en vuelo.** Viaja sin `head_sha` y su
  clave no es la que pinta la ficha. Ahora cuenta para cualquier commit de su
  PR y pipeline mientras no tiene SHA, y el worker reescribe el job en vuelo
  con el SHA resuelto (`ReviewQueue.rekey_inflight`).
- **La ventana de «Riesgos» se cierra.** `forget` y `relaunch` miran antes de
  subir la generación y vuelven a mirar después de retirar lo encolado. Si un
  worker tomó la review en medio, `409`: ya subió la generación y retiró la
  cola, y basta repetir el clic cuando termine.
- **`in_flight` dice qué hay en vuelo.** Devuelve `InFlight.REVIEW`,
  `InFlight.FORGET` o `None`, no un `bool`. Con un borrado en vuelo, el `409`
  dice que ya se está eliminando en vez de pedir que se cancele.
- **Un caso del gold set roto es cualquiera que no se lee.** Un `labels.yaml`
  que no es YAML o un fichero que no es UTF-8 también son `GoldsetError`.
- **Cancelar en pausa necesita la pausa guardada.** Con solo la traza en pausa,
  el servidor ponía la marca sin cancelar nada; la ficha ya no lo ofrece.

## Preguntas abiertas

Ninguna. La de H43 (spec 019 o PR 107) se cerró el 2026-12-12: manda la 019.
