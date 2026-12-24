Última modificación: 2026-12-24 | Creado: 2026-12-23

# Plan — El gold set se maneja entero desde el escritorio (083)

> Plan de la [spec](spec.md), aprobada el 2026-12-23. Dieciocho tareas en cinco
> bloques y una comprobación en real.

## Overview

Primero se saca el núcleo de `scripts/eval.py` a una función que recibe una
petición tipada y guarda la corrida. Después esa función corre en un proceso
propio que lee una cola propia, la API la expone y el escritorio la usa. Al
revés, el escritorio tendría que imitar la consola y los dos caminos se
separarían desde el primer día.

```mermaid
flowchart LR
  CLI["make eval / eval-banco"] --> REQ["EvalRequest"]
  UI["Escritorio: Medir"] --> API["web: POST /api/eval/jobs"]
  API --> Q[("reviews:evals")]
  Q --> EW["eval-worker"]
  EW --> REQ
  REQ --> RUN["run_eval()"]
  RUN --> PG[("eval_runs, eval_recordings")]
  UI2["Escritorio: Lanzar como reviews"] --> L["POST /api/goldset/launch (de hoy)"]
```

## Decisiones de implementación

1. **El núcleo vive en `src/agent_review/eval_jobs.py`.** `EvalRequest` (modo,
   casos, herramientas, verificador, banco, grabación) y `run_eval()`.
   `harness` y `banco` siguen en `tests/eval/` y se cargan como hoy hace
   `eval_score._modules()`. No se mueven: el gold set y su matcher siguen siendo
   código de medida.
2. **`scripts/eval.py` solo traduce argumentos.** Las variables de `make eval` no
   cambian, ni su salida por consola ni su código de salida con `STRICT=1`. Lo
   que cambia es que la consola construye un `EvalRequest`. *Enmienda
   2026-12-23, al implementar GE1 y GE3:* `LIVE=1` y `RECORD=1` también guardan
   su corrida (`mode` `live`), porque el escritorio enseña el resultado desde la
   corrida; la consola gana una línea `corrida ev-…` en stderr. La guardia no las
   toma como base.
3. **Grabar desde la consola sigue escribiendo el fichero; desde un trabajo,
   una candidata.** El destino es un campo de la petición (`sink`), no una rama
   por origen dentro del harness.
4. **Candidatas en una tabla nueva** (`eval_recordings`, migración 27): caso,
   nombre de la grabación, configuración, modelo, fecha, corrida que la produjo,
   contenido (`jsonb`) y `promoted_at`. `Recording` gana un constructor desde
   un diccionario para que el *replay* lea de la base sin tocar disco. La
   configuración de la corrida guarda `recording` (`versionada` o
   `candidata:<id>`).
5. **Cola y proceso propios, como los arreglos.** `reviews:evals` y
   `reviews:evals:dead` siguen el patrón de `reviews:fixes` y su servicio
   `fix-worker`: un servicio `eval-worker` de la misma imagen, con solo las
   variables que lee. Corre un trabajo a la vez. El avance por caso va a
   `reviews:evals:progress:<job>` con TTL, y no es verdad: la verdad es la
   corrida.
6. **La estimación de gasto no llama al modelo.** Casos por lotes planificados
   (la misma cuenta que `banco.planned_groups` y `prioritize_diff`), más las
   llamadas del verificador si está encendido. Es una cota, y el diálogo lo dice.
7. **La confirmación la exige la API, no solo el botón.** `POST /api/eval/jobs`
   y `POST /api/goldset/launch` responden `409` con la estimación si la petición
   gasta y no trae `confirm: true`. Un *replay* no la necesita.
8. **Comparar corridas es celda a celda** con `compare()` sobre los informes
   guardados. No hay baseline en fichero (`expected_report.json` ya no existe):
   `EVAL_COMPARE` sigue en la consola y el escritorio compara contra otra corrida.
9. **El montaje de D6 va en `web`, `worker` y `eval-worker`**, en solo lectura.
   `goldset_root()` ya encuentra `tests/eval` en `/app/tests/eval`.
10. **El escritorio usa Dockview y antd** (skill `web-ui-dockview-antd`), con los
    paneles nuevos junto a `EvalNav` y `EvalCard` en `panels/desk/`.

## Orden y dependencias

1. **Bloque A — núcleo.** GE1 → GE2; GE3 → GE4; GE5 suelta. Sin A no hay nada
   que encolar.
2. **Bloque B — cola y proceso.** GE6 → GE7. GE8 suelta.
3. **Bloque C — API.** Necesita A y B. GE9–GE12 en cualquier orden.
4. **Bloque D — escritorio.** Necesita C. GE13 y GE16 primero; GE14 y GE15
   después.
5. **Bloque E — documentación.** GE17 en cuanto A esté hecho (el ADR describe la
   decisión, no la pantalla); GE18 al final.
6. **Comprobación en real.** GE19, con todo lo anterior desplegado en local.

## Checkpoints

- **A.** `make eval`, `make eval RECORD=1 --case …` y `make eval-banco` dan la
  misma salida que antes. El test de paridad pasa. Una candidata se puede usar en
  un *replay* desde un test y `make eval-promover` la escribe en su caso.
- **B.** Un `EvalRequest` encolado a mano lo ejecuta `eval-worker` y deja su
  corrida; un fallo acaba en `reviews:evals:dead` con el motivo. Con el compose
  local, un caso nuevo aparece en `/api/goldset` sin reconstruir la imagen.
- **C.** La API rechaza con `409` una medida que gasta sin `confirm`. Las
  respuestas tienen tests.
- **D.** Desde el escritorio se puede hacer cada fila de la tabla de la spec.
  `make escritorio-check` en verde.
- **E.** `make ci` y `make docs-check` en verde.

## Riesgos

- **Importar `tests/eval` desde `src`.** Ya pasa en `eval_score`. Si el gold set
  no está en la imagen ni montado, `run_eval()` tiene que fallar con un motivo
  claro, no con un `ImportError`.
- **Un trabajo largo y un despliegue.** Si `eval-worker` se reinicia a mitad, la
  corrida queda abierta. Se cierra como `invalida` al arrancar, igual que el
  worker cierra una celda en la DLQ. *Enmienda 2026-12-23, al implementar GE7:*
  `run_eval` abre y cierra la corrida al final, así que no queda ninguna
  abierta. El riesgo real era otro: reentregar el trabajo volvería a gastar sin
  confirmar. Al arrancar, lo que quedó en procesamiento va a la DLQ con el
  motivo y su estado pasa a `fallido`; no se repite solo.
- **La estimación se queda corta también sin herramientas.** *Añadido
  2026-12-23, al implementar GE5:* un lote que el modelo no cierra se parte en
  dos (`l-despensa`: 3 lotes estimados, 4 llamadas grabadas). La estimación es
  siempre «al menos» cuando gasta.
- **La estimación se queda corta.** Con herramientas, el número de llamadas
  depende del modelo. El diálogo dice «al menos» cuando no hay cota superior.
- **El montaje en local tapa la imagen.** Un caso con un formato nuevo puede
  romper un `eval-worker` con código viejo. Se ve en `GET /api/goldset` como
  caso que no carga, no como un fallo del proceso.
