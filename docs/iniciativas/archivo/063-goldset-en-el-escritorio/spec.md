Última modificación: 2026-12-08 | Creado: 2026-12-08

# El gold set se lanza desde el escritorio

> **Estado:** implementada
>
> **Implementada:** 2026-12-08. El lanzamiento vive en `goldset.py`, en `web` y
> en Lanzar del escritorio. La PR #91 está en `main`.

La petición del 2026-12-08: poder lanzar el gold set en el panel escritorio y
que cada caso tenga su ficha, como el resto de reviews.

## Objetivo

Quien opera el escritorio encola el gold set y abre cada caso en la ficha de
una review: el grafo, el gasto y la salida de los modelos publicados.

## No-objetivos

- No se calcula recall, precisión ni dominancia. Eso sigue en `make eval`.
- No se regraba `recorded.json` desde el panel.
- No se cambia el matcher ni las etiquetas.
- No se lanza con el motor `claude`.

## Decisiones

| Id | Decisión |
|---|---|
| D1 | Cada caso es una review `goldset/<directorio>` con el motor `llm`, el SHA del caso y un `pipeline_id` nuevo por clic. [ADR-0064](../../../adr/0064-goldset-en-el-escritorio.md). |
| D2 | El worker lee el diff y los fixtures. No publica, no avisa y el techo de esa ejecución es `report`. |
| D3 | La ficha es la que ya tienen las reviews. El botón está en Lanzar y pide confirmación porque gasta tokens. |

## Diseño

`POST /api/goldset/launch` encola. El worker, al tomar el job, sustituye el VCS
y baja el techo solo para ese montaje. El escritorio abre la primera clave en
la ficha principal y el resto en pestañas.

## Riesgos

- Un clic de más paga otra review completa. El diálogo lo dice antes de encolar.
- La foto de diales de la ficha sigue siendo lo publicado. El diario anota que
  esta ejecución solo informa.
- Un worker viejo no entiende `goldset` e iría al VCS con un repo que no existe.
  Falla cerrado; no comenta en el PR del que salió el caso.

## Criterios de hecho

- El operador lanza el gold set desde Lanzar y cada caso aparece como review.
- La ficha que se abre es la de una review, con su clave.
- El job no lleva el repo real del caso y el adaptador no escribe comentarios.
- Un lector no puede lanzarlo. Sin casos, no se encola nada.

## Preguntas abiertas

Ninguna.
