# ADR-0043 — El canal de Teams se puede fijar

- **Estado:** Aceptado
- **Fecha:** 2026-12-04

Precisa la captura del canal de [ADR-0016](0016-bot-de-teams-para-el-canal-de-decision.md).
No la sustituye: el bot, la outbox y «se confía en el canal» siguen igual.

## Contexto

Teams no deja inventar un `conversation_id`. La iniciativa 013 captura el canal
al ver una actividad y guarda `conversation_id` más `service_url` en
`reviews:teams:channel`. Quien escribe primero en un canal de equipo se queda
los avisos y la autoridad de decidir. Restringir la captura a
`conversation_type=channel` quita los grupos y las reuniones, y deja ese hueco.

`service_url` sigue teniendo que llegar de una actividad real: sin él no hay
publicación proactiva.

## Decisión

- `TEAMS_CHANNEL_ID` vacío conserva la primera captura de un canal de equipo.
  Otra conversación de tipo `channel` no la sustituye.
- Con valor, solo ese id base se recuerda y solo ese acepta acciones de tarjeta.
  Una actividad de otro canal no se guarda. Una captura previa distinta se
  sustituye cuando llega una actividad del id fijado, que es la que trae el
  `service_url`.
- Sin canal guardado, o si la acción no viene del id fijado, se rechaza.

## Consecuencias

- Un despliegue que fija el id deja de depender de quién hable primero. Hasta
  que el bot vea una actividad de ese canal no hay `service_url` y no publica:
  el alta sigue siendo instalar el bot ahí y dejar que llegue una actividad.
- Vacío, el comportamiento anterior se mantiene para un entorno que no tiene
  el id a mano. Mover el canal sigue siendo borrar la clave de Redis.
- El id no es un secreto. No entra en el contrato de arranque.

## Alternativas descartadas

- **Exigir el id para arrancar.** Rompe los entornos que ya capturan el canal y
  obliga a conocer un id que Teams solo revela en una actividad.
- **Dejar solo la primera captura.** Es lo que ya había: cualquier canal de
  equipo donde el bot esté instalado puede quedarse los avisos.
