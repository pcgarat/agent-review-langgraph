Última modificación: 2026-12-24 | Creado: 2026-12-24

# La ayuda del escritorio, empezando por Evaluaciones

> **Estado:** implementada (2026-12-24)
>
> **Implementada:** 2026-12-24, con el PR #130. El contenido está en
> `src/agent_review/help/`, la API en `src/agent_review/web/help_api.py` y el
> botón, el panel y los tooltips en `escritorio/src/help/`.

## Objetivo

Que quien abre una pantalla del escritorio pueda entender lo que ve sin leer el
código ni los ADR. Hoy la ficha de una corrida enseña `compuertas`, `replay`,
`escritorio`, `sha256:…`, «la guardia estricta fallaría», `trampa`, `revisor`,
`inválida` o `0.6667` sin decir qué significan ni qué hacer con ello. Los
términos están definidos en `CONTEXT.md` y en los ADR 0066, 0071 y 0078, pero
escritos para quien desarrolla, no para quien opera.

La iniciativa añade tres cosas:

1. **Un botón de ayuda** en la barra de título, a la izquierda de «Ver» y
   «Salir». Es el mismo en todas las pantallas: abre la ayuda de la sección y la
   pantalla que tienes delante. Desde ahí se navega a la ayuda de las demás.
2. **La ayuda, escrita en markdown y servida por el servidor.** Por sección: un
   glosario, una página por pantalla y guías paso a paso de cada operación.
3. **Tooltips** en cada término, columna, etiqueta y control de las pantallas
   de la sección, con un enlace a su entrada del glosario.

Este corte solo escribe la sección **Evaluaciones**. El mecanismo (botón, panel,
API, tooltips) sirve para todas; las demás secciones dicen «aún no tiene ayuda»
y enlazan al índice.

## No-objetivos

- Escribir la ayuda de Lanzar, Reviews, Bandeja o Configuración. Cada una será
  un corte posterior con el mismo mecanismo.
- Cambiar el comportamiento de las pantallas de Evaluaciones. Solo se añaden
  tooltips, iconos de ayuda y enlaces a la ayuda.
- Un buscador de texto completo dentro de la ayuda. El índice y el glosario
  bastan para una sección; se revisa cuando haya varias.
- Editar la ayuda desde el escritorio. Es un fichero versionado: se cambia con
  un commit.
- Ayuda en el modo ejemplo (sin servidor). El panel dice que la ayuda necesita
  el servidor.
- Sustituir `CONTEXT.md`. El glosario del repo sigue siendo el de quien
  desarrolla; el de la ayuda es el de quien opera (ver Riesgos).

## Decisiones

- **D1 (2026-12-24).** La ayuda vive en `src/agent_review/help/`, un markdown
  por página, y la sirve la API web. El escritorio la pide y la pinta; no la
  lleva empaquetada. Así se corrige un texto sin recompilar el escritorio.
- **D2 (2026-12-24).** Se abre en un **panel de Dockview** («Ayuda»), a la
  derecha del grupo principal, no en un cajón modal. Así se lee la ayuda con la
  pantalla al lado, que es justo lo que hace falta para entenderla. Si ya está
  abierto, el botón lo trae al frente y lo lleva a la página de la pantalla
  activa.
- **D3 (2026-12-24).** El contexto es **el panel activo**. Cada pantalla declara
  su página de ayuda; el botón abre la de la pestaña que tiene el foco y, si no
  tiene, la de la sección del menú activo. Ejemplo: con la ficha de una corrida
  delante, abre «Pantalla: corrida»; con el gold set, «Pantalla: gold set».
- **D4 (2026-12-24).** **El glosario es la única fuente de los tooltips.** Cada
  entrada lleva un identificador estable y su primer párrafo es la definición
  corta. El tooltip enseña esa definición y un enlace «Más en el glosario» que
  abre la entrada. Una definición no se escribe dos veces.
- **D5 (2026-12-24, P1).** El markdown se pinta en el escritorio
  con `react-markdown` y `remark-gfm` (tablas, listas de tareas), mapeado a los
  componentes de tipografía de antd para que siga el tema claro u oscuro. Los
  enlaces entre páginas de la ayuda navegan dentro del panel; los externos abren
  pestaña nueva. No se inyecta HTML crudo.
- **D6 (2026-12-24).** Lo lee cualquier usuario con sesión, también el rol
  lectura. Las guías marcan qué pasos exigen el rol operador.

- **D7 (2026-12-24).** La ayuda está en español y es una **guía de usuario**:
  cada página explica primero qué ves y qué hacer, sin jerga. Debajo, un bloque
  «Para profundizar» cuenta el detalle técnico (qué módulo lo calcula, qué
  comando de consola equivale, qué ADR lo decidió) para quien quiera bajar.
- **D8 (2026-12-24).** Las páginas se enlazan entre sí: índice general, índice
  de la sección, migas de pan, índice de la página por encabezados, «Anterior» y
  «Siguiente» dentro de cada grupo (pantallas, guías) y «Ver también» al final.
  Un aviso del tipo `> [!TIP]`, `> [!NOTE]`, `> [!WARNING]` o `> [!TECH]` se
  pinta como un recuadro.
- **D9 (2026-12-24, P2).** Conviven dos glosarios: `CONTEXT.md` para quien
  desarrolla y el de la ayuda para quien opera.
- **D10 (2026-12-24, P3).** `F1` abre lo mismo que el botón.

## Diseño

### Estructura de la ayuda

```
src/agent_review/help/
  inicio/index.md             Portada: cómo usar la ayuda, secciones
  evaluaciones/
    index.md                  Qué es la sección y mapa de pantallas y guías
    glosario.md               Todos los términos, con {#id} estable
    pantalla-corridas.md      Menú Evaluaciones: la lista de corridas
    pantalla-corrida.md       Ficha de una corrida y «Comparar con…»
    pantalla-gold-set.md      Casos, grabaciones, candidatas, Medir y Lanzar
    pantalla-candidata.md     Una grabación candidata y cómo se promueve
    guia-*.md                 Una guía por operación (lista abajo)
```

La portada es la sección `inicio` (enmienda del 2026-12-24: así todas las
rutas son `{sección}/{página}`). Cada página empieza con un bloque de cabecera YAML (`title`, `order` y, en las
pantallas, `panel`: el componente de Dockview que la abre). Los términos del
glosario son encabezados `## Término {#id}`.

### Contenido de Evaluaciones

**Glosario.** Al menos: gold set, caso, etiqueta (esperada, trampa, aceptable),
dificultad, hallazgo, corrida, conclusión (`base`, `mejora`, `empeora`,
`compuertas`, `invalida`, `no concluyente`, `muestra`, `abierta`), modo
(Replay, Live, Grabar, Banco), origen (`escritorio`, consola), configuración
(`fabrica`, `auto`), recall, precisión, cobertura, veredicto y dominancia,
compuerta, guardia y guardia estricta, medida inválida, causa (`acierto`,
`trampa`, `invisible`, `lote`, `puerta`, `roster`, `ancla`, `revisor`),
grabación versionada y candidata, huella (fingerprint), promover,
herramientas, verificador, estimación de gasto, trabajo de evaluación y sus
estados, código (`sha256:…`) y commit de la corrida, Medir frente a Lanzar como
reviews, harness y matcher.

**Pantallas.** Una página por cada una: para qué sirve, qué es cada columna,
etiqueta, aviso y botón, y qué hacer según lo que ves. La de la corrida incluye
un ejemplo leído entero: la corrida `compuertas` de la captura que abrió esta
iniciativa, fila a fila.

**Guías paso a paso.** Una por operación de la sección:

1. Leer una corrida: de la conclusión a la causa de cada etiqueta.
2. Pasar la guardia antes de un commit (Replay con «Estricta»).
3. Medir contra el modelo real sin grabar (Live) y entender la estimación de
   gasto.
4. Regrabar un caso cuya huella ya no casa (Grabar) y medir la candidata.
5. Promover una candidata al repositorio.
6. Comparar dos corridas y leer el veredicto.
7. Diagnosticar una etiqueta fallida: de la causa a la ficha de la review.
8. Lanzar el gold set como reviews y leer sus fichas.
9. Correr el banco (fábrica frente a `auto`).
10. Medir solo algunos casos, con herramientas o con verificador.

### Tooltips

Un componente `HelpTip` envuelve un término y toma su `id` del glosario. Va en:

- **Lista de corridas:** el botón Gold set, Recargar y cada corrida (la
  conclusión, el modo y el commit que enseña la línea).
- **Ficha de la corrida:** la conclusión, el modo, el origen, herramientas,
  verificador, la candidata, el commit y el código, el aviso de la guardia, la
  cabecera de cada columna (Caso, Configuración, Recall, Veredicto, Compuertas,
  Causas, Ficha), cada etiqueta de compuerta e `invalida`, cada causa y
  «Comparar con…», con sus columnas.
- **Gold set:** cada cabecera (Caso, Tamaño, Etiquetas, Grabaciones,
  Candidatas), el estado de cada grabación (casa, no casa, ilegible), los cuatro
  modos, Herramientas, Verificador, Estricta, el selector de grabación, Medir,
  Lanzar como reviews y los estados del progreso.
- **Candidata:** cada campo (Caso, Modelo, Grabada, Llamadas, Corrida de la
  grabación, Estado y sus etiquetas), «Usar en replay», «Promoverla» y la
  diferencia con la versionada.

Los tooltips que ya existen (el detalle de una compuerta o de `invalida`) se
conservan: el texto concreto de esa fila va primero y la definición después.

### API

| Método y ruta | Respuesta |
|---|---|
| `GET /api/help` | Índice: secciones y, por cada una, sus páginas (`slug`, `title`, `kind`: glosario, pantalla o guía, `panel`). |
| `GET /api/help/{seccion}/{pagina}` | `{title, markdown}` de la página. `404` si no existe. |
| `GET /api/help/{seccion}/terminos` | `{id: {title, short}}` del glosario de la sección, para los tooltips. |

Los nombres se validan contra el índice: no se lee ninguna ruta que venga de la
petición. Necesita sesión, como el resto de `/api/`.

### Panel de ayuda

A la izquierda, el árbol de la sección (Glosario, Pantallas, Guías) y el
selector de las demás secciones; a la derecha, la página. Atrás y adelante
dentro del panel. Un enlace del tipo `glosario#recall` baja hasta la entrada.

## Riesgos

- **La ayuda se queda atrás del código.** Mitigación: una fila nueva en la
  regla `documentacion-mantenimiento` («Cambias una pantalla con ayuda → su
  página y el glosario»), y un test que comprueba que cada `id` que usa un
  `HelpTip` existe en el glosario y que cada `panel` declarado existe en el
  registro de Dockview.
- **Dos glosarios que discrepan** (`CONTEXT.md` y el de la ayuda). Mitigación:
  el de la ayuda explica para operar y no redefine; donde un término de
  `CONTEXT.md` cambie de sentido, se corrigen los dos en el mismo commit (fila
  de la regla). Si se prefiere una sola fuente, ver P2.
- **Markdown fuera de `docs/`.** La regla `documentacion` lo prohíbe salvo
  excepciones. Se añade `src/agent_review/help/**` como excepción (no es
  documentación del repo sino contenido del producto) y su patrón a
  `scripts/check_docs.py`.
- **Dependencias nuevas en el escritorio** (`react-markdown`, `remark-gfm`).
  Pequeñas y sin HTML crudo; la alternativa está en la P1.

## Criterios de hecho

- El botón de ayuda está en la barra de título, a la izquierda de «Ver», con
  etiqueta accesible, y abre la página de la pantalla activa en las cuatro
  pantallas de Evaluaciones.
- Desde una pantalla de otra sección abre el índice con el aviso «aún no tiene
  ayuda».
- La sección Evaluaciones tiene glosario, las cuatro páginas de pantalla y las
  diez guías, y se pinta con tablas, listas, código y enlaces internos que
  funcionan, en tema claro y oscuro.
- Cada elemento listado en «Tooltips» lo tiene, con la definición del glosario y
  su enlace.
- Tests: la API (índice, página, términos, `404`, nombre no válido), el panel
  (navegación, enlace a una entrada, contexto por panel activo) y la
  correspondencia `HelpTip` ↔ glosario.
- `docs/operacion.md` §5 lista los endpoints; `docs/desarrollo.md` §3 explica
  cómo dar ayuda a una sección nueva; `make ci` en verde.

## Preguntas abiertas

Ninguna. La P1 se resolvió en D5, la P2 en D9 y la P3 en D10 (2026-12-24).
