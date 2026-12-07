Última modificación: 2026-12-07 | Creado: 2026-12-06

# Todo: cada lente recorre el cambio entero

## Bloque 1: la lente viaja

- [x] **LN1** Lente de fábrica sin salida anticipada en `reviewer_prompts`
- [x] **LN2** Clave `lens` en las personas de `node_prompts`; `persona` sale de ellas
- [x] **LN3** `LlmReviewer` monta `system + lente`; el worker le pasa la lente
- [x] **LN4** Migración `0015`: lente fuera de `instructions` y `fixer_window_lines`
- [x] **LN5** `arch.md` sale de la fábrica de la ficha

Checkpoint: tests de `node_prompts` y de migraciones en verde.

## Bloque 2: la puerta

- [x] **LN6** `gate.py` con la tabla de D2 y `scope.surfaces` en el perfil
- [x] **LN7** `scope` escribe `admitted_personas` y `declined_personas`; `dispatch` solo manda a las admitidas
- [x] **LN8** Tope blando por persona con las admitidas

Checkpoint: `pytest` en verde.

## Bloque 3: verificador y corrector

- [x] **LN9** `finding_readings`: el revisor las calcula y el merge las une
- [x] **LN10** Gancho `accept_final` en `run_tool_loop`
- [x] **LN11** El verificador recibe `served` y `unread_cited`, rechaza el `confirmed` sin leer y cierra ante una ruta que no existe
- [x] **LN12** Ventana numerada del corrector y dial `fixer_window_lines`

Checkpoint: `pytest` en verde.

## Bloque 4: lo que se ve

- [x] **LN13** Resumen publicado y Log del panel con las personas que entraron y las que no
- [x] **LN14** Escritorio: ficha «Lente», ayuda con el markdown de solo lectura y `fixer_window_lines`

Checkpoint: tests del escritorio en verde.

## Bloque 5: cierre

- [x] **LN15** ADR que sustituye a ADR-0050 en las personas; enmienda de 044
- [x] **LN16** `CONTEXT.md`, `docs/arquitectura.md`, `docs/operacion.md`, `docs/desarrollo.md`, `fixer.md`, `verifier.md` y la regla de documentación
- [x] **LN17** Spec `implementada` e índice al día
- [x] **LN18** *(humana)* Desplegar parando `web` y `worker` antes de migrar, y ver una review con dos personas condicionales encendidas

Checkpoint: `make ci` y `make docs-check` en verde.
