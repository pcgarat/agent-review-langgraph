Última modificación: 2026-12-07 | Creado: 2026-10-11


# Iniciativas

Cada iniciativa tiene su carpeta `NNN-slug/` con `spec.md` (qué y por qué),
`plan.md` (cómo y en qué orden) y `todo.md` (qué falta). El ciclo de vida y la
nomenclatura están en la regla [`documentacion`](../../.agents/rules/documentacion.md).
Las cerradas sin pendientes se mueven a `archivo/`.

## Activas

| # | Iniciativa | Spec | Estado | Depende de / lo que queda |
|---|---|---|---|---|
| 055 | [Un solo sitio para el modelo de cada rol](055-un-solo-sitio-por-modelo/spec.md) | aprobada | 🟢 El registro ya no tiene `bindings`; la `0017` copia cada binding al dial vacío y el registro de una review lo arma `for_review` | 049 (la `0017` va entre la `0016` y la `0018`) · va antes que 056 · corte en el árbol, sin PR |
| 056 | [Registro de modelos con formulario](056-registro-de-modelos-con-formulario/spec.md) | borrador | 🟠 Revisión → Registro de modelos pasa de JSON a formulario con un dial por campo; **Cargar del catálogo** rellena contexto, salida máxima y tipo con su fuente y fecha; la ficha enseña los roles que usan el modelo y los que no tienen contexto | 049 · 054 · 055 · sin plan |

## Pendientes humanos o externos

**P7.** Rotar la API key de `nan.builders` que quedó expuesta en el chat de diseño.
No tiene iniciativa: se hace con `make env-edit` y un commit del fichero cifrado.

Números retirados el 2026-12-06, que no se reutilizan: 010, 014, 015, 018, 023,
031 y 038. La historia queda en git.

Siguiente número libre: **058** (la 055 y la 056 están abiertas). La Fase 4
(autonomía por política, Jira, memoria, métricas) está esbozada en la
[spec de 001 §13](archivo/001-diseno-base/spec.md) y aún no tiene iniciativa.
