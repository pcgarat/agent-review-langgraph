---
title: Evaluaciones
order: 0
kind: indice
summary: Para qué sirve medir la review, qué pantallas tiene la sección y por dónde empezar.
---

La sección Evaluaciones sirve para medir la calidad de la review automática. Se pasa la review por unos casos de prueba cuyas respuestas correctas conocemos, el [gold set](glosario#gold-set), y se cuenta qué encontró, qué se dejó y qué se inventó. Cada medición queda guardada como una [corrida](glosario#corrida) que puedes reabrir y comparar.

## Para qué sirve medir

- **Antes de cambiar algo** (una guía, un prompt, un dial o el código), para tener el número de partida.
- **Después del cambio**, para ver si mejora, empeora o da igual.
- **Antes de un commit**, para comprobar que no se rompe nada grave: la [guardia](glosario#guardia).
- **Cuando una review real sale mal**, para reproducir el problema en un caso controlado.

## Las pantallas

| Pantalla | Cómo se llega | Para qué sirve |
|---|---|---|
| [Lista de corridas](pantalla-corridas) | Panel de control, pestaña Evaluaciones del menú izquierdo | Ver las mediciones guardadas y abrir una |
| [Corrida](pantalla-corrida) | Pulsa una corrida de la lista | Leer el resultado caso a caso y compararlo con otra |
| [Gold set](pantalla-gold-set) | Botón «Gold set» de la lista | Ver los casos y sus grabaciones, y lanzar una medida |
| [Candidata](pantalla-candidata) | Pulsa una candidata en el gold set | Ver una grabación nueva y decidir si se queda |

Las pantallas de corrida, gold set y candidata se abren como pestañas en el grupo central y se pueden cerrar.

## Las guías

1. [Leer una corrida](guia-leer-una-corrida): de la conclusión a la causa de cada etiqueta.
2. [Pasar la guardia antes de un commit](guia-pasar-la-guardia).
3. [Medir contra el modelo real sin grabar](guia-medir-en-vivo).
4. [Regrabar un caso cuya huella ya no casa](guia-regrabar-un-caso).
5. [Promover una candidata al repositorio](guia-promover-una-candidata).
6. [Comparar dos corridas](guia-comparar-corridas).
7. [Diagnosticar una etiqueta fallida](guia-diagnosticar-una-etiqueta).
8. [Lanzar el gold set como reviews](guia-lanzar-como-reviews).
9. [Correr el banco](guia-correr-el-banco).
10. [Medir solo algunos casos, con herramientas o con verificador](guia-medir-parte-del-gold-set).

## Por dónde empezar

Si nunca has usado esta sección, este recorrido te deja entendiendo lo esencial en un rato:

1. Lee en el glosario cuatro entradas: [gold set](glosario#gold-set), [corrida](glosario#corrida), [recall](glosario#recall) y [compuerta](glosario#compuerta).
2. Abre una corrida de la lista y sigue la guía [leer una corrida](guia-leer-una-corrida). La página de la [pantalla corrida](pantalla-corrida) trae un ejemplo leído fila a fila.
3. Abre el [gold set](pantalla-gold-set) y mira qué casos hay y qué grabaciones tienen.
4. Si tienes el rol de [operador](glosario#operador), lanza un Replay: no gasta. Sigue la guía [pasar la guardia](guia-pasar-la-guardia).

> [!TIP]
> Replay y Banco no gastan nada: puedes lanzarlos cuantas veces quieras. En vivo, Regrabar y «Lanzar como reviews» llaman al modelo y siempre te piden confirmación antes.

## Quién puede hacer qué

Con cualquier sesión se ven las corridas, el gold set, las candidatas y esta ayuda. Para medir, regrabar o lanzar hace falta el rol de [operador](glosario#operador). Promover una candidata no se hace desde el escritorio: es una orden de consola.

## Para profundizar

Todo lo que hace esta sección se puede hacer también desde la consola, con las mismas funciones:

| Escritorio | Consola |
|---|---|
| Medir, Replay | `make eval` |
| Medir, Replay con Estricta | `make eval STRICT=1` |
| Medir, En vivo | `make eval LIVE=1` |
| Medir, Regrabar | `make eval RECORD=1` (pero desde el escritorio queda como candidata) |
| Medir, Banco | `make eval-banco` |
| Promover una candidata | `make eval-promover CANDIDATA=gr-…` |

El escritorio no mide: encola un trabajo en la cola `reviews:evals` y el servicio `eval-worker` lo corre con el mismo `run_eval()` que la consola (`agent_review/eval_jobs.py`). Las corridas y las candidatas se guardan en Postgres. Las decisiones están en ADR-0071, «Una medición del gold set es una corrida», y ADR-0078, «El gold set se opera desde el escritorio».

## Ver también

- [Glosario de Evaluaciones](glosario)
- [Portada de la ayuda](../inicio/index)
