Última modificación: 2026-12-24 | Creado: 2026-12-23

# El gold set se maneja entero desde el escritorio

> **Estado:** implementada (2026-12-24; aprobada el 2026-12-23)
> **Implementada:** 2026-12-24, PR #127. El núcleo en `src/agent_review/eval_jobs.py`,
> las candidatas en `eval_recordings.py`, la cola en `eval_queue.py`, el proceso
> en `evalworker/`, la API en `web/eval_api.py` y los paneles en
> `escritorio/src/panels/desk/`. La decisión, en
> [ADR-0078](../../../adr/0078-el-gold-set-se-opera-desde-el-escritorio.md).

## Objetivo

Que todo lo que hoy se hace con `make eval` y `make eval-banco`, y lo que añada
el evaluador de la [082](../../082-evaluador-que-propone/spec.md), se pueda hacer
también desde el escritorio, con el mismo resultado que en la consola.

Hoy el escritorio hace dos cosas con el gold set:

- **Lanzar** los casos como reviews del motor `llm`, en vivo, y abrir una
  corrida `muestra`
  ([ADR-0064](../../../adr/0064-goldset-en-el-escritorio.md)).
- **Ver** las corridas guardadas, con su conclusión, sus celdas y la causa de
  cada etiqueta (`EvalNav`, `EvalCard`,
  [ADR-0071](../../../adr/0071-corridas-del-gold-set.md)).

Todo lo demás solo se puede hacer desde la consola:

| Orden de hoy | Qué hace |
|---|---|
| `make eval` | *Replay* sin red de la fábrica: la guardia del gold set |
| `make eval TOOLS=1` / `VERIFIER=1` | El mismo *replay*, con herramientas o con el verificador |
| `make eval RECORD=1` | Regraba `recorded*.json` contra el modelo real |
| `make eval LIVE=1` | Mide contra el modelo real sin grabar |
| `make eval EVAL_COMPARE=<ruta>` | Delta de un caso frente a un baseline |
| `make eval STRICT=1` | La guardia sale 1 si salta una compuerta |
| `--case <dir>` | Un solo caso en lugar de todos |
| `make eval-banco` | Matriz de la fábrica y `auto` con `compare()` |

## No-objetivos

- Quitar las órdenes `make`. La consola sigue sirviendo para desarrollar y para
  `make ci`; el escritorio y la consola llaman al mismo código.
- `make eval-buscar`. Hoy siempre sale con error sin llamar al proveedor
  (`banco.buscar`); no hay nada que llevar al escritorio hasta que haga algo.
- Cambiar el matcher, `compare()`, las compuertas o la conclusión de una
  corrida.
- Editar casos del gold set (`labels.yaml`, `diff.patch`, `fixtures/`) desde el
  escritorio. Un caso es código escrito para la medida
  ([ADR-0066](../../../adr/0066-gold-set-sintetico.md)) y entra con un commit.
- El analista de la 082. Esta iniciativa da el mecanismo y las pantallas del
  gold set; la 082 añade sus propias acciones encima.

## Decisiones

- **D1 (2026-12-23).** Paridad con la consola: cada orden de la tabla de arriba
  tiene su acción en el escritorio, salvo `eval-buscar`. Esto revisa dos
  no-objetivos anteriores: el de la
  [069](../069-corridas-del-gold-set/spec.md) («no se regraba
  `recorded.json` ni se editan guías o diales desde el panel») y el punto 4 de
  ADR-0064 («el matcher y el baseline siguen en `make eval`»). Al implementar,
  va un ADR nuevo que sustituye esas partes.
- **D2 (2026-12-23).** Medir en vivo y regrabar desde el escritorio piden
  confirmación. El diálogo dice cuántos casos y cuántas llamadas al modelo, más
  o menos, va a costar. Un *replay* no la pide, porque no gasta.
- **D3 (2026-12-23).** Los trabajos de evaluación van en una cola propia, no en
  la de las reviews reales. Una medida larga no retrasa la review de un PR.
- **D4 (2026-12-23).** Una grabación hecha desde el escritorio es una
  **candidata** que vive en Postgres. Una grabación ocupa como mucho unos 20 KB,
  sirve igual con el escritorio en local que desplegado en otra máquina, y se
  puede usar en un *replay* antes de promoverla. Se promueve con
  `make eval-promover CANDIDATA=<id>`, que la escribe en el caso para el commit.
- **D5 (2026-12-23).** «Medir» y «Lanzar como reviews» son dos acciones del
  mismo formulario, porque miden cosas distintas. «Medir» corre el *harness*
  (`correctness`), da el número comparable con la base y es lo que hace la
  consola. «Lanzar como reviews» es el lanzamiento de hoy
  ([ADR-0064](../../../adr/0064-goldset-en-el-escritorio.md)): corre el grafo
  publicado entero y abre una ficha por caso, para diagnosticar.
- **D6 (2026-12-23).** El compose local monta `./tests/eval` en solo lectura en
  `web` y en el worker, para que un caso nuevo se vea sin reconstruir la imagen.
  La imagen sigue copiando el gold set para un despliegue que no tenga el
  repositorio al lado. El montaje no necesita escritura: las candidatas van a
  Postgres (D4).

## Diseño o contrato

### Un solo código para las dos puertas

Cada operación (*replay*, grabación, vivo, banco) se convierte en una función
que recibe una petición tipada (casos, configuración, herramientas, verificador,
modo) y devuelve la corrida. `scripts/eval.py` traduce los argumentos a esa
petición; el escritorio manda la misma petición por la API. Un test de paridad
comprueba que, con la misma petición, la consola y el escritorio guardan la
misma corrida, salvo el campo que dice de dónde salió.

### Corre en el worker, no en `web`

`web` no arma el grafo ni llama a un modelo. La acción del escritorio encola un
trabajo de evaluación y el worker lo ejecuta, como ya hace con el lanzamiento.
El escritorio sigue el avance (caso por caso) y abre la corrida cuando se
cierra. Los trabajos de evaluación van en su propia cola (D3).

### Pantallas

- **Gold set.** Lista de casos con su tamaño, sus etiquetas y qué grabaciones
  tiene cada uno (fábrica, herramientas, `auto`), con la fecha y el modelo de
  cada grabación. *Enmienda 2026-12-23, al planificar:* `recorded*.json` solo
  guarda `case`, `case_fingerprint`, `calls` y `order`. De una grabación
  versionada se enseña si su huella casa con el caso; la fecha y el modelo, solo
  de las candidatas, que los guardan en Postgres.
- **Medir.** Un formulario con lo mismo que las variables de `make eval`: modo
  (*replay*, vivo, regrabar), casos, herramientas, verificador y banco, más la
  grabación con la que se hace el *replay* (la versionada o una candidata).
  Antes de lanzar, dice si la medida va a gastar tokens y en cuántas llamadas,
  más o menos, y pide confirmación si gasta (D2). *Replay* no gasta. En el mismo
  formulario, «Lanzar como reviews» es la otra acción (D5) y también pide
  confirmación.
- **Candidatas.** Las grabaciones candidatas de cada caso, con su diferencia
  frente a la versionada y la orden con la que se promueven.
- **Corrida.** La `EvalCard` de hoy, más las compuertas con su veredicto en
  lugar del código de salida de `STRICT`, y la comparación con otra corrida
  elegida de la lista en lugar de `EVAL_COMPARE=<ruta>`.

### Grabaciones

La grabación (`RECORD=1`) es lo único que escribe ficheros versionados
(`tests/eval/gold/<caso>/recorded*.json`). Desde el escritorio, el worker no
escribe en el repositorio: deja la grabación nueva como **candidata**, y una
persona la compara con la versionada y decide si la promueve (D4). Una corrida
hecha con una candidata lo dice en su foto, para que no se confunda con una
medida de la base.

## Riesgos

- **Gasto con un clic.** Regrabar o medir en vivo los siete casos cuesta
  tokens, y en el escritorio es más fácil pulsar dos veces que en la consola.
- **Una grabación promovida sin mirar** cambia la base de todas las medidas
  siguientes.
- **Dos caminos que se separan.** Si la consola y el escritorio dejan de usar la
  misma función, darán corridas distintas para la misma petición. El test de
  paridad lo vigila.
- **Imagen y repositorio desalineados.** Fuera del compose local, el worker lee
  el gold set de la imagen (ADR-0064, punto 5). Un caso nuevo no existe para ese
  despliegue hasta que se reconstruye la imagen. En local lo evita el montaje
  (D6), pero un caso con un formato nuevo puede romper a un worker con código
  viejo.

## Criterios de hecho

- Cada fila de la tabla del objetivo tiene su acción en el escritorio, y la
  corrida que guarda es la misma que la de la consola con la misma petición
  (test de paridad).
- Un *replay* lanzado desde el escritorio no llama al proveedor.
- Una medida en vivo o una grabación no se lanza sin confirmar, y la
  confirmación dice cuántas llamadas costará.
- Una medida encolada desde el escritorio no retrasa una review real: va en su
  propia cola.
- Una grabación hecha desde el escritorio no cambia la versionada hasta que una
  persona la promueve.
- Las órdenes `make eval` y `make eval-banco` siguen funcionando igual.
- Una grabación candidata se puede usar en un *replay* desde el escritorio, y
  `make eval-promover CANDIDATA=<id>` la escribe en su caso.
- Con el compose local, un caso añadido a `tests/eval/gold/` aparece en el
  escritorio sin reconstruir la imagen, y el escritorio no puede escribir en esa
  carpeta.

## Preguntas abiertas

Ninguna. Las cinco se resolvieron el 2026-12-23: la 1 en D4, la 2 en D2, la 3
en D3, la 4 en D5 y la 5 en D6.
