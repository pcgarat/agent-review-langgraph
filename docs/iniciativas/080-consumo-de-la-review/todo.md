Última modificación: 2026-12-22 | Creado: 2026-12-22

# Tareas — La review gasta menos (080)

> Lista de la [spec](spec.md) y el [plan](plan.md). Marcar `[x]` en el commit que
> cierra cada tarea.

## Bloque A — la hoja común

- [x] **GM1** `assemble_prompt` con el orden nuevo: `normas`, `contrato`,
      `protocolo`, `contexto`, `material`, `guia`. La guía lleva delante
      `Reviewer name: <rol>`.
- [x] **GM2** Tramo `A7` del manifiesto: quita `Reviewer name: {reviewer_name}` de
      `<review-context>`.
- [x] **GM3** Tests: el orden y los canales; dos personas comparten sistema y
      usuario hasta la guía; la vista de la ficha devuelve el orden nuevo.
- [x] **GM4** ADR-0076; ADR-0065 a `Sustituido por ADR-0076`; índice de ADR;
      `CONTEXT.md`, `arquitectura.md` y `operacion.md` §5.
- [x] **GM5** Persona: review real del PR 107 en `2b0ecb4` con los mismos diales;
      entrada sin caché de `reviewer` frente a la traza de partida, anotada en la
      spec.

**Checkpoint A.** `make ci` verde y la entrada sin caché baja. Si no baja, se
revierte el bloque antes de seguir.

## Bloque B — la hoja más corta

- [x] **GM6** `_SCOPE_PATCHES` (`S1` a `S3`) sobre `diff-scope.md`, comprobados
      por `validate_manifest`.
- [x] **GM7** Tramos `A8` a `A12` de `<output-contract>`.
- [x] **GM8** Tests: ningún tramo en el sistema; un ancla que falta o se repite
      impide arrancar.
- [x] **GM9** ADR-0076 con los tramos.

**Checkpoint B.** `make ci` verde.

## Bloque C — el gold set

- [x] **GM10** Regrabar el gold set con el motor `llm` (`RECORD=1`, autorizado el
      2026-12-22) y comparar recall y descartes con la grabación de la 059.
      Recall 12 → 15 de 16, descartes 0 → 0, trampas 4 → 9; ver la medida en el
      [plan](plan.md).

**Checkpoint C.** El recall no baja y los descartes no suben.

## Bloque D — `verify` en paralelo

- [x] **GM11** `run_tool_loop(prepaid=…)`: el primer turno usa la reserva hecha.
- [x] **GM12** `LlmVerifier`: `fork()` y la comprobación de saldo retenida hasta
      el bucle.
- [x] **GM13** Dial `verifier_max_concurrent` (3, mínimo 1): `Settings`,
      `catalog.ts`, `_CATALOG`, `operacion.md` §2 y la migración `0026`, que
      exige `test_la_siembra_cubre_el_catalogo_y_es_valida`.
- [x] **GM14** Nodo `verify` en paralelo con `copy_context`, resultado en el orden
      de los candidatos y parada al primer transitorio.
- [x] **GM15** Tests: orden y fingerprint estables con llegadas desordenadas; sumas
      de tokens, caché y lecturas; contexto de la traza en cada rama; transitorio;
      saldo retenido con ramas a la vez; con 1, sin hilos.
- [x] **GM16** `arquitectura.md` §3 y `desarrollo.md` §2 y §4.

**Checkpoint D.** `make ci` verde.

## Bloque E — la medida y el cierre

- [x] **GM17** `scripts/medir_verify.py` y su entrada en `operacion.md` §1.
- [x] **GM18** Persona: dos relanzamientos del PR 107 y la medida de `verify`;
      cifras y criterios anotados en la spec. Hechos el 2026-12-22 (en el
      [plan](plan.md)): `verify` 2 min 46 s frente a 7 min 9 s; `reviewer` −54 % y
      −55 % de entrada sin caché. Los dos primeros relanzamientos destaparon que
      `depth` elegía `focused` con la guía al final; arreglado y relanzado.
- [x] **GM19** Cierre: spec `implementada`, índice, `arquitectura.md` §6 y panel.
      Se archiva tras el merge.

**Checkpoint E.** Los criterios de hecho de la spec. `make ci` y `make docs-check`
en verde.

## Bloque F — lo que encontró la revisión del cambio (2026-12-22)

- [x] **GM20** `previous_comments` y `learnings`: el material ajeno va en `material`,
      antes de la guía; la guía sigue siendo lo último.
- [x] **GM21** Lo del PR son datos: párrafo al final del contrato, y las etiquetas
      se recortan antes de pegar lo del PR (`_fill`). Una línea `<persona>` en el
      cuerpo del PR tumbaba el ensamblado. Gold set regrabado.
- [x] **GM22** `run_tool_loop` devuelve lo prepagado si falla antes del primer
      turno.

**Checkpoint F.** `make ci` en verde y el gold set sin pérdida de recall ni
descartes.
