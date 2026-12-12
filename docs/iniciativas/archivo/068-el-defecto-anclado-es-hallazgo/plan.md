Última modificación: 2026-12-12 | Creado: 2026-12-12

# Plan

## Overview

La regla de admisión vive en la cola y en el parche A3 de
`prompt_assembly.py`. Los tests fijan las dos redacciones. Los documentos
vivos dejan de decir que el *replay* del 2026-12-11 sigue siendo la medida.
La regrabación espera credencial.

## Decisiones de implementación

- No se toca `image/claude/skills/**`. El parche sustituye el tramo; el
  fichero de la skill se queda.
- No se borra `recorded.json`. El aborto por *fingerprint* es la señal de que
  esa respuesta ya no mide este prompt
  ([ADR-0017](../../../adr/0017-replay-determinista-con-fingerprint.md)).
- `l-nomina` sigue sin grabación. Esta iniciativa no la crea.

## Orden y dependencias

1. ADR y spec.
2. Cola, presupuesto y test.
3. `CONTEXT.md`, `arquitectura.md`, `desarrollo.md` y el índice.
4. `make eval RECORD=1` cuando haya `LLM_API_KEY`, y etiquetar lo que salga
   sin etiqueta.

## Checkpoints

- **C1.** El sistema dice la regla y el *replay* viejo aborta.
- **C2.** Hay grabación nueva de los cinco casos y el informe dice si los dos
  defectos entraron.

## Riesgos

El de la spec: una grabación que obedezca de más y publique una trampa. Se
mira antes de sustituir el *baseline*, no después.
