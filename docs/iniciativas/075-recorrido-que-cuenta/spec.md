Última modificación: 2026-12-23 | Creado: 2026-12-12

# El recorrido cuenta lo que pasó

> **Estado:** borrador

> **Enmienda 2026-12-12.** El borrador salía de la primera versión del informe
> `var/informe-review-107/`, que tenía dos diagnósticos mal hechos. El razonamiento
> no se pierde por etiquetarse con `node="reviewer"`: el escritorio ya lo asocia por
> `role`, y las diez personas sin razonamiento no razonan. La duración de `merge` no
> es una barrera del fan-out: el trace da a cada nodo la ventana del anterior. Se
> rehacen las decisiones 1, 4 y 6, y se añaden la 8, la 9 y la 10.

## Objetivo

Que el recorrido de una review (`trace.py` → `GET /api/reviews/{key}` → el log de un
nodo en la ficha) permita entender **qué hizo cada nodo, qué recibió, qué devolvió y
qué decidió**, con su razonamiento cuando lo tiene. Y que lo que cuenta sea verdad:
hoy hay nodos que deciden y aparecen vacíos, duraciones que son de otro nodo y
personas que corrieron pintadas como no ejecutadas.

Sale del análisis de la review del
[PR 107](https://github.com/pcgarat/agent-review-langgraph/pull/107) del 2026-12-12
(`var/informe-review-107/`). Defectos medidos:

1. **Las duraciones son las del nodo anterior.** El checkpoint del paso N guarda las
   escrituras de la tarea que arrancó desde él: esa tarea corre entre el sello del
   checkpoint N y el del N+1. `_build_trace` (`trace.py:155`) atribuye bien las
   escrituras (`ran_from = tuples[index - 1]`), pero da a cada nodo la ventana
   N-1 → N. En el 107 la ficha pinta `merge` 593 s (real 2 ms; son las personas),
   `verify` 0 s con 99.201 tokens (real 149,7 s), `policy` 149,7 s (real 5 ms),
   `publish` 1 ms (real 17,8 s) y `fix_wait` 17,8 s (real 1 ms). El docstring da por
   buena una invariante que no se cumple.
2. **`merge` sale doce veces.** Cada rama del fan-out escribe su `branch:to:merge`
   y el trace crea una visita por arista. LangGraph ejecuta `merge` una vez.
3. **Seis nodos deciden y el log los pinta vacíos.** `_output_of()`
   (`trace.py:501`) solo cubre `scope`, `reviewer`, `merge`, `verify`,
   `policy`/`stamp`, `hitl`, `publish` y `fix_*`. `depth`, `intent`,
   `learnings_match`, `select`, `seams`, `notify` y `notify_fix` caen en `return ""`.
   En el 107, cuatro de ellos gastaron **54.150 tokens** decidiendo.
4. **`TraceNode.writes` nunca se rellena.** El campo existe en
   `domain/trace.py:39` y ningún punto de `trace.py` lo asigna.
5. **El truncado es mudo.** `_clip` (`trace.py:494`) corta a 4.000 caracteres y añade
   `…`, sin decir cuánto se perdió. En `policy` (67 decisiones) la lista parece
   completa.
6. **Una persona que corrió sale como «No se ejecutó».** `_personas_of`
   (`trace.py:699`) pone `executed = False` a toda persona de `declined_personas`
   antes de mirar la evidencia. En el 107, `project_standards` gastó 302.629 tokens
   y la ficha la da por no ejecutada.
7. **El tope de hallazgos por persona no deja rastro.** `llm_max_findings` (10)
   recorta en `llm_reviewer.py:742` con un `logger.info`. En el 107, cinco personas
   devuelven exactamente 10. Ni el estado ni la ficha dicen si se recortó ni cuánto.
   (`output_capped`, de la 049, es otra cosa: el techo de salida del modelo.)
8. **El razonamiento vacío no se explica.** El log de `security` dice «Todavía no
   hay razonamiento de este nodo». No va a llegar: su modelo no razona, y sus `end`
   de lote traen `reasoning_tokens: 0`. Solo `correctness` (1.458 trozos) emitió
   razonamiento.

Además, dos huecos de contenido: la pestaña de `policy` no expone `matched_rule`, y
la de `verify` no dice qué pasó con cada veredicto.

## No-objetivos

- **Quién decide el roster.** Que `select` meta personas que la puerta declinó es
  la [077](../077-puerta-y-orquestador/spec.md). Aquí solo se arregla que la ficha
  no diga «No se ejecutó» de una persona que corrió (defecto 6).
- **El verificador.** Que no lea es la [073](../archivo/073-verificador-que-lee/spec.md).
- **El texto publicado.** Lo que entra en el comentario es la
  [071](../archivo/071-comentario-con-cupo/spec.md).
- **El inline.** Que GitHub rechace los inline con 422 es la
  [076](../archivo/076-inline-con-commit/spec.md), que también da salida a los rechazados en
  la pestaña de `publish`.
- **Un registro escrito por cada nodo y un descriptor por nodo en el escritorio.**
  Lo proponía la 078, retirada el 2026-12-22: con las ramas de `_output_of` y el
  test de contrato de la decisión 2 basta.
- **Saltarse la cadena de fix y `notify` cuando no hay nada que hacer.** Cuestan ~1
  ms cada uno. Lo que molesta es la pestaña vacía, y eso lo arregla la decisión 10.
- **Cambiar el formato del trace para terceros.** `ReviewTrace` sigue siendo el
  contrato de `GET /api/reviews/{key}`; solo gana campos.

## Decisiones

1. **El razonamiento vacío dice por qué.** El filtro de `nodeActivity.ts` no cambia:
   ya asocia por `node` o por `role` (`:85`, `reasoningBelongs` en `:523`). Cambia el
   estado vacío. Si los `end` del nodo traen `reasoning_tokens: 0`, dice «Este
   modelo no emite razonamiento». Si la review terminó y no hay eventos, dice «El
   razonamiento ya no se conserva» (`reasoning_ttl_s`). Solo mientras corre dice
   «Todavía no hay razonamiento». `llm_reviewer.py` no cambia.
2. **`_output_of()` cubre todos los nodos del grafo, o falla un test.** Se añaden
   las ramas que faltan (`depth`, `intent`, `learnings_match`, `select`, `seams`,
   `notify`, `notify_fix`) y un test de contrato recorre los nombres de
   `graph.build` y falla si alguno no tiene rama.
3. **`TraceNode.writes` se rellena con los canales del paso.** `_annotate_batch`
   (`trace.py:403`) se queda con los nombres de canal que no son `branch:*` ni
   internos de LangGraph y los pone en la visita que carga las cifras.
4. **La ventana de tiempo es la de la tarea.** En `_build_trace`, el nodo que corre
   desde `ran_from` entra en `ts(ran_from)` y se cierra con el `ts` del checkpoint
   siguiente. Si aún no existe, el nodo está en curso y no tiene cierre. Se corrige
   el docstring. Las aristas `branch:to:` repetidas en un mismo paso dan una sola
   visita; los `Send` siguen dando una por rama.
5. **El truncado se declara.** `TraceNode` gana `output_truncated: int | None`
   (caracteres perdidos). La ficha pinta «recortada: N caracteres» al pie.
6. **El tiempo de cada persona se guarda.** El checkpoint ve el fan-out entero (593
   s en el 107) y no las ramas. Hoy la duración de cada persona solo sale del stream
   de razonamiento, que caduca. Cada rama deja `{persona: [inicio, fin]}` en un canal
   `persona_clock`, con el mismo *reducer* de diccionario que `tokens_spent`, y
   `PersonaStep` gana su duración.
7. **`policy` y `verify` exponen su decisión.** La línea de `policy` añade
   `matched_rule` y `severity_reason`. La de `verify` añade, tras el veredicto, lo
   que la política hizo con él (`DROP`, degradado a Px, publicado).
8. **La evidencia manda sobre la puerta.** En `_personas_of`, una persona con
   evidencia propia (tokens, lecturas, hallazgos) es `executed = True` aunque esté
   en `declined_personas`. Si además estaba declinada, el log lo dice: «declinada
   por la puerta, la despachó `select`».
9. **El tope de hallazgos deja rastro.** `LlmReviewer` escribe cuántos hallazgos
   recortó `llm_max_findings` en un canal `findings_capped: {persona: n}`, y la
   pestaña de la persona dice «N hallazgos fuera por el tope de 10».
10. **Un nodo que no hizo nada lo dice.** `hitl` sin decisión humana: «No hizo
    falta decisión humana». La cadena de fix sin `fixes`: «Sin fixes que
    despachar». `notify` y `notify_fix` sin puerto: «Canal de Teams desactivado».
    `merge`: «69 → 67; fuera: <título> (<persona>)», con los duplicados que quitó.

## Diseño o contrato

`TraceNode` (`domain/trace.py`) gana:

```python
class TraceNode(BaseModel):
    ...
    writes: list[str] = Field(default_factory=list)      # ahora sí, poblado
    output_truncated: int | None = None                   # chars perdidos, o None
```

`PersonaStep` gana `duration_s: float | None` y `findings_capped: int | None`.
`ReviewState` gana `persona_clock`, `findings_capped` y `merge_dropped` (lista de
`{finding_id, persona}`). Los tres los escribe el nodo que ya tiene el dato; ninguno
toca la envoltura de nodo.

El frontend (`nodeActivity.ts`, `NodeActivityLog.tsx`) pinta el truncado, los textos
vacíos nuevos, la duración por persona y las secciones de `policy` y `verify`.

Tests que fijan el contrato:

- Con tres checkpoints de sello conocido, el nodo del medio dura lo que hay entre su
  checkpoint y el siguiente.
- Un fan-out de doce ramas deja doce visitas de `reviewer` y una de `merge`.
- Todo nodo de `graph.build` tiene rama en `_output_of`.
- Una persona declinada con tokens sale `executed = True`.
- Un `output` truncado lo dice; uno completo no.
- Con `reasoning_tokens: 0`, la pestaña no dice «Todavía».

## Riesgos

- **Cambian las duraciones de todas las fichas.** Los hilos guardados se leen con la
  ventana nueva: el histórico pasa a decir la verdad. Un test que fije el cálculo
  viejo (`tests/test_trace.py`) se cambia, no se conserva.
- **`writes` puede ser ruidoso.** Un paso de fan-out escribe 129 canales. Se filtra a
  nombres no internos y se limita a la visita que carga las cifras.
- **El estado crece poco.** `persona_clock` y `findings_capped` son una entrada por
  persona; `merge_dropped`, una por duplicado.
- **Una review relanzada pierde el recorrido.** Un Relanzar borra el hilo
  ([ADR-0034](../../adr/0034-olvidar-una-ejecucion.md)). No se arregla aquí.

## Criterios de hecho

- En el hilo de una review con fan-out, `merge` aparece una vez y con milisegundos,
  y `verify` con la duración de sus llamadas.
- `depth`, `intent`, `learnings_match` y `select` muestran su decisión, no «Este paso
  no dejó salida».
- `TraceNode.writes` de un paso trae los canales que escribió y ninguno más.
- Una persona declinada que corrió no sale como «No se ejecutó».
- La pestaña de una persona que llegó al tope dice cuántos hallazgos quedaron fuera.
- La pestaña de una persona cuyo modelo no razona lo dice.
- Una salida de `policy` con 67 decisiones dice cuántos caracteres se recortaron.
- El test de contrato falla si se añade un nodo al grafo sin rama en `_output_of`.
- `make ci` en verde, incluido `make docs-check`.

## Preguntas abiertas

Ninguna. Las dos del borrador se decidieron el 2026-12-12:

1. `persona_clock` lo escribe la rama de `reviewer` al empezar y al terminar. Lo que
   interesa es el reloj de la rama, con esperas al proveedor y reintentos incluidos:
   es lo que retiene el fan-out.
2. El tope de hallazgos se ve en la ficha, no en el resumen del PR. Los que recorta
   no llegan a `merged`, y el autor del PR no puede hacer nada con el dato.
