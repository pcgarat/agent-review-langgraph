Última modificación: 2026-12-31 | Creado: 2026-10-11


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
pasó) entró con el PR #125 y se archivó el 2026-12-23. La
[083](archivo/083-gold-set-desde-el-escritorio/spec.md) (el gold set se maneja
entero desde el escritorio) quedó implementada con el PR #127, con la
comprobación en real hecha, y se archivó el 2026-12-24. La
[077](archivo/077-puerta-y-orquestador/spec.md) (la puerta y el orquestador dicen
lo mismo) quedó implementada con el PR #129 y se archivó el 2026-12-24. La
[084](archivo/084-ayuda-del-escritorio/spec.md) (la ayuda del escritorio)
quedó implementada con el PR #130 y se archivó el 2026-12-24. La
[081](archivo/081-mismo-hecho-un-solo-bloque/spec.md) (el mismo hecho ocupa un
solo sitio del cupo) quedó implementada con el PR #134 y se archivó el
2026-12-24. La
[082](archivo/082-evaluador-que-propone/spec.md) (el evaluador propone
mejoras) quedó sustituida por la 088 sin llegar a código y se archivó el
2026-12-24. Al ampliar su alcance al grafo entero había abierto la 087 (el
banco mide el grafo entero), que se borró el mismo día sin llegar a código; su
contenido pasó a la [088](archivo/088-evaluador-que-afina-el-grafo/spec.md) (el
evaluador afina el grafo entero). La 088 se aprobó el 2026-12-24 y quedó
implementada el 2026-12-27 con el PR #138, con sus 41 tareas cerradas (AF1–AF41), y se
archivó el mismo día. La
[089](archivo/089-promover-desde-el-escritorio/spec.md) (las candidatas se hacen
oficiales desde el escritorio) quedó implementada con el PR #137 y se archivó el
2026-12-27. La
[092](archivo/092-repetidos-no-son-falsos/spec.md) (un hallazgo repetido no es una
falsa alarma) quedó implementada con el PR #143 y se archivó el 2026-12-28; la
revisión humana de los casos apartados pasó a la 090 como AN21.
La
[093](archivo/093-grabacion-oficial-medible/spec.md) (solo se hace oficial una
grabación que se puede medir) quedó implementada con el PR #152 y se archivó el
2026-12-31.
La [085](archivo/085-corrida-sin-equivocos/spec.md) (la corrida no se equivoca al contar lo que pasó), que sale de las discrepancias que encontró la 084, quedó implementada con el PR #132 y se archivó el 2026-12-24. La [086](archivo/086-evaluaciones-en-claro/spec.md) (Evaluaciones en claro: cada medición con nombre y en español) quedó implementada con el PR #131, con la lista real comprobada en el escritorio, y se archivó el 2026-12-24. La 072 y la 078 se retiraron el 2026-12-22.
Todas salen de la review del PR 107: 65 hallazgos publicados, 6 reales. Los
seis los arregló la [074](archivo/074-defectos-del-pr-107/spec.md) (PR #110),
archivada el 2026-12-12.

Todas mejoran la review automática o su observabilidad. El orden de
implementación propuesto, revisado el 2026-12-24 con la 081 ya archivada,
pone primero la 088 (el evaluador afina el grafo entero), empezando por su
bloque A: el harness corre el grafo de producción. Sustituye a la 082, ya archivada, mide cada nodo y usa
Claude Code como analista. Quedó implementada el 2026-12-27.

La 072 (un nodo con modelo que redactaba el texto publicado) y la 078 (un
registro escrito por cada nodo) se retiraron el 2026-12-22, antes de medir. Lo
que la 072 tenía de fondo ya lo hacen la 073 (descartar lo que no se sostiene) y
la 071 (juntar lo cercano); lo que la 078 arreglaba lo cubre el test de contrato
de la 075. Si el comentario con cupo o la ficha se quedan cortos, se abre una
iniciativa nueva con ese dato.

| | Iniciativa | Estado |
|---|---|---|
| 090 | [El analista trabaja solo desde el escritorio](090-analista-desde-el-escritorio/spec.md) | aprobada el 2026-12-27, con [plan](090-analista-desde-el-escritorio/plan.md) y [todo](090-analista-desde-el-escritorio/todo.md) (AN0–AN21; hechos el servicio, la pasarela, la sesión, el PR, la API, la pantalla y el `juez`: AN0, AN2 y AN4–AN15; falta (AN3) una sesión con el CLI real, que espera el token de AN1 y la sesión de Claude; y AN21, humana, que viene de la 092 y va antes de medir con los apartados). Con un botón o programado, Claude Code cambia guías, diales o código en un contenedor propio, lo mide y abre el PR; un `juez` aparte lo mide con los casos apartados y, según el nivel de autonomía, se publica solo |
| 091 | [Un asistente que conoce el proyecto entero](091-asistente-del-escritorio/spec.md) | aprobada el 2026-12-27, con [plan](091-asistente-del-escritorio/plan.md) y [todo](091-asistente-del-escritorio/todo.md) (AS1–AS34; hechas AS24 y AS26, la ayuda nueva de Evaluaciones). Un panel que responde con la documentación, los ADR, el código y los datos vivos, y enseña a mejorar el grafo con las evaluaciones; propone diales y medidas, pero no ejecuta. Incluye reescribir la ayuda de la 084 |
| 094 | [Avisar cuando hay que sustituir una grabación oficial](094-oficial-por-sustituir/spec.md) | aprobada el 2026-12-28, con [plan](094-oficial-por-sustituir/plan.md) y [todo](094-oficial-por-sustituir/todo.md) (GV1–GV11, sin empezar; el bloque A puede ir ya, el resto va después de la 093). Cada oficial dice si vale, si hay que sustituirla (ya no se puede medir) o si conviene (se grabó con otro modelo), en Evaluaciones y en el CI. Regrabar lo decide una persona. Resolverá la deuda D47 |
| 095 | [Evaluaciones por caso y por medición](095-evaluaciones-por-caso/spec.md) | aprobada el 2026-12-28, con [plan](095-evaluaciones-por-caso/plan.md) y [todo](095-evaluaciones-por-caso/todo.md) (VC1–VC20, sin empezar; va después de la 093). Evaluaciones tiene dos entradas, **Casos** y **Mediciones**. Cada caso tiene su página, con sus fallos, sus grabaciones por serie y sus mediciones; las provisionales de una misma grabación se hacen oficiales juntas, y medir pasa a un cajón |
| 096 | [Un sitio del código, un veredicto](096-un-veredicto-por-sitio/spec.md) | implementada el 2026-12-31, con [plan](096-un-veredicto-por-sitio/plan.md) y [todo](096-un-veredicto-por-sitio/todo.md) (VS1–VS17, todas cerradas; falta fusionar la rama en `main` y archivar). El mismo defecto visto por varias personas gasta una verificación y sale una vez, y un confirmado mal escrito no se esconde. Sale de medir el ruido de la review ([ADR-0088](../adr/0088-la-fabrica-verifica-p2-y-retiene.md)) |
| 097 | [El verificador dice si es verdad y si merece un comentario](097-verdad-y-pertinencia/spec.md) | implementada el 2026-12-31, con [plan](097-verdad-y-pertinencia/plan.md) y [todo](097-verdad-y-pertinencia/todo.md) (VP1–VP11; hecho el código, la enmienda del [ADR-0093](../adr/0093-el-verificador-ve-el-cambio-entero.md) y la regrabación; todas cerradas, falta fusionar la rama en `main` y archivar). El verificador separa si el hecho es cierto de qué consecuencia tiene, y solo un fallo se publica como defecto; una cita sin número de línea se completa buscando su texto. Cambia su *prompt*, así que va antes de regrabar las catorce grabaciones de la 096 |

## Pendientes humanos o externos

Ninguno. La P7 (rotar la API key de `nan.builders` que quedó expuesta en el chat
de diseño) se dio por hecha el 2026-12-24.

Números retirados, que no se reutilizan: 010, 014, 015, 018, 023, 031 y 038
(2026-12-06), 072 y 078 (2026-12-22), y 087 (2026-12-24). La historia queda en git.

Siguiente número libre: **098**. La Fase 4
(autonomía por política, Jira, memoria, métricas) está esbozada en la
[spec de 001 §13](archivo/001-diseno-base/spec.md) y aún no tiene iniciativa.
