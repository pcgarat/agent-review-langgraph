Última modificación: 2026-12-31 | Creado: 2026-12-27

# Plan: el analista trabaja solo desde el escritorio

## Overview

Lo primero es comprobar que Claude Code puede hacer una sesión entera dentro de un
contenedor, porque todo lo demás depende de eso. Después se cierra el camino hasta el PR
(corte 1), se añade el `juez` (corte 2) y solo entonces se deja que aplique algo sin una
persona (corte 3). Nada se publica solo antes de que el `juez` exista. El qué está en la
[spec](spec.md) y las tareas, en el [todo](todo.md).

## Decisiones de implementación

- **Paquete `agent_review/analyst/`:** `queue` y `store` (sesiones), `workspace` (clon y
  rama), `session` (subproceso), `guard` (comprobación de la rama), `publish` (push y PR)
  y `judge`. Los puertos se inyectan, para probarlos sin red, sin GitHub y sin Claude.
- **Etapa propia del `Dockerfile`,** desde la de `claude-runner`, con `uv`, Node y `make`.
  El contenedor corre con un usuario sin privilegios para Claude y otro para el proceso
  que guarda el token de GitHub: con `Bash`, compartir usuario sería compartir el token.
- **La pasarela se decide con una prueba (AN2).** Se intenta reutilizar `nan-gateway`; si
  no puede cortar por sesión, se escribe un proxy pequeño que cuenta y corta.
- **Las sesiones van en Postgres** y la cola en Redis, con las reglas de `reviews:evals`:
  de una en una y sin repetir lo que quedó a medias.
- **El `juez` reutiliza el examen y la medida de apartados** de la 088, con el harness de
  `main` y el grafo de la rama en un subproceso aparte.
- **Las rutas protegidas son una lista en `guard`,** con un test que falla si aparece un
  módulo `eval_*` nuevo sin clasificar.
- **Las pruebas de `make ci` no llaman a ningún modelo.** Claude se sustituye por un
  ejecutable falso, como en `claude-runner`.

## Orden y dependencias

```mermaid
flowchart LR
    P["088 en main"] --> A["A · prueba<br/>en contenedor"]
    A --> B["B · sesión y PR"]
    B --> C["C · escritorio"]
    B --> D["D · juez"]
    C --> E["E · automático"]
    D --> E
    H["cinco apartados"] --> E
```

- El clon sale de `main`, así que **la 088 tiene que estar mergeada** antes del bloque A.
- El token de GitHub hace falta en AN9; hasta ahí se trabaja sin él.
- C y D van en paralelo.
- El bloque H de la [091](../../091-asistente-del-escritorio/todo.md) (barrido y examen desde
  el escritorio) se revisa al cerrar C, por si ya sobra.

## Checkpoints

- **A.** Una sesión lanzada a mano en el contenedor corre `make ci` y un examen en vivo, y
  la pasarela corta en el tope.
- **B.** Una sesión termina en un PR real sin consola de por medio.
- **C.** Un operador la lanza, la sigue y la cancela desde el escritorio.
- **D.** El PR trae la tabla del `juez`, y una rama que toca el examen no se juzga.
- **E.** Con `aplica` y cinco apartados, una mejora se publica sola y se deshace con un
  botón.

## Riesgos

- **El examen en vivo cuesta más de lo previsto.** AN3 lo mide y de ahí salen los topes de
  fábrica.
- **`make ci` tarda demasiado en el contenedor.** Las dependencias se guardan en el volumen
  y Claude corre los tests de lo que toca antes que la suite entera.
- **El código de la rama corre donde están los apartados.** Mitigación: el hijo no tiene
  base, git ni red salvo la pasarela, y solo el padre escribe el veredicto.
- **Sin apartados el corte 3 no se puede estrenar.** Se construye y se prueba con dobles;
  se enciende cuando existan.
