Última modificación: 2026-12-11 | Creado: 2026-10-11


# Iniciativas

Cada iniciativa tiene su carpeta `NNN-slug/` con `spec.md` (qué y por qué),
`plan.md` (cómo y en qué orden) y `todo.md` (qué falta). El ciclo de vida y la
nomenclatura están en la regla [`documentacion`](../../.agents/rules/documentacion.md).
Las cerradas sin pendientes se mueven a `archivo/`.

## Activas

### 060 — Revisión de PR grandes por grupos

**Estado:** spec aprobada. B0–B6 están en el código. Abiertas la medida de tres
PR (RG6, RG9) y el *gold set* (RG19). La fábrica del dial queda en `entero`.

El dial `llm_diff_strategy` elige el reparto: `entero` es la review de hoy;
`auto`, por encima de un lote, reduce el diff, lo parte en grupos y cada
persona revisa los grupos de su superficie. Una pasada aparte mira las costuras
y el siguiente push solo revisa lo que cambió. Va primero leer el diff de un PR
de más de 20 000 líneas, que GitHub no sirve (PR 83). Después, la reducción y
el mapa, sin modelo.
[spec](060-revision-por-grupos/spec.md) ·
[plan](060-revision-por-grupos/plan.md) ·
[todo](060-revision-por-grupos/todo.md).

## Pendientes humanos o externos

**P7.** Rotar la API key de `nan.builders` que quedó expuesta en el chat de diseño.
No tiene iniciativa: se hace con `make env-edit` y un commit del fichero cifrado.

Números retirados el 2026-12-06, que no se reutilizan: 010, 014, 015, 018, 023,
031 y 038. La historia queda en git.

Siguiente número libre: **067**. La Fase 4
(autonomía por política, Jira, memoria, métricas) está esbozada en la
[spec de 001 §13](archivo/001-diseno-base/spec.md) y aún no tiene iniciativa.
