Última modificación: 2026-12-12 | Creado: 2026-12-12

# Cada nodo deja su registro

> **Estado:** borrador

## Objetivo

Que el log de un nodo presente lo que el propio nodo escribió que hizo, en vez de
reconstruirlo. Cuatro preguntas por visita: qué recibió, qué hizo, qué devolvió y
qué decidió, con su motivo.

Hoy lo reconstruyen dos listas de `if` en dos lenguajes: `_output_of()` en
`trace.py` y `nodeActivity()` en el escritorio. Un nodo nuevo necesita una rama en
cada una, y en la review del
[PR 107](https://github.com/pcgarat/agent-review-langgraph/pull/107) cuatro nodos
que deciden no la tenían (`depth`, `intent`, `learnings_match`, `select`). La
[075](../075-recorrido-que-cuenta/spec.md) añade las ramas que faltan y un test de
contrato. Esta iniciativa cambia el modelo: el nodo informa y el trace solo
transporta.

Es el paso que la 075 deja fuera en su tercera pregunta abierta.

## No-objetivos

- Lo que arregla la 075: ramas de `_output_of`, `writes`, truncado declarado,
  ventana de tiempo, razonamiento vacío explicado y personas ejecutadas.
- Cambiar `GET /api/reviews/{key}` para terceros. `ReviewTrace` gana un campo; no
  pierde ninguno.
- Guardar prompts o valores enteros del estado. El registro resume.

## Decisiones

1. **Un contrato `NodeRecord` en el dominio**, por visita:

   ```python
   class NodeDecision(BaseModel):
       what: str          # p. ej. "review_depth"
       value: str         # "full"
       why: str           # el motivo, tal cual lo dio el nodo

   class NodeRecord(BaseModel):
       node: str
       visit: int
       received: dict[str, str]   # resumen legible de la entrada
       did: list[str]             # pasos, en orden
       returned: dict[str, int]   # cifras del resultado
       decided: list[NodeDecision]
   ```

   El texto de salida, el truncado y los tiempos ya los da la 075 en `TraceNode`.
   No se duplican.
2. **Un canal `node_reports`**, con *reducer* que añade. Lo escribe el nodo con un
   ayudante de `node_wrapper` (`graph/wrapper.py`). Tope de 2 KB por registro; lo
   que pase se recorta con aviso.
3. **Adopción por nodo.** Un nodo con registro deja de necesitar rama en
   `_output_of`; uno sin registro sigue con la rama. El test de contrato de la 075
   acepta cualquiera de las dos.
4. **Un descriptor por nodo en el escritorio.** `nodeActivity.ts` deja la cadena de
   `if` y lee una tabla `nodo → secciones` («invocación», «recibió», «decidió»,
   «pasos», «razonamiento», «salida»). Un test falla si un nodo del grafo no tiene
   descriptor.

## Diseño o contrato

`TraceNode` gana `record: NodeRecord | None`. `_annotate_batch` lo toma del canal en
la visita que ya carga las cifras. El escritorio pinta «Recibió» y «Decidió» solo si
hay registro; sin él, lo de hoy.

Primeros nodos que lo adoptan, porque deciden y su motivo ya existe: `depth`
(`review_depth_reason`), `select` (motivo por rol de `skill_roster`), `policy`
(`matched_rule`, `reason`), `verify` (veredicto y lo que pasó después) y `merge`
(qué duplicados quitó y de qué persona venían).

## Riesgos

- **Dos fuentes durante la transición.** Un nodo con registro y con rama en
  `_output_of` puede contar dos cosas distintas. La rama se borra en el mismo
  commit en que el nodo adopta el registro.
- **El estado crece.** Unos 2 KB por visita: ~40 KB en una review como la del 107
  si todo nodo informa. Hay que acotar el fan-out (doce visitas).
- **El registro miente si el nodo miente.** Lo que hoy reconstruye el trace a
  partir de las escrituras es verificable; un registro escrito a mano, no. El test
  de cada nodo fija que su registro casa con lo que escribe.

## Criterios de hecho

- `depth`, `select`, `policy`, `verify` y `merge` escriben `NodeRecord`, y su
  pestaña pinta «Recibió» y «Decidió».
- Un nodo añadido al grafo sin descriptor hace fallar un test del escritorio.
- `make ci` en verde, incluido `make docs-check`.

## Preguntas abiertas

- **¿Sigue haciendo falta?** Se decide al cerrar la 075, mirando el log de los nodos
  de una review grande. Si las ramas de `_output_of` bastan, esta iniciativa se
  retira.

Decidido el 2026-12-12: lo que **recibió** una persona es su dimensión, sus lotes
con los ficheros de cada uno y el tamaño en caracteres de cada capa del prompt. No
lleva el texto: el texto ya está en la foto del arranque.
