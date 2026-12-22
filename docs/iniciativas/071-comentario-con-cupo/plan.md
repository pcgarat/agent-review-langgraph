Última modificación: 2026-12-22 | Creado: 2026-12-22

# Plan

## Overview

Cuatro bloques. El primero es una función pura; los dos siguientes cambian lo
que `publish` escribe en el PR; el último cierra los documentos:

1. **El corte** (decisiones 1, 7, 8 y 9). Una función pura de `ranking.py`
   toma la lista publicable, la agrupa en bloques, la ordena y devuelve los
   que entran, los que no y cuántos dejó el gate en `hold`. La agrupación y el
   orden ya existen: la [073](../archivo/073-verificador-que-lee/spec.md) creó
   `blocks()` y `rank_key()`. Falta el corte.
2. **`publish` publica bloques** (decisión 1 y Diseño). `_publish_review` llama
   al corte antes de repartir entre inline y resumen. Solo la cabeza de un
   bloque puede ir en línea, y los demás miembros salen en su cuerpo como «y N
   más en las líneas …».
3. **El comentario deja de ser el cuaderno** (decisiones 2 y 3). Fuera
   «Personas», «Notas de las personas», «Profundidad», «Intención» y
   «Revisores». Entran el recuento y la línea «Entraron: …».
4. **ADR, documentos vivos y el tope de inline** (decisión 6 y 076 D5).

## Decisiones de implementación

- **El corte vive en `ranking.py`.** `PUBLISH_QUOTA = 8`, al lado de
  `BLOCK_MAX_DISTANCE`. La función nueva es
  `quota(findings, sources, *, severities, limit=PUBLISH_QUOTA)` y devuelve
  `(entran: list[Block], fuera: list[Block])`. Los bloques que encabeza un P0
  efectivo entran todos; del resto, los `limit` primeros por `rank_key` con
  `with_verdict=True`. Es pura, como `blocks()`.
- **La cabeza se elige por severidad efectiva.** `blocks()` ordena hoy cada
  bloque por la severidad que dio la persona, que es lo que necesita la 073
  (corre antes de la política). `blocks()` gana `severities` opcional; sin él
  se comporta como hoy. `publish` le pasa la severidad efectiva de cada
  decisión, para que un P1 degradado a P3 no encabece a un P2.
- **`sources` es `finding_sources`.** Es el mismo mapa (id → persona) que usa
  `_block_personas` en `merge`.
- **El recuento cuenta hallazgos.** La cabecera dice, por ejemplo,
  «12 hallazgos en 8 bloques · 3 en línea · 53 no entran · 2 sin verificar».
  Una parte que vale cero no se escribe. «No entran» son los publicables de
  los bloques que quedaron fuera. «Sin verificar» son las decisiones con
  `matched_rule == "gate:hold"`: el gate ya las marca así y son `DROP`, así
  que no llegan a la lista publicable ni ocupan sitio (decisión 9).
- **El reparto inline/resumen recorre las cabezas en el orden del cupo.**
  Hoy recorre los publicables por severidad. Con el cambio, el tope de inline
  (`max_inline_comments`) se lo quedan las cabezas mejor ordenadas. Las reglas
  del reparto no cambian: `SUMMARY`, `REJECTED`, confianza 50 sin P0, ancla
  fuera del diff y ancla sin resolver mandan al resumen.
- **El resto del bloque se pinta, no se publica aparte.** `_render_inline` y
  la viñeta del resumen ganan una línea «y N más en las líneas L1, L2, …».
  La marca inline sigue siendo `_finding_id` de la cabeza, así que el dedupe
  no cambia.
- **Lo que se queda en el comentario.** Los avisos de lo que no se revisó no
  son cuaderno y se quedan: cabecera de fuente sin cubrir, cabecera parcial,
  «Presupuesto» (`_budget_lines`), las líneas de grupo, «No se leyó» y «El
  verificador no llegó». Por eso `_orchestrator_lines` se parte: lo de
  profundidad, intención y roster sale, y los dos avisos siguen.
- **«Entraron: …» sale de `admitted_personas`.** Es la misma fuente que el
  bloque «Personas» de hoy, sin el motivo. La forma la da `gate.py`, al lado
  de `persona_lines`, que el log del panel sigue usando (decisión 2).
- **`_render_persona_notes` se queda** con su test de tope, pero `publish` no
  la llama.
- **Los dos grafos.** Los dos llaman a `_publish_review`, así que el corte es
  el mismo (decisión 5). El silencio sin elección de `claude` se aplica antes
  de construir la lista publicable, como hoy.

## Orden y dependencias

```mermaid
flowchart LR
  A[A · el corte] --> B[B · publish publica bloques]
  B --> C[C · el comentario sin cuaderno]
  C --> D[D · ADR y documentos]
```

A no depende de nada. B necesita A. C se puede hacer junto a B, pero va
después para que los tests de B no cambien dos veces. El ADR-0077 se escribe al
aprobar la spec. El resto de D, al terminar C.

## Checkpoints

- **A.** Los tests puros de `quota()` pasan: P0 siempre dentro, ocho del resto,
  orden estable entre dos corridas y cabeza por severidad efectiva.
- **B.** Con más de ocho bloques publicables, el VCS de test recibe ocho más
  los P0. Ningún miembro que no es cabeza recibe inline.
- **C.** El comentario de un grafo de prueba con orquestador y notas no
  contiene ninguno de los cinco bloques, y sí el recuento y «Entraron: …».
  `make ci` en verde.
- **D.** El ADR-0077, `docs/arquitectura.md` y `CONTEXT.md` dicen lo mismo que
  el código, y el tope de inline está revisado. `make docs-check` en verde.

## Riesgos

- **Muchos tests leen el resumen.** `tests/test_graph.py` y
  `tests/test_fix_render.py` fijan el bloque «Personas», las notas y la
  cabecera vieja. Se cambian a lo nuevo, no se conservan.
- **El grafo `claude` cambia de comentario.** Su skill ya sintetiza, así que
  el cupo casi nunca corta, pero la cabecera y la línea de nombres cambian.
- **El gold set no lo nota.** El matcher lee `merged`, no el comentario
  ([ADR-0025](../../adr/0025-matcher-del-gold-set-mide-el-defecto.md)). El cupo no
  cambia el recall. Esto es deliberado, pero significa que el gold set no
  sirve para medir esta iniciativa: se mira un PR real.
- **Teams no cambia.** `_render_teams_body` cuenta sobre `merged`. Si el aviso
  de Teams tiene que contar como el PR, es otra tarea.
