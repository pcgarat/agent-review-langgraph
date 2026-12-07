Última modificación: 2026-12-07 | Creado: 2026-10-11


# Iniciativas

Cada iniciativa tiene su carpeta `NNN-slug/` con `spec.md` (qué y por qué),
`plan.md` (cómo y en qué orden) y `todo.md` (qué falta). El ciclo de vida y la
nomenclatura están en la regla [`documentacion`](../../.agents/rules/documentacion.md).
Las cerradas sin pendientes se mueven a `archivo/`.

## Activas

| # | Iniciativa | Spec | Estado | Depende de / lo que queda |
|---|---|---|---|---|
| 056 | [Registro de modelos con formulario](056-registro-de-modelos-con-formulario/spec.md) | implementada | 🟢 El escritorio edita el registro con fichas. **Cargar del catálogo** rellena contexto y salida máxima sobre el borrador y no toca el tipo. La ficha nombra los roles y marca los `chat` sin ventana. Falta archivar cuando la PR esté en main | [plan](056-registro-de-modelos-con-formulario/plan.md) · [todo](056-registro-de-modelos-con-formulario/todo.md) sin casillas abiertas |

## Pendientes humanos o externos

**P7.** Rotar la API key de `nan.builders` que quedó expuesta en el chat de diseño.
No tiene iniciativa: se hace con `make env-edit` y un commit del fichero cifrado.

Números retirados el 2026-12-06, que no se reutilizan: 010, 014, 015, 018, 023,
031 y 038. La historia queda en git.

Siguiente número libre: **058** (solo la 056 está abierta). La Fase 4
(autonomía por política, Jira, memoria, métricas) está esbozada en la
[spec de 001 §13](archivo/001-diseno-base/spec.md) y aún no tiene iniciativa.
