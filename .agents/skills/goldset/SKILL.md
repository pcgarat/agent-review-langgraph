---
name: goldset
description: >
  Corre y lee el gold set siempre con el motor llm, nunca con claude.
  Usar al ejecutar, medir o analizar el gold set: «corre el goldset»,
  «make eval», «evalúa el gold set», lanzar los casos desde el escritorio,
  o mirar recall, trampas y nodos de una corrida. También al medir, regrabar
  o promover una candidata desde el panel Casos de prueba del escritorio.
---

# Gold set

El motor de una evaluación del gold set es `llm`. No se cambia el dial
`review_engine` para medir, y no se encola un caso como review de `claude`.

## Motor

- `make eval` monta el grafo del motor `llm`. No consulta el dial publicado.
- «Medir» en el escritorio (`POST /api/eval/jobs`) corre el mismo
  `run_eval()` que `make eval`, en el `eval-worker`. Tampoco consulta el
  dial.
- «Lanzar reviews completas» (`POST /api/goldset/launch`) encola cada caso
  con `engine=llm`. El worker lo vuelve a forzar en `bind_goldset_job` y en
  `_review_runtime` antes de montar el grafo. El dial publicado puede seguir
  en `claude`: esa review no lo hereda.
- Esa ejecución solo informa: no publica, no avisa y el techo es `report`.

## Cómo correr

Medida de fábrica, sin red:

```bash
make eval
```

`make eval` mide el grafo de producción (`recorded_grafo.json`).
`CONFIG=correctness` mide un revisor (`recorded.json`). `STRICT=1` hace
fallar el proceso si una compuerta falla. `TOOLS=1` y `VERIFIER=1` eligen
`correctness` y leen `recorded_tools.json`; si no existe, no hay medida.
`RECORD=1` y `LIVE=1` llaman al modelo: no se usan salvo que se pidan.
`RECORD=1` escribe `recorded_grafo.json`, o `recorded.json` con
`CONFIG=correctness`.

Un caso sin la grabación de esa configuración imprime el oráculo y no tiene
recall. No se inventa un número. Una huella que no casa sale «medida
invalida» y el proceso termina en 2: no es un recall 0.

Desde el escritorio, panel **Casos de prueba**, el formulario «Medir» tiene los
mismos modos: *Con grabación* (`make eval`), *Con el modelo real* (`LIVE=1`),
*Grabar de nuevo* (`RECORD=1`) y *Entero o por grupos* (`make eval-banco`), con
herramientas, verificador y estricta. *Con el modelo real*, *Grabar de nuevo* y
«Lanzar reviews completas» gastan: la API
responde `409` con la estimación y no encola sin `confirm: true`. Esa
confirmación la da la persona. No se manda `confirm` en su nombre si no lo ha
pedido.

Grabar de nuevo desde el escritorio no escribe `recorded*.json`: deja una
**grabación provisional** (candidata, `gr-…`) en Postgres. Se mide eligiéndola en
«Grabación», y esa corrida no es la base de la guardia. Entra en el caso
cuando la persona pide hacerla oficial: el botón del escritorio escribe y
commitea ese fichero; `make eval-promover CANDIDATA=<id>` escribe y no
commitea. No se promueve una candidata sin que la persona lo pida. El push
de la rama es otro paso.

## Qué mide cada camino

`make eval` es el grafo de producción: orquestador, todas las personas,
costuras y verificador, con los diales de fábrica. El informe puntúa
`merged`, lo que deja pasar `policy` y lo publicado.

`make eval CONFIG=correctness` es la fábrica de un revisor: diff `entero`,
lote de 20 000, sin herramientas, sin verificador, sin orquestador, solo
`correctness`. Con el orquestador apagado, `depth`, `intent`,
`learnings_match` y `select` no llaman al modelo. `seams` no corre en
`entero`. `verify` es un paso directo. Esos nodos no se juzgan con ese
informe.

«Lanzar reviews completas» sí usa los diales publicados del motor `llm`
(personas, orquestador, estrategia de diff). Su corrida es `muestra`: el
número comparable con la base es el de `make eval` o el de «Medir».

## Leer el informe

Cada caso grabado sale en JSON. Se miran `matched`, `missing`, `counts`
(`fp_labeled` es una trampa publicada; `repeated`, un hallazgo que repite un
defecto ya encontrado y no es falso) y `metrics` (`recall`, `precision`,
`severity_accuracy`). Las compuertas salen por la salida de error.

Un fallo se atribuye al nodo que lo produjo. En `CONFIG=correctness`, el que
decide es `reviewer`. No se propone encender `claude` para explicar un número
de esa medida. En el grafo, el verificador no ve un P2, y otra persona no
mueve el ancla que el matcher exige.

El matcher casa `file` + `line` (distancia ≤ 5) y un fragmento. No lee
`failure_scenario` ni `evidence`. No se afloja el matcher para contar un
hallazgo anclado en otro fichero.

Para afinar un nodo a partir de una corrida, sigue
[afinar-grafo](../afinar-grafo/SKILL.md).
