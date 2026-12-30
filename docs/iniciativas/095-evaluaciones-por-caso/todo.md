Última modificación: 2026-12-31 | Creado: 2026-12-28

# Tareas — Evaluaciones por caso y por medición (095)

> Lista de la [spec](spec.md) y el [plan](plan.md). Marcar `[x]` en el commit que
> cierra cada tarea, con los documentos vivos que toque.

Antes de empezar, la [093](../archivo/093-grabacion-oficial-medible/todo.md) tiene que estar en
`main`. VC1 y VC4 no dependen de ella.

## Bloque A — los datos (corte 1)

- [ ] **VC1** Cada caso de una medición guarda la huella de la grabación que leyó o dejó.
      Migración y columna en `eval_run_cases`. Tests: con la oficial, con una provisional,
      al grabar, y vacía con el modelo real y en las de antes (D15).
- [ ] **VC2** `GET /api/goldset/{case}`: anotaciones, grabaciones por serie, provisionales
      comparadas y mediciones del caso. Tests: oficial caducada, sin medición, un caso que
      no existe (`404`) y Postgres parado (D4, D5).
- [ ] **VC3** `GET /api/goldset` añade la última medición válida y las provisionales sin
      decidir. Tests de la regla de D8, también sin fecha de la oficial (D1, D8).
- [ ] **VC4** `GET /api/eval/jobs`: los trabajos en cola y corriendo. Tests con la cola en
      memoria y con la de Redis (D12).

**Checkpoint A.** La página de un caso sale entera de la API, y sin Postgres, con lo que
hay en los ficheros.

## Bloque B — las pantallas (corte 1)

- [ ] **VC5** `MeasureDrawer`: el formulario sale de `GoldsetCard` y recibe los casos ya
      elegidos. Sin «Entero o por grupos» ni elegir provisional; lo poco usado, en
      «Avanzado» (D9, D10).
- [ ] **VC6** `CaseCard` con «Cómo va» y «Mediciones de este caso» (D4).
- [ ] **VC7** «Grabaciones» en `CaseCard`: las tres series y la provisional desplegada, con
      su comparación, su diferencia, **Medir** y **Hacerla oficial** (D3–D5).
- [ ] **VC8** El menú con las listas Casos y Mediciones, que recuerda la última, y el panel
      de caso que la sigue, con «Abrir aparte» (D1, D2).
- [ ] **VC9** En el menú, la medición en marcha, que sobrevive a recargar y actualiza las
      listas al acabar, y el aviso de subir la rama (D12, D13).
- [ ] **VC10** Se retiran `goldset` y `candidate`; sus enlaces abren el caso. «Reviews
      completas» queda como enlace a Lanzar. Test de una disposición guardada con los
      paneles viejos (D3, D11).
- [ ] **VC11** La ayuda (pantallas, guías que nombran botones y glosario), `CONTEXT.md`,
      `docs/operacion.md` §5, `docs/arquitectura.md` y la skill `goldset`.
- [ ] **VC12** Comprobarlo en el escritorio real: decidir una provisional, recargar con una
      medición en marcha, teclado, claro y oscuro, 1280×720, y Postgres parado.

**Checkpoint B.** Una provisional se compara y se hace oficial sin salir de su caso, y
`make ci` está en verde.

## Bloque C — decidir en bloque (corte 2)

- [ ] **VC13** Hacer oficiales varias en `eval_jobs`: se comprueban todas antes de escribir
      y se restauran los ficheros si algo falla. Tests: una inválida, dos de la misma serie
      y caso, y un fallo al escribir o al marcar (D7).
- [ ] **VC14** `gold_git` y `POST /gold/commit` aceptan varias rutas en un commit, con la
      misma lista blanca. Tests: una ruta de fuera rechaza el grupo entero (D7).
- [ ] **VC15** `POST /api/eval/candidates/promote`, con `confirm` y el motivo de cada una
      que no valga. ADR nuevo que enmienda el 0082 (D7).
- [ ] **VC16** En la medición de «Grabar de nuevo», la tabla de oficial y provisional con
      **Hacer oficiales las seleccionadas**, sin ninguna marcada, y en el menú, el aviso de
      las que faltan por decidir (D6, D8).
- [ ] **VC17** La ayuda y los documentos vivos, y comprobarlo en el escritorio real.

**Checkpoint C.** Siete entran con un commit; con una rota, ninguna, y se lee cuál.

## Bloque D — el historial (corte 3)

- [ ] **VC18** `stack-status` da los commits de una grabación con la huella de cada versión:
      misma lista blanca, solo lectura y con tope (D14).
- [ ] **VC19** `GET /api/goldset/{case}/history`: cruza esos commits con la provisional de
      la que salió cada una y con su medición. Sin huella guardada, «sin nota» (D14, D15).
- [ ] **VC20** «Oficiales anteriores», plegadas en cada serie; la ayuda, los documentos
      vivos y la comprobación en el escritorio real.

**Checkpoint D.** Se cumplen los «Criterios de hecho» de la spec y `make ci` está en verde.
