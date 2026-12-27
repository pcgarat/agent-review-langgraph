# ADR-0080 — Las guías de depth, intent y select son documentos de fábrica del repo

- **Estado:** Aceptado
- **Fecha:** 2026-12-24

## Contexto

Con el orquestador encendido ([ADR-0068](0068-orquestador-en-el-grafo-llm.md)),
cada llamada de `depth`, `intent` y `select` lleva una guía: un extracto de la
copia de la skill `ce-code-review` (`image/claude/skills/**`) que
`orchestrator.step_guide` armaba en cada llamada, leyendo el disco. Esa copia no
se edita: la imagen la vuelca tal cual y la usa el motor `claude`.

La [088](../iniciativas/archivo/088-evaluador-que-afina-el-grafo/spec.md) quiere afinar
el grafo `llm` entero con números, y el orquestador decide cuántas personas
corren y cuáles. Una guía que no se puede cambiar sin tocar la copia de la skill
no se puede proponer, medir ni publicar.

## Decisión

1. La guía de `depth`, `intent` y `select` es un documento de fábrica del repo:
   `src/agent_review/personas/depth.md`, `intent.md` y `select.md`. Su contenido
   inicial es, byte a byte, el extracto que armaba `step_guide` el 2026-12-24,
   para que las huellas de las grabaciones del gold set sigan casando.
2. Los tres pasos entran en el dial `node_prompts` con una sola clave, `guide`,
   como una persona. La migración `0028` los añade al documento publicado con el
   texto de fábrica si faltan; uno publicado no se toca. «Restaurar valores» y
   `complete_node_prompts` usan el mismo fichero.
3. `build_graph` recibe las guías (`orchestrator_guides`). El worker pasa las del
   dial y el harness del gold set, las de fábrica o las de una candidata. `_ask`
   ya no lee el disco. Un paso sin guía, o con la guía vacía, usa la de fábrica.
4. El contrato de salida de cada paso (`orchestrator._CONTRACTS`) sigue en el
   código: el parser lo lee y no se publica.
5. La copia de la skill en `image/claude/skills/**` no se toca. El motor
   `claude` sigue usándola.
6. El escritorio no gana editor. Como el verificador, se editan en el JSON del
   dial `node_prompts`.

## Consecuencias

- El motor `llm` y el motor `claude` dejan de compartir el texto del
  orquestador. Una mejora en la guía de uno no llega al otro.
- Una actualización de la copia de la skill ya no cambia lo que recibe el
  orquestador del motor `llm`. `step_guide` se queda como extractor: un test
  compara la fábrica con su salida, y si la skill cambia, ese test avisa. Quien
  actualiza la skill decide si regenera la fábrica con `step_guide` (y regraba
  el gold set) o si deja la fábrica como está y ajusta el test.
- Cambiar la guía de un paso cambia la huella de sus llamadas y de las que
  dependen de su salida: tras cambiar `intent` o `select` hay que regrabar casi
  todo.
- El hash de la configuración `grafo` (`guide_sha256`) cubre ahora también las
  tres guías. Cambia una vez con esta decisión, aunque lo que recibe el modelo
  no cambia.
- `node_prompts` gana tres roles; un documento publicado de antes de `0028`
  no valida hasta que la migración lo completa.

## Alternativas descartadas

- **Editar la copia de la skill.** La imagen la vuelca tal cual y la usa el
  motor `claude`: un cambio para el motor `llm` cambiaría también el otro.
- **Un parche sobre el extracto de la skill.** Habría que mantener tramos
  anclados a un texto ajeno, como el del peer, y una guía candidata no sería un
  texto que se lee entero.
- **Publicar también el contrato de salida.** Un contrato editado que el parser
  no entiende deja la review sin roster; el contrato de las personas tampoco se
  publica.
