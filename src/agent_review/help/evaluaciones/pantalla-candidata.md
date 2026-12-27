---
title: "Pantalla: candidata"
order: 40
kind: pantalla
panel: candidate
summary: Una grabación hecha desde el escritorio, qué cambia frente a la oficial y cómo se hace oficial.
---

Una [candidata](glosario#grabacion-candidata) es una grabación nueva de un caso, hecha desde el escritorio con el modo Regrabar. Esta pantalla dice de qué caso es, en qué se diferencia de la grabación del repositorio y cómo hacer que la sustituya. Se abre al pulsar una candidata en la [pantalla Casos de referencia](pantalla-casos-de-referencia) o la etiqueta «con la candidata gr-…» de una [medición](pantalla-medicion).

## Qué ves

| Campo | Qué es |
|---|---|
| **Caso** | El caso y el nombre de la grabación, por ejemplo `m-pedido · recorded.json` |
| **Modelo** | El modelo que respondió al grabar |
| **Grabada** | Fecha y hora de la grabación |
| **Llamadas** | Cuántas veces se preguntó al modelo y, entre paréntesis, cuántas tiene la oficial. Ver [llamadas](glosario#llamadas) |
| **Medición de la grabación** | La medición que dejó la grabación. Púlsala para abrirla |
| **Estado** | Etiquetas que dicen en qué punto está (abajo) |

Las etiquetas del estado:

| Etiqueta | Qué quiere decir |
|---|---|
| `aún no es oficial` | Aún no está en el repositorio |
| `oficial desde` y la fecha | Ya se copió al caso |
| `el caso cambió desde que se grabó` | La [huella](glosario#huella) ya no coincide: ni se puede medir ni hacer oficial. Hay que grabar otra |
| `igual que la oficial` | Es idéntica a la del repositorio: hacerla oficial no cambia nada |
| `el caso no tiene esta grabación` | El caso no tiene una grabación oficial con ese nombre (por ejemplo `recorded_tools.json`): hacerla oficial la crearía |

## Usar en una repetición

Solo con el rol de [operador](glosario#operador). El botón **Usar en una repetición** mide el caso con esta grabación en lugar de la oficial. No gasta. Aparece el progreso de la medición y, al terminar, «Abrir la medición». Esa medición lleva la etiqueta «con la candidata …» y no sirve de referencia para la prueba de regresión.

El botón está desactivado si el caso cambió desde que se grabó.

## Hacerla oficial

Solo con el rol de operador. El botón **Hacerla oficial** escribe la grabación en el caso y hace el commit de ese solo fichero en la rama actual. Pide confirmación. No sube al remoto: eso es **Subir la rama**, en Casos de referencia.

La pantalla sigue dando la orden de consola lista para copiar:

```
make eval-promover CANDIDATA=gr-1a2b3c4d
```

Esa orden escribe y no hace commit. Ver la guía [hacer oficial una candidata](guia-hacer-oficial-una-candidata).

## Diferencia con la oficial

Si la candidata no es igual a la oficial, al final sale la diferencia línea a línea: en verde lo que añade la candidata, en rojo lo que quita. Si es muy larga, se corta y lo dice.

> [!TIP]
> Una diferencia pequeña en el texto de las respuestas es normal: el modelo no contesta dos veces igual. Lo que decide si te quedas con la candidata es la medición de «Usar en una repetición», no esta diferencia.

## Para profundizar

La pantalla lee `GET /api/eval/candidates/{id}`, que devuelve la candidata, si su huella coincide con el caso de hoy, la grabación oficial del mismo nombre, la diferencia unificada (hasta 400 líneas) y la orden de consola (`eval_jobs.candidate_diff()`). «Usar en una repetición» manda `POST /api/eval/jobs` con `mode: report` y la candidata; una repetición no pide confirmación. «Hacerla oficial» manda `POST /api/eval/candidates/{id}/promote` con `confirm: true`. La candidata vive en la tabla `eval_recordings` de Postgres. `eval_jobs.promote()` se niega si la candidata ya es oficial, si el caso no está o si su huella ya no coincide (ADR-0082, «Hacer oficial una candidata desde el escritorio»).

## Ver también

- [Guía: regrabar un caso](guia-regrabar-un-caso)
- [Guía: hacer oficial una candidata](guia-hacer-oficial-una-candidata)
- [Glosario: candidata](glosario#grabacion-candidata)
- [Glosario: huella](glosario#huella)
