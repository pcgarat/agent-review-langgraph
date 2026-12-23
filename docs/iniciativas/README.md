Última modificación: 2026-12-24 | Creado: 2026-10-11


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
visto, y se archivó el 2026-12-23. La
[071](archivo/071-comentario-con-cupo/spec.md) (el comentario publica un cupo)
quedó implementada con el PR #123 y se archivó el 2026-12-23. El tope de inline
se queda en 3 (CU13), y su comprobación sobre el 107 (CU14) abrió la 081. La
[075](archivo/075-recorrido-que-cuenta/spec.md) (el recorrido cuenta lo que
pasó) entró con el PR #125 y se archivó el 2026-12-23. La 083 se aprobó el
2026-12-23 y está en implementación: bloques A–E hechos; falta la comprobación en real (GE19). La 077, la 081 y la 082 siguen en
borrador: no hay código hasta que una persona apruebe su spec. La 072 y la 078 se retiraron el 2026-12-22.
Todas salen de la review del PR 107: 65 hallazgos publicados, 6 reales. Los
seis los arregló la [074](archivo/074-defectos-del-pr-107/spec.md) (PR #110),
archivada el 2026-12-12.

Todas mejoran la review automática o su observabilidad. El orden de
implementación propuesto, revisado el 2026-12-23 con la 071 y la 075 ya
archivadas, es 077 y 081. La 083 y la 082 (el gold set en el escritorio y el
evaluador que propone) no tienen puesto todavía; la 083 va antes, porque la
082 se apoya en ella.

1. **077.** Ahorra gasto en un caso concreto (una persona declinada que `select`
   despacha) y alinea ADR-0068 con el código. Manda la puerta sobre `select`
   (decidido el 2026-12-12). Exige regrabar el replay.
2. **081.** El mismo hecho dicho desde sitios lejanos ocupa varios sitios del
   cupo: en 3 de las 5 reviews `llm` del 107, dos o tres de ocho. Falta decidir
   con qué señal se juntan sin un modelo.

La 072 (un nodo con modelo que redactaba el texto publicado) y la 078 (un
registro escrito por cada nodo) se retiraron el 2026-12-22, antes de medir. Lo
que la 072 tenía de fondo ya lo hacen la 073 (descartar lo que no se sostiene) y
la 071 (juntar lo cercano); lo que la 078 arreglaba lo cubre el test de contrato
de la 075. Si el comentario con cupo o la ficha se quedan cortos, se abre una
iniciativa nueva con ese dato.

| | Iniciativa | Estado |
|---|---|---|
| 077 | [La puerta y el orquestador dicen lo mismo](077-puerta-y-orquestador/spec.md) | borrador. Manda la puerta (decidido el 2026-12-12) |
| 081 | [El mismo hecho ocupa un solo sitio del cupo](081-mismo-hecho-un-solo-bloque/spec.md) | borrador, abierta el 2026-12-23 por la CU14 de la 071 |
| 082 | [El evaluador propone mejoras y las mide](082-evaluador-que-propone/spec.md) | borrador, abierta el 2026-12-23. Sobre corridas del gold set y, bajo demanda, sobre ejecuciones reales. Va después de la 083 |
| 083 | [El gold set se maneja entero desde el escritorio](083-gold-set-desde-el-escritorio/spec.md) | aprobada el 2026-12-23, en implementación: GE1–GE18 hechos (bloques A–E, [ADR-0078](../adr/0078-el-gold-set-se-opera-desde-el-escritorio.md)); falta GE19, la comprobación en real. Todo `make eval` y `make eval-banco` en el escritorio; base de la 082 |

## Pendientes humanos o externos

**P7.** Rotar la API key de `nan.builders` que quedó expuesta en el chat de diseño.
No tiene iniciativa: se hace con `make env-edit` y un commit del fichero cifrado.

Números retirados, que no se reutilizan: 010, 014, 015, 018, 023, 031 y 038
(2026-12-06), y 072 y 078 (2026-12-22). La historia queda en git.

Siguiente número libre: **084**. La Fase 4
(autonomía por política, Jira, memoria, métricas) está esbozada en la
[spec de 001 §13](archivo/001-diseno-base/spec.md) y aún no tiene iniciativa.
