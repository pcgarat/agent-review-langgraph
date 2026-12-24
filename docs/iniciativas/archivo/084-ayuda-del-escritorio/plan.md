Última modificación: 2026-12-24 | Creado: 2026-12-24

# Plan: la ayuda del escritorio, empezando por Evaluaciones

## Overview

Tres piezas independientes que se juntan al final: el contenido en markdown
(`src/agent_review/help/`), la API que lo sirve (`web/help_api.py`) y el
escritorio que lo pinta (panel de ayuda, botón, `F1` y `HelpTip`). La spec es
[spec.md](spec.md).

## Decisiones de implementación

- **Formato de página.** Cabecera YAML entre `---` con `title`, `order`, `kind`
  (`indice`, `glosario`, `pantalla` o `guia`) y, en las pantallas, `panel`: el
  componente de Dockview (`evalNav`, `eval`, `goldset`, `candidate`). El resto es
  markdown con GFM.
- **Términos del glosario.** Un encabezado con `{#id}` al final es un término;
  su definición corta es el primer párrafo que le sigue. El glosario agrupa con
  `##` y define con `###`. La API devuelve los términos ya extraídos, para que
  el escritorio no tenga que parsear el glosario para un tooltip.
- **Enlaces internos.** `pagina` o `pagina#ancla` (misma sección) y
  `../seccion/pagina` (otra sección). El panel los intercepta y navega; los
  `http(s)` abren pestaña nueva.
- **Avisos.** Una cita que empieza por `[!TIP]`, `[!NOTE]`, `[!WARNING]` o
  `[!TECH]` se pinta como `Alert` de antd; `[!TECH]` es el bloque «Para
  profundizar».
- **Contexto.** El escritorio pide el índice una vez, lo guarda en memoria y
  busca la página cuyo `panel` es el componente del panel activo. Si no hay, el
  índice de la sección del menú activo; si tampoco, la portada con el aviso.
- **Tooltips.** `HelpTip` pide los términos de la sección una vez (caché en
  memoria) y pinta un `Tooltip` con la definición corta y «Más en el glosario».
  Un `id` que no existe se ve en el test, no en producción.
- **Ubicación del panel.** Panel `help`, cerrable, a la derecha del grupo de la
  ficha. Una sola instancia: el botón la reutiliza y la lleva a la página.

## Orden y dependencias

```mermaid
graph LR
  A[Bloque A: API y estructura] --> C[Bloque C: panel y botón]
  B[Bloque B: contenido] --> D[Bloque D: tooltips]
  C --> D
  D --> E[Bloque E: documentación y cierre]
```

A y B se pueden hacer a la vez: la API solo necesita una página de prueba.

## Checkpoints

- **Tras A.** `pytest tests/test_web_help_api.py` en verde; `make docs-check`
  acepta `src/agent_review/help/**`.
- **Tras B.** Todas las páginas cargan por la API y cada enlace interno apunta a
  una página o ancla que existe (test).
- **Tras C.** El botón y `F1` abren la página de cada una de las cuatro
  pantallas; navegación, migas, índice de página, anterior y siguiente.
- **Tras D.** Cada `HelpTip` del escritorio usa un `id` del glosario (test).
- **Tras E.** `make ci` en verde y los documentos vivos al día.

## Riesgos

- **Enlaces rotos dentro de la ayuda.** Un test de Python recorre todas las
  páginas y comprueba enlaces y anclas.
- **El texto de la ayuda contradice al código.** Las guías se escriben leyendo
  el código de las pantallas y de `eval_jobs`, `eval_runs` y `eval_api`, no de
  memoria; los números de los ejemplos salen de una corrida real.
- **Tamaño del bundle.** `react-markdown` y `remark-gfm` se cargan con el panel
  de ayuda (import diferido), no en el arranque.
