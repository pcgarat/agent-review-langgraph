Última modificación: 2026-12-07 | Creado: 2026-10-11


# Iniciativas

Cada iniciativa tiene su carpeta `NNN-slug/` con `spec.md` (qué y por qué),
`plan.md` (cómo y en qué orden) y `todo.md` (qué falta). El ciclo de vida y la
nomenclatura están en la regla [`documentacion`](../../.agents/rules/documentacion.md).
Las cerradas sin pendientes se mueven a `archivo/`.

## Activas

| # | Iniciativa | Spec | Estado | Depende de / lo que queda |
|---|---|---|---|---|
| 024 | [Contexto conversacional del bucle](024-contexto-conversacional-del-bucle/spec.md) | aprobada | 🟠 El puerto pasa a mensajes. La medida de caché ya está; partir la review en fases quedó cerrado · [plan](024-contexto-conversacional-del-bucle/plan.md) · [todo](024-contexto-conversacional-del-bucle/todo.md) | S1–S5 hechas · queda el bloque A (A1–A6) · B cerrado el 2026-12-06 |
| 042 | [Revisión en profundidad](042-revision-en-profundidad/spec.md) | borrador | 🟠 Una persona, un bucle: índice del cambio, diff bajo demanda, cobertura obligatoria, dos cupos (páginas y contexto) y checkpoint por turno | 024 A · enmienda el payload de 041 · recoge la apertura, el cupo y el alcance de [048](archivo/048-lente-sobre-el-cambio-entero/spec.md) (enmienda 2026-12-06) · sin plan hasta que se apruebe la spec |
| 049 | [Capacidades del modelo, respetadas por el adaptador](049-capacidades-del-modelo/spec.md) | borrador | 🟠 El adaptador recorta `max_tokens` a `max_output_tokens`, comprueba la ventana antes de llamar con el estimador único y un margen que es dial, manda `max_completion_tokens` donde el modelo lo pide y deja rastro de cada recorte; una migración aditiva da los campos a los de nan sin editar la `0006` | 040 · enmienda de alcance el 2026-12-07: el catálogo pasa a 054, `bindings` a 055 y el formulario a 056 · sin plan |
| 054 | [Catálogo de capacidades de modelos](054-catalogo-de-capacidades/spec.md) | borrador | 🟠 Puerto `ModelCatalog` y adaptador de `models.dev/api.json`, con caché de 24 h y corte a 5 s, servido en `GET /api/models/catalog` con su fuente y su fecha; sin botón ni escritura | 049 D1 y [ADR-0045](../adr/0045-lo-publicado-manda-en-cada-tramo.md) (nada externo entra en una review) · provee a 056 · sin plan |
| 055 | [Un solo sitio para el modelo de cada rol](055-un-solo-sitio-por-modelo/spec.md) | borrador | 🟠 El registro pierde `bindings`; una migración copia cada binding a su dial vacío para que ningún rol cambie de modelo, vacío pasa a ser «sin modelo» y el anuncio y el aviso de deriva hablan de diales | 049 (migraciones `0016` y `0017`, en ese orden) · va antes que 056 · sin plan |
| 056 | [Registro de modelos con formulario](056-registro-de-modelos-con-formulario/spec.md) | borrador | 🟠 Revisión → Registro de modelos pasa de JSON a formulario con un dial por campo; **Cargar del catálogo** rellena contexto, salida máxima y tipo con su fuente y fecha; la ficha enseña los roles que usan el modelo y los que no tienen contexto | 049 · 054 · 055 · sin plan |
| 057 | [Log de cada contenedor desde Servidores](057-log-de-cada-contenedor/spec.md) | aprobada | 🟠 Botón **Logs** junto a **Reiniciar** en la lista blanca de Servidores; abre «Log de \<servicio\>» en el grupo del log del arranque sin tocar las otras pestañas. `stack-status` gana `GET /containers/{id}/logs`, redactado como el arranque, y `web` lo reenvía solo al operador | [ADR-0052](../adr/0052-reinicio-de-un-servicio.md) y [ADR-0058](../adr/0058-log-del-arranque.md) (pide el ADR-0060) · sin plan |

## Pendientes humanos o externos

**P7.** Rotar la API key de `nan.builders` que quedó expuesta en el chat de diseño.
No tiene iniciativa: se hace con `make env-edit` y un commit del fichero cifrado.

Números retirados el 2026-12-06, que no se reutilizan: 010, 014, 015, 018, 023,
031 y 038. La historia queda en git.

Siguiente número libre: **058** (la 024, 042, 049 y la 054–057 están abiertas). La Fase 4
(autonomía por política, Jira, memoria, métricas) está esbozada en la
[spec de 001 §13](archivo/001-diseno-base/spec.md) y aún no tiene iniciativa.
