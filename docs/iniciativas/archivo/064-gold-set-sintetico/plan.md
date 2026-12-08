Última modificación: 2026-12-08 | Creado: 2026-12-08

# Plan: gold set sintético

## Overview

Sustituir el caso del PR #3 por cinco casos escritos para la medida. El
oráculo queda en las etiquetas. No se graba nada en este corte.

## Decisiones de implementación

- Los árboles se escriben a mano. `tests/eval/goldset.py` solo regenera el
  diff y define las bandas. No hay un generador versionado: el código del
  caso es la fuente.
- `Label.difficulty` y `Case.size` viajan en el harness con valor vacío en
  los casos de juguete del matcher, para no romperlos.
- `scripts/eval.py` recorre `tests/eval/gold` si no se pasa `--case`. Sin
  `recorded.json`, imprime el oráculo.

## Orden y dependencias

1. Casos, diff y etiquetas.
2. Test del oráculo y del comportamiento.
3. Quitar `tests/eval/pr_3/` y apuntar la CLI, los documentos vivos y la 059
   al corpus nuevo.

## Checkpoints

- **C1.** Los cinco casos cargan, el diff coincide con los árboles y el
  `head` hace lo que dice la etiqueta.
- **C2.** `make docs-check` y el eval sin grabación salen bien. No queda
  `pr_3` en el árbol de tests.

## Riesgos

El de la spec: una trampa que en realidad falla. Lo cubre el test de
comportamiento, no una lectura del diff.
