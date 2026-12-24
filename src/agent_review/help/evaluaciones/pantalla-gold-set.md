---
title: "Pantalla: gold set"
order: 30
kind: pantalla
panel: goldset
summary: Los casos del gold set, sus grabaciones y candidatas, y el formulario para medir o lanzar.
---

La pantalla Gold set enseña los [casos](glosario#caso) de prueba, qué [grabaciones](glosario#grabacion) tiene cada uno y qué [candidatas](glosario#grabacion-candidata) se han hecho desde el escritorio. Si tienes el rol de [operador](glosario#operador), debajo está el formulario para medir. Se abre con el botón «Gold set» de la [lista de corridas](pantalla-corridas).

## La tabla de casos

| Columna | Qué enseña |
|---|---|
| Casilla (solo operador) | Marca los casos que quieres medir. Sin ninguno marcado, se miden todos |
| **Caso** | El nombre del caso y, debajo, una frase que lo describe |
| **Tamaño** | `S`, `M` o `L`. Ver [tamaño](glosario#tamano) |
| **Etiquetas** | Cuántos defectos [esperados](glosario#etiqueta-esperada) y cuántas [trampas](glosario#trampa) tiene, por ejemplo «3 esperadas · 3 trampas». Un recuadro rojo quiere decir que el caso no se puede cargar |
| **Grabaciones** | Una etiqueta por cada grabación [versionada](glosario#grabacion-versionada) del caso, o «sin grabación» |
| **Candidatas** | Las grabaciones hechas desde el escritorio: nombre, de qué grabación son, fecha y, si ya se promovió, «promovida». Pulsa una para abrir su [pantalla](pantalla-candidata) |

Las etiquetas de la columna «Grabaciones» van por colores:

| Color | Texto | Qué quiere decir |
|---|---|---|
| Verde | `recorded.json` | La [huella](glosario#huella) casa con el caso: el replay funcionará |
| Naranja | `recorded.json · no casa` | El caso cambió desde que se grabó: el replay saldrá inválido. Hay que [regrabar](guia-regrabar-un-caso) |
| Rojo | `recorded.json · ilegible` | El fichero no se puede leer |

Pasa el ratón sobre la etiqueta para ver el motivo.

> [!NOTE]
> Si arriba sale «La base no responde: no se ven las grabaciones candidatas.», la base de datos no contesta. Los casos y las versionadas se ven igual, pero no las candidatas.

## El formulario Medir

Solo lo ve quien tiene el rol de operador. Arriba se elige el modo:

| Modo | Qué hace | ¿Gasta? |
|---|---|---|
| [Replay](glosario#modo-replay) | Repite las respuestas grabadas, sin red. Es la guardia de `make eval` | No |
| [En vivo](glosario#modo-live) | Mide contra el modelo real sin grabar | Sí |
| [Regrabar](glosario#modo-grabar) | Graba de nuevo contra el modelo real. La grabación queda como candidata, no toca el repositorio | Sí |
| [Banco](glosario#modo-banco) | Fábrica y `auto` sobre las grabaciones, comparadas entre sí | No |

Debajo, según el modo:

- **Herramientas**: el revisor puede abrir otros ficheros del caso. Ver [herramientas](glosario#herramientas). No sale en Banco.
- **Verificador**: un segundo paso repasa los hallazgos. En Replay y Regrabar marca también Herramientas, y esa casilla queda fija. Ver [verificador](glosario#verificador). No sale en Banco.
- **Estricta (las compuertas cuentan como fallo)**: solo en Replay. El trabajo termina con error si salta alguna [compuerta](glosario#compuerta). Ver [guardia estricta](glosario#guardia-estricta).
- **Grabación**: solo en Replay. «Grabación versionada» usa la del repositorio; una candidata mide solo su caso con ella.

Una línea gris resume qué se va a medir: «Todos los casos.», «Casos: m-pedido, s-reembolso.» o «Solo el caso de la candidata.».

## Los dos botones

- **Medir** corre la medida de referencia y deja una [corrida](glosario#corrida) con un número comparable con la base. Ver [medir](glosario#medir).
- **Lanzar como reviews** pasa todos los casos por la review completa del despliegue y abre una ficha por caso, para diagnosticar. No hace caso del modo, de las casillas ni de los casos marcados. Ver [lanzar como reviews](glosario#lanzar-como-reviews).

Si lo que pides gasta tokens, antes sale un diálogo con la [estimación de gasto](glosario#estimacion-de-gasto), por ejemplo «Al menos 10 llamadas al modelo en 7 casos, y hasta 35 más del verificador.». Con «Gastar y lanzar» se encola; con «Cancelar», no pasa nada.

> [!WARNING]
> En vivo, Regrabar y Lanzar como reviews llaman al modelo real y cuestan dinero. La estimación es un mínimo: puede haber más llamadas.

## El progreso del trabajo

Tras pulsar «Medir», aparece el [trabajo](glosario#trabajo-de-evaluacion):

| Lo que ves | Qué quiere decir |
|---|---|
| «Trabajo ej-…: leyendo…» | El escritorio aún no tiene noticias del trabajo |
| `en cola` | Espera su turno: las medidas se hacen de una en una |
| `corriendo` · caso 3 de 7: m-pedido | Va por ese caso |
| `hecho` y «Corrida ev-…» | Terminó. «Abrir la corrida» abre su ficha |
| «salió con 1» | Terminó con una compuerta y la casilla Estricta marcada (o una compuerta en el banco) |
| «salió con 2» | Algún caso no se pudo medir: la corrida lo dice |
| `fallido` y un recuadro rojo | El trabajo no pudo terminar. El recuadro dice por qué |
| «El trabajo acabó sin guardar una corrida: mira la salida.» | Terminó pero la base no guardó la corrida |
| **Salida** | Se despliega y enseña lo mismo que imprimiría la consola |

Al terminar, la tabla de casos se recarga sola para enseñar las candidatas nuevas. La lista de corridas no: pulsa «Recargar» allí.

## Para profundizar

La tabla viene de `GET /api/goldset` (`web/eval_api.py`), que lee los casos de `tests/eval/gold/` con el harness y las candidatas de la tabla `eval_recordings`. «Medir» manda `POST /api/eval/jobs` con el modo, los casos, las casillas y la candidata. Si la petición gasta y no trae `confirm`, la API responde `409` con la estimación (`eval_jobs.estimate()`); el diálogo la enseña y repite la petición con `confirm: true` (`postConfirmed()` en `goldset.ts`). El trabajo va a la cola `reviews:evals` y lo ejecuta el servicio `eval-worker` con el mismo `run_eval()` que `make eval`. El progreso se consulta cada dos segundos en `GET /api/eval/jobs/{id}`.

Desde el escritorio, Regrabar siempre deja candidatas: la API fija el destino `candidate` y el origen `escritorio`. Con verificador en Replay o Regrabar, la API enciende las herramientas y usa `recorded_tools.json`, como `make eval VERIFIER=1`. Elegir una candidata hace que la API use su grabación y su caso.

«Lanzar como reviews» es `POST /api/goldset/launch` (`goldset.launch_cases()`): abre una corrida `muestra` y encola cada caso como una review del motor `llm` (ADR-0064, «El gold set se lanza desde el escritorio como reviews»; ADR-0078, «El gold set se opera desde el escritorio»).

## Ver también

- [Guía: pasar la guardia](guia-pasar-la-guardia)
- [Guía: medir en vivo](guia-medir-en-vivo)
- [Guía: regrabar un caso](guia-regrabar-un-caso)
- [Guía: medir parte del gold set](guia-medir-parte-del-gold-set)
- [Guía: lanzar como reviews](guia-lanzar-como-reviews)
- [Pantalla: candidata](pantalla-candidata)
