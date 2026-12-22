Última modificación: 2026-12-22 | Creado: 2026-10-11


# Iniciativas

Cada iniciativa tiene su carpeta `NNN-slug/` con `spec.md` (qué y por qué),
`plan.md` (cómo y en qué orden) y `todo.md` (qué falta). El ciclo de vida y la
nomenclatura están en la regla [`documentacion`](../../.agents/rules/documentacion.md).
Las cerradas sin pendientes se mueven a `archivo/`.

## Activas

La 073 quedó implementada el 2026-12-21: bloques A–E en el código y bloque H
publicado desde la ficha, y se archivó junto a la 074. La 079 quedó implementada el
2026-12-22 y espera al merge del PR #116 para archivarse. Las otras siete activas
están en borrador: no hay código hasta que una persona apruebe su spec. Seis salen de
la review del PR 107: 65 hallazgos publicados, 6 reales. Los
seis los arregló la [074](archivo/074-defectos-del-pr-107/spec.md) (PR #110),
archivada el 2026-12-12.

Todas mejoran la review automática o su observabilidad. El orden de
implementación propuesto es 073, 076, 071, 072 y 075. La 073 es la que filtra;
sin ella, el cupo de la 071 ordena ruido. La 076 arregla el inline en GitHub y no
espera a la 071: hasta que la 071 y la 073 estén hechas, se publica con
`max_inline_comments = 3` (decidido el 2026-12-12). La 072 no se empieza
sin la 071 y la 073 hechas, y puede retirarse si con ellas ya no hace falta. La 075
es independiente de todas: arregla lo que el recorrido y el log de un nodo cuentan
de sí mismos (enmendada el 2026-12-12). La 078 va detrás de la 075 y puede
retirarse si la 075 basta. En la 077 manda la puerta sobre `select`
(decidido el 2026-12-12). La 079 (trazas en LangSmith) no sale del PR 107 ni
depende de ninguna: LangSmith gestionado en la región UE, en el plan gratuito y sin
método de pago. La 080 (consumo de la review) sale de la
traza en LangSmith de la review del PR 107 del 2026-12-21. No depende de
ninguna: la medida ya está tomada.

| | Iniciativa | Estado |
|---|---|---|
| 071 | [El comentario publica un cupo](071-comentario-con-cupo/spec.md) | borrador. Su orden usa el veredicto de la 073 |
| 072 | [El informe de lo que se publica](072-informe-del-hallazgo/spec.md) | borrador. Depende de la 071 y la 073 |
| 075 | [El recorrido cuenta lo que pasó](075-recorrido-que-cuenta/spec.md) | borrador, enmendada el 2026-12-12. Independiente del resto |
| 076 | [El inline llega a GitHub](076-inline-con-commit/spec.md) | borrador. Tope de 3 inline hasta la 071 y la 073 |
| 077 | [La puerta y el orquestador dicen lo mismo](077-puerta-y-orquestador/spec.md) | borrador. Manda la puerta (decidido el 2026-12-12) |
| 078 | [Cada nodo deja su registro](078-registro-de-nodo/spec.md) | borrador. Depende de la 075; retirable |
| 079 | [Trazas de la review en LangSmith](079-trazas-en-langsmith/spec.md) | implementada el 2026-12-22, sus 17 tareas cerradas. Se archiva con el merge del PR #116 |
| 080 | [La review gasta menos](080-consumo-de-la-review/spec.md) | borrador. Caché compartida entre personas, hoja más corta y `verify` en paralelo |

## Pendientes humanos o externos

**P7.** Rotar la API key de `nan.builders` que quedó expuesta en el chat de diseño.
No tiene iniciativa: se hace con `make env-edit` y un commit del fichero cifrado.

Números retirados el 2026-12-06, que no se reutilizan: 010, 014, 015, 018, 023,
031 y 038. La historia queda en git.

Siguiente número libre: **080**. La Fase 4
(autonomía por política, Jira, memoria, métricas) está esbozada en la
[spec de 001 §13](archivo/001-diseno-base/spec.md) y aún no tiene iniciativa.
