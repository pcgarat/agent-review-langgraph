Última modificación: 2026-12-08 | Creado: 2026-12-08

# Todo: gold set sintético

## Bloque 1: corpus

- [x] **G1** Cinco casos en `tests/eval/gold/` con bandas S, M y L, las cuatro dificultades en defectos y en trampas, y el diff regenerable

Checkpoint C1: `test_eval_goldset` en verde.

## Bloque 2: quitar la medida vieja

- [x] **G2** Borrar `tests/eval/pr_3/` y `test_eval_pr_3.py`. `make eval` sin grabación imprime el oráculo y no un recall
- [x] **G3** ADR-0064, `CONTEXT.md`, `docs/desarrollo.md` y el CP21 de la 059 apuntan al corpus nuevo

Checkpoint C2: `make docs-check` en verde.
