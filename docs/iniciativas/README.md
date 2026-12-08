Última modificación: 2026-12-08 | Creado: 2026-10-11


# Iniciativas

Cada iniciativa tiene su carpeta `NNN-slug/` con `spec.md` (qué y por qué),
`plan.md` (cómo y en qué orden) y `todo.md` (qué falta). El ciclo de vida y la
nomenclatura están en la regla [`documentacion`](../../.agents/rules/documentacion.md).
Las cerradas sin pendientes se mueven a `archivo/`.

## Activas

### 060 — Revisión de PR grandes por tramos

**Estado:** spec en borrador. Sin plan ni tareas.

Por encima de un lote, el código reduce el diff, lo parte en tramos y cada
persona revisa los tramos de su superficie. Una pasada aparte mira las costuras
y el siguiente push solo revisa lo que cambió. Va primero leer el diff de un PR
de más de 20 000 líneas, que GitHub no sirve (PR 83). Después, la reducción y
el mapa, sin modelo.
[spec](060-revision-por-tramos/spec.md).

### 065 — El orquestador de la skill en el grafo llm

**Estado:** spec aprobada, con [plan](065-orquestador-de-la-skill/plan.md) y
[tareas](065-orquestador-de-la-skill/todo.md). Ninguna cerrada (0/16).

`depth`, `intent` y `select` entre `scope` y el despacho, con un dial de modelo
compartido y la puerta de entrada como reserva. El validador de la skill es el
verificador de hoy, con la política de temas protegidos. Sin `report` ni peer
externo. Depende del bloque 1 de la 059.
[spec](065-orquestador-de-la-skill/spec.md).

### 066 — Herramientas de lectura git para las personas

**Estado:** spec aprobada, con [plan](066-herramientas-de-lectura-git/plan.md) y
[tareas](066-herramientas-de-lectura-git/todo.md). Ninguna cerrada (0/10).

`git_blame`, `git_log` y `git_show` sobre el clon de lectura del
`sandbox-runner`, con argv cerrado y la historia hasta el merge-base. Sin
`glob` ni `git_diff` nuevos: `list_dir` y `read_diff` ya los cubren. No
depende de la 059.
[spec](066-herramientas-de-lectura-git/spec.md).

## Pendientes humanos o externos

**P7.** Rotar la API key de `nan.builders` que quedó expuesta en el chat de diseño.
No tiene iniciativa: se hace con `make env-edit` y un commit del fichero cifrado.

Números retirados el 2026-12-06, que no se reutilizan: 010, 014, 015, 018, 023,
031 y 038. La historia queda en git.

Siguiente número libre: **067**. La Fase 4
(autonomía por política, Jira, memoria, métricas) está esbozada en la
[spec de 001 §13](archivo/001-diseno-base/spec.md) y aún no tiene iniciativa.
