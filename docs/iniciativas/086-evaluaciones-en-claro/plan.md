Última modificación: 2026-12-24 | Creado: 2026-12-24

# Plan: Evaluaciones en claro

Spec: [spec.md](spec.md). Todo: [todo.md](todo.md).

## Overview

Dos cambios sobre las mismas pantallas, en este orden: primero el dato que le
falta a la lista (los casos de cada medición), después el vocabulario y el nombre
de cada medición en el escritorio, y al final la ayuda y `CONTEXT.md` con los
nombres nuevos. Los códigos guardados no cambian en ningún paso.

## Decisiones de implementación

- **Una tabla, no textos sueltos.** `escritorio/src/help/evalTerms.ts` pasa a
  exportar, por familia (resultado, modo de medición, modo del formulario,
  configuración, control, motivo, dificultad, estado del trabajo), un
  `{ label, term }` por código, y funciones `conclusionLabel(code)`,
  `gateLabel(code)`… El código desconocido sale tal cual: un valor nuevo de la API
  se ve, aunque sea feo, en vez de desaparecer.
- **`runLabel.ts` es puro** (sin React) para probarlo sin montar nada: recibe el
  resumen y devuelve `{ what, scope, scopeFull, when, whenShort }`. La fecha se
  formatea con `Intl.DateTimeFormat('es-ES')` en la zona del navegador; los tests
  fijan `TZ`.
- **`cases` en Postgres con una segunda consulta**, `WHERE run_id = ANY(%s)`, sobre
  los ids que devolvió la primera. En memoria, de `run.cells`. `summary()` recibe
  los casos como argumento opcional para no cargar las celdas en el listado.
- **Las anclas nuevas del glosario se cambian de una vez**, con un mapa
  viejo → nuevo aplicado a la ayuda, a los `HelpTip` y a `evalTerms.ts`. El test de
  contenido (`tests/test_help_content.py`) es la red: falla si queda un ancla o un
  término sin destino.
- **Las páginas renombradas se mueven con `git mv`** para conservar la historia.
  El campo `panel` de su cabecera no cambia, así que el botón de ayuda sigue
  abriendo la página de la pantalla activa.
- **Lanzar y el estado del stack también dicen «casos de referencia»**
  (`LaunchCard.tsx`, `config/servers.ts`): es el mismo concepto, y D1 habla del
  escritorio entero. La ayuda de nodos (`NodeHelp.tsx`) habla de la review, no de
  Evaluaciones: no se toca.

## Orden y dependencias

```mermaid
flowchart LR
  A[A. API: cases] --> B[B. Escritorio: vocabulario y nombre]
  B --> C[C. Ayuda con los nombres nuevos]
  C --> D[D. CONTEXT.md y documentos vivos]
  D --> E[E. Cierre]
```

- B necesita `cases` de A para el alcance.
- C necesita las anclas y nombres definitivos de B (los `HelpTip` apuntan a ellas).
- D cierra el vocabulario del dominio cuando la ayuda ya lo usa.

## Checkpoints

- **A:** `GET /api/eval-runs` trae `cases` en memoria y en Postgres; tests en verde.
- **B:** las pantallas de Evaluaciones no enseñan ningún código de D2; la lista
  enseña nombre, alcance, fecha y resultado; tests del escritorio en verde.
- **C:** la ayuda usa los nombres nuevos, sin enlaces ni anclas rotos;
  `test_help_content` en verde.
- **D:** `CONTEXT.md` y `docs/operacion.md` §5 al día; `make docs-check` en verde.
- **E:** `make ci` en verde y la lista real comprobada en el escritorio.

## Riesgos

- **Reescribir 16 páginas de ayuda** puede dejar frases con el término viejo. Se
  busca cada término viejo con `rg` al final de C; los únicos que quedan son los
  de «Para profundizar», que nombran el código.
- **Tests del escritorio que buscan textos viejos** («Gold set», «Compuertas»…):
  se actualizan en el mismo bloque que el texto.
- **Zona horaria en los tests** de `runLabel`: sin fijarla, la hora depende de la
  máquina. Se fija en el test.
