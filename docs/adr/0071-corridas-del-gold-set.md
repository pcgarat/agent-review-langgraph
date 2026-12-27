# ADR-0071 — Una medición del gold set es una corrida

- **Estado:** Aceptado
- **Fecha:** 2026-12-12
- **Corrección:** 2026-12-12. La poda de las 100 no borra una corrida que sigue abierta.

## Contexto

`make eval` y `make eval-banco` imprimen el informe y no lo guardan. El
lanzamiento del escritorio abre una ficha por caso y no lo puntúa
([ADR-0064](0064-goldset-en-el-escritorio.md)). El hilo del checkpointer se
poda. Quien cambia el grafo no puede reabrir la foto con la que se midió, ni
la causa de cada etiqueta, ni una conclusión que se pueda comparar con la
anterior.

El matcher ya existe y puntúa `merged`, antes de `policy`. Meterlo en un nodo
pondría las etiquetas en el prompt que se mide.

## Decisión

1. **La unidad es la corrida.** Vive en Postgres (`eval_runs`,
   `eval_run_cases`, migración 23), no en el checkpointer y no en `var/`. El
   worker monta `var/` solo para lectura y `web` no lo monta. Se conservan las
   100 cerradas más recientes. Una corrida abierta no entra en esa poda. Borrar
   una corrida no borra los hilos.
2. **Tres comandos, un registro.** `make eval` y `make eval-banco` guardan si
   la base responde; si no, el código de salida no cambia. El lanzamiento del
   escritorio abre siempre una corrida `muestra` y cada job lleva
   `eval_run_id`. El worker cierra la celda cuando el hilo termina o el job
   cae en la DLQ. Una pausa no se puntúa.
3. **La foto es la del proceso que midió.** Hash de los `.py` de
   `agent_review`, hash de la guía, documento de configuración, `graph_shape`
   y el primer tramo de diales. En una muestra se congelan al cerrar la
   primera celda, con los diales con los que el worker montó ese job. El
   commit de git se guarda solo si el proceso ve un repositorio.
4. **La conclusión es calculada.** `eval` es `base`, `compuertas` o
   `invalida`. `banco` se queda con el peor veredicto de `compare()` frente a
   la fábrica. `launch` es siempre `muestra`: una celda puede decir el
   veredicto contra la última guardia válida, y eso no regraba ni publica
   diales. Un caso sin grabación no arrastra la corrida a `invalida` si otra
   celda tiene informe.
5. **Cada etiqueta tiene una causa:** `invisible`, `lote`, `puerta`,
   `roster`, `ancla`, `revisor`, `trampa` o `acierto`. No se atribuye a
   `verify` ni a `policy`. El escritorio lista las corridas y, desde una
   celda, abre la ficha que ya existe.
   *Nota del 2026-12-24:* la
   [088](../iniciativas/archivo/088-evaluador-que-afina-el-grafo/spec.md) (AF9) suma
   `verificador`, `politica` y `cupo` para la etiqueta que `merged` casa y no
   se publica. El resto de esa medida (grabación completa, barrido y examen
   por nodo) está en [ADR-0081](0081-barrido-y-examen-del-grafo.md).

## Consecuencias

- Cada lanzamiento sigue gastando los tokens del motor `llm`. Puntuar no
  añade una llamada.
- `make eval` sin Postgres imprime una línea en la salida de error y sale
  como hasta ahora.
- ADR-0064 sigue vigente en el lanzamiento (motor `llm`, sin VCS del
  despliegue, techo `report`, ficha de review). Deja de ser verdad que ese
  clic no calcula el recall.

## Alternativas descartadas

- **Un fichero en `var/`.** El worker no puede escribirlo y `web` no lo ve.
  Varios casos que terminan a la vez se pisarían.
- **Redis, con el histórico de reviews.** Se poda con
  `checkpoint_retention_days` y un flush se lo lleva.
- **Puntuar dentro de `web`.** `web` no llama al modelo y no tiene el estado
  del grafo. El worker ya lo tiene al terminar.
- **Un segundo grafo en el panel.** La ficha ya pinta `graph_shape`.
