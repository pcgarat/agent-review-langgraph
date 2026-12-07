# ADR-0050 — La ficha edita el documento de la persona

- **Estado:** Sustituido por [ADR-0062](0062-la-hoja-por-capas.md). Las decisiones 2, 3 y 4 en las personas ya las había sustituido [ADR-0055](0055-la-ficha-edita-la-lente.md), a su vez sustituido por ADR-0062. Lo que quedaba —el documento `persona` del verificador, el corrector y `cli`— también lo sustituye ADR-0062: su ficha ya no edita un texto que el modelo no recibe.
- **Fecha:** 2026-12-05

## Contexto

Cada rol que llama a un modelo tiene en `node_prompts` el sistema y el prefijo
del prompt que el adaptador envía ([ADR-0047](0047-instrucciones-por-nodo.md)).
El escritorio los enseñaba en la ficha. El operador quiere leer y editar el
documento de la persona —el de `references/personas/` en la skill, y uno
equivalente donde la skill no tiene fichero— sin que esa edición cambie la
llamada.

## Decisión

1. Cada rol gana una clave `persona` en el mismo dial. La migración `0011` la
   siembra con el fichero y no toca `system` ni `instructions`.
2. La fábrica de los dieciséis se lee de los markdown de la skill. La de
   `arch`, `verifier`, `fixer` y `cli` se lee de `src/agent_review/personas/`.
   Esos cuatro no se meten en el árbol de la skill: la imagen lo vuelca y no
   son revisores suyos.
3. La ficha muestra solo `persona`. «Restaurar valores» copia el fichero y
   deja el sistema y el prompt publicados como estaban. El JSON que se publica
   los reenvía.
4. Quien monta `LlmReviewer`, el verificador, el fixer o la línea del CLI lee
   `system` e `instructions`. No lee `persona`.

## Consecuencias

- Editar la persona no cambia el mensaje del modelo ni el fingerprint de una
  grabación hecha con el sistema y el prompt actuales.
- Montar la llamada no lee `persona`. Si la clave falta o está en blanco (un
  documento de antes de `0011`, o uno restaurado del historial), el lector pone
  el fichero y sigue con el `system` y las `instructions` publicados. Publicar
  un documento sin `persona` sigue siendo inválido.
- La imagen anterior no entiende la clave. Su `web` y su `worker` tienen que
  estar parados antes de que esta imagen aplique `0011`: si no, `role_body`
  rechaza el rol y la review acaba en la cola de fallos.
- Un `POST` que mande el rol sin `system` e `instructions` sigue siendo
  inválido: el cargador los exige. El escritorio los reenvía aunque no los
  pinte. Un escritorio anterior, que reenvía el rol sin `persona`, recibe `400`
  y no guarda: se publica con este corte.
- Actualizar un fichero de la skill cambia lo que «Restaurar valores» escribe.
  Lo ya publicado no se mueve.
- La imagen del worker copia `references/personas/` a `/app/ce-personas`,
  porque no lleva la skill entera.

## Alternativas descartadas

- **Sustituir `system` e `instructions` por el markdown.** La siguiente review
  cambiaría de prompt, que es lo que esta decisión deja quieto.
- **Un dial distinto.** La ficha ya publica `node_prompts`. Otra clave en el
  mismo rol evita un segundo documento que el cliente tendría que mantener a
  la par.
- **Escribir los cuatro que faltan dentro de la skill.** El siguiente volcado
  de la imagen los borra, y el verificador, el corrector y el CLI no son
  personas de esa skill.
