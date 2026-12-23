Última modificación: 2026-12-23 | Creado: 2026-12-23

# El mismo hecho ocupa un solo sitio del cupo

> **Estado:** borrador

## Objetivo

Que un mismo defecto, dicho desde varios sitios del PR, ocupe un solo sitio del
cupo del comentario ([071](../archivo/071-comentario-con-cupo/spec.md),
[ADR-0077](../../adr/0077-el-resumen-publica-un-cupo.md)).

La 071 junta solo las anclas a cinco líneas o menos del mismo fichero, y aceptó
el riesgo de que el mismo hecho en sitios lejanos ocupara varios bloques. Su
tarea CU14 lo midió el 2026-12-23: se volvió a pintar el comentario de las cinco
reviews `llm` del [PR 107](https://github.com/pcgarat/agent-review-langgraph/pull/107)
guardadas en el checkpointer, con el código de la 071 y sin publicar nada.

- En 3 de las 5, una tesis ocupa dos o tres de los ocho sitios.
- `medida-080-4`: «el encaje no se repite» sale en `GraphCanvas.tsx:309`, `:320`
  y `:333`. Son tres de ocho sitios para un solo efecto.
- `medida-080-3`: la misma tesis del encaje, en `GraphCanvas.tsx:309` y `:333`.
- `medida-080-1`: «el menú contextual no se cierra al hacer scroll ni al
  redimensionar» en `ReviewCard.tsx:251` y `:355`, con títulos casi idénticos.

El comentario se lee (como mucho 8 viñetas y unos 4000 caracteres), pero esos
sitios repetidos echan del cupo a otros hallazgos.

## No-objetivos

- Tocar `merged` o el criterio de merge de
  [ADR-0014](../../adr/0014-criterio-de-merge-entre-personas.md). Como en la 071,
  la agrupación es solo de pintado.
- Un nodo con modelo que redacte o funda por sentido. Era la 072, retirada el
  2026-12-22.
- Cambiar el tamaño del cupo (8) o el tope de inline.

## Decisiones

Ninguna todavía. Ver «Preguntas abiertas».

## Diseño o contrato

Pendiente de las preguntas abiertas. Lo que no cambia: la función es pura y
determinista, vive junto a `ranking.blocks` y `ranking.quota`, y un bloque
ampliado se pinta como hoy (cabeza y «y N más en las líneas …»).

## Riesgos

- Juntar por parecido del título puede fundir dos defectos distintos del mismo
  fichero. En el 107, `ReviewLog.tsx:136` tenía dos tesis distintas en el mismo
  sitio.
- Un criterio por fichero no junta el mismo hecho entre ficheros. En el 107, la
  pausa con Eliminar y Relanzar habilitados salió en `ReviewCommands.tsx` y en
  `commands.py`.

## Criterios de hecho

- Con los estados de CU14, las tesis repetidas de `medida-080-1`, `-3` y `-4`
  ocupan un sitio cada una.
- Dos tesis distintas en el mismo fichero siguen en bloques distintos.
- Dos corridas iguales publican los mismos bloques en el mismo orden.

## Preguntas abiertas

1. ¿Qué señal junta dos bloques lejanos del mismo fichero? Por ejemplo: títulos
   que comparten la mayoría de sus palabras significativas, el mismo símbolo
   citado en la evidencia o el mismo `failure_scenario` resumido.
2. ¿Se junta también entre ficheros? Si es así, ¿con qué señal que no dependa de
   un modelo?
3. En la cabecera de la 071, «N sin verificar» (las decisiones `gate:hold`) y
   «N hallazgos sin verificar por presupuesto» (en «Presupuesto») usan la misma
   palabra para conjuntos distintos. ¿Se cambia el rótulo aquí o en otra
   iniciativa?
