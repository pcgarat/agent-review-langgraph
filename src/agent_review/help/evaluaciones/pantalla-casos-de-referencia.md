---
title: "Pantalla: casos de referencia"
order: 30
kind: pantalla
panel: goldset
summary: Los casos de referencia, sus grabaciones y candidatas, y el formulario para medir o lanzar.
---

La pantalla Casos de referencia enseña los [casos](glosario#caso) de prueba, qué [grabaciones](glosario#grabacion) tiene cada uno y qué [candidatas](glosario#grabacion-candidata) se han hecho desde el escritorio. Si tienes el rol de [operador](glosario#operador), arriba está **Subir la rama** y debajo el formulario para medir. Se abre con el botón «Casos de referencia» de la [lista de mediciones](pantalla-mediciones).

## La tabla de casos

| Columna | Qué enseña |
|---|---|
| Casilla (solo operador) | Marca los casos que quieres medir. Sin ninguno marcado, se miden todos |
| **Caso** | El nombre del caso y, debajo, una frase que lo describe |
| **Tamaño** | `S`, `M` o `L`. Ver [tamaño](glosario#tamano) |
| **Anotaciones** | Cuántos [defectos esperados](glosario#defecto-esperado) y cuántos [señuelos](glosario#senuelo) tiene, por ejemplo «3 defectos esperados · 3 señuelos». Un recuadro rojo quiere decir que el caso no se puede cargar |
| **Grabaciones** | Una etiqueta por cada grabación [oficial](glosario#grabacion-oficial) del caso, o «sin grabación» |
| **Candidatas** | Las grabaciones hechas desde el escritorio: nombre, de qué grabación son, fecha y, si ya se hizo oficial, «ya es oficial». Pulsa una para abrir su [pantalla](pantalla-candidata) |

Las etiquetas de la columna «Grabaciones» van por colores:

| Color | Texto | Qué quiere decir |
|---|---|---|
| Verde | `recorded.json` | La [huella](glosario#huella) coincide con el caso: la repetición funcionará |
| Naranja | `recorded.json · desactualizada` | El caso cambió desde que se grabó: la repetición saldrá no medible. Hay que [regrabar](guia-regrabar-un-caso) |
| Rojo | `recorded.json · ilegible` | El fichero no se puede leer |

Pasa el ratón sobre la etiqueta para ver el motivo.

> [!NOTE]
> Si arriba sale «La base no responde: no se ven las grabaciones candidatas.», la base de datos no contesta. Los casos y las grabaciones oficiales se ven igual, pero no las candidatas.

## El formulario Medir

Solo lo ve quien tiene el rol de operador. Arriba se elige el modo:

| Modo | Qué hace | ¿Gasta? |
|---|---|---|
| [Repetición](glosario#modo-repeticion) | Repite las respuestas grabadas, sin llamar al modelo. Es la prueba de regresión de `make eval` | No |
| [En vivo](glosario#modo-en-vivo) | Mide contra el modelo real sin grabar | Sí |
| [Regrabar](glosario#modo-regrabar) | Graba de nuevo contra el modelo real. La grabación queda como candidata; no toca el repositorio | Sí |
| [Comparativa](glosario#modo-comparativa) | Compara la configuración de fábrica con la de por grupos, sobre las grabaciones | No |

Debajo, según el modo:

- **Qué se mide**: [Grafo de producción](glosario#configuracion-grafo), por defecto, o [Un revisor](glosario#configuracion-de-fabrica). Si en Grabación eliges una candidata de la [grabación completa](glosario#configuracion-completa), «Qué se mide» dice Grabación completa y queda fijo. No sale en la Comparativa, que mide sus dos configuraciones.
- **Leer otros ficheros**: el revisor puede abrir otros ficheros del caso. Ver [leer otros ficheros](glosario#leer-otros-ficheros). Solo con «Un revisor».
- **Verificador**: un segundo paso repasa los hallazgos. En Repetición y Regrabar marca también «Leer otros ficheros», y esa casilla queda fija. Ver [verificador](glosario#verificador). Solo con «Un revisor».
- **Fallar si falla un control**: solo en Repetición; al cambiar de modo se desmarca. La medición termina con error si falla algún [control obligatorio](glosario#control-obligatorio). Ver [prueba de regresión estricta](glosario#prueba-de-regresion-estricta).
- **Grabación**: solo en Repetición. «Grabación oficial» usa la del repositorio; una candidata mide solo su caso con ella. Salen todas las candidatas: al elegir una, «Qué se mide» pasa a la configuración de su grabación.

Una línea gris resume qué se va a medir: «Todos los casos.», «Casos: m-pedido, s-reembolso.» o «Solo el caso de la candidata.».

## Los dos botones

- **Medir** corre la medida de referencia y deja una [medición](glosario#medicion) con un número que se compara con la referencia. Ver [medir](glosario#medir).
- **Lanzar reviews completas** pasa todos los casos por la review completa del despliegue y abre una ficha por caso, para diagnosticar. No hace caso del modo, de las casillas ni de los casos marcados. Ver [lanzar reviews completas](glosario#lanzar-reviews-completas).

Si lo que pides gasta tokens, antes sale un diálogo con la [estimación de gasto](glosario#estimacion-de-gasto), por ejemplo «Al menos 10 llamadas al modelo en 7 casos, y hasta 35 más del verificador.». Con «Gastar y lanzar» se encola; con «Cancelar», no pasa nada.

> [!WARNING]
> En vivo, Regrabar y «Lanzar reviews completas» llaman al modelo real y cuestan dinero. La estimación es un mínimo: puede haber más llamadas.

## El progreso de la medición

Tras pulsar «Medir», aparece la [medición en marcha](glosario#medicion-en-marcha):

| Lo que ves | Qué quiere decir |
|---|---|
| «Medición en marcha ej-…: leyendo…» | El escritorio aún no tiene noticias de la medición |
| En cola | Espera su turno: las medidas se hacen de una en una |
| En marcha · caso 3 de 7: m-pedido | Va por ese caso |
| Terminada y «Medición ev-…» | Terminó. «Abrir la medición» abre su ficha |
| «salió con 1» | Terminó con un control fallido y la casilla «Fallar si falla un control» marcada (o un control fallido en la comparativa) |
| «salió con 2» | Algún caso no se pudo medir: la medición lo dice |
| Fallida y un recuadro rojo | La medición no pudo terminar. El recuadro dice por qué |
| «Terminó sin guardar una medición: mira la salida.» | Terminó pero la base no guardó la medición |
| **Salida** | Se despliega y enseña lo mismo que imprimiría la consola |

Al terminar, la tabla de casos se recarga sola para enseñar las candidatas nuevas. La lista de mediciones no: pulsa «Recargar» allí.

## Para profundizar

La tabla viene de `GET /api/goldset` (`web/eval_api.py`), que lee los casos de `tests/eval/gold/` con el medidor y las candidatas de la tabla `eval_recordings`. «Medir» manda `POST /api/eval/jobs` con el modo, los casos, las casillas y la candidata. Sin candidata lleva también `config` (`grafo` o `correctness`); con candidata no la manda, porque la grabación decide qué se mide. Si la petición gasta y no trae `confirm`, la API responde `409` con la estimación (`eval_jobs.estimate()`); el diálogo la enseña y repite la petición con `confirm: true` (`postConfirmed()` en `goldset.ts`). La medición va a la cola `reviews:evals` y la ejecuta el servicio `eval-worker` con el mismo `run_eval()` que `make eval`. El progreso se consulta cada dos segundos en `GET /api/eval/jobs/{id}`; sus estados en el código son `en cola`, `corriendo`, `hecho` y `fallido`.

Desde el escritorio, Regrabar siempre deja candidatas: la API fija el destino `candidate` y el origen `escritorio`. Con «Un revisor» y verificador en Repetición o Regrabar, la API enciende la lectura de otros ficheros y usa `recorded_tools.json`, como `make eval VERIFIER=1`. Elegir una candidata hace que la API use su grabación, su caso y su configuración (`recorded_grafo.json` es del grafo).

«Lanzar reviews completas» es `POST /api/goldset/launch` (`goldset.launch_cases()`): abre una medición con modo `muestra` y encola cada caso como una review del motor `llm` (ADR-0064, «El gold set se lanza desde el escritorio como reviews»; ADR-0078, «El gold set se opera desde el escritorio»).

**Subir la rama** pide `GET /api/eval/push`, enseña los commits por delante del remoto y, al confirmar, `POST /api/eval/push` con `confirm: true`. `stack-status` hace el `git push` con el agente SSH del host (ADR-0082, «Hacer oficial una candidata desde el escritorio»).

## Ver también

- [Guía: pasar la prueba de regresión](guia-pasar-la-prueba-de-regresion)
- [Guía: medir en vivo](guia-medir-en-vivo)
- [Guía: regrabar un caso](guia-regrabar-un-caso)
- [Guía: medir parte de los casos](guia-medir-parte-de-los-casos)
- [Guía: lanzar reviews completas](guia-lanzar-reviews-completas)
- [Pantalla: candidata](pantalla-candidata)
