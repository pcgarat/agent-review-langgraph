Última modificación: 2026-12-31 | Creado: 2026-12-28

# Tareas — Avisar cuando hay que sustituir una grabación oficial (094)

> Lista de la [spec](spec.md) y el [plan](plan.md). Marcar `[x]` en el commit que
> cierra cada tarea, con los documentos vivos que toque.

## Bloque A — la grabación guarda el modelo

No depende de la 093.

- [ ] **GV1** `Recording` lee y escribe `models`. Tests: sin la clave, los bytes de las
      oficiales de hoy no cambian; con ella, las huellas y la reproducción son las mismas
      (D1).
- [ ] **GV2** `_keep_recording()` la rellena con los roles que hicieron alguna llamada.
      Tests con `grafo`, `completa` y `correctness`, en fichero y en candidata (D1).

**Checkpoint A.** Una grabación nueva lleva `models` y las de hoy siguen intactas.

## Bloque B — el estado, la consola y el CI

Necesita OM1 y OM2 de la [093](../archivo/093-grabacion-oficial-medible/todo.md).

- [ ] **GV3** Función en `eval_jobs` con los cuatro estados, su motivo y los modelos que
      difieren. Tests: cada estado, los dos motivos a la vez, un rol que no está en la
      grabación y un modelo publicado que no cuenta (D2, D4–D6).
- [ ] **GV4** El modelo de una grabación sin `models` sale de la candidata con el mismo
      contenido. Tests: la hay, no la hay y Postgres no responde (D3).
- [ ] **GV5** `scripts/eval.py oficiales` y `make eval-oficiales`: una línea por grabación,
      sin `recorded_referencia.json`. Sale `2` solo con alguna en `sustituir`.
- [ ] **GV6** Paso del CI con esa orden: cada `conviene` deja una anotación en el PR y no
      falla (D10).

**Checkpoint B.** Cambiar un modelo avisa, cambiar una guía sale `2`, y ninguna de las dos
cosas llama al modelo ni guarda una corrida.

## Bloque C — el escritorio

Necesita OM4 de la 093.

- [ ] **GV7** `GET /api/goldset/recordings/status`, con la caché en memoria y
      `code_matches`. Tests: contrato, sin sesión, sin Postgres y que la segunda petición
      no reproduce nada (D7, D11).
- [ ] **GV8** Casos de prueba: la etiqueta de cada grabación con su motivo, y el aviso con
      cuántas hay que sustituir y cuántas conviene. La lista no espera a los estados. Tests
      del escritorio (D7, D8).
- [ ] **GV9** «Grabar de nuevo» desde el aviso rellena el formulario; para la completa, la
      orden de consola lista para copiar. Test de que nada se lanza sin confirmar (D9).

**Checkpoint C.** Comprobado en el escritorio real, con `web` al día y con `web` atrasado.

## Bloque D — documentación y cierre

- [ ] **GV10** Ayuda de Evaluaciones: los estados en el glosario, «Cuándo grabar» y
      «Problemas», y quitar que un cambio de modelo no avisa. `CONTEXT.md` con los términos
      nuevos.
- [ ] **GV11** `docs/operacion.md` (la orden y el endpoint), `docs/desarrollo.md` (tests y
      formato de la grabación), un ADR con D2 y D10, y quitar la D47 de
      `docs/arquitectura.md`.

**Checkpoint D.** Se cumplen los «Criterios de hecho» de la spec y `make ci` está en verde.
