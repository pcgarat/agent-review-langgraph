---
name: panel-de-iniciativas
description: >
  Rehace el canvas panel-iniciativas con el estado real de las iniciativas:
  spec (borrador, aprobada, implementada), plan, casillas abiertas y cerradas,
  y la cola acordada. Usar al cerrar o abrir una tarea de un todo.md, al
  cambiar el estado de una spec, al archivar, crear o retirar una iniciativa,
  al pedir el estado del proyecto o del panel, y al terminar un corte de una
  iniciativa activa.
---

# Panel de iniciativas

El panel es un canvas, no un markdown del repo. La fuente es el árbol de
trabajo, no el tablero de GitHub.

Canvas, ruta exacta:

`/home/pacogarat/.cursor/projects/home-pacogarat-projects-reviews/canvases/panel-iniciativas.canvas.tsx`

## Cuándo rehacerlo

Sí, en el mismo cambio, si tocas cualquiera de estos:

- una casilla de `docs/iniciativas/**/todo.md`
- la línea `> **Estado:**` de una spec
- el índice `docs/iniciativas/README.md` (alta, archivo, retirada)
- el usuario pide el estado del proyecto, la cola o el panel

No, si el cambio no mueve iniciativas ni tareas. No lo rehagas «por si acaso»
en un arreglo de código que no cierra ninguna casilla.

## Cómo rehacerlo

1. Lee las carpetas `docs/iniciativas/[0-9]*` (no `archivo/`). De cada una:
   estado de la spec, si hay `plan.md`, casillas `- [ ]` y `- [x]`, y el título.
2. Cuenta las de `archivo/` y los números que el índice llama retirados.
3. Sustituye los datos del canvas (corte con la fecha de hoy, stats, barras,
   tabla de iniciativas, bloques de tareas). No dejes una cifra del corte
   anterior.
4. Conserva las tres vistas (`cola`, `iniciativas`, `tareas`), los componentes
   de `cursor/canvas` y la prohibición de hex, gradientes y emojis. Un import
   que no exista en `cursor/canvas` rompe el panel.
5. No crees otro `.canvas.tsx` ni un markdown en `docs/` para este panel.

## Qué no es una tarea nueva

El todo puede seguir con casillas que la decisión del 2026-12-06 ya sacó de la
cola. El panel las enseña como «No hacer» o «Marcar hecha», no como trabajo:

- 024: LB1, A6, R1, B1, A1–A5 y D1 no se hacen. La lista de mensajes no tiene
  iniciativa desde la reescritura de 042 (2026-12-07). No se parte la review
  en fases.
- 040 IM15: el selector ya existe. Se marca hecha; no se crea la sección
  «Operación».
- 041 N7: la ficha ya no edita el sistema. Se cierra en el todo con esa frase.
- 010, 014, 015, 018, 023, 031 y 038 están retiradas. No vuelven a la cola.

Si una de esas casillas se tacha de verdad, desaparece del panel. Si aparece
una casilla nueva, entra con su ID y se dice si está en la cola.

## La cola

El orden por defecto, mientras el usuario no lo cambie:

1. Lo que quede de código o de despliegue de la iniciativa en curso.
2. Huecos cuyo backend ya está (034, aviso IM17) antes que un editor o un
   puerto nuevo.
3. 042, implementar el plan (spec aprobada el 2026-12-07). La lista de
   mensajes no está en esa spec y no entra en la cola.
4. D6, solo si hay un `production`.
5. Smokes de `make up` (ME21, AR22, C6, R4, CR9, IM19). No adelantan al
   producto.

La P7 (rotar la clave de `nan.builders`) se dio por hecha el 2026-12-24 y ya no
entra en la cola.

El tablero `agent-review-langgraph`
(`https://github.com/users/pcgarat/projects/1`) y el issue 00 pueden ir por
detrás. El canvas lo dice cuando no coinciden. No los reescribas salvo que el
usuario lo pida.
