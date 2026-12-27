---
title: Evaluaciones
order: 0
kind: indice
summary: Para qué sirve medir la review, qué pantallas tiene la sección y por dónde empezar.
---

La sección Evaluaciones sirve para medir la calidad de la review automática. Se pasa la review por unos casos de prueba cuyas respuestas correctas conocemos, los [casos de referencia](glosario#casos-de-referencia), y se cuenta qué encontró, qué se dejó y qué se inventó. Cada vez queda guardada una [medición](glosario#medicion) que puedes reabrir y comparar.

## Para qué sirve medir

- **Antes de cambiar algo** (una guía, un prompt, un dial o el código), para tener el número de partida.
- **Después del cambio**, para ver si mejora, empeora o da igual.
- **Antes de un commit**, para comprobar que no se rompe nada grave: la [prueba de regresión](glosario#prueba-de-regresion).
- **Cuando una review real sale mal**, para reproducir el problema en un caso controlado.

## Las pantallas

| Pantalla | Cómo se llega | Para qué sirve |
|---|---|---|
| [Lista de mediciones](pantalla-mediciones) | Panel de control, pestaña Evaluaciones del menú izquierdo | Ver las mediciones guardadas y abrir una |
| [Medición](pantalla-medicion) | Pulsa una medición de la lista | Leer el resultado caso a caso y compararlo con otra |
| [Casos de referencia](pantalla-casos-de-referencia) | Botón «Casos de referencia» de la lista | Ver los casos y sus grabaciones, y lanzar una medida |
| [Candidata](pantalla-candidata) | Pulsa una candidata en los casos de referencia | Ver una grabación nueva y decidir si se queda |

Las pantallas de medición, casos de referencia y candidata se abren como pestañas en el grupo central y se pueden cerrar.

## Las guías

1. [Leer una medición](guia-leer-una-medicion): del resultado al motivo de cada anotación.
2. [Pasar la prueba de regresión antes de un commit](guia-pasar-la-prueba-de-regresion).
3. [Medir contra el modelo real sin grabar](guia-medir-en-vivo).
4. [Regrabar un caso cuya grabación está desactualizada](guia-regrabar-un-caso).
5. [Hacer oficial una candidata](guia-hacer-oficial-una-candidata).
6. [Comparar dos mediciones](guia-comparar-mediciones).
7. [Diagnosticar una anotación fallida](guia-diagnosticar-una-anotacion).
8. [Lanzar reviews completas de los casos de referencia](guia-lanzar-reviews-completas).
9. [Hacer una comparativa](guia-hacer-una-comparativa).
10. [Medir solo algunos casos, leyendo otros ficheros o con verificador](guia-medir-parte-de-los-casos).

## Por dónde empezar

Si nunca has usado esta sección, este recorrido te deja entendiendo lo esencial en un rato:

1. Lee en el glosario cuatro entradas: [casos de referencia](glosario#casos-de-referencia), [medición](glosario#medicion), [encontrados](glosario#encontrados) y [control obligatorio](glosario#control-obligatorio).
2. Abre una medición de la lista y sigue la guía [leer una medición](guia-leer-una-medicion). La página de la [pantalla medición](pantalla-medicion) trae un ejemplo leído fila a fila.
3. Abre los [casos de referencia](pantalla-casos-de-referencia) y mira qué casos hay y qué grabaciones tienen.
4. Si tienes el rol de [operador](glosario#operador), lanza una Repetición: no gasta. Sigue la guía [pasar la prueba de regresión](guia-pasar-la-prueba-de-regresion).

> [!TIP]
> La Repetición y la Comparativa no gastan nada: puedes lanzarlas cuantas veces quieras. En vivo, Regrabar y «Lanzar reviews completas» llaman al modelo y siempre te piden confirmación antes.

## Quién puede hacer qué

Con cualquier sesión se ven las mediciones, los casos de referencia, las candidatas y esta ayuda. Para medir, regrabar, lanzar, hacer oficial una candidata o subir la rama hace falta el rol de [operador](glosario#operador).

## Para profundizar

Todo lo que hace esta sección se puede hacer también desde la consola, con las mismas funciones:

| Escritorio | Consola |
|---|---|
| Medir, Repetición | `make eval` |
| Medir, Repetición con «Fallar si falla un control» | `make eval STRICT=1` |
| Medir, En vivo | `make eval LIVE=1` |
| Medir, Regrabar | `make eval RECORD=1` (pero desde el escritorio queda como candidata) |
| Medir, Comparativa | `make eval-banco` |
| Hacer oficial una candidata | `make eval-promover CANDIDATA=gr-…` (escribe; el escritorio también hace el commit) |
| Subir la rama | `git push` (el escritorio enseña el resumen y pide confirmación) |

El escritorio no mide: encola una medición en la cola `reviews:evals` y el servicio `eval-worker` la corre con el mismo `run_eval()` que la consola (`agent_review/eval_jobs.py`). Las mediciones y las candidatas se guardan en Postgres. Las decisiones están en ADR-0071, «Una medición del gold set es una corrida», ADR-0078, «El gold set se opera desde el escritorio», y ADR-0082, «Hacer oficial una candidata desde el escritorio» (los ADR conservan los nombres de entonces).

## Ver también

- [Glosario de Evaluaciones](glosario)
- [Portada de la ayuda](../inicio/index)
