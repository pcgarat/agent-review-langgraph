Última modificación: 2026-12-24 | Creado: 2026-12-24

# Todo: Evaluaciones en claro

Spec: [spec.md](spec.md). Plan: [plan.md](plan.md).

## Bloque A — API: los casos de cada medición

- [x] **EC1** `Run.summary()` con `cases` (distintos y ordenados), de las celdas
  en memoria y de una segunda consulta agregada en Postgres.
- [x] **EC2** Tests de `list_runs()` y de `GET /api/eval-runs` con `cases`, también
  para una medición sin celdas.

Checkpoint A: `GET /api/eval-runs` trae `cases`; tests en verde.

## Bloque B — Escritorio: vocabulario y nombre de cada medición

- [x] **EC3** `evalTerms.ts` con `{ label, term }` por código para resultados,
  modos, configuraciones, controles, motivos, dificultades y estados del trabajo.
- [x] **EC4** `runLabel.ts` (qué se hizo, alcance, fecha y hora local) con tests.
- [x] **EC5** La lista (`EvalNav.tsx`) en dos renglones, con el resultado en color
  y el id y los casos en el tooltip.
- [x] **EC6** La ficha (`EvalCard.tsx`): cabecera, columnas, etiquetas, avisos y
  «Comparar con…» con los nombres nuevos y la hora local.
- [x] **EC7** El panel de casos (`GoldsetCard.tsx`, `goldset.ts`), la candidata
  (`CandidateCard.tsx`) y el trabajo en marcha (`JobProgress.tsx`).
- [x] **EC8** El título de la pestaña de una medición (`evalTabs.ts`) y la de
  «Casos de referencia».
- [x] **EC9** Lanzar (`LaunchCard.tsx`) y el estado del stack (`config/servers.ts`)
  dicen «casos de referencia».
- [x] **EC10** Test: ninguna pantalla de Evaluaciones enseña un código de D2 en
  lugar de su nombre.

Checkpoint B: tests del escritorio en verde y la lista distingue cada medición.

## Bloque C — La ayuda con los nombres nuevos

- [x] **EC11** Glosario con los nombres de D2, anclas nuevas y el código en
  «Para profundizar».
- [x] **EC12** Las cuatro pantallas y su nombre de página (`pantalla-mediciones`,
  `pantalla-medicion`, `pantalla-casos-de-referencia`).
- [x] **EC13** Las diez guías, la portada de Evaluaciones y la de la ayuda, con
  los nombres de página que lo pidan.
- [x] **EC14** `HelpTip` y `evalTerms.ts` apuntan a las anclas nuevas;
  `test_help_content` en verde.

Checkpoint C: ninguna página dice un término viejo fuera de «Para profundizar».

## Bloque D — Dominio y documentos vivos

- [x] **EC15** `CONTEXT.md`: la sección de evaluación con los nombres nuevos y el
  código entre paréntesis.
- [x] **EC16** `docs/operacion.md` §5 (el campo `cases`) y `docs/desarrollo.md` §2
  (los tests nuevos).

Checkpoint D: `make docs-check` en verde.

## Bloque E — Cierre

- [x] **EC17** `make ci` en verde y la lista real comprobada en el escritorio.
- [x] **EC18** Spec `implementada`, índice y `docs/arquitectura.md` §6 al día.

Checkpoint E: la iniciativa se puede archivar tras el merge.
