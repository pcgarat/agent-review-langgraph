Última modificación: 2026-12-12 | Creado: 2026-10-11


# Iniciativas

Cada iniciativa tiene su carpeta `NNN-slug/` con `spec.md` (qué y por qué),
`plan.md` (cómo y en qué orden) y `todo.md` (qué falta). El ciclo de vida y la
nomenclatura están en la regla [`documentacion`](../../.agents/rules/documentacion.md).
Las cerradas sin pendientes se mueven a `archivo/`.

## Activas

La 070 y la 074 están implementadas. Las otras siete están en borrador: no hay
código hasta que una persona apruebe su spec. Salen de la review del PR 107: 65
hallazgos publicados, 6 reales.

La 074 arregla esos seis defectos y no depende de las demás. En Cancelar en
pausa manda la spec 019 (decidido el 2026-12-12). Se hizo en paralelo a la 070:
no toca prompts ni el grafo.

Las demás mejoran la review automática o su observabilidad. El orden de
implementación propuesto es 073, 076, 071, 072 y 075. La 073 es la que filtra;
sin ella, el cupo de la 071 ordena ruido. La 076 arregla el inline en GitHub y no
espera a la 071: hasta que la 071 y la 073 estén hechas, se publica con
`max_inline_comments = 3` (decidido el 2026-12-12). La 072 no se empieza
sin la 071 y la 073 hechas, y puede retirarse si con ellas ya no hace falta. La 075
es independiente de todas: arregla lo que el recorrido y el log de un nodo cuentan
de sí mismos (enmendada el 2026-12-12). La 078 va detrás de la 075 y puede
retirarse si la 075 basta. En la 077 manda la puerta sobre `select`
(decidido el 2026-12-12).

| | Iniciativa | Estado |
|---|---|---|
| 074 | [Los defectos reales del PR 107](074-defectos-del-pr-107/spec.md) | implementada. [Plan](074-defectos-del-pr-107/plan.md) en dos bloques: servidor y escritorio |
| 073 | [El verificador lee antes de juzgar](073-verificador-que-lee/spec.md) | borrador |
| 071 | [El comentario publica un cupo](071-comentario-con-cupo/spec.md) | borrador. Su orden usa el veredicto de la 073 |
| 072 | [El informe de lo que se publica](072-informe-del-hallazgo/spec.md) | borrador. Depende de la 071 y la 073 |
| 075 | [El recorrido cuenta lo que pasó](075-recorrido-que-cuenta/spec.md) | borrador, enmendada el 2026-12-12. Independiente del resto |
| 076 | [El inline llega a GitHub](076-inline-con-commit/spec.md) | borrador. Tope de 3 inline hasta la 071 y la 073 |
| 077 | [La puerta y el orquestador dicen lo mismo](077-puerta-y-orquestador/spec.md) | borrador. Manda la puerta (decidido el 2026-12-12) |
| 078 | [Cada nodo deja su registro](078-registro-de-nodo/spec.md) | borrador. Depende de la 075; retirable |

Implementadas sin pendientes: [070](070-admision-sin-adivinar/spec.md), el 2026-12-12.
La etiqueta la calcula el merge, el cuerpo del PR llega a la intención y a las
personas, y la cola separa el defecto ya visible del que solo existe al suponer
código ausente. El caso `l-despensa` guarda su referencia grabada con la cola de
antes.

## Pendientes humanos o externos

**P7.** Rotar la API key de `nan.builders` que quedó expuesta en el chat de diseño.
No tiene iniciativa: se hace con `make env-edit` y un commit del fichero cifrado.

Números retirados el 2026-12-06, que no se reutilizan: 010, 014, 015, 018, 023,
031 y 038. La historia queda en git.

Siguiente número libre: **079**. La Fase 4
(autonomía por política, Jira, memoria, métricas) está esbozada en la
[spec de 001 §13](archivo/001-diseno-base/spec.md) y aún no tiene iniciativa.
