# ADR-0078 — El gold set se opera desde el escritorio

- **Estado:** Aceptado (el punto 4, enmendado el 2026-12-27 por [ADR-0082](0082-hacer-oficial-desde-el-escritorio.md): hacer oficial desde el escritorio escribe y commitea ese fichero)
- **Fecha:** 2026-12-24

## Contexto

Hasta ahora el escritorio solo lanzaba el gold set como reviews y enseñaba las
corridas guardadas ([ADR-0064](0064-goldset-en-el-escritorio.md),
[ADR-0071](0071-corridas-del-gold-set.md)). Todo lo demás era de la consola:
la guardia (`make eval`), las variantes con herramientas o con verificador,
regrabar, medir en vivo, comparar con un baseline, `STRICT` y el banco. El
punto 4 de ADR-0064 lo fijaba así: «el matcher y el baseline siguen en
`make eval`». La [069](../iniciativas/archivo/069-corridas-del-gold-set/spec.md)
dejaba regrabar fuera del panel.

`scripts/eval.py` tenía dentro el bucle de casos, la grabación y la corrida.
Si se copia ese código para el escritorio, los dos caminos acaban dando
corridas distintas para la misma petición.

Además, regrabar y medir en vivo gastan tokens del proveedor. Una grabación
cambia la base de todas las medidas siguientes.

## Decisión

1. **Un solo núcleo para las dos puertas.** `eval_jobs.run_eval()` recibe un
   `EvalRequest` tipado y guarda la corrida. Los campos de la petición son el
   modo, los casos, las herramientas, el verificador, `strict`, la grabación y
   el destino. `scripts/eval.py` solo traduce argumentos, y el escritorio manda
   la misma petición por la API. Un test de paridad comprueba que las dos
   puertas guardan la misma corrida. Lo único que cambia es `origin`.
2. **La medida corre fuera de `web` y fuera de la cola de reviews.** La API
   encola un trabajo en `reviews:evals`, y el servicio `eval-worker`, de la
   misma imagen, lo ejecuta de uno en uno. `web` no arma el grafo ni llama al
   modelo. Una medida larga no retrasa la review de un PR.
3. **La API exige la confirmación.** Una petición que gasta y no trae
   `confirm: true` recibe `409` con la estimación. Gastan regrabar y medir en
   vivo. La regla vale también para el lanzamiento como reviews. La
   estimación no llama al modelo y es siempre «al menos»: un lote que el modelo
   no cierra se parte en dos. Un *replay* y el banco no gastan y no la piden.
4. **Lo que se graba desde el escritorio es una candidata.** El `eval-worker`
   no escribe en el repositorio. La grabación va a Postgres (`eval_recordings`)
   con el modelo, la fecha y la corrida que la produjo. Sirve para un *replay*
   antes de promoverla. `make eval-promover CANDIDATA=<id>` la escribe en su
   caso para el commit, solo si la huella casa. Esa orden corre en un
   contenedor de un solo uso de `eval-worker`, en la red del stack y con el
   usuario de quien la lanza: Postgres no publica puerto. La consola sigue escribiendo el
   fichero. La diferencia está en el campo `sink` de la petición, no en una
   rama por origen.
5. **Una corrida con candidata no es la base.** Su configuración guarda
   `recording: candidata:<id>`. La guardia toma como base la última corrida
   `report` con la grabación versionada.
6. **Comparar es entre corridas.** El escritorio compara dos corridas
   guardadas celda a celda con `compare()`. `EVAL_COMPARE=<ruta>` sigue en la
   consola.
7. **«Medir» y «Lanzar como reviews» son acciones distintas.** «Medir» corre
   el harness (`correctness`) y da el número comparable con la base. «Lanzar
   como reviews» es lo de ADR-0064: el grafo publicado entero y una ficha por
   caso.

Este ADR enmienda el punto 4 de ADR-0064. El matcher, la guardia y la
comparación ya no son solo de `make eval`: el escritorio corre el mismo código.
También revisa el no-objetivo de la 069 sobre regrabar desde el panel.
`make eval-buscar` se queda en la consola, porque todavía no hace nada.

## Consecuencias

- Hay un servicio más en el perfil `stack`. `eval-worker` lee
  `data/stack.env` porque medir en vivo necesita la clave del modelo
  (`LLM_API_KEY`). Compose deja vacío cualquier otro secreto de ese fichero:
  tokens de VCS, del sandbox, del runner, de Teams, de decisión, del webhook,
  la clave del clúster y la de LangSmith.
- En el compose local, `web`, `worker` y `eval-worker` montan `./tests/eval`
  en solo lectura. Un caso nuevo aparece sin reconstruir la imagen, y el
  escritorio no puede escribir en esa carpeta. Fuera del compose local manda la
  copia de la imagen (ADR-0064, punto 5).
- `LIVE=1` y `RECORD=1` también guardan su corrida (modo `live`), y la consola
  imprime una línea `corrida ev-…`. La guardia no las toma como base.
- Si `eval-worker` se reinicia a mitad de un trabajo, ese trabajo va a
  `reviews:evals:dead` y su estado pasa a `fallido`. No se repite solo: volver
  a entregarlo gastaría sin confirmar.
- Una grabación promovida sin mirar cambia la base. Por eso la vista de la
  candidata enseña la diferencia con la versionada, y promover es un commit.
- De cada caso se guardan las 20 candidatas sin promover más recientes. Las
  promovidas no se borran.

## Alternativas descartadas

- **Correr el harness en `web`.** `web` no llama al modelo. Una medida en vivo
  bloquearía un proceso que sirve el escritorio.
- **Encolar la medida en `reviews:jobs`.** Una medida de siete casos retrasaría
  la review de un PR real.
- **Grabar en `tests/eval/` desde el contenedor.** Haría falta montar el repo
  con escritura. Un despliegue sin el repo al lado no tendría dónde escribir.
  La grabación tampoco pasaría por un commit.
- **Confirmar solo en el botón.** Otro cliente de la API gastaría sin
  confirmar.
- **Reentregar el trabajo tras un reinicio**, como `reviews:jobs`. Volvería a
  gastar sin confirmación.
