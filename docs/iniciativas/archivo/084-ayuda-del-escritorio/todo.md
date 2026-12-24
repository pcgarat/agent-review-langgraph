Última modificación: 2026-12-24 | Creado: 2026-12-24

# Todo: la ayuda del escritorio, empezando por Evaluaciones

Spec: [spec.md](spec.md). Plan: [plan.md](plan.md).

## Bloque A — API y estructura

- [x] **AY1** `src/agent_review/help/` con la portada y el índice de Evaluaciones.
- [x] **AY2** `web/help_api.py`: `GET /api/help`, `/api/help/{seccion}/{pagina}` y
  `/api/help/{seccion}/terminos`, con sesión y nombres validados contra el índice.
- [x] **AY3** Tests de la API: índice, página, términos, `404`, nombre no válido,
  sin sesión.
- [x] **AY4** Excepción `src/agent_review/help/**` en la regla `documentacion` y en
  `scripts/check_docs.py`.

Checkpoint A: tests de la API en verde y `make docs-check` acepta la ayuda.

## Bloque B — Contenido de Evaluaciones

- [x] **AY5** Glosario de Evaluaciones, con `{#id}` estable por término.
- [x] **AY6** Las cuatro pantallas: corridas, corrida, gold set y candidata.
- [x] **AY7** Las diez guías paso a paso.
- [x] **AY8** Test: cada enlace interno y cada ancla de la ayuda existen.

Checkpoint B: todas las páginas cargan y no hay enlaces rotos.

## Bloque C — Panel, botón y F1

- [x] **AY9** Panel `help` en el registro de Dockview: árbol de la sección,
  selector de sección, migas, índice de página, anterior y siguiente, ver
  también, atrás y adelante.
- [x] **AY10** Pintado del markdown con `react-markdown` y `remark-gfm` sobre antd,
  con avisos `[!TIP]`, `[!NOTE]`, `[!WARNING]` y `[!TECH]`, y enlaces internos.
- [x] **AY11** Botón de ayuda en la barra de título, a la izquierda de «Ver», y
  `F1`; abre la página del panel activo.
- [x] **AY12** Tests del panel: contexto por panel activo, navegación y anclas.

Checkpoint C: el botón abre la página de cada pantalla de Evaluaciones.

## Bloque D — Tooltips

- [x] **AY13** Componente `HelpTip` con la definición corta y «Más en el glosario».
- [x] **AY14** Tooltips en la lista de corridas, la ficha de la corrida y
  «Comparar con…».
- [x] **AY15** Tooltips en el gold set, el progreso del trabajo y la candidata.
- [x] **AY16** Test: cada `id` de un `HelpTip` existe en el glosario.

Checkpoint D: todos los elementos de la spec llevan tooltip.

## Bloque E — Documentación y cierre

- [x] **AY17** `docs/operacion.md` §5 (endpoints), `docs/desarrollo.md` §3 (dar
  ayuda a una sección) y §2 (tests), y la fila nueva en
  `documentacion-mantenimiento`.
- [x] **AY18** `make ci` en verde; spec `implementada` e índice al día.
