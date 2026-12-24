---
title: "Pantalla: candidata"
order: 40
kind: pantalla
panel: candidate
summary: Una grabación hecha desde el escritorio, qué cambia frente a la versionada y cómo se promueve.
---

Una [candidata](glosario#grabacion-candidata) es una grabación nueva de un caso, hecha desde el escritorio con el modo Regrabar. Esta pantalla dice de qué caso es, en qué se diferencia de la grabación del repositorio y cómo hacer que la sustituya. Se abre al pulsar una candidata en la [pantalla Gold set](pantalla-gold-set) o la etiqueta «con la candidata gr-…» de una [corrida](pantalla-corrida).

## Qué ves

| Campo | Qué es |
|---|---|
| **Caso** | El caso y el nombre de la grabación, por ejemplo `m-pedido · recorded.json` |
| **Modelo** | El modelo que respondió al grabar |
| **Grabada** | Fecha y hora de la grabación |
| **Llamadas** | Cuántas veces se preguntó al modelo y, entre paréntesis, cuántas tiene la versionada. Ver [llamadas](glosario#llamadas) |
| **Corrida de la grabación** | La corrida que dejó la grabación. Púlsala para abrirla |
| **Estado** | Etiquetas que dicen en qué punto está (abajo) |

Las etiquetas del estado:

| Etiqueta | Qué quiere decir |
|---|---|
| `sin promover` | Aún no está en el repositorio |
| `promovida` y la fecha | Ya se copió al caso |
| `el caso cambió desde que se grabó` | La [huella](glosario#huella) ya no casa: ni se puede medir ni promover. Hay que grabar otra |
| `igual que la versionada` | Es idéntica a la del repositorio: promoverla no cambia nada |
| `el caso no tiene esta grabación` | El caso no tiene una versionada con ese nombre (por ejemplo `recorded_tools.json`): promoverla la crearía |

## Usar en replay

Solo con el rol de [operador](glosario#operador). El botón **Usar en replay** mide el caso con esta grabación en lugar de la versionada. No gasta. Aparece el progreso del trabajo y, al terminar, «Abrir la corrida». Esa corrida lleva la etiqueta «con la candidata …» y no cuenta como base de la guardia.

El botón está desactivado si el caso cambió desde que se grabó.

## Promoverla

El escritorio no escribe en el repositorio. La pantalla da la orden lista para copiar:

```
make eval-promover CANDIDATA=gr-1a2b3c4d
```

Se ejecuta en una consola, dentro del repositorio y con el stack en marcha. Después hay que revisar `git diff` y hacer el commit. Ver la guía [promover una candidata](guia-promover-una-candidata).

## Diferencia con la versionada

Si la candidata no es igual a la versionada, al final sale la diferencia línea a línea: en verde lo que añade la candidata, en rojo lo que quita. Si es muy larga, se corta y lo dice.

> [!TIP]
> Una diferencia pequeña en el texto de las respuestas es normal: el modelo no contesta dos veces igual. Lo que decide si te quedas con la candidata es la corrida de «Usar en replay», no esta diferencia.

## Para profundizar

La pantalla lee `GET /api/eval/candidates/{id}`, que devuelve la candidata, si su huella casa con el caso de hoy, la versionada del mismo nombre, la diferencia unificada (hasta 400 líneas) y la orden de promoverla (`eval_jobs.candidate_diff()`). «Usar en replay» manda `POST /api/eval/jobs` con `mode: report` y la candidata; un replay no pide confirmación. La candidata vive en la tabla `eval_recordings` de Postgres. `make eval-promover` corre `scripts/eval.py promover` en un contenedor de un solo uso de `eval-worker` y llama a `eval_jobs.promote()`, que se niega si la candidata ya se promovió, si el caso no está o si su huella ya no casa (ADR-0078, «El gold set se opera desde el escritorio»).

## Ver también

- [Guía: regrabar un caso](guia-regrabar-un-caso)
- [Guía: promover una candidata](guia-promover-una-candidata)
- [Glosario: candidata](glosario#grabacion-candidata)
- [Glosario: huella](glosario#huella)
