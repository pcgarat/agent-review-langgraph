Última modificación: 2026-12-12 | Creado: 2026-12-12

# El recorrido cuenta lo que pasó

> **Estado:** borrador

## Objetivo

Que el recorrido de una review (`trace.py` → `GET /api/reviews/{key}` → el log de un
nodo en la ficha) permita entender **qué hizo cada nodo, qué recibió, qué devolvió y
qué decidió**, con su razonamiento cuando lo tiene. Y que lo que cuenta sea verdad:
hoy hay nodos que deciden y aparecen vacíos, duraciones imposibles y razonamiento que
se tira.

Sale del análisis de la review del
[PR 107](https://github.com/pcgarat/agent-review-langgraph/pull/107) del 2026-12-12
(`var/informe-review-107/`). Cinco defectos medidos:

1. **El razonamiento está etiquetado con el nodo, no con la persona.**
   `adapters/llm_reviewer.py:717` hace `body.setdefault("node", "reviewer")`. En el
   107: 1.458 eventos de razonamiento de `correctness` y **0 de las otras diez
   personas**, que sí razonaron (24–30 eventos cada una). El log de `security` dice
   «Todavía no hay razonamiento de este nodo».
2. **Seis nodos deciden y el log los pinta vacíos.** `_output_of()`
   (`trace.py:501`) solo cubre `scope`, `reviewer`, `merge`, `verify`,
   `policy`/`stamp`, `hitl`, `publish` y `fix_*`. `depth`, `intent`,
   `learnings_match`, `select`, `seams`, `notify` y `notify_fix` caen en `return ""`.
   En el 107, cuatro de ellos gastaron **54.150 tokens** decidiendo.
3. **`TraceNode.writes` nunca se rellena.** El campo existe en
   `domain/trace.py:39` y ningún punto de `trace.py` lo asigna: la ficha recibe
   siempre `[]`.
4. **Las duraciones no son duraciones.** `merge` aparece con 593 s (es la barrera del
   fan-out: la rama lenta fue `correctness`) y `verify` con 0,00 s y 99.201 tokens.
   El trace mide huecos entre checkpoints, no ejecución de nodo.
5. **El truncado es mudo.** `_clip` (`trace.py:494`) corta a 4.000 caracteres y añade
   `…`, pero no dice cuánto se perdió. En `policy` (67 decisiones) la lista parece
   completa.

Además, dos huecos de contenido que el contrato actual no puede rellenar: la pestaña
de `policy` no expone sus `decisions` con `matched_rule`, y la de `verify` no dice qué
pasó con los refutados.

## No-objetivos

- **La puerta de admisión.** Que `select` meta personas que la puerta declinó es un
  defecto de `roster()` (`orchestrator.py:100`), no del log. Va en
  [070](../070-admision-sin-adivinar/spec.md) o en una propia; aquí solo se arregla
  que la ficha **lo muestre** en vez de mentir con «No se ejecutó».
- **El verificador.** Que no lea es la [073](../073-verificador-que-lee/spec.md).
  Aquí solo se arregla que su pestaña diga «unproven por falta de lectura» en vez de
  un veredicto indistinguible.
- **El texto publicado.** Es la [072](../072-informe-del-hallazgo/spec.md).
- **El cupo y el inline.** Que GitHub rechace los inline con 422
  (`github_vcs.py:277`, falta `commit_id`) es la
  [071](../071-comentario-con-cupo/spec.md) o una propia. Aquí no se toca la
  publicación.
- **Cambiar el formato del trace para terceros.** `ReviewTrace` sigue siendo el
  mismo contrato que consume `GET /api/reviews/{key}`; lo que se añade son campos.

## Decisiones

1. **El razonamiento se etiqueta con quien lo emite.**
   `body.setdefault("node", self.name)` en `llm_reviewer.py:717`. El campo `role`
   sigue igual; `node` pasa a ser la persona. Para `verify` y `policy`, que no son
   personas, su adaptador emite con `node="verify"` / `node="policy"` cuando emita.
   `reasoningBelongs` (`nodeActivity.ts:522`) acepta `role == nodeId` o
   `meta.node == nodeId`, y se amplía con `meta.persona` si en el futuro se separan
   los dos conceptos.
2. **`_output_of()` cubre todos los nodos del grafo, o falla un test.** Se añaden las
   ramas que faltan (`depth`, `intent`, `learnings_match`, `select`, `seams`,
   `notify`, `notify_fix`) y un test de contrato que recorre los nombres de
   `graph.build` y falla si alguno no tiene rama. Es lo que impide que vuelva a pasar
   lo del 107: `depth` no tenía rama porque nadie añadió el caso.
3. **`TraceNode.writes` se rellena con los canales del paso.** `_annotate_batch`
   (`trace.py:403`) ya recibe `PendingWrite`; se queda con los nombres de canal que no
   empiezan por `branch:` ni son `__pregel_tasks`, y los pone en `writes` de la visita
   que carga las cifras (la última del paso), igual que hoy hace con `tokens` y
   `output`. Sin valores: solo nombres, para no arrastrar el estado al panel.
4. **El trace distingue el nodo de la barrera.** `TraceNode` gana `fan_in: bool`.
   `merge` en un fan-out lo lleva a `True` y la ficha **no pinta duración** en los
   nodos de barrera: pinta «espera del fan-out» con el span entre paréntesis. `verify`
   gana `duration_unknown: bool` cuando el nodo no deja checkpoint propio y su tiempo
   no está representado. El arreglo de fondo (marcas reales de entrada y salida) es la
   decisión 6.
5. **El truncado se declara.** `_clip` pasa a devolver `(text, truncated)` o el dominio
   gana `output_truncated: int | None`. La ficha pinta «recortada: N caracteres» al
   pie de una salida cortada. `None` es «no se recortó»; un entero, cuántos se
   perdieron.
6. **Las marcas de progreso se guardan en el estado.** `node_wrapper`
   (`graph/wrapper.py`) ya anota `start_node` y `finish_node` para el puerto de
   progreso. Se añade un canal `node_clock: dict[str, [entrada, salida]]` que escribe
   el mismo par de marcas, para que `trace.py` tenga el tiempo real de cada nodo sin
   depender del checkpointer ni del stream de razonamiento. Es la mejora que arregla a
   la vez `merge`, `verify` y las doce visitas del fan-out.
7. **`policy` y `verify` exponen su decisión en su pestaña.** `_output_of("policy")`
   ya da una línea por decisión con `action` y `reason`; se amplía con `matched_rule`
   y `severity_reason`. La de `verify` añade el veredicto seguido de lo que pasó
   (`drop`, `degrade`, `hold`), no solo el veredicto suelto.

## Diseño o contrato

`ReviewTrace` / `TraceNode` (`domain/trace.py`) ganan:

```python
class TraceNode(BaseModel):
    ...
    writes: list[str] = Field(default_factory=list)      # ahora sí, poblado
    fan_in: bool = False                                  # nodo de barrera
    duration_unknown: bool = False                        # sin checkpoint propio
    output_truncated: int | None = None                   # chars perdidos, o None
```

`ReviewState` gana `node_clock: dict[str, tuple[datetime, datetime]]`, escrito por
`node_wrapper` cuando hay puerto de progreso. `trace.py` lo lee si está y, si no,
cae al cálculo actual.

El frontend (`nodeActivity.ts`, `NodeActivityLog.tsx`) pinta las tres cosas nuevas:
duración real o «espera del fan-out», aviso de recorte y las secciones de `policy` y
`verify`. El descriptor por nodo que propone el informe §3 puede esperar: primero que
los datos existan.

Tests que fijan el contrato:

- Todo nodo de `graph.build` tiene rama en `_output_of`.
- El razonamiento de una persona no aparece en la pestaña de otra.
- Un paso de barrera no pinta duración de ejecución.
- Un `output` truncado lo dice; uno completo no.
- `writes` de un paso concreto trae los canales que ese paso escribió y ninguno más.

## Riesgos

- **El estado del grafo crece.** `node_clock` son dos timestamps por visita: ~50 B por
  visita, ~2 KB por review. Insignificante, pero hay que acotarlo por si un bucle
  futuro deja cientos de visitas.
- **`writes` puede ser ruidoso.** Un paso de fan-out escribe 129 canales. Se filtra a
  nombres no internos y se limita a la visita que ya carga las cifras.
- **Cambiar `meta.node` rompe la heurística actual.** Hay tests que fijan
  `reasoningNode` (`nodeLog.ts`); se cambian, no se conservan dos comportamientos.
- **La decisión 6 toca la envoltura**, que es el *seam* con la `RetryPolicy` y con la
  cancelación. Hay que respetar la firma (`functools.wraps`) como ya se hace.
- **Una review relanzada pierde el recorrido.** Hoy un Relanzar borra el hilo
  ([ADR-0034](../../adr/0034-olvidar-una-ejecucion.md)) y el log de la ejecución
  anterior desaparece. No se arregla aquí; se anota como deuda en `arquitectura §7`
  si sigue doliendo.

## Criterios de hecho

- En una review con diez personas, cada pestaña de persona enseña su propio
  razonamiento y ninguno ajeno.
- `depth`, `intent`, `learnings_match` y `select` muestran su decisión, no «Este paso
  no dejó salida».
- `TraceNode.writes` de una persona del fan-out trae al menos `findings`.
- El nodo `merge` de un fan-out **no** pinta una duración de ejecución; pinta la
  espera de la barrera.
- Una salida de `policy` con 67 decisiones dice cuántos caracteres se recortaron.
- El test de contrato falla si se añade un nodo al grafo sin rama en `_output_of`.
- `make ci` en verde, incluido `make docs-check`.

## Preguntas abiertas

Ninguna bloqueante. Las tres de diseño que quedan se resuelven al escribir el plan:

1. ¿`node_clock` va en el estado (decisión 6) o se queda en el puerto de progreso y
   `trace.py` lo lee de ahí? La primera opción es más barata y sobrevive al reinicio.
2. ¿`output_truncated` va en `TraceNode` o `_clip` devuelve una tupla y el dominio no
   cambia? La tupla es menos invasiva, pero obliga a tocar cada llamada.
3. ¿El descriptor por nodo entra ya, o en una iniciativa aparte? El informe lo
   propone; aquí se deja fuera para no mezclar «que el dato exista» con «cómo se
   pinta».
