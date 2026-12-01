Última modificación: 2026-10-29 | Creado: 2026-10-29

# Plan: la transcripción del CLI se lee como en Claude Code

## Overview

Todo ocurre en el frontend y en dos capas: un reducer puro que convierte las
líneas del SSE en un árbol de bloques, y una vista que pinta ese árbol. El reducer
se prueba solo, sobre los recortes reales de TC12, y la vista, con la ficha
entera. Ni el servidor ni el SSE cambian. Spec: [spec.md](spec.md).

## Decisiones de implementación

- **Estado normalizado.** `Transcript` guarda `root` (claves de los bloques de la
  raíz), `blocks` (`Map` de clave a bloque), `children` (`Map` del id de un
  `Agent` a las claves de sus hijos), `seen` (los `uuid` aplicados), el `cwd` del
  `system/init`, el primer y el último `timestamp`, y los `result` de la raíz.
  `children` acepta un padre que todavía no existe: así el hijo «espera en un
  aparte» (TC5) sin estructura aparte, y al acabar el stream los grupos sin padre
  se pintan en la raíz.
- **Copia por lote, no por línea.** `applyLines(state, lines)` copia `root`,
  `blocks`, `children` y `seen` una sola vez, la primera vez que una línea del
  lote cambia algo, y muta esa copia. Si ninguna línea cambia nada, devuelve el
  mismo objeto (TC1, R8). Un bloque nunca se muta: se sustituye. `applyEvent` es
  `applyLines` con una línea.
- **El panel agrupa las líneas por frame.** `ClaudePanel` acumula en un `ref` y
  aplica el lote en un `requestAnimationFrame`. Los 12.000 eventos que llegan al
  abrir una ficha vieja son unos pocos lotes, no 12.000 renders.
- **El fin de stream no entra en el reducer.** La vista recibe `ended` (el
  `status` `done` del hook) y de ahí salen «sin resultado» (TC9), los hijos
  huérfanos en la raíz y el pie sin `result`.
- **Titulares y vistas de código son funciones puras** en `claudeTranscript.ts`
  (`toolHeadline`, `readLines`, `isDiff`, `finalAnswer`, `footerText`), para
  probarlas sin DOM.
- **Markdown.** `react-markdown` con `remark-gfm`, `disallowedElements={['img']}`
  y el `urlTransform` por defecto. El `pre` se sustituye por la vista de código,
  que lee el lenguaje de la clase `language-*` del `code` hijo.
- **Autoscroll.** La dependencia es `rootCount`: bloques de la raíz más la
  respuesta final y el pie.
- **IDs de tarea:** `TX` (transcripción).

## Orden y dependencias

```mermaid
flowchart LR
    A["Bloque A<br/>reducer y tests"] --> B["Bloque B<br/>vista y panel"]
    B --> C["Bloque C<br/>docs y cierre"]
```

## Checkpoints

- **A:** los tres recortes de TC12 producen el árbol esperado; 10.000 eventos de
  servicio devuelven el mismo objeto; una línea repetida no cambia el estado.
- **B:** `make frontend-check` en verde. La ficha pinta titulares cerrados, prosa
  con markdown, código con canal y diff, y el pie.
- **C:** `make docs-check` en verde, spec `implementada` e índice al día.

## Riesgos

Los de la spec §6. Además: `react-markdown` y `remark-gfm` arrastran `unified` y
suman unos 166 kB (50 kB gzip). La vista se carga con `lazy` desde `ClaudePanel`:
solo la descarga la ficha de una review con el motor `claude`.
