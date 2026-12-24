---
name: goldset
description: >
  Corre y lee el gold set siempre con el motor llm, nunca con claude.
  Usar al ejecutar, medir o analizar el gold set: «corre el goldset»,
  «make eval», «evalúa el gold set», lanzar los casos desde el escritorio,
  o mirar recall, trampas y nodos de una corrida. También al medir, regrabar
  o promover una candidata desde el panel Gold set del escritorio.
---

# Gold set

El motor de una evaluación del gold set es `llm`. No se cambia el dial
`review_engine` para medir, y no se encola un caso como review de `claude`.

## Motor

- `make eval` monta el grafo del motor `llm`. No consulta el dial publicado.
- «Medir» en el escritorio (`POST /api/eval/jobs`) corre el mismo
  `run_eval()` que `make eval`, en el `eval-worker`. Tampoco consulta el
  dial.
- «Lanzar como reviews» (`POST /api/goldset/launch`) encola cada caso
  con `engine=llm`. El worker lo vuelve a forzar en `bind_goldset_job` y en
  `_review_runtime` antes de montar el grafo. El dial publicado puede seguir
  en `claude`: esa review no lo hereda.
- Esa ejecución solo informa: no publica, no avisa y el techo es `report`.

## Cómo correr

Medida de fábrica, sin red:

```bash
make eval
```

`STRICT=1` hace fallar el proceso si una compuerta falla. `TOOLS=1` y
`VERIFIER=1` leen otra grabación (`recorded_tools.json`); si no existe, no
hay medida. `RECORD=1` y `LIVE=1` llaman al modelo: no se usan salvo que se
pidan. `RECORD=1` es el único camino que escribe `recorded.json`.

Un caso sin `recorded.json` imprime el oráculo y no tiene recall. No se
inventa un número.

Desde el escritorio, panel **Gold set**, el formulario «Medir» tiene los
mismos modos: *Replay* (`make eval`), *En vivo* (`LIVE=1`), *Regrabar*
(`RECORD=1`) y *Banco* (`make eval-banco`), con herramientas, verificador y
estricta. *En vivo*, *Regrabar* y «Lanzar como reviews» gastan: la API
responde `409` con la estimación y no encola sin `confirm: true`. Esa
confirmación la da la persona. No se manda `confirm` en su nombre si no lo ha
pedido.

Regrabar desde el escritorio no escribe `recorded*.json`: deja una
**candidata** (`gr-…`) en Postgres. Se mide con un *replay* eligiéndola en
«Grabación», y esa corrida no es la base de la guardia. Solo entra en el caso
con `make eval-promover CANDIDATA=<id>`, revisando `git diff` antes del
commit. No se promueve una candidata sin que la persona lo pida.

## Qué mide cada camino

`make eval` es la fábrica: diff `entero`, lote de 20 000, sin herramientas,
sin verificador, sin orquestador, solo la persona `correctness`. El informe
puntúa los hallazgos de `merge`, antes de `policy`.

Con el orquestador apagado, `depth`, `intent`, `learnings_match` y `select`
no llaman al modelo. `seams` no corre en `entero`. `verify` es un paso
directo. Esos nodos no se juzgan con este informe.

«Lanzar como reviews» sí usa los diales publicados del motor `llm`
(personas, orquestador, estrategia de diff). Su corrida es `muestra`: el
número comparable con la base es el de `make eval` o el de «Medir».

## Leer el informe

Cada caso grabado sale en JSON. Se miran `matched`, `missing`, `counts`
(`fp_labeled` es una trampa publicada) y `metrics` (`recall`, `precision`,
`severity_accuracy`). Las compuertas salen por la salida de error.

Un fallo se atribuye al nodo que lo produjo. En la fábrica, el que decide es
`reviewer`. No se propone encender `claude`, ni el verificador, ni otra
persona, para explicar un número de esta medida: el verificador no ve un P2,
y otra persona no mueve el ancla que el matcher exige.

El matcher casa `file` + `line` (distancia ≤ 5) y un fragmento. No lee
`failure_scenario` ni `evidence`. No se afloja el matcher para contar un
hallazgo anclado en otro fichero.
