Última modificación: 2026-12-24 | Creado: 2026-12-24

# Todo: Evaluaciones en claro

Spec: [spec.md](spec.md). Plan: [plan.md](plan.md).

## Bloque A — API: los casos de cada medición

- [ ] **EC1** `Run.summary()` con `cases` (distintos y ordenados), de las celdas
  en memoria y de una segunda consulta agregada en Postgres.
- [ ] **EC2** Tests de `list_runs()` y de `GET /api/eval-runs` con `cases`, también
  para una medición sin celdas.

Checkpoint A: `GET /api/eval-runs` trae `cases`; tests en verde.

## Bloque B — Escritorio: vocabulario y nombre de cada medición

- [ ] **EC3** `evalTerms.ts` con `{ label, term }` por código para resultados,
  modos, configuraciones, controles, motivos, dificultades y estados del trabajo.
- [ ] **EC4** `runLabel.ts` (qué se hizo, alcance, fecha y hora local) con tests.
- [ ] **EC5** La lista (`EvalNav.tsx`) en dos renglones, con el resultado en color
  y el id y los casos en el tooltip.
- [ ] **EC6** La ficha (`EvalCard.tsx`): cabecera, columnas, etiquetas, avisos y
  «Comparar con…» con los nombres nuevos y la hora local.
- [ ] **EC7** El panel de casos (`GoldsetCard.tsx`, `goldset.ts`), la candidata
  (`CandidateCard.tsx`) y el trabajo en marcha (`JobProgress.tsx`).
- [ ] **EC8** El título de la pestaña de una medición (`evalTabs.ts`) y la de
  «Casos de referencia».
- [ ] **EC9** Lanzar (`LaunchCard.tsx`) y el estado del stack (`config/servers.ts`)
  dicen «casos de referencia».
- [ ] **EC10** Test: ninguna pantalla de Evaluaciones enseña un código de D2 en
  lugar de su nombre.

Checkpoint B: tests del escritorio en verde y la lista distingue cada medición.

## Bloque C — La ayuda con los nombres nuevos

- [ ] **EC11** Glosario con los nombres de D2, anclas nuevas y el código en
  «Para profundizar».
- [ ] **EC12** Las cuatro pantallas y su nombre de página (`pantalla-mediciones`,
  `pantalla-medicion`, `pantalla-casos-de-referencia`).
- [ ] **EC13** Las diez guías, la portada de Evaluaciones y la de la ayuda, con
  los nombres de página que lo pidan.
- [ ] **EC14** `HelpTip` y `evalTerms.ts` apuntan a las anclas nuevas;
  `test_help_content` en verde.

Checkpoint C: ninguna página dice un término viejo fuera de «Para profundizar».

## Bloque D — Dominio y documentos vivos

- [ ] **EC15** `CONTEXT.md`: la sección de evaluación con los nombres nuevos y el
  código entre paréntesis.
- [ ] **EC16** `docs/operacion.md` §5 (el campo `cases`) y `docs/desarrollo.md` §2
  (los tests nuevos).

Checkpoint D: `make docs-check` en verde.

## Bloque E — Cierre

- [ ] **EC17** `make ci` en verde y la lista real comprobada en el escritorio.
- [ ] **EC18** Spec `implementada`, índice y `docs/arquitectura.md` §6 al día.

Checkpoint E: la iniciativa se puede archivar tras el merge.
