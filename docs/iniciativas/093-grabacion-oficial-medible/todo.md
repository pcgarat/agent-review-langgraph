Última modificación: 2026-12-30 | Creado: 2026-12-28

# Tareas — Solo se hace oficial una grabación que se puede medir (093)

> Lista de la [spec](spec.md) y el [plan](plan.md). Marcar `[x]` en el commit que
> cierra cada tarea, con los documentos vivos que toque.

Antes de empezar, la [092](../archivo/092-repetidos-no-son-falsos/todo.md) tiene que estar en
`main` (PR #143).

## Bloque A — el CI reproduce las oficiales

- [x] **OM1** Función en `eval_jobs` que dice si una grabación se puede medir en un
      directorio de caso, sin guardar corrida ni llamar al modelo. Tests: válida, con una
      huella cambiada, ilegible, y una que solo suspende una compuerta (D1, D2).
- [x] **OM2** Un test por cada `recorded*.json` del gold set, salvo
      `recorded_referencia.json`. Su fallo nombra el caso, el fichero y el motivo (D7, D9).

**Checkpoint A.** Las oficiales pasan y una rota puesta a mano hace fallar el CI.

## Bloque B — hacer oficial mide antes de escribir

- [x] **OM3** `promote()` se niega si la medida es inválida, antes de tocar el fichero.
      Tests por la API (`409`) y por `scripts/eval.py promover` (sale `2`), también con
      `--raiz` (D1).
- [x] **OM4** `GET /gold/code-digest` da la huella del código de la rama. La negativa
      dice que hay que hacer `make up` si `web` lleva otro (D3, D4).

**Checkpoint B.** Una rota no se escribe ni se commitea, y el motivo se lee.

## Bloque C — la ficha y el cierre

- [x] **OM5** `GET /api/eval/candidates/{id}` añade `measurable`, `measure_error`,
      `code_matches` y `official` (D5, D6).
- [x] **OM6** La ficha: etiqueta «no se puede medir» con el motivo y botón desactivado,
      aviso de más antigua y de otro código en el diálogo, y «fue oficial» (D4–D6, D8).
      Tests del escritorio.
- [x] **OM7** ADR nuevo que precisa el 0078 (D3); `docs/operacion.md` §5 y §7,
      `docs/arquitectura.md`, `docs/desarrollo.md`, `CONTEXT.md` y las páginas de ayuda
      de «Grabación provisional», «Problemas» y el glosario.
- [x] **OM8** Comprobarlo en el escritorio real con el contenido de `gr-7ffd8afa`, dado de
      alta como candidata nueva.
- [x] **OM9** Revisión del PR: la huella ve los prompts en markdown y tiene su propia
      ruta, la ficha avisa de `make up` si no se puede medir, y una grabación con
      verificador reproduce también sus llamadas. Tests de cada una (D1, D4, D5).

**Checkpoint C.** Se cumplen los «Criterios de hecho» de la spec y `make ci` está en verde.
