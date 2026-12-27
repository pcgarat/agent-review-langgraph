---
title: Ayuda del escritorio
order: 0
kind: indice
summary: Cómo usar la ayuda y qué secciones del escritorio tienen ya la suya.
---

Esta es la ayuda del escritorio de Agent Code Reviewer. Está escrita para quien usa el escritorio, aunque no conozca el proyecto. El detalle técnico va aparte, en recuadros que te puedes saltar.

## Cómo se abre

- **El botón de ayuda**, el del signo de interrogación arriba a la derecha, junto a «Ver» y «Salir». Abre la página de la pantalla que tienes delante.
- **La tecla F1** hace lo mismo que el botón.
- **Pasar el ratón por encima** de una columna, una etiqueta de color o un botón muestra una explicación corta, con el enlace «Más en el glosario».

La ayuda se abre en un panel al lado de la pantalla, no encima. Así puedes leer la explicación sin dejar de ver lo que estás mirando. Puedes moverlo, ensancharlo o cerrarlo como cualquier otra pestaña.

## Cómo se navega

- **El índice de la izquierda** lista las páginas de la sección: el manual, las pantallas y el glosario.
- **El selector de sección** cambia a la ayuda de otra parte del escritorio.
- **La ruta de arriba** dice dónde estás y te deja volver a la portada.
- **Atrás y adelante** recorren las páginas que has visitado en el panel.
- **Anterior y siguiente**, al final de cada página, pasan a la de al lado. Con ellos se lee el manual de seguido.

Los recuadros de colores destacan lo importante:

> [!TIP]
> Un consejo práctico.

> [!WARNING]
> Algo que gasta dinero o que no se puede deshacer.

> [!TECH]
> Detalle técnico para quien quiera saber cómo funciona por dentro. Se puede saltar.

## Secciones

| Sección | Ayuda |
|---|---|
| [Evaluaciones](../evaluaciones/index) | Sí: un manual de diez capítulos, cuatro pantallas y el glosario |
| Lanzar | Todavía no |
| Reviews | Todavía no |
| Bandeja | Todavía no |
| Configuración | Todavía no |

Si abres la ayuda desde una sección que aún no tiene la suya, llegas a esta página.

> [!TECH]
> Las páginas son ficheros de texto en `src/agent_review/help/`. Lo que sale al pasar el ratón es el primer párrafo de cada entrada del glosario. Se corrigen con un commit, sin recompilar el escritorio.
