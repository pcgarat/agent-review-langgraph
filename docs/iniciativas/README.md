Última modificación: 2026-12-07 | Creado: 2026-10-11


# Iniciativas

Cada iniciativa tiene su carpeta `NNN-slug/` con `spec.md` (qué y por qué),
`plan.md` (cómo y en qué orden) y `todo.md` (qué falta). El ciclo de vida y la
nomenclatura están en la regla [`documentacion`](../../.agents/rules/documentacion.md).
Las cerradas sin pendientes se mueven a `archivo/`.

## Activas

### 058 — Panel de control en el escritorio

**Estado:** spec aprobada el 2026-12-07. Plan escrito. Las trece tareas están hechas. La spec sigue aprobada: el cierre es otro paso.

La operación de las reviews está en el escritorio (Lanzar, Reviews, Bandeja, grafo
con React Flow). El escritorio es la interfaz y `web` sirve la API.
[spec](058-panel-de-control/spec.md) · [plan](058-panel-de-control/plan.md) ·
[todo](058-panel-de-control/todo.md).

## Pendientes humanos o externos

**P7.** Rotar la API key de `nan.builders` que quedó expuesta en el chat de diseño.
No tiene iniciativa: se hace con `make env-edit` y un commit del fichero cifrado.

Números retirados el 2026-12-06, que no se reutilizan: 010, 014, 015, 018, 023,
031 y 038. La historia queda en git.

Siguiente número libre: **059**. La Fase 4
(autonomía por política, Jira, memoria, métricas) está esbozada en la
[spec de 001 §13](archivo/001-diseno-base/spec.md) y aún no tiene iniciativa.
