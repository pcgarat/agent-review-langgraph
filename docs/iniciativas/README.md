Última modificación: 2026-12-08 | Creado: 2026-10-11


# Iniciativas

Cada iniciativa tiene su carpeta `NNN-slug/` con `spec.md` (qué y por qué),
`plan.md` (cómo y en qué orden) y `todo.md` (qué falta). El ciclo de vida y la
nomenclatura están en la regla [`documentacion`](../../.agents/rules/documentacion.md).
Las cerradas sin pendientes se mueven a `archivo/`.

## Activas

### 063 — El gold set se lanza desde el escritorio

**Estado:** implementada. Pendiente de archivar cuando se mergee.

Lanzar encola cada caso como una review del motor `llm`. La ficha es la de
cualquier review. El recall sigue en `make eval`.
[spec](063-goldset-en-el-escritorio/spec.md).

### 062 — El nodo enseña sus herramientas y el sandbox

**Estado:** implementada. Pendiente de archivar cuando se mergee.

Al elegir un nodo, el panel derecho dice a qué herramientas tenía acceso y si
tenía el sandbox. La sección Nodos dice lo mismo de cada rol. Las instrucciones
siguen fuera.
[spec](062-acceso-del-nodo/spec.md).

### 061 — La ficha de una review enseña la ejecución

**Estado:** implementada. Pendiente de archivar cuando se mergee.

El panel derecho de una review enseña el gasto y las cifras, o la salida del
nodo elegido. Los tokens quedan por nodo. El grafo es el del arranque y un
nodo no llamado se ve apagado.
[spec](061-ficha-de-la-review/spec.md).

### 060 — Revisión de PR grandes por tramos

**Estado:** spec en borrador. Sin plan ni tareas.

Por encima de un lote, el código reduce el diff, lo parte en tramos y cada
persona revisa los tramos de su superficie. Una pasada aparte mira las costuras
y el siguiente push solo revisa lo que cambió. Va primero leer el diff de un PR
de más de 20 000 líneas, que GitHub no sirve (PR 83). Después, la reducción y
el mapa, sin modelo.
[spec](060-revision-por-tramos/spec.md).

### 059 — El grafo llm replica la skill

**Estado:** spec en borrador. Sin plan ni tareas: no se escribe código hasta
que una persona la apruebe.

El tramo `llm` entre `scope` y `merge` sigue la espina de `ce-code-review`:
mismos roles, los markdown pegados por el worker y el orquestador en el mismo
orden. El peer externo no se copia. El merge de código se queda.
[spec](059-replica-de-la-skill/spec.md).

## Pendientes humanos o externos

**P7.** Rotar la API key de `nan.builders` que quedó expuesta en el chat de diseño.
No tiene iniciativa: se hace con `make env-edit` y un commit del fichero cifrado.

Números retirados el 2026-12-06, que no se reutilizan: 010, 014, 015, 018, 023,
031 y 038. La historia queda en git.

Siguiente número libre: **064**. La Fase 4
(autonomía por política, Jira, memoria, métricas) está esbozada en la
[spec de 001 §13](archivo/001-diseno-base/spec.md) y aún no tiene iniciativa.
