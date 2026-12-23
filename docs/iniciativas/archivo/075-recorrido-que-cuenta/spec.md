Última modificación: 2026-12-23 | Creado: 2026-12-12

# El recorrido cuenta lo que pasó

> **Estado:** implementada

> **Implementada:** 2026-12-23 (PR #125). La ventana de cada paso y su salida se
> calculan en `src/agent_review/trace.py`; lo que cada nodo deja en el estado
> (`persona_clock`, `findings_capped`, `merge_dropped`, `notified`,
> `quota_left_out`), en `src/agent_review/graph/build.py`; la ficha lo pinta desde
> `escritorio/src/nodeActivity.ts`. CU1 se dio por buena el 2026-12-23 por decisión
> del responsable, sin la review real.

> **Enmienda 2026-12-12.** El borrador salía de la primera versión del informe
> `var/informe-review-107/`, que tenía dos diagnósticos mal hechos. El razonamiento
> no se pierde por etiquetarse con `node="reviewer"`: el escritorio ya lo asocia por
> `role`, y las diez personas sin razonamiento no razonan. La duración de `merge` no
> es una barrera del fan-out: el trace da a cada nodo la ventana del anterior. Se
> rehacen las decisiones 1, 4 y 6, y se añaden la 8, la 9 y la 10.

> **Enmienda 2026-12-23.** Revisión contra `main` después de la 073, la 076, la
> 079, la 080 y la 071. Los ocho defectos siguen en el código (líneas al día). La
> revisión encuentra cuatro que la spec no veía (defectos 9 a 12) y tres
> decisiones que no se pueden cumplir tal como estaban escritas:
>
> - **D1.** Cuando llegan eventos `end`, el escritorio ya pinta un trozo por lote con
>   «0 tokens de razonamiento», así que el estado vacío no se ve nunca con
>   `reasoning_tokens: 0`. Lo que falla es que el estado vacío diga «Todavía» con
>   la review terminada.
> - **D6.** Un nodo de LangGraph solo escribe al devolver, y un reintento vuelve a
>   llamar a la función: no puede escribir «al empezar», y un reloj local pierde
>   los intentos anteriores. Basta con el sello de fin; el inicio es el del
>   checkpoint del fan-out.
> - **D10.** `notify` y `notify_fix` devuelven `{}` en todos los casos, también
>   cuando avisan. El checkpoint no distingue «avisó», «apagado», «nada que avisar»
>   y «falló».
>
> Entran las decisiones 11 a 14. Las tres preguntas que abrió esta revisión se
> cerraron el mismo día: `started_at` pasa a `closed_at`, el log de `security` se
> reprodujo con el stream guardado del 107 y `persona_clock` se queda. Aprobada el
> 2026-12-23; el plan y el todo se rehicieron ese día.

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
   N-1 → N (`entered_at = ts(tuples[index])`, `started_at = ts(ran_from)`). En el
   107 la ficha pinta `merge` 593 s (real 2 ms; son las personas), `verify` 0 s con
   99.201 tokens (real 149,7 s), `policy` 149,7 s (real 5 ms), `publish` 1 ms (real
   17,8 s) y `fix_wait` 17,8 s (real 1 ms). El docstring da por buena una invariante
   que no se cumple, y el campo `TraceNode.started_at` guarda el **cierre** del nodo
   (pregunta abierta 3).
2. **`merge` sale doce veces.** Cada rama del fan-out escribe su `branch:to:merge`
   y el trace crea una visita por arista. LangGraph ejecuta `merge` una vez. Como
   el paso tiene más de un destino, `_summarize` no corre y `merge` pierde además
   sus cifras (`before`/`after`).
3. **Seis nodos deciden y el log los pinta vacíos.** `_output_of()`
   (`trace.py:503`) solo cubre `scope`, `reviewer`, `merge`, `verify`,
   `policy`/`stamp`, `hitl`, `publish` y `fix_*`. `depth`, `intent`,
   `learnings_match`, `select`, `seams`, `notify` y `notify_fix` caen en `return ""`.
   En el 107, cuatro de ellos gastaron **54.150 tokens** decidiendo. Los cuatro del
   prólogo dejan su decisión en el estado (`review_depth` y `review_depth_reason`,
   `review_intent`, `learnings_matches`, `skill_roster` con el motivo de cada rol,
   `orchestrator_unread`). Con el orquestador apagado no escriben nada.
4. **`TraceNode.writes` nunca se rellena.** El campo existe en
   `domain/trace.py:39` y ningún punto de `trace.py` lo asigna.
5. **El truncado es mudo.** `_clip` (`trace.py:496`) corta a 4.000 caracteres y añade
   `…`, sin decir cuánto se perdió. En `policy` (67 decisiones) la lista parece
   completa.
6. **Una persona que corrió sale como «No se ejecutó».** `_personas_of`
   (`trace.py:706`) pone `executed = False` a toda persona de `declined_personas`
   antes de mirar la evidencia. En el 107, `project_standards` gastó 302.629 tokens
   y la ficha la da por no ejecutada.
7. **El tope de hallazgos por persona no deja rastro.** `LlmReviewer._cap`
   (`llm_reviewer.py:740`) recorta a `llm_max_findings` (10) el total de **todos los
   lotes** de la persona, con un `logger.info` que dice «correctness» sea cual sea la
   persona. Cada lote ya pide al modelo «como máximo 10». Con un solo lote, una
   persona que devuelve 10 se ha limitado a sí misma y el código no recorta nada.
   Con varios lotes (el 107 tuvo 8 por persona), el código sí tira hallazgos. En el
   107, cinco personas devuelven exactamente 10. Ni el estado ni la ficha distinguen
   los dos casos. (`output_capped`, de la 049, es otra cosa: el techo de salida del
   modelo.)
8. **El razonamiento vacío no se explica.** El informe decía que el log de
   `security` pintaba «Todavía no hay razonamiento de este nodo». Su modelo no
   razona: sus `end` de lote traen `reasoning_tokens: 0`. Solo `correctness` (1.458
   trozos) emitió razonamiento. *Reproducido el 2026-12-23* (pregunta abierta 4).
   Con el stream guardado del 107 (`var/evidencia-107/reasoning.json`: 26 eventos de
   `security` con `role=security`, 13 `start`, 9 `end` y 4 `error`) metido por el
   SSE en `NodeActivityLog`, el log de `security` pinta sus 9 lotes y no dice
   «Todavía». `applySlice` (`NodeActivityLog.tsx:126`) crea un trozo por lote con
   `start` y `end` aunque no haya texto, y lo cierra con «N hallazgos · 0 tokens de
   razonamiento». Ese código ya estaba cuando se miró el 107 (`8d1f76d`, 12-12 07:21),
   así que lo que vio el informe no sale de estos eventos. Lo más probable es que el
   log se abriera sin eventos de ese nodo, con el canal ya caducado o con otro hilo.
   Lo que sí falla, y se reproduce, es el estado vacío: sin eventos dice «Todavía no
   hay razonamiento» aunque la review haya terminado. Y el trozo de un modelo que no
   razona solo enseña cifras y ficheros, sin decir que no habrá texto.

Defectos encontrados el 2026-12-23, leyendo el código de `main`:

9. **`seams` se queda con lo de todas las personas.** En el despacho por grupos
   (`_dispatch_groups`, `graph/build.py:1535`), `seams` es un `Send` más del fan-out
   y corre en el mismo paso que las personas. `_annotate_batch` (`trace.py:405`)
   cuelga **todas** las escrituras del paso de la última visita, que es `seams`
   porque su `Send` va el último. Resultado: la visita de `seams` carga los tokens,
   las lecturas y los cortes de las doce personas. Su salida se calcula con la rama
   de `seams`, que no existe, y sale vacía. Las visitas de `reviewer` salen a cero.
   Añadir una rama de `seams` a `_output_of` (decisión 2) no lo arregla: recibiría
   los hallazgos de todos.
10. **«Reintentos» cuenta las ramas del fan-out.** `_retries` (`trace.py:791`) suma
    `request.attempts` más las visitas de más de cada nombre de nodo, y doce visitas
    de `reviewer` cuentan como once reintentos. Las doce de `merge` (defecto 2) suman
    otros once. La ficha lo pinta como «Reintentos» (`reviewFacts.ts:53`): una review
    de doce personas sin un solo reintento dice 22. Lo que quería contar era el
    bucle del fix (`fix_dispatch` → `fix_wait` → `fix_dispatch`).
11. **`notify` y `notify_fix` no dejan rastro de nada.** `_notify_review`
    (`graph/build.py:2836`) y `notify_fix` (`:2122`) devuelven `{}` si el canal está
    apagado, si no hay nada que avisar, si avisan y si el envío falla sin ser
    transitorio (se registra y se traga). Desde el checkpoint los cuatro casos son
    iguales.
12. **Lo que la 071 y la 073 dejaron en el estado no sale en la ficha.** `publish`
    calcula `left_out` (los hallazgos que no entran en el cupo,
    `graph/build.py:2722`), lo pasa al comentario y no lo escribe en el estado: la
    pestaña de `publish` dice «Comentario en el PR» y no «8 en el comentario · 57 no
    entran». `persona_notes` (riesgos residuales y huecos de tests) solo vive en el
    estado: la 071 los quitó del PR «hasta que alguien los enseñe en la ficha». Y
    `verification_omitted` (lo que el verificador no llegó a mirar por el tope) va al
    comentario pero no a la pestaña de `verify`.

Además, dos huecos de contenido: la pestaña de `policy` no expone `matched_rule`, y
la de `verify` no dice qué pasó con cada veredicto.

## No-objetivos

- **Quién decide el roster.** Que `select` meta personas que la puerta declinó es
  la [077](../../077-puerta-y-orquestador/spec.md). Aquí solo se arregla que la ficha
  no diga «No se ejecutó» de una persona que corrió (defecto 6).
- **El verificador.** Que no lea es la [073](../073-verificador-que-lee/spec.md).
- **El texto publicado.** Lo que entra en el comentario es la
  [071](../071-comentario-con-cupo/spec.md). Aquí solo se enseña en la ficha
  lo que el cupo dejó fuera (defecto 12).
- **El inline.** Que GitHub rechace los inline con 422 es la
  [076](../076-inline-con-commit/spec.md), que también da salida a los rechazados en
  la pestaña de `publish`.
- **Un registro escrito por cada nodo y un descriptor por nodo en el escritorio.**
  Lo proponía la 078, retirada el 2026-12-22: con las ramas de `_output_of` y el
  test de contrato de la decisión 2 basta.
- **Saltarse la cadena de fix y `notify` cuando no hay nada que hacer.** Cuestan ~1
  ms cada uno. Lo que molesta es la pestaña vacía, y eso lo arregla la decisión 10.
- **Cambiar el formato del trace para terceros.** `ReviewTrace` sigue siendo el
  contrato de `GET /api/reviews/{key}`, y solo gana campos. La excepción es
  `TraceNode.started_at`, que pasa a `closed_at` (decisión 4). El único cliente es
  el escritorio, que vive en el mismo repo y cambia en el mismo PR.
- **Repetir LangSmith en la ficha.** La [079](../079-trazas-en-langsmith/spec.md)
  ya da, con el dial `langsmith_enabled`, un *run* por nodo y por rama con su
  duración, y cada llamada al modelo con su prompt, su respuesta y sus tokens. La
  ficha no copia prompts ni llamadas. Cuenta lo que el operador necesita sin salir
  del escritorio (qué decidió cada nodo, cuánto tardó, qué se quedó fuera) y tiene
  que funcionar con LangSmith apagado (079, no-objetivos).

## Decisiones

1. **El razonamiento vacío dice por qué.** El filtro de `nodeActivity.ts` no cambia:
   ya asocia por `node` o por `role` (`:85`, `reasoningBelongs` en `:522`).
   *Rehecha 2026-12-23* (defecto 8, reproducido). Cambian dos textos:
   - **El trozo de un lote sin texto.** Si su `end` trae `reasoning_tokens: 0` y no
     llegó texto, el trozo dice «Este modelo no emitió razonamiento en este lote»,
     en vez de quedarse con el pie de cifras como único contenido.
   - **El estado vacío, sin ningún evento.** Mientras la review corre: «Todavía no
     hay razonamiento». Terminada: «El razonamiento ya no se conserva»
     (`reasoning_ttl_s`). El texto de canal apagado (`reasoningChannel`) no cambia.

   *Enmienda de implementación 2026-12-23:* `reasoningChannel` ya es «el stream
   existe» (`reasoning_available`, `review_detail.py:177`), así que «ya no se
   conserva» es justo el caso del canal apagado: ese texto pasa a «No hay
   razonamiento guardado de este nodo: caducó o no se pidió». Con stream, lo que
   separa «todavía» de «no emitió» no es el estado de la review sino el `fin` del
   SSE: cuando llega y no trajo eventos del nodo, la pestaña dice «Este nodo no
   emitió razonamiento». Así no lo dice antes de tiempo un nodo cuyo stream aún se
   está repitiendo.

   `llm_reviewer.py` no cambia.
2. **`_output_of()` cubre todos los nodos del grafo, o falla un test.** Se añaden
   las ramas que faltan (`depth`, `intent`, `learnings_match`, `select`, `seams`,
   `notify`, `notify_fix`). Un test de contrato recorre los nodos de **los dos**
   grafos (`build_graph` y `build_claude_graph`, que trae `stamp`) y falla si alguno
   no tiene rama. Toda rama tiene texto para cuando el nodo no escribió nada. En
   el prólogo, ese texto es «Orquestador apagado: no decidió», si el estado final
   no tiene `skill_roster` ni `review_depth`.
3. **`TraceNode.writes` se rellena con los canales del paso.** `_annotate_batch`
   (`trace.py:405`) se queda con los nombres de canal que no son `branch:*` ni
   internos de LangGraph. Con la decisión 11, cada visita lleva los de su tarea.
4. **La ventana de tiempo es la de la tarea.** En `_build_trace`, el nodo que corre
   desde `ran_from` entra en `ts(ran_from)` y se cierra con el `ts` del checkpoint
   siguiente. Si aún no existe, el nodo está en curso, en pausa o fallido, y no
   tiene cierre: el estado del hilo (`_state_of`) dice cuál. Se corrige el
   docstring de `_build_trace` y el de `TraceNode`. Las aristas `branch:to:`
   repetidas en un mismo paso dan una sola visita; los `Send` siguen dando una por
   rama. Así `merge` vuelve a tener cifras. *Precisión 2026-12-23:* un nodo que
   pausa con `interrupt` (`hitl`, `fix_wait`) se cierra con el checkpoint que deja
   la reanudación, así que su ventana incluye la espera. La ficha dice «esperó» en
   vez de «tardó» cuando el paso de ese nodo tiene `__interrupt__`.
   *Decidido 2026-12-23* (pregunta abierta 3): `TraceNode.started_at`, que guarda
   el cierre, pasa a llamarse `closed_at` en el mismo PR. Cambian el modelo, el
   test de campos de `tests/test_trace.py` y el escritorio (`nodeActivity.ts`,
   `nodeMeasures.ts`, `nodeLog.ts`, `reviewSession.ts`, `ReviewCard.tsx`). Los hilos
   guardados no se tocan, porque el trace se calcula al leerlos.
   `ReviewTrace.started_at`, el inicio del hilo, sí es un inicio y no cambia.
5. **El truncado se declara.** `TraceNode` gana `output_truncated: int | None`
   (caracteres perdidos). La ficha pinta «recortada: N caracteres» al pie.
6. **El tiempo de cada persona se guarda.** El checkpoint ve el fan-out entero (593
   s en el 107) y no las ramas. Hoy la duración de cada persona solo sale del stream
   de razonamiento, que caduca. *Rehecha 2026-12-23:* cada rama escribe al devolver
   `{persona: fin}` en un canal `persona_clock`, con el *reducer* de diccionario de
   `tokens_spent`. El inicio es el `ts` del checkpoint del fan-out, el mismo para
   todas las ramas, porque arrancan juntas. Así el reloj cubre los reintentos de la
   `RetryPolicy`, que vuelven a llamar a la función, y la espera al proveedor.
   `PersonaStep` gana `duration_s`. Una rama que falla del todo no escribe y queda
   sin duración. `seams` también escribe su sello: es lo que la decisión 11 usa
   para separar sus escrituras.
7. **`policy` y `verify` exponen su decisión.** La línea de `policy` añade
   `matched_rule` y `severity_reason`. La de `verify` añade, tras el veredicto, lo
   que la política hizo con él (`DROP`, degradado a Px, publicado) y, al pie, los
   hallazgos de `verification_omitted` (defecto 12).
8. **La evidencia manda sobre la puerta.** En `_personas_of`, una persona con
   evidencia propia (tokens, lecturas, hallazgos) es `executed = True` aunque esté
   en `declined_personas`. Si además estaba declinada, el log lo dice: «declinada
   por la puerta, la despachó `select`».
9. **El tope de hallazgos deja rastro.** *Rehecha 2026-12-23* (defecto 7).
   `LlmReviewer` escribe en un canal `findings_capped: {persona: [antes, tope]}` los
   hallazgos que tenía antes de `_cap` y el tope, siempre que `antes >= tope`. La
   pestaña de la persona dice «23 → 10: 13 fuera por el tope» si recortó el código,
   y «10, el tope: el modelo pudo callarse alguno» si llegó justo. El `logger.info`
   de `_cap` pasa a nombrar la persona.
10. **Un nodo que no hizo nada lo dice.** `hitl` sin decisión humana: «No hizo
    falta decisión humana». La cadena de fix sin `fixes`: «Sin fixes que
    despachar». `merge`: «69 → 67; fuera: <título> (<persona>)», con los duplicados
    que quitó. *Rehecha 2026-12-23* (defecto 11): `notify` y `notify_fix` escriben
    lo que hicieron en un canal `notified: {nodo: resultado}`, con resultado
    `enviado`, `apagado`, `nada que avisar` o `falló`. Sin ese canal, «Canal de
    Teams desactivado» saldría también cuando el aviso se envió. *Enmienda de la
    revisión del código, 2026-12-23:* el adaptador solo encola para el bot y se
    traga una outbox caída. `enviado` pasa a `encolado`, entra `perdido`, y
    `ChatPort.notify` devuelve `False` cuando el aviso no salió del worker.
11. **Cada visita del fan-out lleva lo de su tarea.** *Nueva 2026-12-23*
    (defecto 9). `_annotate_batch` agrupa las escrituras del paso por `task_id`, que
    va en cada `PendingWrite`. Una tarea con `persona_clock` de `seams` es la visita
    de `seams`, y el resto son de `reviewer`. Las cifras de `reviewer` siguen
    sumadas en su última visita, como hoy, y `seams` lleva solo las suyas. El
    reparto por persona sigue en `PersonaStep`, no en las visitas.
12. **«Reintentos» cuenta reintentos.** *Nueva 2026-12-23* (defecto 10). `_retries`
    no suma las visitas de `reviewer`, que son ramas, ni las de `merge`, que tras la
    decisión 4 son una. Quedan `request.attempts` y las vueltas del bucle del fix,
    una por cada `fix_dispatch` de más (cada vuelta repite tres nodos).
    Un `RetryPolicy` sigue sin dejar visita, como dice el docstring de `ReviewTrace`.
13. **`publish` dice qué se quedó fuera del cupo.** *Nueva 2026-12-23*
    (defecto 12). `publish` escribe `quota_left_out: int`, el mismo `left_out` que
    pinta el comentario. Su pestaña pasa a «Comentario en el PR · 8 en el comentario
    · 57 no entran · 3 en línea». *Enmienda de implementación 2026-12-23:* con un
    solo entero en el estado, la pestaña dice «Comentario en el PR · 57 no entraron
    en el cupo · 3 en línea». Cuántos entraron ya lo cuenta la cabecera del
    comentario.
14. **La pestaña de la persona enseña sus notas.** *Nueva 2026-12-23* (defecto 12).
    `PersonaStep` gana `notes: list[str]`, con los riesgos residuales y los huecos de
    tests de `persona_notes`. Es lo que la 071 dejó pendiente al quitarlos del PR.

## Diseño o contrato

`TraceNode` (`domain/trace.py`) gana:

```python
class TraceNode(BaseModel):
    ...
    entered_at: datetime | None = None                    # ts(ran_from): cuándo corrió
    closed_at: datetime | None = None                     # antes `started_at`; None si no cerró
    writes: list[str] = Field(default_factory=list)      # ahora sí, poblado
    output_truncated: int | None = None                   # chars perdidos, o None
```

`TraceNode` gana además `waited: bool` (el paso pasó por `__interrupt__`, decisión
4), y `PersonaStep`, `declined: bool` (decisión 8). Los dos se añadieron al
implementar, el 2026-12-23: la ficha necesita el dato y no se puede deducir.

`PersonaStep` gana `duration_s: float | None`, `findings_capped: list[int] | None`
(`[antes, tope]`) y `notes: list[str]`. `ReviewState` gana cinco canales, y cada
uno lo escribe el nodo que ya tiene el dato. Ninguno toca la envoltura de nodo
(`node_wrapper`), ni el *seam* de la `RetryPolicy` y la cancelación:

| Canal | Forma | Lo escribe |
|---|---|---|
| `persona_clock` | `{persona: ts_fin}` | la rama de `reviewer` y `seams` |
| `findings_capped` | `{persona: [antes, tope]}` | la rama de `reviewer` y `seams` |
| `merge_dropped` | `[{finding_id, persona}]` | `merge` |
| `notified` | `{nodo: resultado}` | `notify` y `notify_fix` |
| `quota_left_out` | `int` | `publish` |

Los cinco son tipos planos: no entran en la allowlist del serde.

El frontend (`nodeActivity.ts`, `NodeActivityLog.tsx`) pinta el truncado, los textos
vacíos nuevos, la duración por persona y sus notas, el cupo de `publish` y las
secciones de `policy` y `verify`.

Tests que fijan el contrato:

- Con tres checkpoints de sello conocido, el nodo del medio dura lo que hay entre su
  checkpoint y el siguiente.
- Un fan-out de doce ramas deja doce visitas de `reviewer` y una de `merge`, y
  `merge` trae `before`/`after`.
- Un fan-out por grupos con `seams` deja en la visita de `seams` solo sus tokens y
  sus hallazgos.
- Una review de doce personas sin reintentos tiene `retries == 0`.
- Todo nodo de `build_graph` y de `build_claude_graph` tiene rama en `_output_of`.
- Una persona declinada con tokens sale `executed = True`.
- Un `output` truncado lo dice; uno completo no.
- Un lote con `reasoning_tokens: 0` y sin texto dice que el modelo no emitió
  razonamiento; sin eventos y con la review terminada, que ya no se conserva.
- `notify` con el canal apagado y `notify` que envía dan textos distintos.

## Riesgos

- **Cambian las duraciones de todas las fichas.** Los hilos guardados se leen con la
  ventana nueva: el histórico pasa a decir la verdad. Un test que fije el cálculo
  viejo (`tests/test_trace.py`) se cambia, no se conserva. Lo mismo vale para
  «Reintentos», que baja en toda review con fan-out.
- **Los hilos de antes no traen los canales nuevos.** Sin `persona_clock`,
  `findings_capped`, `notified` ni `quota_left_out`, la ficha calla, como hoy con
  `output_capped`. En un hilo viejo, la decisión 11 no puede separar `seams` y lo
  deja como hoy.
- **`writes` puede ser ruidoso.** Un paso de fan-out escribe 129 canales. Con la
  decisión 11 cada visita lleva los de su tarea, sin nombres internos.
- **Agrupar por `task_id` se apoya en la forma de `PendingWrite`.** Es la tupla
  pública de `BaseCheckpointSaver` que `trace.py` ya desempaqueta, no un interno de
  LangGraph. El test de `seams` lo fija.
- **El estado crece poco.** Una entrada por persona en `persona_clock` y
  `findings_capped`, una por duplicado en `merge_dropped`, dos en `notified` y un
  entero.
- **Una review relanzada pierde el recorrido.** Un Relanzar borra el hilo
  ([ADR-0034](../../../adr/0034-olvidar-una-ejecucion.md)). No se arregla aquí.

## Criterios de hecho

- En el hilo de una review con fan-out, `merge` aparece una vez, con milisegundos
  y con sus cifras, y `verify` con la duración de sus llamadas.
- `TraceNode` trae `closed_at` y no `started_at`, y el escritorio lee el nuevo
  nombre.
- `hitl` y `fix_wait` en pausa dicen cuánto esperaron, no cuánto «tardaron».
- «Reintentos» es 0 en una review con fan-out que no reintentó.
- En un fan-out por grupos, `seams` enseña solo lo suyo y `reviewer` no sale a cero.
- `depth`, `intent`, `learnings_match` y `select` muestran su decisión, no «Este paso
  no dejó salida».
- `notify` dice si avisó, si el canal está apagado, si no había nada o si falló.
- `publish` dice cuántos hallazgos no entraron en el cupo.
- `TraceNode.writes` de un paso trae los canales que escribió y ninguno más.
- Una persona declinada que corrió no sale como «No se ejecutó».
- La pestaña de una persona que llegó al tope dice si el código recortó y cuántos,
  enseña su duración y sus notas.
- La pestaña de una persona cuyo modelo no razona lo dice.
- Una salida de `policy` con 67 decisiones dice cuántos caracteres se recortaron.
- El test de contrato falla si se añade un nodo a cualquiera de los dos grafos sin
  rama en `_output_of`.
- `make ci` en verde, incluido `make docs-check`.

## Preguntas abiertas

Las dos del borrador se decidieron el 2026-12-12:

1. `persona_clock` lo escribe la rama de `reviewer`. Lo que interesa es el reloj de
   la rama, con esperas al proveedor y reintentos incluidos: es lo que retiene el
   fan-out. *Precisión 2026-12-23:* se escribe una vez, al devolver, y el inicio es
   el checkpoint del fan-out (decisión 6).
2. El tope de hallazgos se ve en la ficha, no en el resumen del PR. Los que recorta
   no llegan a `merged`, y el autor del PR no puede hacer nada con el dato.

Las tres que abrió la revisión del 2026-12-23 se cerraron ese mismo día:

3. **`TraceNode.started_at` pasa a `closed_at`.** Guarda el cierre del nodo, y la
   ficha ya lo lee así (`nodeActivity.ts:180`, `nodeMeasures.ts:79`). Se renombra
   en el mismo PR que la decisión 4 (ver allí).
4. **El log de `security` del 107 no se reproduce como decía el informe.** Con su
   stream guardado, el escritorio pinta sus 9 lotes. El fallo que sí se reproduce es
   el estado vacío sin eventos, que dice «Todavía» con la review terminada (defecto
   8 y decisión 1).
5. **`persona_clock` y la duración por persona se quedan** (decisión 6). La ficha
   tiene que funcionar con LangSmith apagado, y la decisión 11 usa el sello para
   separar `seams`. Sin él, `group_visits` de `seams` sirve cuando `seams` encuentra
   algo, pero no cuando devuelve `{"findings": []}`.

No queda ninguna abierta.
