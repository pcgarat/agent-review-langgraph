# ADR-0076 — La hoja por capas: lo común primero y la guía al final

- **Estado:** Aceptado
- **Fecha:** 2026-12-22

Spec: [080](../iniciativas/archivo/080-consumo-de-la-review/spec.md) (D1, D2). Sustituye a
[ADR-0065](0065-la-hoja-por-capas.md). Cambia el orden de las capas y los tramos
que salen de la hoja. Lo demás de ADR-0065 sigue igual y se repite aquí, para que
la decisión viva en un solo sitio.

## Contexto

ADR-0065 abría el sistema con la guía de la persona. El proveedor cachea por
prefijo, y el de dos personas divergía en el primer carácter. En la review del
PR 107 del 2026-12-21, el contexto del PR, el diff del lote y los documentos
(unos 13 000 tokens) se pagaron sin caché diez veces por lote, una por persona.
`reviewer` leyó 3,47 M tokens de entrada, de los que 1,63 M fueron sin caché.

## Decisión

1. **Seis capas, en este orden.** `assemble_prompt` devuelve `PromptSection`
   (nombre, dueño, canal, texto). El worker concatena por canal y se salta la
   capa vacía.
   - Sistema: normas (`skill`), contrato (`codigo`) y protocolo (`codigo`).
     Iguales para todas las personas de la review.
   - Usuario: contexto (`codigo`), material (`codigo`) y guía (`dial`). El
     contexto y el material son iguales para todas las personas del mismo lote,
     salvo el cuaderno, que va al final del material.
   - La guía es `Reviewer name: <rol>`, una línea en blanco y
     `<persona>…</persona>`. Es lo único que cambia entre personas antes del
     cuaderno, y lo último del mensaje.

   Vale para las personas del fan-out y `seams`. La vista de la ficha, los
   tests y el worker usan esa lista.

   *Corrección del 2026-12-22:* los pasos del orquestador (`depth`, `intent`,
   `select`) no siguen este orden. `guide_first` les pone la guía como primera
   capa del sistema, delante de las normas. En un paso, la guía es la regla que
   decide, y al final del mensaje de usuario el modelo la siguió peor. Con el
   estado de la review de partida del PR 107, `depth` eligió `focused` 8 de 8
   veces con la guía al final, y `full` 8 de 8 con la guía delante, también
   con el código anterior. Con `focused` entran 3 personas en vez de 10. Los
   pasos no comparten prefijo entre ellos, así que el orden de las personas no
   les ahorraba caché.
2. **Las normas y el contrato salen de la skill, con parches con ancla.** Las
   normas son la primera línea de la plantilla, `<calibration>` y
   `diff-scope.md` dentro de `<scope-rules>`. El contrato es `<output-contract>`
   ya parcheado, el esquema y una cola del código, que manda si choca con el
   extracto. Cada parche es un tramo literal, de la frase de inicio a la de fin
   (o una línea entera), y tiene que aparecer exactamente una vez. Los tramos y
   sus sustitutos están en el manifiesto (`prompt_assembly.py`):
   - `A1` a `A6`, de la 059: el artefacto en disco, el retorno compacto, el
     presupuesto, la solo lectura, la evidencia y la nota del diff.
   - `A7`: la línea `Reviewer name: {reviewer_name}` de `<review-context>`, que
     pasa a la guía.
   - `A8` a `A12`, órdenes de otro sistema que este motor no cumple: la
     síntesis de la skill (que descarta la confianza 50, al revés que la
     cola), «leaf reviewer» de compound-engineering, la regla que remite a
     `action-class-rubric.md`, la frase de `pr-remote` en «Line provenance» y
     la de «PR-comment output». Salen sin sustituto.
   - `S1` a `S3`, sobre `diff-scope.md`: «Scope Discovery», «Remote scope» y la
     frase de «Evidence Tools» que remite a esa sección. Explican cómo obtener
     un diff que aquí ya llega en el mensaje.

   El esquema se queda en el contrato: la llamada pide `json_object`, no un
   esquema estructurado. «Line provenance» también se queda: el lector de
   herramientas ofrece `git blame`.

   `validate_manifest` recorre el manifiesto al arrancar el worker y `web`: si
   falta un fichero, una etiqueta o un tramo no está una sola vez, el proceso no
   arranca.
3. **La ficha de una persona edita solo la guía.** La clave es `guide`, no
   vacía, con tope de 32 000 caracteres. Publicar `system`, `lens`,
   `instructions` o `persona` en una persona responde 400. La fábrica es el
   fichero del rol. «Restaurar valores» copia el fichero. La guía no decide si
   la persona entra: eso es de la puerta de entrada.
4. **La migración `0019` (`guia_de_cada_persona`)** siembra `guide` con el
   fichero y quita `system`, `lens` e `instructions`; `upgrade_to_guide`
   convierte un documento restaurado del historial.
5. **Verificador, corrector y `cli`.** Su `system` y sus `instructions` siguen
   en el dial y el modelo los recibe (`cli` solo tiene `instructions`).
   Publicar `persona` responde 400. No usan `assemble_prompt`.

## Consecuencias

- El prefijo común (sistema, contexto y material sin el cuaderno) es idéntico
  byte a byte entre personas del mismo lote. Un test lo fija. Que el proveedor
  lo sirva de caché es de mejor esfuerzo: la medida está en la spec de la 080.
- La guía de una persona viaja en el mensaje de usuario. El modelo puede seguir
  peor la lente; se mide con el gold set y con los hallazgos por persona. En los
  pasos del orquestador pasó: por eso ellos llevan la guía delante (decisión 1).
- *Corrección del 2026-12-22, por la revisión del cambio:* sin la guía en el
  sistema, lo que escribe el autor del PR comparte canal con ella. Por eso:
  - El contrato acaba con un párrafo, detrás de la cola, que dice que la guía es
    el último `<persona>` y que lo del PR son datos. Como primer punto de la
    cola, el modelo dejó de rellenar `failure_scenario` en 6 de 24 hallazgos
    del gold set.
  - `assemble_prompt` recorta las etiquetas antes de pegar el contexto del PR,
    la intención, la lista de ficheros y el diff, en una sola pasada. Una línea
    `<persona>` en el cuerpo del PR ya no tumba el ensamblado.
  - El material ajeno de `previous_comments` y `learnings` (comentarios previos,
    soluciones) va dentro del material, antes de la guía.
- Cambiar el orden o un byte de `references/` cambia el fingerprint
  ([ADR-0017](0017-replay-determinista-con-fingerprint.md)) y obliga a
  regrabar el gold set.
- La imagen lleva `references/` entero en `/app/ce-code-review/references`. La
  vista (`POST /api/config/node-prompts/{rol}/preview`) pide las secciones con
  la guía en borrador y no guarda nada.
- Una guía editada puede contradecir el contrato. La vista lo enseña; no lo
  impide.
- Un volcado de la skill que mueva una frase anclada impide arrancar. El
  arreglo es actualizar el tramo en el manifiesto, en el mismo cambio que la
  imagen. Cada parche nuevo añade un ancla.

## Alternativas descartadas

- **La guía al final del sistema.** El material del lote va después y seguiría
  sin compartirse entre personas.
- **El contexto y el material del lote en el sistema, con la guía al final del
  sistema.** Comparte la caché igual, pero sube al canal del sistema lo que
  escribe el autor del PR (cuerpo y diff), que no es de fiar.
- **Mantener el orden de ADR-0065 y compartir solo la hoja común.** El sistema
  ya se cachea por persona; el ahorro sería pequeño.
- Las de ADR-0065 siguen descartadas: pegar la plantilla entera, una plantilla
  propia, mantener `system`, `lens` e `instructions` junto a la guía, un dial
  para elegir la hoja y decirle al modelo que lea el fichero.
