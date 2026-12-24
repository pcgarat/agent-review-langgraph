---
title: Ayuda del escritorio
order: 0
kind: indice
summary: Cómo usar la ayuda y qué secciones del escritorio tienen ya la suya.
---

Esta es la ayuda del escritorio de Agent Code Reviewer. Explica qué ves en cada pantalla, qué significa cada palabra y cómo hacer cada operación, paso a paso. Está escrita para quien usa el escritorio. Si quieres bajar al detalle técnico, cada página tiene un apartado «Para profundizar» y recuadros técnicos.

## Cómo se abre

- **El botón de ayuda**, el del signo de interrogación arriba a la derecha, junto a «Ver» y «Salir». Abre la página de la pantalla que tienes delante.
- **La tecla F1** hace lo mismo que el botón.
- **Los tooltips**. Pasa el ratón por encima de una columna, una etiqueta de color o un botón: sale una definición corta y el enlace «Más en el glosario».

La ayuda se abre en un panel al lado de la pantalla, no encima. Así puedes leer la explicación sin dejar de ver lo que estás mirando. Puedes moverlo, ensancharlo o cerrarlo como cualquier otra pestaña.

## Cómo se navega

- **El árbol de la izquierda** lista las páginas de la sección: el glosario, las pantallas y las guías.
- **El selector de sección** cambia a la ayuda de otra parte del escritorio.
- **Las migas de pan**, arriba, dicen dónde estás y te dejan subir.
- **Atrás y adelante** recorren las páginas que has visitado en el panel.
- **Anterior y siguiente**, al final de cada pantalla y de cada guía, pasan a la de al lado.
- **Ver también**, al final de cada página, lleva a las páginas relacionadas.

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
| [Evaluaciones](../evaluaciones/index) | Sí: glosario, cuatro pantallas y diez guías |
| Lanzar | Todavía no |
| Reviews | Todavía no |
| Bandeja | Todavía no |
| Configuración | Todavía no |

Si abres la ayuda desde una sección que aún no tiene la suya, llegas a esta página.

## Para profundizar

La ayuda son ficheros markdown del servidor, en `src/agent_review/help/`, uno por página. La API los sirve en `GET /api/help` (el índice) y `GET /api/help/{seccion}/{pagina}`; los tooltips salen de `GET /api/help/{seccion}/terminos`, que extrae la definición corta de cada entrada del glosario. Se corrigen con un commit, sin recompilar el escritorio. El diseño está en la iniciativa 084, «La ayuda del escritorio, empezando por Evaluaciones».

## Ver también

- [Qué es la sección Evaluaciones](../evaluaciones/index)
- [Glosario de Evaluaciones](../evaluaciones/glosario)
