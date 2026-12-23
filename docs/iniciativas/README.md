Última modificación: 2026-12-23 | Creado: 2026-10-11


# Iniciativas

Cada iniciativa tiene su carpeta `NNN-slug/` con `spec.md` (qué y por qué),
`plan.md` (cómo y en qué orden) y `todo.md` (qué falta). El ciclo de vida y la
nomenclatura están en la regla [`documentacion`](../../.agents/rules/documentacion.md).
Las cerradas sin pendientes se mueven a `archivo/`.

## Activas

La 073 quedó implementada el 2026-12-21: bloques A–E en el código y bloque H
publicado desde la ficha, y se archivó junto a la 074. La
[079](archivo/079-trazas-en-langsmith/spec.md) (trazas en LangSmith) quedó
implementada el 2026-12-22 con los PR #116 y #117, y se archivó el mismo día. La
[080](archivo/080-consumo-de-la-review/spec.md) (la review gasta menos) quedó
implementada el 2026-12-22 con el PR #119 y se archivó el mismo día. La
[076](archivo/076-inline-con-commit/spec.md) (el inline llega a GitHub) quedó
implementada con el PR #121, con el tope de 3 inline publicado y un inline real
visto, y se archivó el 2026-12-23. La 071 se aprobó el 2026-12-22 y tiene el código
hecho desde el 2026-12-23; le faltan revisar el tope de inline y una tarea humana. Las otras dos
activas están en borrador: no hay código hasta que una persona apruebe su spec. La 072 y la 078 se retiraron el
2026-12-22.
Todas salen de la review del PR 107: 65 hallazgos publicados, 6 reales. Los
seis los arregló la [074](archivo/074-defectos-del-pr-107/spec.md) (PR #110),
archivada el 2026-12-12.

Todas mejoran la review automática o su observabilidad. El orden de
implementación propuesto, revisado el 2026-12-22 con la 073 ya implementada, es
071, 075 y 077. La 076, que iba primera, está archivada.

1. **071.** Es lo que más cambia para quien lee el PR. El código está hecho
   desde el 2026-12-23: el corte vive en `ranking.quota`. El despliegue sigue
   publicando con `max_inline_comments = 3` (076 D5) hasta revisar el tope (CU13).
2. **075.** No cambia lo que se publica, pero hoy el recorrido da duraciones
   falsas y nodos vacíos, y es la ficha con la que se diagnostica todo lo demás.
3. **077.** Ahorra gasto en un caso concreto (una persona declinada que `select`
   despacha) y alinea ADR-0068 con el código. Manda la puerta sobre `select`
   (decidido el 2026-12-12). Exige regrabar el replay.

La 072 (un nodo con modelo que redactaba el texto publicado) y la 078 (un
registro escrito por cada nodo) se retiraron el 2026-12-22, antes de medir. Lo
que la 072 tenía de fondo ya lo hacen la 073 (descartar lo que no se sostiene) y
la 071 (juntar lo cercano); lo que la 078 arreglaba lo cubre el test de contrato
de la 075. Si el comentario con cupo o la ficha se quedan cortos, se abre una
iniciativa nueva con ese dato.

| | Iniciativa | Estado |
|---|---|---|
| 071 | [El comentario publica un cupo](071-comentario-con-cupo/spec.md) | aprobada el 2026-12-22, código hecho (CU1–CU12). Cupo de 8 ([ADR-0077](../adr/0077-el-resumen-publica-un-cupo.md)). Faltan CU13 (el tope de inline) y CU14 (mirar una review real), humanas |
| 075 | [El recorrido cuenta lo que pasó](075-recorrido-que-cuenta/spec.md) | borrador, enmendada el 2026-12-12. Independiente del resto |
| 077 | [La puerta y el orquestador dicen lo mismo](077-puerta-y-orquestador/spec.md) | borrador. Manda la puerta (decidido el 2026-12-12) |

## Pendientes humanos o externos

**P7.** Rotar la API key de `nan.builders` que quedó expuesta en el chat de diseño.
No tiene iniciativa: se hace con `make env-edit` y un commit del fichero cifrado.

Números retirados, que no se reutilizan: 010, 014, 015, 018, 023, 031 y 038
(2026-12-06), y 072 y 078 (2026-12-22). La historia queda en git.

Siguiente número libre: **081**. La Fase 4
(autonomía por política, Jira, memoria, métricas) está esbozada en la
[spec de 001 §13](archivo/001-diseno-base/spec.md) y aún no tiene iniciativa.
