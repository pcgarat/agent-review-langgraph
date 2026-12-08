Última modificación: 2026-12-07 | Creado: 2026-12-07

# Todo: herramientas de lectura git

[Spec](spec.md) · [Plan](plan.md)

## Bloque 1: el runner

- [ ] **HG1** `ReadWorkspace`: `blame` de un rango, `log` entre el merge-base y `HEAD`, y `show` solo de un sha de ese rango. Argv cerrado, denegación y tope de líneas
- [ ] **HG2** Una línea `boundary` o del merge-base sale como «anterior a este cambio», sin autor ni fecha. Sin merge-base, las tres responden que no hay base
- [ ] **HG3** `GET /workspaces/{id}/blame`, `/log` y `/commit`

Checkpoint: el test con un repositorio git local pasa. Un sha de fuera no devuelve el commit y una ruta denegada no se lee.

## Bloque 2: el puerto

- [ ] **HG4** Capacidades `git.blame`, `git.log` y `git.show`. Solo el lector del runner las anuncia
- [ ] **HG5** El adaptador HTTP las pide a los tres endpoints. El lector de VCS y el fixture no las tienen
- [ ] **HG6** `CachingReader` cachea las tres con el dial `review_tools_io_cache`

Checkpoint: un segundo `blame` del mismo rango no llama al runner.

## Bloque 3: el bucle

- [ ] **HG7** El bucle despacha las tres, suma `tool_calls` y `bytes_served`, y sirve el texto dentro de `<tool_result>`
- [ ] **HG8** El protocolo las nombra solo si el lector las tiene, y dice que `list_dir` con `glob` y `depth` equivale a `Glob`

Checkpoint: sin runner, el protocolo no las nombra. `pytest` del bucle en verde.

## Bloque 4: documentos

- [ ] **HG9** `docs/arquitectura.md` (puerto de contexto y runner) y `docs/operacion.md` §5 (los tres endpoints)
- [ ] **HG10** Spec `implementada`, índice y `docs/arquitectura.md` §6

Checkpoint: `make ci` y `make docs-check` en verde.
