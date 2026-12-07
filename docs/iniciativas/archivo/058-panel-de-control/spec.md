Última modificación: 2026-12-07 | Creado: 2026-12-07

# Panel de control en el escritorio

> **Estado:** implementada
>
> **Aprobada:** 2026-12-07. El plan y las tareas están en `plan.md` y `todo.md`.
>
> **Implementada:** 2026-12-07. El puesto vive en `escritorio/src/panels/desk/` y
> `escritorio/src/graph/`. `web` sirve la API y ya no monta la SPA. La PR #83
> está en `main`.
>
> **Enmienda (2026-12-07):** el formulario de Lanzar va en la ficha, encima del
> grafo. La pestaña izquierda abre esa ficha y no contiene el formulario.

---

## 1. Objetivo

Quien opera este despliegue lanza reviews, mira lo que está en marcha y abre
las últimas desde el escritorio. Hoy ese trabajo vive en la SPA (`frontend/`)
y el modo Panel de control del escritorio es un hueco.

Se quiere:

1. **Dos modos en el mismo puesto.** Configuración se queda como está. Panel de
   control ocupa su lugar: al entrar, las pestañas de la izquierda de
   Configuración se ocultan y aparecen las de operación. Al volver, al revés.
2. **Tres pestañas de operación:** Lanzar, Reviews y Bandeja.
3. **El grafo dibujado con React Flow**, el mismo dibujo en los dos sitios donde
   se trabaja: en Lanzar, el grafo que va a ejecutarse con lo publicado; en una
   review abierta, ese grafo con el nodo actual y los que ya terminaron.
4. **Una review abierta enseña, sin buscarlo,** el estado, la foto de los
   parámetros con los que empezó y un panel con el volcado del log. Pinchar un
   nodo enseña sus herramientas, sus ciclos de lectura, lo gastado y la entrada
   y la salida.
5. **La SPA desaparece** cuando el escritorio cubre lo que hoy hace ella. `web`
   sigue siendo la API.

Quien solo lee sigue pudiendo mirar. Lanzar, cancelar, reintentar, olvidar y
decidir son del operador, como en la SPA.

## 2. No-objetivos

- **Cambiar la configuración al lanzar.** En Lanzar se elige el pull request y
  se ve el grafo de lo publicado. El modo, las herramientas, los ciclos y el
  techo de gasto se cambian en Configuración.
- **Cambiar qué diales aplica el worker.** Cada tramo sigue montando lo
  publicado, salvo el motor y los modelos del hilo
  ([ADR-0045](../../../adr/0045-lo-publicado-manda-en-cada-tramo.md)). Esta
  iniciativa enseña la foto; no congela la ejecución en el instante del clic.
- **Más pestañas a la izquierda.** Cola, en marcha, pausas, aparcadas,
  descartes y terminadas son filtros del listado de Reviews.
- **Un lienzo para editar el grafo.** Los nodos no se arrastran. El dibujo es
  de lectura: dice qué va a correr o qué ha corrido.
- **Rehacer la sesión de Claude ni el registro de modelos.** Ya están en
  Configuración. Si al retirar la SPA falta un gesto que solo ella tenía, se
  cubre aquí; no se abre otra pantalla.
- **Métricas de negocio** (precisión, recall, aceptación). Siguen fuera, como
  en [019](../019-panel-de-operacion/spec.md).
- **Otro contrato de escritura.** El escritorio lee y encola, igual que la SPA
  ([ADR-0020](../../../adr/0020-panel-como-servicio-aparte.md)).

## 3. Decisiones

| # | Decisión | Motivo |
|---|---|---|
| D1 | El modo Panel de control sustituye al hueco actual (`desk`). Las pestañas de la izquierda son Lanzar, Reviews y Bandeja, en el mismo grupo en el que hoy están Revisión, Grafo y Despliegue. Cambiar de modo oculta un grupo y muestra el otro. La ficha de la derecha cambia con el modo. | Es el puesto que se pidió. Un segundo dock, o dejar las pestañas de configuración visibles, mezcla editar diales con seguir una review. |
| D2 | Elegir una review en el listado la abre en la ficha principal y sustituye la anterior. El botón derecho, y el mismo gesto de teclado que en las secciones de Configuración, ofrece **Abrir en pestaña nueva**. Esa pestaña es la review entera. | Así funciona ya una sección de Configuración (`Abrir en pestaña nueva` en `SectionNav`). Una pestaña que fuera solo el grafo obligaría a compartir la foto y el log entre dos reviews. |
| D3 | Dentro de la pestaña de una review no hay otro Dockview. El reparto es un `Splitter` de Ant Design: grafo, ficha del nodo o foto, y el panel del log. | Dockview anidado pelea con el arrastre del puesto. El log y la foto son regiones de una review, no ventanas del escritorio. |
| D4 | El grafo se pinta con `@xyflow/react` (React Flow, la librería de [reactflow.dev](https://reactflow.dev/)). Los nodos no se arrastran ni se conectan. Las posiciones salen de un mapa fijo por motor (`llm` y `claude`), no de un algoritmo de layout. Hay botones de acercar, alejar y encajar. Un nodo se elige con puntero o con teclado. | Se pidió esa librería para dibujar, no para editar. Los dos grafos ya están fijados en [arquitectura §3](../../../arquitectura.md). Un layout automático añade otra dependencia para diez nodos y mueve el dibujo en cada refresco. |
| D5 | En Lanzar el grafo es el del motor publicado. El nodo revisor nombra las personas que tienen modelo. No dibuja una caja por persona: la puerta de entrada aún no ha visto el diff. Cuando la review ya corrió, el detalle del nodo dice cuáles entraron y cuáles no. | En el lanzamiento no existe el diff. Inventar el fan-out sería mentir. |
| D6 | La foto de parámetros es el documento de la primera revisión que el worker escribió en `dial_snapshot.segments`, leído de `panel_config_history`. Si todavía no hay foto (sigue en cola), la ficha dice que saldrá con lo publicado ahora, y ese texto cambia si se publica antes de que el worker la tome. Si hubo tramos posteriores, la ficha lo dice con los `dial_segments` que ya devuelve la API, sin presentar el documento del último tramo como si fuera el del arranque. | `dial_snapshot.overrides` es el documento del último tramo, no el del arranque. Enseñarlo como «cómo se lanzó» miente en cuanto se publica otra cosa. El historial de revisiones ya guarda cada documento. El clic de Lanzar no es el arranque: el worker fija motor y modelos al tomar el job. |
| D7 | La foto muestra la revisión, el motor, los modelos y los diales agrupados como en Configuración. Los que coinciden con fábrica van cerrados, con su número. El panel está abierto; no hace falta que cada dial quepa en la primera pantalla. | «Todos los parámetros a la vista» como formulario desplegado tapa el grafo. El grupo cerrado se puede abrir; el dato no se esconde. |
| D8 | El panel del log abre por el diario (notas y journal, lo que hoy pinta `LogPanel`). Si la review tiene consola, razonamiento o transcripción de Claude, son segmentos de ese mismo panel, no más paneles. Un segmento que el contrato dice que no existe no se pinta. | La SPA apila cuatro canales y hay que hacer scroll para llegar al que importa. El volcado pedido es el diario. Los otros canales siguen estando, porque si no la SPA no se puede retirar. |
| D9 | El listado abre en «En curso y últimas»: cola, en marcha, pausas y aparcadas, y debajo las últimas terminadas. Los filtros son en cola, en marcha, pausa humana, pausa de fix, aparcadas, descartes y terminadas. Si hay descartes, el filtro lo dice con su número aunque no esté elegido. | El trabajo de los dos primeros minutos es ver qué corre y qué acaba de salir. Un listado histórico por defecto esconde eso. Un descarte sin aviso es el fallo que el cuadro de mando de la SPA pone en la primera pantalla. |
| D10 | El techo de gasto se cambia en Configuración (Lotes y coste). La review muestra lo gastado frente a ese techo, y el nodo el gasto y las lecturas que ya registran la traza y el estado. | «Gestión» del techo es un dial. Mezclarlo con el lanzamiento crea una segunda Configuración, que quedó fuera. |
| D11 | La Bandeja lista las pausas humanas, con el número en la pestaña. Elegir una muestra la decisión (hallazgos y acciones) en la ficha de la derecha. Desde el estado de una review en pausa humana se llega a esa decisión. La pausa de fix no entra en la Bandeja: es un estado del listado y un texto en la ficha, como hoy. | Decidir no exige leer el grafo. Meter las pausas de fix en la Bandeja mezcla una espera del sandbox con una pregunta a una persona. |
| D12 | La SPA se retira al final de esta iniciativa, cuando el escritorio cubre el criterio de §6. `web` deja de servir `frontend/` y sigue sirviendo la API. El escritorio, que ya reenvía `/api`, es la única interfaz. | Retirarla antes deja el puesto a medias. Dejarla después mantiene dos sitios para el mismo trabajo, que es lo que se quiere cerrar. |
| D13 | El esquema guardado del layout sube de versión. Una disposición anterior cae a la de por defecto. | Las pestañas nuevas no existen en un JSON viejo. Restaurarlas a medias deja el dock sin navegación. |

## 4. Diseño

### 4.1 El puesto

```mermaid
flowchart LR
  subgraph modos [Barra superior]
    cfg[Configuración]
    desk[Panel de control]
  end
  subgraph izq [Grupo izquierdo, uno u otro]
    navCfg[Revisión, Grafo, Despliegue]
    navDesk[Lanzar, Reviews, Bandeja]
  end
  subgraph der [Grupo derecho]
    ficha[Ficha del modo]
  end
  cfg --> navCfg --> ficha
  desk --> navDesk --> ficha
```

La barra ya tiene el interruptor. Panel de control deja de maximizar el hueco
`desk`. El ancho mínimo del grupo izquierdo se mantiene, para que los nombres
no se corten.

Lanzar abre una ficha con un campo, la URL del pull request, y un botón
primario **Lanzar review** en la primera fila. El grafo ocupa el alto que
queda. Mientras se encola, el botón
muestra el envío en curso y no se puede repetir. Al terminar, un aviso dice el
repositorio y el número, o el motivo del fallo. El aviso de error no se cierra
solo.

Reviews es el listado, con los filtros de D9 encima. Cada fila dice la review,
el estado y el motor. Elegirla abre la ficha principal. El menú contextual
repite el de las secciones: la acción se llama igual, **Abrir en pestaña
nueva**, y se llega a ella con teclado.

Bandeja es el listado de pausas. Si no hay ninguna, el texto dice que no hay
decisiones esperando. El número de la pestaña sale del mismo documento que el
listado, no de otra lectura.

Un lector ve los tres sitios. Los botones de lanzar, cancelar, reintentar,
olvidar y decidir no están.

### 4.2 La ficha de una review

De arriba abajo, dentro de la pestaña:

1. **Estado.** Clave, motor, estado y la hora de la traza. Si el motor o los
   modelos ya no son los publicados, el aviso que hoy calcula `pinned_drift`.
   Al lado, las acciones que el estado permite (cancelar, reintentar, olvidar),
   solo para el operador.
2. **Cuerpo.** El `Splitter`: el grafo a un lado; al otro, la ficha del nodo
   seleccionado. Sin nodo seleccionado, ese lado es la foto de parámetros (D6,
   D7). Elegir un nodo la sustituye por el detalle del nodo, y un control del
   mismo lado vuelve a la foto. La foto no es una pantalla a la que haya que
   navegar por el menú.
3. **Log.** El panel de D8, con su propia barra de desplazamiento. El grafo no
   crece por debajo del log.

Al cargar, el hueco del grafo y el del listado tienen la forma de lo que va a
llegar, no un indicador suelto en el centro. Un fallo de lectura dice qué falló
y ofrece reintentar, y no borra lo que ya se estaba mirando si el siguiente
refresco falla.

### 4.3 El grafo

Hay dos mapas, uno por motor, tomados de los grafos de
[arquitectura §3](../../../arquitectura.md). El de `claude` no dibuja `verify`,
`policy` ni los nodos de fix. El de `llm` sí.

Cada nodo dice su nombre y su fase: pendiente, en curso, en pausa, hecho o
saltado. El nodo en curso o en pausa es el que lleva el foco visual. Las fases
usan los tokens de Ant Design, en claro y en oscuro. No hay color escrito en
el componente.

El detalle de un nodo, cuando ya corrió, sale de la traza y del estado que la
ficha ya recibe: cifras del paso, descartes, lecturas, tokens y el tope. Cuando
aún no corrió, el detalle dice qué hará con lo publicado: herramientas del nodo
(el revisor con bucle de lectura; el resto, ninguna, dicho así) y los topes de
lectura de la configuración publicada. No se inventa una herramienta para un
nodo que no lee.

En Lanzar todos los nodos están pendientes y el detalle es ese plan. No hay
estado, foto ni log: todavía no hay review.

### 4.4 Qué se reutiliza

No hay un read model nuevo para cola, pausas, aparcadas, descartes, bandeja,
traza, diario, consola, razonamiento ni transcripción. El escritorio llama a
los mismos `GET` y `POST` que la SPA.

La lectura nueva, si el detalle de la review no trae ya el documento de la
primera revisión, es leer esa fila de `panel_config_history` por el número de
revisión del primer tramo. No se copia el documento al checkpoint.

### 4.5 Retirada de la SPA

Cuando §6 se cumple, se quita `frontend/`, `web` deja de servir ese build y
`make ci` deja de pasar por `frontend-ci`. Los documentos vivos que dicen que
el escritorio no sustituye a la SPA se corrigen en ese momento. Hasta entonces
siguen diciendo la verdad de hoy.

## 5. Riesgos

| Riesgo | Qué lo contiene |
|---|---|
| Retirar la SPA con un hueco (un canal, un comando, el rol lector) | D12: la retirada es el último paso, y §6 enumera lo que la SPA hace hoy. |
| Enseñar `overrides` del último tramo como foto del arranque | D6. El documento sale del historial, por la revisión del primer segmento. |
| El arrastre de un nodo mueve el panel de Dockview, o al revés | D4: los nodos no se arrastran. El único arrastre del grafo es el del lienzo, y ocurre dentro del panel. |
| La foto de todos los diales tapa el grafo | D7: el panel está abierto y los diales de fábrica van cerrados. |
| Una disposición guardada no conoce las pestañas nuevas | D13. |
| Dos grafos dibujados como uno | D4 y D5: un mapa por motor, personas dentro del nodo revisor. |

## 6. Criterios de hecho

- Con Panel de control activo no se ven las pestañas de Configuración, y al
  volver no se ven Lanzar, Reviews ni Bandeja.
- Lanzar encola con la URL, enseña el grafo del motor publicado y el detalle de
  un nodo pendiente. El operador lanza; el lector, no.
- El listado abre en «En curso y últimas» y cada filtro de D9 deja solo ese
  estado. Un descarte se ve en el filtro aunque no esté seleccionado.
- Elegir una review muestra el grafo con fases, el estado, la foto del primer
  tramo y el diario. Elegir otra sustituye esa ficha. **Abrir en pestaña nueva**
  deja la anterior abierta, con puntero y con teclado.
- Pinchar un nodo hecho enseña cifras, lecturas y gasto. Pinchar uno pendiente
  enseña el plan publicado para ese nodo.
- La Bandeja decide una pausa humana y el número de la pestaña coincide con las
  que esperan. Una pausa de fix no aparece ahí.
- Los dos temas se leen. El foco del teclado llega al listado, al grafo, a los
  filtros y a las acciones. Una disposición de una versión anterior del layout
  vuelve a la de por defecto en vez de quedar a medias.
- `make escritorio-check` cubre el cambio de modo, los filtros, el menú de
  pestaña, los dos mapas del grafo y la foto del primer tramo frente a un
  último tramo distinto.
- La SPA ya no está, `make ci` y `make docs-check` pasan, y arquitectura,
  operación y desarrollo dicen que el escritorio es la interfaz.

## 7. Preguntas abiertas

Ninguna. Lo que se podría discutir está en §3. Si una decisión no vale, se
cambia aquí antes de aprobar la spec.
