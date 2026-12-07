Última modificación: 2026-12-07 | Creado: 2026-10-11


# Iniciativas

Cada iniciativa tiene su carpeta `NNN-slug/` con `spec.md` (qué y por qué),
`plan.md` (cómo y en qué orden) y `todo.md` (qué falta). El ciclo de vida y la
nomenclatura están en la regla [`documentacion`](../../.agents/rules/documentacion.md).
Las cerradas sin pendientes se mueven a `archivo/`.

## Activas

| # | Iniciativa | Spec | Estado | Depende de / lo que queda |
|---|---|---|---|---|
| 049 | [Capacidades del modelo, respetadas por el adaptador](049-capacidades-del-modelo/spec.md) | aprobada | 🟠 El adaptador recorta `max_tokens` a `max_output_tokens`, comprueba la ventana antes de llamar con el estimador único y un margen que es dial, manda `max_completion_tokens` donde el modelo lo pide y deja rastro de cada recorte; la `0016` da los campos a los de nan sin editar la `0006`. El código está en el árbol | prueba real con `qwen3.8-flash` bien (2026-12-07); se archiva cuando entre en `main` · [plan](049-capacidades-del-modelo/plan.md) y [tareas](049-capacidades-del-modelo/todo.md) · la 054, la 055 y la 056 siguen en borrador |
| 054 | [Catálogo de capacidades de modelos](054-catalogo-de-capacidades/spec.md) | borrador | 🟠 Puerto `ModelCatalog` y adaptador de `models.dev/api.json`, con caché de 24 h y corte a 5 s, servido en `GET /api/models/catalog` con su fuente y su fecha; sin botón ni escritura | 049 D1 y [ADR-0045](../adr/0045-lo-publicado-manda-en-cada-tramo.md) (nada externo entra en una review) · provee a 056 · sin plan |
| 055 | [Un solo sitio para el modelo de cada rol](055-un-solo-sitio-por-modelo/spec.md) | borrador | 🟠 El registro pierde `bindings`; una migración copia cada binding a su dial vacío para que ningún rol cambie de modelo, vacío pasa a ser «sin modelo» y el anuncio y el aviso de deriva hablan de diales | 049 (migraciones `0016` y `0017`, en ese orden) · va antes que 056 · sin plan |
| 056 | [Registro de modelos con formulario](056-registro-de-modelos-con-formulario/spec.md) | borrador | 🟠 Revisión → Registro de modelos pasa de JSON a formulario con un dial por campo; **Cargar del catálogo** rellena contexto, salida máxima y tipo con su fuente y fecha; la ficha enseña los roles que usan el modelo y los que no tienen contexto | 049 · 054 · 055 · sin plan |

## Pendientes humanos o externos

**P7.** Rotar la API key de `nan.builders` que quedó expuesta en el chat de diseño.
No tiene iniciativa: se hace con `make env-edit` y un commit del fichero cifrado.

Números retirados el 2026-12-06, que no se reutilizan: 010, 014, 015, 018, 023,
031 y 038. La historia queda en git.

Siguiente número libre: **058** (la 049 y la 054–056 están abiertas). La Fase 4
(autonomía por política, Jira, memoria, métricas) está esbozada en la
[spec de 001 §13](archivo/001-diseno-base/spec.md) y aún no tiene iniciativa.
