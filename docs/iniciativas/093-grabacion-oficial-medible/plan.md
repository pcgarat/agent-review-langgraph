Última modificación: 2026-12-30 | Creado: 2026-12-28

# Plan: solo se hace oficial una grabación que se puede medir

## Overview

Primero el test que reproduce las oficiales, que protege el repo desde el primer día.
Después, la medida dentro de `promote()`. Al final, la ficha del escritorio y la
documentación. Todo reproduce grabaciones: no hay llamadas al modelo. Las tareas están en
el [todo](todo.md); el porqué, en la [spec](spec.md).

## Decisiones de implementación

- **Una sola función dice si una grabación se puede medir.** Vive en `eval_jobs`, recibe
  el contenido, el nombre del fichero y el directorio del caso, y devuelve el motivo o
  nada. La usan `promote()`, la ficha y el test del CI.
- **No pasa por `run_eval()`.** Esa función guarda una corrida y busca el caso en el gold
  set, y aquí el directorio puede ser el de `--raiz`. Se llama a la reproducción de un
  caso con la salida descartada.
- **Inválida es lo que dice `measure_errors()`,** más un contenido que no se puede leer
  como grabación. Un código de salida `1` es una compuerta que salta y no cuenta (D2).
- **La comparación de código usa `measure_digest()`,** que suma a los `.py` los prompts en
  markdown (`personas/` y `references/`). `web` calcula el suyo y `stack-status`, el del
  repo. Viaja en `GET /gold/code-digest`, aparte de las comprobaciones del commit, para
  que abrir la ficha no llame a git ni firme. Si `stack-status` no la da en 5 s, «no se
  sabe».
- **El verificador se reproduce si la grabación lo trae.** El nombre del fichero no lo
  dice; lo dicen sus llamadas.
- **La oficial se reconoce por su contenido.** Entre las candidatas del mismo caso y
  fichero, la que da los mismos bytes con `dump()`. No hay columna ni migración nuevas.
- **La ficha no guarda el resultado en caché.** Depende del código y del caso, y medir
  tarda menos de un segundo.

## Orden y dependencias

```mermaid
flowchart LR
    P["092 en main<br/>(PR #143)"] --> A["A · el CI reproduce<br/>las oficiales"]
    A --> B["B · promote mide<br/>antes de escribir"]
    B --> C["C · la ficha<br/>y documentación"]
```

- La [092](../archivo/092-repetidos-no-son-falsos/spec.md) va antes: cambia `eval_jobs.py`, las
  etiquetas y la ayuda que toca esta, y trae revertida la grabación rota.
- A va antes que B porque define la función que B usa.

## Checkpoints

- **A.** Las oficiales pasan. Con `gr-7ffd8afa` en `l-inventario`, el test falla y nombra
  el caso y el fichero.
- **B.** Hacer oficial una rota se niega sin escribir, por la API y por la consola. Una
  que solo suspende una compuerta entra.
- **C.** La ficha dice si se puede medir, si es más antigua y si «fue oficial».
  Comprobado en el escritorio; `make ci` en verde.

## Riesgos

- **Que no quede una rota con la que probar.** `gr-7ffd8afa` ya consta como promovida, así
  que el botón no sale en su ficha. Su contenido está en el commit `77a8900`: para probar
  el botón se da de alta como candidata nueva. Los tests no dependen de ella: fabrican
  una rota cambiando una huella.
- **Que el test alargue el CI.** Son 20 reproducciones de alrededor de un segundo.
- **Que un dial publicado cambie la medida en `web`.** Se usa la configuración de fábrica,
  como en el `eval-worker`, y un test comprueba que un dial distinto no la mueve.
