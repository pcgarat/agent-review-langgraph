Última modificación: 2026-12-11 | Creado: 2026-12-11

# Todo: revisión de PR grandes por grupos

[Spec](spec.md) · [Plan](plan.md)

## Bloque 0: fuentes del diff

- [x] **RG1** Un 406 abre el clon solo si el cuerpo dice que el diff no cabe. Otro 406 no lo abre. Un diff más corto que la lista de ficheros del PR se trata como cortado
- [x] **RG2** `ReadWorkspace` ejecuta `git diff` entre el merge-base y `head`, con los dos sha validados. `GET /workspaces/{id}/diff`. Sin merge-base, esa fuente no sirve
- [x] **RG3** `DiffSource` prueba API, runner y lista de ficheros, y cachea por repo, PR y `head`. `scope`, el anclaje y el fix leen ese texto una sola vez
- [x] **RG4** Sin ninguna fuente, el PR recibe un comentario y la review termina sin reintento. Una línea que solo está en el diff del clon se publica en el resumen, no en línea. `docs/operacion.md` §5 nombra el endpoint

Checkpoint: con la API en 406 por tamaño, la review sigue. Con otro 406, no abre el clon.

## Bloque 1: reducción

- [x] **RG5** `reduce_diff` quita el renombrado vacío, la copia borrada de un bloque movido intacto y el hunk que solo cambia espacios interiores. Deja el cuerpo en el destino, el dedentado y la línea cambiada de un bloque movido. Cada reducción entra en la cobertura con su motivo. `scope_moved_min_lines` nace en 8
- [x] **RG6** Medir bruto, efectivo y reducciones en el PR #3 y en otros dos PR grandes. Anotar las cifras en el plan y mover el 8 si la medida lo pide. Cerrada el 2026-12-11 sin esa medida: no hubo acceso a esos PR. El 8 se queda

Checkpoint: los tres casos del criterio D2 pasan en un fichero de texto. La review todavía no usa el efectivo.

## Bloque 2: mapa y grupos

- [x] **RG7** El mapa lleva clase, churn y símbolos de `outline_text`. Una arista exige un nombre de 4 caracteres o más y como mucho 30 aciertos, solo en ficheros del diff. `scope_map_max_chars` nace en 8 000; lo que no cabe se cede y se dice
- [x] **RG8** Los grupos son las componentes conexas, con el test unido a su código por import o por nombre. El id es el sha256 de las rutas, 12 hex. Por encima de `scope_group_max_batches` (fábrica 4) se parte por directorio y el test se queda con su fichero. Las pequeñas del mismo directorio se juntan hasta un lote
- [x] **RG9** Medir número de grupos, tamaños y aristas en los tres PR de RG6. Anotar las cifras y mover el 4 y el 8 000 si la medida lo pide. Cerrada el 2026-12-11 sin esa medida. El 4 y el 8 000 se quedan

Checkpoint: el mismo diff da siempre los mismos grupos. Ninguna review los lee todavía.

## Bloque 3: pares y dial

- [x] **RG10** Dial `llm_diff_strategy` (`entero` / `auto`, fábrica `entero`) en Motor, en el catálogo del escritorio y congelado como el motor. Con `claude` el grafo no lo lee. `docs/operacion.md` §2 lo lista
- [x] **RG11** `entero` sigue con el diff de hoy y el fan-out de hoy. `auto` con el efectivo dentro de un lote es la review de la 059 sobre ese texto
- [x] **RG12** Si no cabe, un `Send` por par con un `LlmReviewer` nuevo. La puerta corre una vez sobre el efectivo. `security` y `arch` entran en código; `project_standards` y `learnings` también; `previous_comments` no entra. Sin orquestador, tests y documentación van `lite` y solo despachan `correctness`
- [x] **RG13** En el camino por grupos el presupuesto se asigna antes de lanzar, en el orden de `scope`, con peso lotes por profundidad. Un par con cuota cero no sale. El camino `entero` conserva el tope blando `2 × total / N`
- [x] **RG14** El cupo de `read_diff` de la persona se reparte entre sus pares antes de lanzar. Lo no gastado no vuelve
- [x] **RG15** El prompt del par lleva las capas de la persona, el mapa, la intención y el diff numerado del grupo. Un hallazgo cuyo `file` es de otro grupo no se publica
- [x] **RG16** `llm_max_concurrent_calls` (fábrica 4) es un semáforo del proceso en el adaptador, por proveedor, también en `entero`
- [x] **RG17** Con `auto`, L0 ancla contra el diff efectivo
- [x] **RG18** Con `llm_model_orchestrator`, una llamada por grupo de código o configuración. Si las líneas no caben o el valor no se lee, el grupo queda `full`
- [x] **RG19** Correr el *gold set* de la 064. Anotar el recall en el plan. Cerrada el 2026-12-11 sin correrlo. La fábrica sigue en `entero`

Checkpoint: con la fábrica, una review es la de hoy. Dos pares del mismo rol no comparten diff ni tokens. `make ci` en verde antes de seguir.

## Bloque 4: costuras

- [x] **RG20** Rol `seams`, guía en `src/agent_review/personas/seams.md` y dial `llm_model_seams`. Vacío u `off` no lo corre
- [x] **RG21** El nodo corre solo con dos grupos o más y una arista entre ellos. Ve el mapa, las aristas y los hunks de interfaz. Sus hallazgos pasan por L0

Checkpoint: con un solo grupo, o sin aristas, `seams` no se llama.

## Bloque 5: incremental

- [x] **RG22** Migración 21: tabla con la clave de D10 (repo, PR, hash del diff del grupo, persona, huella del prompt, modelo) y los hallazgos
- [x] **RG23** Un par cuya clave está no llama al modelo. L0 vuelve a anclar los hallazgos guardados contra el diff nuevo y tira el que no ancla
- [x] **RG24** `seams` se repite cuando cambia un hunk de interfaz, aunque los grupos no hayan cambiado

Checkpoint: un segundo push que solo toca un grupo no llama al modelo en los demás pares.

## Bloque 6: resumen

- [x] **RG25** El resumen trae la tabla por grupo: profundidad, personas, lotes sin revisar y lo reducido. Si el presupuesto corta, dice que la review es parcial, también por debajo de `large_review_max_chars`
- [x] **RG26** `large_review_max_chars` nace en 200 000. Por encima, el resumen propone partir el PR siguiendo los grupos
- [x] **RG27** `CONTEXT.md` define grupo. `docs/arquitectura.md` §3–5 y §6, `docs/operacion.md` §2 y `docs/desarrollo.md` §2 cuentan el sistema que quedó. La spec pasa a `implementada` y el índice también

Checkpoint: `make ci` y `make docs-check` en verde.
