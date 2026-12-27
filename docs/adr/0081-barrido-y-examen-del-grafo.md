# ADR-0081 — La medida del gold set graba el grafo entero, barre sin coste y examina un nodo

- **Estado:** Aceptado
- **Fecha:** 2026-12-24
- **Corrección:** 2026-12-27. El veredicto del examen suma los casos, un fallo del
  proveedor lo invalida y una completa con un hallazgo sin juzgar no vale. Valen
  cinco de las seis grabaciones completas.

Extiende [ADR-0071](0071-corridas-del-gold-set.md). El 0071 sigue aceptado: una
medición sigue siendo una corrida en Postgres, con foto, matcher y conclusión.
Este ADR añade cómo se mide el grafo `llm` entero.

## Contexto

Hasta la [088](../iniciativas/088-evaluador-que-afina-el-grafo/spec.md), el banco
medía `correctness` con un solo revisor y sin orquestador. Cada variante de
roster, guía o dial pedía una pasada en vivo de la review entera, y una sola
pasada no separaba una mejora del ruido. Con una nota para la review entera no
se sabía qué nodo había ganado o perdido.

El 0071 fijó la corrida, la foto y la causa de cada etiqueta. No decía de dónde
salen las respuestas cuando se prueba otra configuración, ni cómo se mide un
nodo sin volver a llamar al modelo en todos los demás.

## Decisión

1. **Grabación completa.** Por cada caso se graba una vez, en vivo, todo lo que
   el grafo podría hacer: la respuesta real de `depth`, `intent` y `select`;
   todas las personas que admite la puerta; `seams` si aplica; y el verificador
   sobre todos los candidatos, sin tope, sin filtro de severidad y sin
   presupuesto. Es la configuración de la medida `completa`, un modo del
   harness. `make eval-completa` la deja como grabación candidata; se promueve
   a `recorded_completa.json` como cualquier otra.
2. **Barrido sin coste.** Una variante que solo elige entre salidas ya grabadas
   se mide en *replay* sobre esa grabación, sin llamar al modelo.
   `make eval-barrido` recorre la rejilla uno a uno: roster (fábrica, puerta, y
   dejar fuera o meter una persona cada vez), `verifier_max_findings`, umbral
   del verificador, `severity_gate`, `publish_quota` y tope de inline. El
   verificador no se re-sirve por huella: se adjunta el `VerificationResult`
   del mismo grupo de merge. Sin match o grupo ambiguo, la variante sale
   `invalida`. Una variante con `depth` `lite` o `focused` también. El motor
   vive en `tests/eval/barrido.py`.
3. **Un examen por nodo.** Cambiar la guía o el modelo de un nodo exige
   llamadas en vivo. Entonces solo ese nodo va en vivo y lo que tiene delante
   se reproduce desde la grabación completa. `make eval-examen` corre *k*
   pasadas (3 por defecto) de la fábrica y de una candidata de configuración
   (`tests/eval/candidatas/<nombre>.yaml`). El ruido de cada métrica es
   `max − min` de las pasadas de fábrica; una diferencia menor sale
   `no concluyente`. El veredicto suma las etiquetas de los casos medidos; un rol
   con menos de 5 sale `muestra insuficiente`. Un fallo del proveedor invalida el
   caso. En el examen del orquestador las personas no corren: basta el roster. `compare()` no cambia. El motor vive en `tests/eval/examen.py`.
4. **Barrido y examen solo por CLI.** El escritorio no gana pantalla para ellos.
5. **Los casos apartados no viven en el repo.** Se guardan en Postgres
   (`eval_heldout_cases`) y solo los mide el `eval-worker`. La salida son
   cifras agregadas y el veredicto.

## Consecuencias

- Un barrido no gasta modelo. Un examen gasta solo las llamadas del nodo
  medido, repetidas *k* veces por lado.
- Cambiar la guía de un nodo invalida sus llamadas grabadas y las de los nodos
  que dependen de su salida. Tras cambiar `intent` o `select` hay que regrabar
  casi todo.
- Adjuntar el veredicto del grupo de merge es una aproximación: en producción
  se re-verificaría al nuevo representante.
- Hoy vale la `recorded_completa.json` de `s-reembolso`, `s-reintento`,
  `m-pedido`, `m-sesion` y `l-nomina`. La de `l-inventario` tiene un hallazgo sin
  juzgar y hay que regrabarla; falta la de `l-despensa`. Un caso sin grabación
  válida sale inválido con su motivo y no corta el resto.
- ADR-0071 sigue vigente en la corrida, la foto y las causas. Las causas
  `verificador`, `politica` y `cupo` ya están anotadas allí.

## Alternativas descartadas

- **Una pasada en vivo de la review entera por cada variante.** No separa la
  mejora del ruido y cobra el grafo entero aunque solo cambie un nodo.
- **Reescribir el ADR-0071.** Un ADR aceptado no se reescribe: este lo amplía.
- **Meter el barrido y el examen en `harness.py`.** El harness monta el grafo y
  puntúa; la rejilla y el veredicto con ruido viven aparte.
- **Pantalla nueva en el escritorio.** Barrido y examen son de consola.
