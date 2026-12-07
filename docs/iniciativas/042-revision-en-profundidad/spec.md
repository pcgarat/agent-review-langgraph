Última modificación: 2026-12-06 | Creado: 2026-12-05

# Revisión en profundidad

> **Estado:** borrador
>
> **Enmienda 2026-12-06.** Con la aprobación de
> [048](../archivo/048-lente-sobre-el-cambio-entero/spec.md), este fichero recoge lo que
> aquella spec cambiaba del bucle: D1 (la apertura no lleva el glosario; los
> `context_docs` van en el índice como entradas `DOC`), D4 y D5 (dos cupos por
> persona, páginas y contexto, cada uno con sus llamadas y sus bytes), D6
> (`llm_context_max_chars` deja de existir) y el alcance (quien supere la puerta
> de entrada de 048 D2, no solo tres personas). La lente editable, la puerta, la
> semilla del verificador y la ventana del corrector son de 048.

La petición del 2026-12-05: las tres personas leen el repositorio, y la revisión
tiene que poder seguir un cambio hasta sus consecuencias. El lote de diff deja
de ser la unidad de trabajo.

Hoy `LlmReviewer` parte el diff en lotes de `llm_batch_max_chars` (20 000) y, si
el rol está en `review_tools_roles`, abre un bucle nuevo en cada lote. El modelo
que ve el lote 3 no sabe lo que concluyó en el lote 1. El prompt le pide como
máximo `llm_max_findings` (10) y el bucle de un lote tiene 4 turnos y 8 lecturas.
Con razonamiento, un prompt más grande se corta: por eso existe el lote
([ADR-0023](../../adr/0023-razonamiento-por-streaming-y-stream-de-redis.md)), no
porque un cubo de caracteres sea una buena unidad de revisión.

## Objetivo

Cada persona LLM que supera la puerta de entrada
([048](../archivo/048-lente-sobre-el-cambio-entero/spec.md) D2) hace **una** revisión del
cambio entero. Recibe su lente y el índice de ficheros. Pide el diff, a
páginas cortas, y el código que necesita para entenderlo (llamadores, tests, lo
que el cambio usa). No puede dar la revisión por cerrada mientras quede diff
sin servir y quede cupo. Si el cupo se acaba, lo que falte queda declarado y la
review sale parcial.

El diff lo sigue calculando `scope`. L0 sigue exigiendo una cita en una línea
añadida para publicar en la línea. La evidencia de impacto puede citar código
servido que el diff no toca.

## No-objetivos

- El motor `claude`. El CLI ya tiene sus herramientas y no usa `LlmReviewer`.
- Partir la persona en nodos `plan` / `read` / `review`. Es la parte B de
  [024](../024-contexto-conversacional-del-bucle/spec.md); aquí no se abre.
- El bucle del verificador y el del fixer. Solo cambia **qué candidatos** llegan
  al verificador.
- Especializar el texto largo de cada persona. [041](../archivo/041-instrucciones-por-nodo/spec.md)
  ya lo publica. Aquí se enmienda el valor de fábrica y el payload que el código
  añade detrás.
- Que el modelo calcule el diff leyendo la base y la cabeza. `read_file` en
  `base` sigue existiendo para comparar; el delta del PR sale de `read_diff`.
- Ejecutar tests. Sigue fuera, como en 014.
- Un investigador compartido por las personas. Siguen en paralelo, cada una
  con su lente. La caché de E/S es lo único que comparten.

## Decisiones

| | Decisión | Por qué |
|---|---|---|
| D1 | La unidad es la persona. El mensaje de apertura lleva el sistema con la lente ([048](../archivo/048-lente-sobre-el-cambio-entero/spec.md) D5), el protocolo de herramientas y el índice del cambio (ruta, clase y tamaño, en el orden de `scope`). No lleva cuerpos de fichero ni el glosario del perfil. Cada `context_doc` aparece al final del índice como entrada `DOC`, sin cuerpo. Si la entrada trae fragmento (`docs/operacion.md#2`), `scope` calcula con `slice_markdown_section` el rango de líneas de la sección y el índice lo enseña, para pedirlo con `start`/`end`. Leer una entrada `DOC` sale del cupo de páginas y no es obligatorio para cerrar. *(Enmienda 2026-12-06, de 048.)* | Un lote corta un cambio que cruza ficheros. El índice cabe; el cuerpo se pide. Un glosario de hasta 40 000 caracteres empuja fuera al índice, igual que el cuerpo del fichero empuja fuera a los llamadores. `read_file` no entiende `#2`: sin el rango leería el documento entero. |
| D2 | `read_diff(path, offset)` lo sirve el bucle desde el diff que ya tiene la review, a páginas de `review_tools_diff_page_chars` (8 000). No entra en `ContextReaderPort`. Una ruta que no está en el índice responde error. Una página registra un `Reading` de tipo `diff` con los rangos de línea que trajo, y eso prueba una cita de esas líneas igual que `full` o `range`. | El diff de `scope` ya está filtrado y es el que usa L0. Los tres lectores no tienen por qué saber partirlo. 8 000 deja margen al razonamiento: con 20 000 el proveedor cortaba el stream. |
| D3 | Un fichero está servido cuando se han devuelto todas sus páginas. Mientras queden ficheros sin servir y quede cupo de páginas, un `{"findings": ...}` no cierra: el bucle añade la lista de rutas pendientes y sigue. Ese aviso gasta un turno. Cuando el cupo de páginas ya no da para las que faltan, el turno siguiente es el final forzado. La cobertura es común a todas las personas que entran; la lente dice qué hallazgo emitir y cuál callar, no qué ficheros abrir. | Un solo aviso y tirar la review, que es lo que hace hoy un JSON malo, tira una investigación larga. El cupo impide el bucle infinito. Una lente que devuelve vacío «si no es su superficie» es un filtro que el modelo aplica antes de leer. |
| D4 | Dos cupos por persona, cada uno con sus llamadas y sus bytes. **Páginas:** cada página del índice se sirve una vez con cargo a este cupo, hasta `review_tools_max_diff_chars` caracteres de diff. Lo que no cabe sale `budget`. Volver a pedir una página ya servida descuenta una lectura de contexto. **Contexto** (`read_file`, `grep`, `list_dir`): llamadas = `min(max(review_tools_context_reads_min, review_tools_context_reads_per_file × n), review_tools_max_context_calls)`; bytes = `min(max(review_tools_context_bytes_min, review_tools_context_bytes_per_file × n), review_tools_max_context_bytes)`. `n` es el número de ficheros de diff del índice, sin las entradas `DOC`. **Turnos** = `ceil((páginas + llamadas de contexto) / review_tools_calls_per_turn) + 2 + 1`: dos avisos de cierre rechazado (D3) y el final. Agotar el contexto no impide terminar de servir el diff: una lectura de contexto pedida sin cupo recibe un `ERROR` que lo dice. Agotar las páginas con ficheros sin servir los marca `budget` y pasa al turno final. *(Enmienda 2026-12-06, de 048.)* | 4 turnos y 8 lecturas por lote son poca profundidad en un PR pequeño. Con un solo contador, un solo tope de bytes y unos turnos derivados de él, un diff grande se come el margen que necesita seguir una consecuencia. El piso evita que un PR de un fichero tenga menos lecturas (3) de las que hoy tiene un lote con herramientas (8 peticiones, 60 000 bytes). |
| D5 | Valores de fábrica: página 8 000; 300 000 caracteres de diff por persona; contexto con piso de 8 lecturas y 60 000 bytes, 3 lecturas y 20 000 bytes por fichero, y techo de 40 lecturas y 300 000 bytes; 3 peticiones por turno (el dial que ya existe), 2 reintentos de turno. *(Enmienda 2026-12-06, de 048.)* | Son diales. El número de fábrica se aprueba con esta spec; medirlo no bloquea el contrato. La suma de los dos techos de bytes (600 000 caracteres, unos 150 000 tokens) cabe en la ventana más pequeña del registro de fábrica (262 144 tokens de `qwen3.6` y `gemma4`). |
| D6 | Las personas llevan herramientas siempre. Se retiran `review_tools_roles`, `review_tools_precache_context`, `llm_batch_max_chars`, `llm_batch_retries`, `review_tools_max_turns`, `review_tools_max_calls`, `review_tools_max_bytes` y `llm_context_max_chars`. *(Enmienda 2026-12-06, de 048: `llm_context_max_chars` también sale.)* | El camino sin herramientas era el lote con el diff dentro. Con las personas leyendo, ese camino sobra. Precargar el fichero completo o el glosario compite con el índice. |
| D7 | El bucle es un subgrafo de la rama `reviewer`, un superpaso por turno, persistido por el checkpointer del hilo de la review. Se compila **sin** checkpointer propio. El namespace es el de la rama `Send` de esa persona. `checkpointer=True` no se usa. | Un corte a mitad de una investigación larga tiene que reanudar el turno, no repetir la persona. `checkpointer=True` recuerda entre reviews y choca con las tres ramas en paralelo. |
| D8 | Un turno vacío, cortado o sin JSON se reintenta `review_tools_turn_retries` veces, con el aviso de cierre al final del mensaje. Agotado, se conservan los hallazgos ya anclados y los ficheros no servidos salen `failed`. Ya no se parte el lote en dos. En el último intento del nodo no se degradan a cero los hallazgos ya anclados. | El corte por la mitad existía porque el modelo se quedaba en blanco con el contenido de ese lote. Con páginas cortas el reintento es el turno. Tirar la persona entera tira lo ya encontrado. |
| D9 | L0 no cambia el ancla de publicación: cita en línea añadida → se publica en la línea; cita solo en contexto o en línea borrada del diff → al resumen; sin ancla → se tira. Una evidencia adicional se conserva si `cite_served` la prueba, aunque el fichero no esté en el diff. Una cita a un fichero no servido se quita, como ahora. | Profundidad es seguir el cambio. Un comentario que solo habla de código viejo no es un hallazgo del PR. |
| D10 | El prompt de fábrica ya no dice «como máximo N hallazgos». `{max_findings}` deja de ser marcador obligatorio de las personas en `node_prompts`; si un texto publicado aún lo trae, se sustituye por `llm_max_findings`. Sigue haciendo falta `"findings"`. Tras L0 se conservan como mucho `llm_max_findings`, los más graves primero. De fábrica, 40. El verificador recibe **todos** los P0 y P1 que queden; `verifier_max_findings` solo recorta P2 y P3. | El tope de 10 está dentro del encargo y la persona deja de buscar. El cupo de después evita un aluvión en el merge. Verificar solo 5 hallazgos tira la profundidad en los graves. |
| D11 | El sistema de fábrica de cada persona ya nombra el rol y su lente viaja detrás ([048](../archivo/048-lente-sobre-el-cambio-entero/spec.md) D5). Las instrucciones de fábrica (el contrato JSON) dejan de pedir el tope y dicen: la primera evidencia cita una línea añadida; el impacto en otro fichero se cita solo si se ha leído; lo que no se ha podido leer se declara `outside_diff`. | Varias personas idénticas hacen la misma pregunta. La pregunta de cada una es su lente. |
| D12 | `review_tools_io_cache` pasa a encendido de fábrica. Sigue sin ahorrar tokens de prompt. | Las tres personas piden los mismos ficheros al runner. |
| D13 | Un fichero no servido por cupo (llamadas, turnos, bytes o tokens) se declara `budget`. `too_large` deja de salir del revisor LLM: una página que corte una línea enorme lo anuncia con el aviso de truncado y la página cuenta como servida. | `too_large` significaba «no cabe en un lote». La página sustituye al lote. |
| D14 | El orden de prioridad de `scope` se respeta en el índice, como pista. El modelo elige qué pide. Lo que no llegue a servir queda en la cobertura de esa persona con su motivo. | Un planificador aparte escondería ficheros. El índice los enseña todos. |
| D15 | Depende de que el bucle hable una lista de mensajes ([024](../024-contexto-conversacional-del-bucle/spec.md) A, aún sin hacer). El estado del subgrafo es esa lista más lo servido, las lecturas y los hallazgos ya anclados. Si A no está al empezar, el primer entregable de esta iniciativa es la lista **en la persona**; el verificador sigue en 024. | Sin mensajes, cada turno reenvía un único prompt y el checkpoint guarda un bloque opaco. |

## Diseño o contrato

```mermaid
flowchart TD
  open[apertura: rol, índice, glosario]
  turn[turno del modelo]
  serve[servir herramientas]
  refuse[aviso con las rutas pendientes]
  final[turno final sin herramientas]
  close[L0, tope de hallazgos, cobertura]
  open --> turn
  turn -->|herramientas| serve
  serve --> turn
  turn -->|hallazgos, queda diff y queda cupo| refuse
  refuse --> turn
  turn -->|hallazgos, índice servido| close
  turn -->|el cupo no da para lo que falta| final
  final --> close
```

Cada caja desde la apertura hasta el cierre es un superpaso del subgrafo. El
checkpointer del hilo guarda el superpaso. Reanudar la review continúa en el
último turno de esa persona. El razonamiento que ve el panel se etiqueta con la
persona y el turno, ya no con «lote i/N».

`read_diff` no lee el repositorio. `read_file`, `grep` y `list_dir` siguen en
el puerto de 016, con las mismas vetas de rutas. Lo servido sigue yendo como
dato, entre el marcado de resultado de herramienta.

Cobertura publicada: se mantiene `ReviewCoverage.combine` (un fichero está
revisado si **alguna** persona lo sirvió). Cada persona declara antes los que
ella no sirvió. Una persona que cae entera, sin ningún hallazgo anclado y sin
haber servido nada, marca sus ficheros `failed`. Una persona que no entró por la
puerta de 048 no marca ficheros.

`read_diff` y las páginas no descuentan el cupo de contexto. `follow` (las
lecturas de contexto) puede intercalarse con las páginas: lo que no puede pasar
es cerrar con páginas pendientes y cupo de páginas disponible.

Diales. Los que se retiran salen del documento publicado en una migración; un
valor viejo guardado se ignora.

| Dial | Fábrica | Qué acota |
|---|---|---|
| `review_tools_diff_page_chars` | `8000` | Caracteres de una página de `read_diff` |
| `review_tools_max_diff_chars` | `300000` | Caracteres de diff servidos a una persona. Lo que no cabe sale `budget` |
| `review_tools_context_reads_min` | `8` | Piso de lecturas de contexto: lo que hoy tiene un lote |
| `review_tools_context_reads_per_file` | `3` | Lecturas de contexto por fichero de diff del índice |
| `review_tools_max_context_calls` | `40` | Techo de lecturas de contexto por persona |
| `review_tools_context_bytes_min` | `60000` | Piso de bytes de contexto: lo que hoy tiene un lote |
| `review_tools_context_bytes_per_file` | `20000` | Bytes de contexto por fichero de diff del índice |
| `review_tools_max_context_bytes` | `300000` | Techo de bytes de contexto por persona |
| `review_tools_turn_retries` | `2` | Reintentos de un turno vacío, cortado o sin JSON |
| `review_tools_calls_per_turn` | `3` | Sin cambio de significado |
| `review_tools_io_cache` | encendido | Sin cambio de significado |
| `llm_max_findings` | `40` | Tope aplicado después de L0, no anunciado en el prompt |
| `verifier_max_findings` | `5` | Solo recorta P2 y P3 |

`llm_context_max_chars` sale del documento publicado en la migración de esta
iniciativa; un valor viejo se ignora. *(Enmienda 2026-12-06: la tabla sustituye
`review_tools_max_calls_cap` y `review_tools_max_bytes_cap`, que no se crean.)*

El presupuesto de tokens de la review sigue siendo el tope de dinero. Cuando
no queda, el comportamiento es el de D3: turno final y el resto `budget`.

Enmienda de [041](../archivo/041-instrucciones-por-nodo/spec.md) al implementar, no
antes: el bloque fijo de las personas pasa a ser el índice y el glosario; el
cargador deja de exigir `{max_findings}` en las personas; la página de ayuda
de una persona deja de explicar lotes. El verificador, el fixer y `cli` no se
tocan.

Las grabaciones de persona anteriores a este formato no se reproducen. El
harness lo trata como medida incompleta (sale con error), no como una review
de recall 0. Hace falta un ADR: sustituye, para el revisor LLM, el tamaño de
lote y el reintento por lote de ADR-0023, y el reparto por lotes de ficheros
de 012.

## Riesgos

- **Varias investigaciones completas cuestan.** El cupo, la puerta de 048 y el
  presupuesto de tokens son el freno. La caché de E/S no baja el prompt: cada
  persona tiene que ver el código para hacer su pregunta.
- **El coste crece con el cuadrado de los turnos.** Cada turno reenvía la
  conversación, y el presupuesto suma `total_tokens`, cacheados incluidos.
  Paginar 300 000 caracteres de diff (38 páginas, 13 turnos de 3) cuesta del
  orden de 500 000 tokens de prompt por persona, sin contar las lecturas de
  contexto. Con tres personas son unos 1,5 M de los 2 M de fábrica de
  `llm_budget_tokens_per_pr`. Con nueve, el tope blando (unos 444 000 por
  persona) corta a cada una antes de terminar el diff. La palanca es la puerta o
  el presupuesto, no relajar D3.
- **Un PR enorme no cabe bajo el techo de diff.** La review sale parcial por
  `budget` y el índice dice cuáles faltan. Es el mismo desenlace que hoy
  cuando se acaba el presupuesto a mitad de los lotes, con la diferencia de que
  la persona elige el orden.
- **Reanudar el subgrafo y la `RetryPolicy` del nodo.** Si un reintento del nodo
  `reviewer` volviera a entrar al subgrafo desde cero, D8 no se cumple. El
  reintento tiene que continuar en el último superpaso de esa rama.
- **El prompt de fábrica cambia y el *fingerprint* de 041 deja de casar.** Está
  aceptado: las grabaciones viejas no se reproducen. Un texto que el operador
  ya publicó se conserva; solo se reescribe el valor de fábrica y, si aún
  contiene `{max_findings}`, se sustituye.
- **024 A no está.** Sin la lista de mensajes el subgrafo checkpointa un prompt
  reconstruido. D15 lo pone como primer entregable, no como una segunda copia
  del trabajo del verificador.

## Criterios de hecho

- Cada persona admitida recibe un mensaje de apertura con el índice de todos
  los ficheros del cambio, sin el cuerpo del diff, sin cuerpos de fichero y sin
  el texto de los `context_docs`. Una entrada `DOC` con fragmento enseña el
  rango de líneas de su sección. `read_diff` de una ruta del índice
  devuelve como mucho una página, numerada, y dice si queda más. `read_diff` de
  una ruta fuera del índice devuelve error y no marca nada como servido.
- Con cupo de sobra, un cierre con ficheros sin servir no se acepta y el turno
  siguiente recibe esas rutas. Cuando las páginas pendientes no caben en el
  cupo de páginas que queda, el turno siguiente es final y esos ficheros salen
  `budget`.
- Pedir una página de `read_diff` no decrementa el cupo de contexto ni sus
  bytes. Agotar el contexto deja seguir pidiendo páginas y la lectura rechazada
  recibe un `ERROR`. Un PR de un fichero tiene 8 lecturas de contexto.
- Una cita en una línea añadida de una página ya servida se publica en la línea
  sin haber hecho `read_file` de ese fichero. Una evidencia extra a un fichero
  leído fuera del diff se conserva. Un hallazgo cuya única cita está fuera del
  diff y no cae en contexto o línea borrada se tira.
- El sistema y las instrucciones que llegan al modelo empiezan por el texto
  publicado en `node_prompts`. El de fábrica nombra el rol y no contiene
  `{max_findings}`. Publicar instrucciones de persona sin `{max_findings}` y con
  `"findings"` responde 200. El verificador sigue exigiendo `"verdict"`.
- Con 12 hallazgos P0 y P1 tras L0, el verificador los recibe todos aunque
  `verifier_max_findings` sea 5. Un P2 de más no entra si con los P2 ya se cubrió
  ese cupo.
- Matar el worker a mitad del turno N y reanudar el mismo hilo no vuelve a pedir
  las páginas ya servidas: el turno N se repite o continúa, y los hallazgos ya
  anclados siguen. Un turno que agota `review_tools_turn_retries` no borra esos
  hallazgos.
- El escritorio, en Lectura del código, ya no ofrece tamaño de lote, reintentos
  de lote, contexto por lote, «quién puede leer» ni turnos y lecturas por lote.
  Ofrece los diales de la tabla. La ayuda de una persona en Nodos describe el
  índice, `read_diff` y el cupo, no los lotes. El catálogo de la SPA, si lista
  los mismos diales, dice lo mismo.
- `make ci` y `make docs-check` en verde. Un ADR nuevo. `CONTEXT.md` define el
  índice del cambio y la página de diff. `docs/arquitectura.md` §3 y
  `docs/operacion.md` §2 describen el bucle único y los diales vigentes.

## Preguntas abiertas

Ninguna. Los números de la tabla de diales son los de fábrica que se aprueban
con esta spec. Si el visto bueno cambia un fábrica, se enmienda aquí antes de
escribir código.
