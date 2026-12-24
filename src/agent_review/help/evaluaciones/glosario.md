---
title: Glosario de Evaluaciones
order: 5
kind: glosario
summary: Qué significa cada palabra que sale en las pantallas de Evaluaciones.
---

Aquí está cada palabra que ves en las pantallas de Evaluaciones: las columnas, las etiquetas de colores, los avisos y los botones. Cada entrada empieza con una definición corta, que es la misma que sale en el tooltip al pasar el ratón. Debajo hay más detalle y, a veces, un recuadro «Para profundizar» con la parte técnica. Si es tu primera vez, empieza por [gold set](#gold-set), [corrida](#corrida), [recall](#recall) y [compuerta](#compuerta).

## El gold set

### Gold set {#gold-set}

El conjunto de casos de prueba con los que se mide si la review automática encuentra los defectos que debe y no se inventa los que no debe.

Cada caso es un cambio de código pequeño, escrito a propósito, con sus defectos y sus trampas marcados por una persona. Medir es pasar la review por esos casos y contar cuántos acierta. Hoy hay siete casos: `s-reembolso`, `s-reintento`, `m-pedido`, `m-sesion`, `l-despensa`, `l-inventario` y `l-nomina`. La letra del principio es el [tamaño](#tamano).

Se ve y se maneja en la [pantalla Gold set](pantalla-gold-set).

> [!TECH]
> Los casos viven en `tests/eval/gold/`. Son sintéticos: no copian código de un PR real (ADR-0066, «El gold set es sintético y no congela una medida»). La etiqueta es el oráculo: lo que dice `labels.yaml` es la verdad contra la que se mide.

### Caso {#caso}

Un cambio de código de prueba del gold set, con la lista de defectos que la review debe encontrar y de trampas que no debe publicar.

Un caso es como un PR pequeño: tiene un diff, el código de antes y el de después, y unas [etiquetas](#etiqueta). En las tablas sale por su nombre, por ejemplo `m-pedido`.

> [!TECH]
> Un caso es un directorio de `tests/eval/gold/<caso>/` con `labels.yaml` (procedencia, `size`, `scope` y etiquetas), `diff.patch` y `fixtures/base` y `fixtures/head`. Si ya se midió, trae además una o varias [grabaciones](#grabacion) (`recorded*.json`).

### Tamaño {#tamano}

Lo grande que es el caso: `S` (pequeño), `M` (mediano) o `L` (grande).

La primera letra del nombre del caso lo repite: `s-reembolso` es `S`, `m-pedido` es `M`, `l-nomina` es `L`. Un caso `L` puede no caber en una sola llamada al modelo y partirse en varios lotes.

> [!TECH]
> Es el campo `size` de `labels.yaml`. `l-nomina` no cabe en un lote de 20 000 caracteres (`llm_batch_max_chars`).

### Etiqueta {#etiqueta}

La marca que una persona puso en el caso para decir qué debe salir, qué no debe salir y qué da igual que salga.

Hay tres clases: [esperada](#etiqueta-esperada), [trampa](#trampa) y [aceptable](#etiqueta-aceptable). La pantalla Gold set cuenta las dos primeras en la columna «Etiquetas», por ejemplo «3 esperadas · 2 trampas». Cada etiqueta tiene un nombre corto, como `iva-sin-escala`, que es el que sale en la columna «Causas» de una corrida.

> [!TECH]
> En `labels.yaml` son las listas `expected`, `must_not_report` y `acceptable`. Cada etiqueta lleva `id`, `difficulty`, `file`, `line` y los fragmentos `match` que el [matcher](#matcher) busca en el texto del hallazgo.

### Esperada {#etiqueta-esperada}

Un defecto real del caso que la review tiene que encontrar.

Si la review lo publica, es un acierto y sube el [recall](#recall). Si no lo publica, la [causa](#causa) dice por qué se perdió. Una esperada de severidad `P0` que no sale hace saltar la [compuerta p0](#compuerta-p0).

> [!TECH]
> Lista `expected` de `labels.yaml`. Cada una tiene `severity` (`P0` a `P3`) y `subset`, la [persona](#persona) a la que le toca.

### Trampa {#trampa}

Algo que parece un defecto pero no lo es: la review no debe publicarlo.

Las trampas están puestas a propósito para pillar falsos positivos. Si la review publica una, aparece la causa `trampa` en esa fila y salta la [compuerta trampa](#compuerta-trampa). En la columna «Causas» verás el nombre de la trampa seguido de `: trampa`, por ejemplo `rango-sin-guardia: trampa`.

> [!TECH]
> Lista `must_not_report` de `labels.yaml`, cada una con su motivo. En el informe cuentan como `fp_labeled`.

### Aceptable {#etiqueta-aceptable}

Algo cierto pero sin valor: si la review lo publica, no cuenta ni a favor ni en contra.

Sirve para no castigar a la review por comentarios correctos que no aportan. No mueve el recall ni la precisión.

> [!TECH]
> Lista `acceptable` de `labels.yaml`. En el informe, `counts.acceptable`. Un hallazgo que no casa con ninguna etiqueta, en cambio, cuenta como falso positivo (`fp_unknown`).

### Dificultad {#dificultad}

Qué hace falta para ver un defecto o para descartar una trampa: `obvio`, `local`, `cruce`, `sutil` o `ajeno`.

- `obvio`: se ve en las líneas que cambian.
- `local`: está en el mismo fichero, pero fuera de las tres líneas de contexto del diff.
- `cruce`: hace falta mirar otro fichero del mismo cambio.
- `sutil`: la línea parece correcta y hay que pensar.
- `ajeno`: el dato está en un fichero que el cambio no toca.

Un defecto `local`, `cruce` o `ajeno` medido sin [herramientas](#herramientas) sale con la causa [invisible](#causa-invisible): el revisor no tenía cómo verlo.

> [!TECH]
> Campo `difficulty` de cada etiqueta. `ajeno` lo introdujo ADR-0069, «El gold set distingue el fichero que el diff no toca».

### Hallazgo {#hallazgo}

Un problema que la review publica sobre el código: un fichero, una línea y un texto que lo explica.

En la medida, cada hallazgo se cruza con las etiquetas del caso. Si casa con una esperada, es un acierto. Si casa con una trampa, es una trampa publicada. Si no casa con nada, es un falso positivo que baja la [precisión](#precision).

### Persona {#persona}

Cada revisor especializado de la review: corrección, seguridad, arquitectura y otros. Cada uno mira el cambio desde su punto de vista.

La medida de fábrica usa solo la persona `correctness`. Cuando se [lanza como reviews](#lanzar-como-reviews), entran las personas que tenga publicadas el despliegue. Si una persona no entró, los defectos que le tocaban salen con la causa [puerta](#causa-puerta) o [roster](#causa-roster).

> [!TECH]
> El campo `subset` de cada etiqueta dice a qué persona le toca. La puerta de entrada de `scope` decide quién entra; el orquestador (`select`) decide el roster.

## Corridas y conclusiones

### Corrida {#corrida}

Una medición guardada del gold set: qué se midió, con qué código y configuración, qué salió en cada caso y una conclusión.

Cada vez que mides, se guarda una corrida con un nombre como `ev-e0462033`. Puedes reabrirla cuando quieras desde el menú Evaluaciones, compararla con otra y, si viene de un «Lanzar como reviews», abrir la ficha de cada caso. La lista enseña las cien más recientes.

> [!TECH]
> Tablas `eval_runs` y `eval_run_cases` de Postgres (`agent_review/eval_runs.py`). Cada fila de la tabla de la corrida es una celda caso × configuración. ADR-0071, «Una medición del gold set es una corrida».

### Conclusión {#conclusion}

La palabra que resume la corrida, en la etiqueta de color junto a su nombre: `base`, `compuertas`, `invalida`, `mejora`, `empeora`, `no concluyente`, `muestra` o `abierta`.

Se calcula sola al cerrar la corrida, mirando todas sus filas. Qué palabras puede dar depende de qué se midió:

| Qué se midió | Conclusiones posibles |
|---|---|
| Medir en Replay, En vivo o Regrabar | `base`, `compuertas`, `invalida` |
| Medir en Banco | `base`, `mejora`, `empeora`, `no concluyente`, `invalida` |
| Lanzar como reviews | `muestra` (o `abierta` mientras no acaba) |

> [!TECH]
> La calcula `eval_runs.conclude()`. Primero mira si falta alguna medida (`invalida`), después el banco (`compare()`), después las compuertas.

### base {#conclusion-base}

Todo se pudo medir y ninguna compuerta saltó: esta corrida vale como punto de referencia.

En el banco, `base` quiere decir además que no hubo con qué comparar (por ejemplo, porque `auto` no tenía grabación).

### mejora {#conclusion-mejora}

Solo en el banco: alguna configuración probada mejora a la de fábrica y ninguna empeora.

Mejorar aquí es estricto: ver la [dominancia](#dominancia).

### empeora {#conclusion-empeora}

Solo en el banco: al menos una configuración probada sale peor que la de fábrica en algún caso.

Basta un caso que empeore para que la corrida diga `empeora`, aunque otros mejoren.

### compuertas {#conclusion-compuertas}

Todo se pudo medir, pero en algún caso saltó una compuerta: un P0 perdido, una trampa publicada o un lote sin revisar.

El recall puede ser bueno y aun así salir `compuertas`: las compuertas no se compensan con la media. La ficha de la corrida dice en qué casos saltó y la columna «Compuertas» de cada fila dice cuál.

### invalida {#conclusion-invalida}

La corrida no se pudo puntuar: algún caso quedó sin medida, o no se midió ninguno.

Pasa si la [huella](#huella) de una grabación ya no casa con el caso, si un lote quedó sin revisar o si la guía no es la esperada. No es un recall de cero: es que no hay número. Un caso que simplemente no tiene grabación no hace inválida la corrida.

### no concluyente {#conclusion-no-concluyente}

Solo en el banco: hubo comparaciones, pero ninguna mejora ni empeora claramente.

Por ejemplo, sube el recall pero baja la precisión. Ver la [dominancia](#dominancia).

### muestra {#conclusion-muestra}

La corrida de un «Lanzar como reviews»: sirve para diagnosticar caso a caso, no para comparar con la base.

Cada caso pasó por la review completa del despliegue, con sus personas y diales. Su número no es comparable con el de [Medir](#medir).

### abierta {#conclusion-abierta}

La corrida aún no ha terminado: falta alguna fila por cerrar.

Pasa sobre todo con un «Lanzar como reviews», que espera a que acabe la review de cada caso. Recarga más tarde.

## Modos y configuraciones

### Modo {#modo}

Cómo se midió: repitiendo respuestas grabadas (`replay`), llamando al modelo real (`live`) o como reviews completas (`muestra`).

En la ficha de la corrida, el modo es la primera etiqueta gris tras la conclusión. No confundir con los cuatro botones del formulario «Medir» de la pantalla Gold set, que eligen qué hacer: [Replay](#modo-replay), [En vivo](#modo-live), [Regrabar](#modo-grabar) o [Banco](#modo-banco). Replay y Banco dejan una corrida `replay`; En vivo y Regrabar, una `live`.

### Replay {#modo-replay}

Repetir la review con las respuestas del modelo que se grabaron antes, sin llamar al modelo. No gasta y da siempre el mismo resultado.

Es la medida de referencia y la que usa la [guardia](#guardia). Si el caso o lo que se pregunta al modelo cambió desde que se grabó, la grabación ya no vale y la medida sale [inválida](#medida-invalida).

> [!TECH]
> Es `make eval`. El puerto `ReplayLlm` devuelve la respuesta grabada para cada llamada y aborta si la [huella](#huella) no casa (ADR-0017, «Replay determinista con fingerprint para medir la review»). En el formulario es el valor `report`.

### En vivo {#modo-live}

Medir contra el modelo real, sin guardar lo que responde. Gasta tokens y cada vez puede salir distinto.

Sirve para ver cómo se porta el modelo hoy sin tocar las grabaciones. Antes de lanzar, el escritorio enseña la [estimación de gasto](#estimacion-de-gasto) y pide confirmación.

> [!TECH]
> Es `make eval LIVE=1`. Corrida con modo `live`.

### Regrabar {#modo-grabar}

Medir contra el modelo real y guardar sus respuestas como una grabación nueva, para poder repetirla después en replay. Gasta tokens.

Desde el escritorio, la grabación no entra en el repositorio: queda como [candidata](#grabacion-candidata), una por caso. Hay que medirla y, si convence, [promoverla](#promover).

> [!TECH]
> Es `make eval RECORD=1`, pero con destino `candidate`: la consola escribe `recorded.json` en el caso; el escritorio escribe en la tabla `eval_recordings`. En el formulario es el valor `record`.

### Banco {#modo-banco}

Medir dos configuraciones a la vez sobre las grabaciones, la de fábrica y `auto`, y comparar cada caso. No gasta.

La tabla de la corrida tiene dos filas por caso, una por [configuración](#configuracion). La de fábrica lleva el veredicto `base`; la de `auto`, el [veredicto](#veredicto) de compararla con la de fábrica.

> [!TECH]
> Es `make eval-banco` (`tests/eval/banco.py`). `auto` lee su propia grabación (`recorded-auto.json`), no la de la fábrica: sin ella, su fila sale «sin grabación».

### Origen {#origen}

Desde dónde se lanzó la medida: `escritorio` o `cli` (la consola).

Sale como etiqueta gris en la ficha de la corrida, tras el modo. Una corrida de la consola suele traer el commit; una del escritorio, no.

### Configuración {#configuracion}

El conjunto de ajustes con el que se midió un caso: cómo se parte el diff, el tamaño del lote, si hay herramientas o verificador, qué personas y qué modelo.

En la tabla de la corrida, la columna «Configuración» dice cuál: [fabrica](#configuracion-fabrica), [auto](#configuracion-auto) o `publicada` (la del despliegue, en un «Lanzar como reviews»).

> [!TECH]
> Es el `EvalConfig` de `tests/eval/banco.py`, guardado en la corrida como `config_document`. No es un dial publicado.

### fabrica {#configuracion-fabrica}

La configuración de referencia: diff entero, lotes de 20 000 caracteres, sin herramientas, sin verificador y solo la persona `correctness`.

Es lo que mide `make eval` y la base contra la que se compara todo lo demás. Si marcas Herramientas o Verificador, la fila sigue llamándose `fabrica`, pero la corrida lo dice con sus etiquetas grises.

### auto {#configuracion-auto}

La configuración que parte el cambio en grupos de ficheros relacionados antes de revisarlo. Solo sale en el banco.

Si el cambio es pequeño y no hace falta partirlo, sigue el mismo camino que la fábrica.

> [!TECH]
> `diff_strategy=auto`. Si `prepare_auto` no arma grupos, la celda es «mismo camino».

### Herramientas {#herramientas}

Deja que el revisor abra otros ficheros del caso, además del diff, para comprobar lo que sospecha.

Sin herramientas, el revisor solo ve las líneas que cambian y un poco de contexto: por eso un defecto `local`, `cruce` o `ajeno` le es [invisible](#causa-invisible). Con herramientas, el replay usa otra grabación (`recorded_tools.json`); si el caso no la tiene, no hay medida.

> [!TECH]
> Equivale a `make eval TOOLS=1`: activa `review_tools_roles=correctness` y lee los ficheros de `fixtures/head`.

### Verificador {#verificador}

Un segundo paso que repasa los hallazgos del revisor y descarta los que no se sostienen.

En Replay y Regrabar, marcar el verificador marca también Herramientas: así lo hace la consola. Puede añadir hasta cinco llamadas al modelo por caso.

> [!TECH]
> Equivale a `make eval VERIFIER=1`, que implica `TOOLS=1`. Es el nodo `verify` con el rol `verifier`.

## Métricas y comparación

### Recall {#recall}

De los defectos que había que encontrar, la parte que la review encontró. 1 es todos; 0,5 es la mitad.

Ejemplo: `m-pedido` tiene tres defectos esperados; si la review encuentra dos, el recall es 0.6667. Las trampas no cuentan en el recall: van a las compuertas. Si en lugar de un número ves «inválida», ese caso no tiene medida.

> [!TECH]
> `aciertos / esperadas`, sin contar el subconjunto `tooling`, redondeado a cuatro decimales (`harness.measure`). Vacío si el caso no tiene esperadas.

### Precisión {#precision}

De lo que la review publicó, la parte que era un defecto de verdad.

Baja cuando la review publica trampas o hallazgos que no casan con ninguna etiqueta. No sale como columna en la ficha de la corrida, pero entra en la [comparación](#comparar).

> [!TECH]
> `aciertos / (aciertos + falsos positivos)`. Los aceptables no cuentan.

### Cobertura {#cobertura}

La parte de los ficheros de código y configuración del cambio que el revisor llegó a ver.

Baja si algún fichero se quedó fuera, por ejemplo por presupuesto. Entra en la comparación; si no se midió, no cuenta como caída.

### Veredicto {#veredicto}

El resultado de comparar una fila con otra de referencia: `mejora`, `empeora`, `no concluyente` o `base`.

- En el banco, la fila `fabrica` lleva `base` y la de `auto` se compara con ella.
- En un «Lanzar como reviews», cada caso se compara con su último replay válido de la guardia.
- En «Comparar con…», cada fila se compara con la misma fila de la otra corrida.

En un Replay normal no hay veredicto: la columna sale vacía. Las reglas están en [dominancia](#dominancia).

### Dominancia {#dominancia}

La regla para decir «mejora»: nada empeora y algo mejora. Si una cosa sube y otra baja, es «no concluyente».

Se miran cuatro cosas: precisión, recall y cobertura (mejor si suben) y los falsos `P0`/`P1` (mejor si bajan).

| Lo que pasa | Veredicto |
|---|---|
| Nada baja y algo sube | `mejora` |
| Nada sube y algo baja | `empeora` |
| Todo igual, o unas suben y otras bajan | `no concluyente` |

Así no se puede «mejorar» publicando más ruido: subir el recall a costa de la precisión es `no concluyente`.

> [!TECH]
> `harness.compare()`. Una métrica sin medir (`None`) no cuenta ni como subida ni como bajada.

### Comparar con {#comparar}

Pone esta corrida frente a otra que elijas y da un veredicto por cada fila que tengan en común.

Está al pie de la ficha de la corrida. Si una de las dos filas no tiene medida, no hay veredicto: lo dice con palabras. Ver la [guía de comparar](guia-comparar-corridas).

> [!TECH]
> `GET /api/eval-runs/{id}/compare/{otra}` y `eval_jobs.compare_runs()`. Es lo mismo que `EVAL_COMPARE` en la consola, pero contra una corrida guardada en lugar de un fichero.

## Compuertas y guardia

### Compuerta {#compuerta}

Una comprobación que no admite fallos, aunque el recall sea bueno: un P0 perdido, una trampa publicada, un lote sin revisar o una medida inválida.

Las compuertas salen como etiquetas en la columna «Compuertas» de la corrida; pasa el ratón por encima para ver el detalle. Basta una en un caso para que la corrida diga `compuertas`.

| Etiqueta | Salta cuando… |
|---|---|
| [p0](#compuerta-p0) | Un defecto esperado de severidad P0 no sale |
| [trampa](#compuerta-trampa) | Se publica una trampa o un falso P0/P1 |
| [lote](#compuerta-lote) | Un trozo del cambio quedó sin revisar |
| [invalida](#compuerta-invalida) | La medida no vale |

> [!TECH]
> `banco.gate_hits()` en `tests/eval/banco.py`. Son las mismas compuertas para la consola y el escritorio.

### p0 {#compuerta-p0}

Un defecto esperado de severidad `P0`, el más grave, no salió en la review.

El detalle del tooltip es el nombre de la etiqueta perdida.

### trampa (compuerta) {#compuerta-trampa}

La review publicó una trampa, o un falso positivo grave (`P0` o `P1`) que no estaba etiquetado.

El tooltip dice «se publicó una trampa». Para saber cuál, mira la columna «Causas»: las trampas salen como `nombre: trampa`. Si no hay ninguna `: trampa` en la fila, fue un falso P0/P1 sin etiqueta.

> [!TECH]
> Salta con `counts.fp_labeled > 0` o `counts.fp_p0_p1 > 0`.

### lote (compuerta) {#compuerta-lote}

Algún trozo del cambio quedó sin revisar porque su llamada al modelo falló.

Lo que no se revisó no puede dar aciertos: el recall de ese caso no es de fiar.

### invalida (compuerta) {#compuerta-invalida}

La medida de ese caso no vale: la grabación no casa, faltan lotes o la guía no es la esperada. Pasa el ratón por la etiqueta roja para ver el motivo.

Si el motivo empieza por «sin grabación», no es un fallo: el caso aún no se ha grabado, y la guardia no lo cuenta. Ver [medida inválida](#medida-invalida).

### Guardia {#guardia}

El control que se pasa antes de dar un cambio por bueno: un replay de fábrica más las compuertas.

Pasa si ninguna compuerta salta. El recall medio no la sustituye: un caso con una trampa publicada la tumba aunque los demás estén perfectos. Ver la [guía de la guardia](guia-pasar-la-guardia).

> [!TECH]
> `make eval STRICT=1`. Una corrida hecha con una grabación candidata no cuenta como base de la guardia.

### Guardia estricta {#guardia-estricta}

Lo que diría la guardia si se lanzara en modo «Estricta»: que falla en cuanto salta una compuerta.

La ficha de cada corrida medida lo dice en un aviso: verde si pasaría, naranja con la lista de casos si fallaría. En el formulario «Medir», la casilla «Estricta» hace que el trabajo termine con un código de error (1) si salta alguna; la conclusión de la corrida es la misma con o sin ella.

> [!TECH]
> Es `STRICT=1`: el proceso sale con 1. El aviso lo calcula `strictVerdict()` en `EvalCard.tsx` y no cuenta los casos «sin grabación».

### Medida inválida {#medida-invalida}

Un caso que no se pudo puntuar. No es un recall de cero: es que no hay número.

Motivos habituales:

- La [huella](#huella) no casa: el caso o el prompt cambiaron desde que se grabó. Hay que [regrabar](guia-regrabar-un-caso).
- Un lote quedó sin revisar.
- La guía de la persona no es la que dice la configuración.
- Sin grabación: el caso nunca se grabó. Se enseñan sus etiquetas y no hay recall. Este motivo no tumba la guardia ni hace inválida la corrida.

En Replay, el primer caso con la huella rota corta la medida: los casos de después no se miden.

## Causas de una etiqueta

### Causa {#causa}

Por qué una etiqueta salió como salió: si se acertó, si se publicó una trampa o, si se perdió, en qué punto se perdió.

La columna «Causas» de la corrida lista las etiquetas que no son acierto, como `nombre: causa`. Se asigna la primera causa que encaja, en este orden: invisible, lote, puerta, roster, ancla y, si no es ninguna, revisor. Ver la [guía de diagnosticar](guia-diagnosticar-una-etiqueta).

> [!TECH]
> `eval_runs.attribute()` y `_cause()`. Una causa por etiqueta.

### acierto {#causa-acierto}

La review encontró el defecto esperado. No sale en la columna «Causas», que solo lista lo que falló.

### trampa (causa) {#causa-trampa}

La review publicó esta trampa, que no debía salir.

### invisible {#causa-invisible}

El defecto no se podía ver sin abrir otros ficheros, y la medida se hizo sin herramientas.

Pasa con dificultad `local`, `cruce` o `ajeno`. No es culpa del revisor: no tenía el dato delante. El detalle dice qué dificultad era.

### lote (causa) {#causa-lote}

El fichero del defecto se quedó fuera de la revisión: por presupuesto, por ser demasiado grande o porque su lote falló.

### puerta {#causa-puerta}

La persona a la que le tocaba el defecto no entró en la review: la puerta de entrada la dejó fuera.

Solo pasa al lanzar como reviews; la medida de fábrica usa siempre `correctness`.

### roster {#causa-roster}

La persona a la que le tocaba el defecto no estaba en el reparto que eligió el orquestador.

Solo pasa al lanzar como reviews.

### ancla {#causa-ancla}

La review habló del defecto, pero lo situó en otro fichero o lejos de la línea correcta, y no se le cuenta.

El matcher exige el fichero y la línea, con un margen de cinco líneas. Un hallazgo que nombra el problema pero lo ancla en otro sitio no es un acierto.

### revisor {#causa-revisor}

El revisor tuvo el defecto delante y no lo vio. Es la causa que queda cuando ninguna otra explica la pérdida.

Es la señal de que hay que mirar el texto del revisor o su guía. Ver la [guía de diagnosticar](guia-diagnosticar-una-etiqueta).

## Grabaciones

### Grabación {#grabacion}

Las respuestas que el modelo dio una vez en un caso, guardadas para repetirlas en replay sin volver a llamarlo.

Un caso puede tener varias: `recorded.json` (la de fábrica), `recorded_tools.json` (con herramientas) y otras. En la pantalla Gold set salen como etiquetas de color: verde si casan con el caso, naranja «no casa» si hay que regrabar, rojo «ilegible» si el fichero está roto.

### Versionada {#grabacion-versionada}

La grabación que está en el repositorio, dentro del caso. Es la que usa la guardia.

Solo cambia con un commit: desde el escritorio no se toca.

### Candidata {#grabacion-candidata}

Una grabación hecha desde el escritorio, guardada aparte, que aún no está en el repositorio. Su nombre empieza por `gr-`.

Sirve para probarla en replay antes de decidir. La corrida que la usa lo dice con una etiqueta naranja y no cuenta como base de la guardia. Para que entre en el caso hay que [promoverla](#promover). Ver la [pantalla de la candidata](pantalla-candidata).

> [!TECH]
> Tabla `eval_recordings` de Postgres (`agent_review/eval_recordings.py`). La corrida que la usa guarda `recording: candidata:<id>`.

### Huella {#huella}

Una firma del caso y de lo que se pregunta al modelo. Si cambia, la grabación vieja ya no vale y hay que regrabar.

Evita medir el pasado: una respuesta grabada a una pregunta que ya no se hace no dice nada del sistema de hoy. «No casa» y «el caso cambió desde que se grabó» quieren decir que la huella ya no coincide.

> [!TECH]
> El *fingerprint*. Del caso: nombre, diff y `scope`. De cada llamada: rol, `system`, prompt y `max_tokens` (ADR-0017).

### Llamadas {#llamadas}

Cuántas veces se preguntó al modelo al grabar.

Una candidata con muchas más o muchas menos llamadas que la versionada indica que algo cambió en cómo se parte el caso.

### Promover {#promover}

Copiar una candidata dentro de su caso, en el repositorio, para que pase a ser la grabación versionada.

No se hace desde el escritorio: es una orden de consola, `make eval-promover`, seguida de revisar el diff y hacer el commit. Se niega si la candidata ya se promovió o si el caso cambió desde que se grabó. Ver la [guía de promover](guia-promover-una-candidata).

> [!TECH]
> `eval_jobs.promote()`: comprueba la huella, escribe el `recorded*.json` y marca `promoted_at`.

## Acciones y trabajos

### Medir {#medir}

Correr la medida de referencia sobre el gold set y guardar una corrida con un número comparable con la base.

Es el botón principal del formulario de la pantalla Gold set. Mide con la persona `correctness` y la configuración de fábrica, más lo que marques. Ver la [guía de medir parte del gold set](guia-medir-parte-del-gold-set).

> [!TECH]
> `POST /api/eval/jobs`. El `eval-worker` corre el mismo `run_eval()` que `make eval` (ADR-0078, «El gold set se opera desde el escritorio»).

### Lanzar como reviews {#lanzar-como-reviews}

Pasar cada caso por la review completa del despliegue, como si fuera un PR real, y abrir una ficha por caso. Gasta tokens.

Sirve para diagnosticar: ves qué hizo cada nodo en cada caso. Su corrida es una [muestra](#conclusion-muestra) y su número no se compara con la base. No publica nada ni avisa a nadie.

> [!TECH]
> `POST /api/goldset/launch`. Cada caso se encola como una review del motor `llm` con clave `goldset/<caso>:…` (ADR-0064, «El gold set se lanza desde el escritorio como reviews»).

### Estimación de gasto {#estimacion-de-gasto}

El aviso que sale antes de lanzar algo que llama al modelo: cuántas llamadas hará, como mínimo, y en cuántos casos.

Por ejemplo: «Al menos 10 llamadas al modelo en 7 casos, y hasta 35 más del verificador». Es un mínimo: un lote que el modelo no cierra se parte en dos. Hasta que no pulsas «Gastar y lanzar», no se encola nada.

> [!TECH]
> `eval_jobs.estimate()`. La API responde `409` con la estimación si la petición gasta y no trae `confirm: true`; el diálogo repite la petición con el sí.

### Trabajo de evaluación {#trabajo-de-evaluacion}

La medida que pediste, mientras está en marcha. Pasa por `en cola`, `corriendo` y termina en `hecho` o `fallido`.

Mientras corre, la pantalla dice por qué caso va. Al terminar, ofrece «Abrir la corrida». El trabajo es pasajero: lo que queda es la corrida. Si el servicio se reinicia a mitad, el trabajo no se repite solo.

> [!TECH]
> Un `EvalJob` en la cola `reviews:evals` de Redis, que ejecuta el servicio `eval-worker` de uno en uno. Su nombre empieza por `ej-`.

### Código de la corrida {#codigo-de-la-corrida}

Una firma del código del sistema en el momento de medir. Dos corridas con el mismo código midieron exactamente el mismo programa.

Sale bajo el nombre de la corrida, como `sha256:2283ec36e9d`.

> [!TECH]
> SHA-256 de todos los `.py` de `src/agent_review` (`eval_runs.code_digest()`).

### Commit de la corrida {#commit-de-la-corrida}

El commit de git del que salió la medida, si se pudo saber. Desde el escritorio suele decir «sin commit».

El servicio que mide desde el escritorio no ve el repositorio git. Para saber qué código se midió, usa el [código de la corrida](#codigo-de-la-corrida).

### Ficha {#ficha}

La pantalla de una review, con su recorrido nodo a nodo, sus hallazgos y su resultado.

En una corrida de «Lanzar como reviews», el botón «Abrir» de la columna «Ficha» lleva a la ficha de ese caso. En las corridas de Medir no hay ficha: la medida no pasa por la cola de reviews.

### Harness {#harness}

El programa que corre la review sobre un caso y produce su informe. Es el mismo para la consola y para el escritorio.

> [!TECH]
> `tests/eval/harness.py`. Lo carga `agent_review/eval_score.py`; no es código del grafo.

### Matcher {#matcher}

La parte que cruza cada hallazgo publicado con las etiquetas del caso: mismo fichero, línea cercana y un fragmento de texto.

Mide el defecto, no la redacción: basta con que el texto nombre el problema. Pero si el fichero o la línea no casan, no cuenta (ver [ancla](#causa-ancla)).

> [!TECH]
> `harness.match()`. Casa `file`, `line` con distancia de hasta 5 y los fragmentos `match` de la etiqueta. ADR-0025, «El matcher del gold set mide el defecto, no la redacción».

### Operador {#operador}

El rol que puede lanzar cosas desde el escritorio. Con el rol de lectura se ve todo, pero no se mide ni se lanza.

Sin el rol de operador, la pantalla Gold set no enseña el formulario «Medir» ni las casillas para elegir casos, y la candidata no enseña «Usar en replay». El rol sale abajo a la derecha, en la barra de estado.
