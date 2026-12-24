Última modificación: 2026-12-24 | Creado: 2026-12-23

# Tareas — El gold set se maneja entero desde el escritorio (083)

> Lista de la [spec](spec.md) y el [plan](plan.md). Marcar `[x]` en el commit que
> cierra cada tarea.

## Bloque A — núcleo compartido

- [x] **GE1** `EvalRequest` y `run_eval()` en `src/agent_review/eval_jobs.py`;
      `scripts/eval.py` construye la petición para `report`, `record`, `live` y
      `banco`, sin cambiar su salida ni su código de salida.
- [x] **GE2** Test de paridad: la misma petición por la consola y por un trabajo
      guarda la misma corrida, salvo `origin`.
- [x] **GE3** Migración 27 `eval_recordings`; grabar desde un trabajo deja una
      candidata; `Recording` desde un diccionario; la configuración de la corrida
      dice `recording` (`versionada` o `candidata:<id>`).
- [x] **GE4** `make eval-promover CANDIDATA=<id>` escribe la candidata en su caso
      y marca `promoted_at`. Se niega si la huella del caso no casa.
- [x] **GE5** Estimación de llamadas sin modelo (casos × lotes, más verificador),
      con «al menos» cuando hay herramientas.

**Checkpoint A.** `make eval`, `make eval RECORD=1` y `make eval-banco` dan la
misma salida que antes; paridad en verde; una candidata sirve para un *replay* y
se promueve con `make`.

## Bloque B — cola y proceso propios

- [x] **GE6** Cola `reviews:evals` y `reviews:evals:dead` (Redis y memoria), con
      el patrón de `reviews:fixes`.
- [x] **GE7** Servicio `eval-worker` en el compose: consume la cola de uno en
      uno, publica el avance en `reviews:evals:progress:<job>`, cierra la
      corrida, manda a la DLQ con motivo y cierra como `invalida` una corrida
      que quedó abierta al arrancar.
- [x] **GE8** `./tests/eval` montado en solo lectura en `web`, `worker` y
      `eval-worker` en el compose local.

**Checkpoint B.** Un trabajo encolado a mano deja su corrida; un fallo va a la
DLQ; un caso nuevo aparece sin reconstruir la imagen.

## Bloque C — API

- [x] **GE9** `GET /api/goldset` con las grabaciones versionadas (y si su huella
      casa) y las candidatas de cada caso.
- [x] **GE10** `POST /api/eval/jobs` (`409` con la estimación si gasta y no trae
      `confirm`) y `GET /api/eval/jobs/{id}` con el avance.
- [x] **GE11** `GET /api/eval/candidates/{id}` con su diferencia frente a la
      versionada.
- [x] **GE12** `GET /api/eval-runs/{id}/compare/{other}` celda a celda con
      `compare()`; `POST /api/goldset/launch` pide `confirm` como GE10.

**Checkpoint C.** Tests de cada respuesta; una medida que gasta no se encola sin
`confirm`.

## Bloque D — escritorio

- [x] **GE13** Panel «Gold set»: casos, grabaciones y candidatas.
- [x] **GE14** Formulario con «Medir» y «Lanzar como reviews»: diálogo de
      confirmación con la estimación, avance caso por caso y apertura de la
      corrida.
- [x] **GE15** Vista de una candidata: diferencia, «Usar en *replay*» y la orden
      para promoverla.
- [x] **GE16** `EvalCard`: compuertas con su veredicto y «Comparar con…» otra
      corrida.

**Checkpoint D.** Cada fila de la tabla de la spec se hace desde el escritorio;
`make escritorio-check` en verde.

## Bloque E — documentación

- [x] **GE17** ADR nuevo «El gold set se opera desde el escritorio»; ADR-0064
      anota en su estado que el punto 4 lo enmienda ese ADR.
- [x] **GE18** Documentos vivos: `docs/operacion.md` §1 (`eval-worker`, montaje)
      y §5 (endpoints, `make eval-promover`), `docs/arquitectura.md` §3 y §5
      (cola, claves, `eval_recordings`), `docs/desarrollo.md` §2 (paridad),
      `CONTEXT.md` (grabación candidata, trabajo de evaluación, «Medir» frente a
      «Lanzar como reviews») y la skill `goldset`.

**Checkpoint E.** `make ci` y `make docs-check` en verde.

## Comprobación en real

- [x] **GE19** Con el compose local: *replay* de todos los casos desde el
      escritorio sin llamar al proveedor y con la misma corrida que `make eval`;
      regrabar un caso pide confirmación y deja una candidata; un *replay* con
      ella; `make eval-promover` y `git diff` del caso. Si sale bien, la spec
      pasa a `implementada`. *Hecho el 2026-12-24:* el *replay* de los siete
      casos (`ev-e0462033`) da en las seis celdas con grabación los mismos
      `matched`, `missing`, `counts`, métricas y compuertas que `make eval`, y
      `l-nomina` sale sin grabación en los dos. Regrabar `s-reembolso` sin
      `confirm` da `409` («al menos 1 llamada») y no encola; con él, una llamada
      y la candidata `gr-c519c0f9`, sin tocar el caso. El *replay* con ella
      (`ev-a00818e2`) lo dice, y la guardia sigue tomando `ev-e0462033`.
      `make eval-promover` escribió el caso a nombre del usuario, `make eval` lo
      reproduce, una segunda promoción sale 2, y el cambio se revirtió. Paneles
      vistos en claro y oscuro.
