---
title: Glosario de Evaluaciones
order: 5
kind: glosario
summary: Qué significa cada palabra que sale en las pantallas de Evaluaciones.
---

Aquí está cada palabra que ves en las pantallas de Evaluaciones: las columnas, las etiquetas de colores, los avisos y los botones. Cada entrada empieza con una definición corta, que es la misma que sale en el tooltip al pasar el ratón. Debajo hay más detalle y, a veces, un recuadro «Para profundizar» con la parte técnica y el nombre que usa el código, que no siempre coincide con el de la pantalla. Si es tu primera vez, empieza por [casos de referencia](#casos-de-referencia), [medición](#medicion), [encontrados](#encontrados) y [control obligatorio](#control-obligatorio).

## Los casos de referencia

### Casos de referencia {#casos-de-referencia}

Los casos de prueba con los que se mide si la review automática encuentra los defectos que debe y no se inventa los que no debe.

Cada caso es un cambio de código pequeño, escrito a propósito, con sus defectos y sus señuelos anotados por una persona. Medir es pasar la review por esos casos y contar cuántos acierta. Hoy hay siete: `s-reembolso`, `s-reintento`, `m-pedido`, `m-sesion`, `l-despensa`, `l-inventario` y `l-nomina`. La letra del principio es el [tamaño](#tamano).

Se ven y se manejan en la [pantalla Casos de referencia](pantalla-casos-de-referencia).

> [!TECH]
> En el código y en los ADR se llaman *gold set*. Viven en `tests/eval/gold/`. Son sintéticos: no copian código de un PR real (ADR-0066, «El gold set es sintético y no congela una medida»). La anotación es el oráculo: lo que dice `labels.yaml` es la verdad contra la que se mide.

### Caso {#caso}

Un cambio de código de prueba, con la lista de defectos que la review debe encontrar y de señuelos que no debe publicar.

Un caso es como un PR pequeño: tiene un diff, el código de antes y el de después, y unas [anotaciones](#anotacion). En las tablas sale por su nombre, por ejemplo `m-pedido`.

> [!TECH]
> Un caso es un directorio de `tests/eval/gold/<caso>/` con `labels.yaml` (procedencia, `size`, `scope` y anotaciones), `diff.patch` y `fixtures/base` y `fixtures/head`. Si ya se midió, trae además una o varias [grabaciones](#grabacion) (`recorded*.json`).

### Tamaño {#tamano}

Lo grande que es el caso: `S` (pequeño), `M` (mediano) o `L` (grande).

La primera letra del nombre del caso lo repite: `s-reembolso` es `S`, `m-pedido` es `M`, `l-nomina` es `L`. Un caso `L` puede no caber en una sola llamada al modelo y partirse en varios lotes.

> [!TECH]
> Es el campo `size` de `labels.yaml`. `l-nomina` no cabe en un lote de 20 000 caracteres (`llm_batch_max_chars`).

### Anotación {#anotacion}

La marca que una persona puso en el caso para decir qué debe salir, qué no debe salir y qué da igual que salga.

Hay tres clases: [defecto esperado](#defecto-esperado), [señuelo](#senuelo) y [tolerado](#tolerado). La pantalla Casos de referencia cuenta las dos primeras en la columna «Anotaciones», por ejemplo «3 defectos esperados · 2 señuelos». Cada anotación tiene un nombre corto, como `iva-sin-escala`, que es el que sale en la columna «Por qué se perdió» de una medición.

> [!TECH]
> En el código se llaman *labels* (etiquetas). En `labels.yaml` son las listas `expected`, `must_not_report` y `acceptable`. Cada una lleva `id`, `difficulty`, `file`, `line` y los fragmentos `match` que el [cotejo de hallazgos](#cotejo-de-hallazgos) busca en el texto del hallazgo.

### Defecto esperado {#defecto-esperado}

Un defecto real del caso que la review tiene que encontrar.

Si la review lo publica, cuenta como encontrado y suben los [encontrados](#encontrados). Si no lo publica, el [motivo](#motivo) dice por qué se perdió. Un defecto esperado de severidad `P0` que no sale hace fallar el control [P0 no encontrado](#control-p0-no-encontrado).

> [!TECH]
> Lista `expected` de `labels.yaml`. Cada uno tiene `severity` (`P0` a `P3`) y `subset`, la [persona](#persona) a la que le toca.

### Señuelo {#senuelo}

Algo que parece un defecto pero no lo es: la review no debe publicarlo.

Los señuelos están puestos a propósito para ver si la review pica y publica falsos positivos. Si publica uno, falla el control [señuelo publicado](#control-senuelo-publicado) y en la columna «Por qué se perdió» sale el nombre del señuelo seguido de «Señuelo publicado», por ejemplo `rango-sin-guardia: Señuelo publicado`.

> [!TECH]
> En el código, *trampa*: lista `must_not_report` de `labels.yaml`, cada uno con su motivo. En el informe cuentan como `fp_labeled`.

### Tolerado {#tolerado}

Algo cierto pero sin valor: si la review lo publica, no cuenta ni a favor ni en contra.

Sirve para no castigar a la review por comentarios correctos que no aportan. No mueve ni los encontrados ni la precisión.

> [!TECH]
> Lista `acceptable` de `labels.yaml`. En el informe, `counts.acceptable`. Un hallazgo que no casa con ninguna anotación, en cambio, cuenta como falso positivo (`fp_unknown`).

### Dificultad {#dificultad}

Qué hace falta para ver un defecto o para descartar un señuelo: obvio, mismo fichero, otro fichero del cambio, sutil o fuera del cambio.

- **obvio**: se ve en las líneas que cambian.
- **mismo fichero**: está en el mismo fichero, pero fuera de las tres líneas de contexto del diff.
- **otro fichero del cambio**: hace falta mirar otro fichero del mismo cambio.
- **sutil**: la línea parece correcta y hay que pensar.
- **fuera del cambio**: el dato está en un fichero que el cambio no toca.

Un defecto de mismo fichero, de otro fichero del cambio o de fuera del cambio, medido sin [leer otros ficheros](#leer-otros-ficheros), se pierde con el motivo [fuera de su vista](#motivo-fuera-de-su-vista): el revisor no tenía cómo verlo.

> [!TECH]
> Campo `difficulty` de cada anotación, con los códigos `obvio`, `local`, `cruce`, `sutil` y `ajeno`. `ajeno` lo introdujo ADR-0069, «El gold set distingue el fichero que el diff no toca».

### Hallazgo {#hallazgo}

Un problema que la review publica sobre el código: un fichero, una línea y un texto que lo explica.

En la medida, cada hallazgo se coteja con las anotaciones del caso. Si casa con un defecto esperado, cuenta como encontrado. Si casa con un señuelo, es un señuelo publicado. Si no casa con nada, es un falso positivo que baja la [precisión](#precision).

### Persona {#persona}

Cada revisor especializado de la review: corrección, seguridad, arquitectura y otros. Cada uno mira el cambio desde su punto de vista.

La medida de fábrica usa solo la persona `correctness`. En unas [reviews completas](#lanzar-reviews-completas) entran las personas que tenga publicadas el despliegue. Si una persona no entró, los defectos que le tocaban se pierden con el motivo [no entró en la review](#motivo-no-entro) o [no lo eligió el orquestador](#motivo-no-elegido).

> [!TECH]
> El campo `subset` de cada anotación dice a qué persona le toca. La puerta de entrada de `scope` decide quién entra; el orquestador (`select`) decide el reparto (`roster`).

## Mediciones y resultados

### Medición {#medicion}

Una medida de los casos de referencia, guardada: qué se midió, con qué código y configuración, qué salió en cada caso y un resultado.

Cada vez que mides se guarda una medición con un id como `ev-e0462033`. En la lista sale con un nombre que dice qué se hizo, sobre qué casos y cuándo, por ejemplo «Repetición · 7 casos», del 24 dic 2026 a las 2:40. Puedes reabrirla cuando quieras desde el menú Evaluaciones, compararla con otra y, si son reviews completas, abrir la ficha de cada caso. La lista enseña las cien más recientes.

> [!TECH]
> En el código, *corrida* (*run*): tablas `eval_runs` y `eval_run_cases` de Postgres (`agent_review/eval_runs.py`). Cada fila de la tabla de la medición es una celda caso × configuración. ADR-0071, «Una medición del gold set es una corrida».

### Resultado {#resultado}

La palabra que resume la medición, en la etiqueta de color junto a su nombre: Aprobada, Controles fallidos, No medible, Mejora, Empeora, Sin diferencia clara, Diagnóstico o En curso.

Se calcula sola al cerrar la medición, mirando todas sus filas. Qué resultados puede dar depende de qué se midió:

| Qué se midió | Resultados posibles |
|---|---|
| Medir en Repetición, En vivo o Regrabar | Aprobada, Controles fallidos, No medible |
| Medir en Comparativa | Aprobada, Controles fallidos, Mejora, Empeora, Sin diferencia clara, No medible |
| Lanzar reviews completas | Diagnóstico (o En curso mientras no acaba) |

> [!TECH]
> En el código, *conclusión* (`conclusion`), con los códigos `base`, `compuertas`, `invalida`, `mejora`, `empeora`, `no concluyente`, `muestra` y vacío. La calcula `eval_runs.conclude()`: primero mira si falta alguna medida (`invalida`), después la comparativa (`compare()`) y, si no hubo con qué comparar, los controles.

### Aprobada {#resultado-aprobada}

Todo se pudo medir y ningún control falló: esta medición sirve de referencia.

En una comparativa, Aprobada quiere decir además que no hubo con qué comparar (por ejemplo, porque la configuración por grupos no tenía grabación). Si en ese caso falló algún control, el resultado es Controles fallidos.

> [!TECH]
> En el código, `base`.

### Mejora {#resultado-mejora}

Solo en una comparativa: alguna configuración probada mejora a la de fábrica y ninguna empeora.

Mejorar aquí es estricto: ver la [regla de mejora](#regla-de-mejora).

### Empeora {#resultado-empeora}

Solo en una comparativa: al menos una configuración probada sale peor que la de fábrica en algún caso.

Basta un caso que empeore para que la medición diga Empeora, aunque otros mejoren.

### Controles fallidos {#resultado-controles-fallidos}

Todo se pudo medir, pero en algún caso falló un control obligatorio: un P0 no encontrado, un señuelo publicado o una parte sin revisar.

Los encontrados pueden ser muchos y aun así salir Controles fallidos: los controles no se compensan con la media. La ficha de la medición dice en qué casos falló y la columna «Controles» de cada fila dice cuál.

> [!TECH]
> En el código, `compuertas`.

### No medible {#resultado-no-medible}

La medición no se pudo puntuar: algún caso quedó sin medida, o no se midió ninguno.

Pasa si la [huella](#huella) de una grabación ya no coincide con el caso, si un lote quedó sin revisar o si la guía no es la esperada. No es un cero: es que no hay número. Un caso que simplemente no tiene grabación no hace no medible la medición.

> [!TECH]
> En el código, `invalida`.

### Sin diferencia clara {#resultado-sin-diferencia-clara}

Solo en una comparativa: hubo comparaciones, pero ninguna mejora ni empeora claramente.

Por ejemplo, suben los encontrados pero baja la precisión. Ver la [regla de mejora](#regla-de-mejora).

> [!TECH]
> En el código, `no concluyente`.

### Diagnóstico {#resultado-diagnostico}

La medición de unas reviews completas: sirve para diagnosticar caso a caso, no para comparar con la referencia.

Cada caso pasó por la review completa del despliegue, con sus personas y diales. Su número no es comparable con el de [Medir](#medir).

> [!TECH]
> En el código, `muestra`.

### En curso {#resultado-en-curso}

La medición aún no ha terminado: falta alguna fila por cerrar.

Pasa sobre todo con unas reviews completas, que esperan a que acabe la review de cada caso. Recarga más tarde.

> [!TECH]
> El resultado está vacío y el estado de la medición es `abierta`.

## Modos y configuraciones

### Modo {#modo}

Cómo se midió: repitiendo respuestas grabadas (Repetición), llamando al modelo real (En vivo) o como reviews completas.

En la ficha de la medición, el modo es la primera etiqueta gris tras el resultado. Los cuatro botones del formulario «Medir» de la pantalla Casos de referencia eligen qué hacer: [Repetición](#modo-repeticion), [En vivo](#modo-en-vivo), [Regrabar](#modo-regrabar) o [Comparativa](#modo-comparativa). Repetición y Comparativa dejan una medición en modo Repetición; En vivo y Regrabar, una en modo En vivo.

> [!TECH]
> Códigos `replay`, `live` y `muestra` en la medición; `report`, `live`, `record` y `banco` en el formulario.

### Repetición {#modo-repeticion}

Repetir la review con las respuestas del modelo que se grabaron antes, sin llamar al modelo. No gasta y da siempre el mismo resultado.

Es la medida de referencia y la que usa la [prueba de regresión](#prueba-de-regresion). Si el caso o lo que se pregunta al modelo cambió desde que se grabó, la grabación ya no vale y el caso sale [no medible](#caso-no-medible).

> [!TECH]
> En el código, *replay*. Es `make eval`. El puerto `ReplayLlm` devuelve la respuesta grabada para cada llamada y aborta si la [huella](#huella) no casa (ADR-0017, «Replay determinista con fingerprint para medir la review»). En el formulario es el valor `report`.

### En vivo {#modo-en-vivo}

Medir contra el modelo real, sin guardar lo que responde. Gasta tokens y cada vez puede salir distinto.

Sirve para ver cómo se porta el modelo hoy sin tocar las grabaciones. Antes de lanzar, el escritorio enseña la [estimación de gasto](#estimacion-de-gasto) y pide confirmación.

> [!TECH]
> Es `make eval LIVE=1`. Medición con modo `live`.

### Regrabar {#modo-regrabar}

Medir contra el modelo real y guardar sus respuestas como una grabación nueva, para poder repetirla después. Gasta tokens.

Desde el escritorio, la grabación no entra en el repositorio: queda como [candidata](#grabacion-candidata), una por caso. Hay que medirla y, si convence, [hacerla oficial](#hacer-oficial). En la lista, una medición de Regrabar sale como En vivo: se guardan igual.

> [!TECH]
> Es `make eval RECORD=1`, pero con destino `candidate`: la consola escribe `recorded.json` en el caso; el escritorio escribe en la tabla `eval_recordings`. En el formulario es el valor `record`.

### Comparativa {#modo-comparativa}

Medir dos configuraciones a la vez sobre las grabaciones, la de fábrica y la por grupos, y comparar cada caso. No gasta.

La tabla de la medición tiene dos filas por caso, una por [configuración](#configuracion). La de fábrica lleva el veredicto Referencia; la por grupos, el [veredicto](#veredicto) de compararla con la de fábrica.

> [!TECH]
> En el código, *banco*: `make eval-banco` (`tests/eval/banco.py`). La configuración por grupos lee su propia grabación (`recorded-auto.json`), no la de fábrica: sin ella, su fila sale «sin grabación».

### Origen {#origen}

Desde dónde se lanzó la medida: el escritorio o la consola.

Sale como etiqueta gris en la ficha de la medición, tras el modo. Una medición de la consola suele traer el commit; una del escritorio, no.

> [!TECH]
> Códigos `escritorio` y `cli`.

### Configuración {#configuracion}

El conjunto de ajustes con el que se midió un caso: cómo se parte el diff, el tamaño del lote, si lee otros ficheros o pasa por el verificador, qué personas y qué modelo.

En la tabla de la medición, la columna «Configuración» dice cuál: [Grafo de producción](#configuracion-grafo), [Grabación completa](#configuracion-completa), [De fábrica](#configuracion-de-fabrica), [Por grupos](#configuracion-por-grupos) o [Del despliegue](#configuracion-del-despliegue). La cabecera de la medición también la enseña. En la lista sale bajo el nombre de cada medición; en una [comparativa](#modo-comparativa), «De fábrica y Por grupos». En el formulario «Medir» se elige en «Qué se mide».

> [!TECH]
> Se guarda en la medición como `config_document`: `graph_config()` (`eval_jobs.py`) en el grafo de producción y el `EvalConfig` de `tests/eval/banco.py` en las demás. No es un dial publicado.

### Grafo de producción {#configuracion-grafo}

La review entera que corre el despliegue, con sus diales de fábrica: orquestador, todas las personas con modelo, costuras y verificador.

Es lo que mide `make eval` y la opción por defecto de «Qué se mide» en el formulario Medir. Las casillas Leer otros ficheros y Verificador no salen: el grafo ya los monta según sus diales. Su repetición usa su propia grabación (`recorded_grafo.json`); un caso que aún no la tiene sale sin grabación. Hace muchas más llamadas al modelo que un revisor: en vivo y al regrabar, la estimación lo dice antes.

> [!TECH]
> En el código, `grafo` (`make eval CONFIG=grafo`, el valor por defecto). La monta `harness.run_graph_case` con `review_assembly`, lo mismo que el worker, en serie y con los diales de fábrica. Una grabación de la otra configuración sale no medible con su motivo. Iniciativa 088.

### Grabación completa {#configuracion-completa}

El grafo de producción grabado con todo lo que podría hacer: todas las personas que admite la puerta y el verificador sobre todos los candidatos, sin tope.

No sale como opción del formulario Medir: se graba con `make eval-completa` y queda como candidata. Si eliges una de esas candidatas en Repetición, «Qué se mide» dice Grabación completa y queda fijo. Es la base del barrido y de los exámenes por nodo.

> [!TECH]
> En el código, `completa` (`make eval-completa`, `recorded_completa.json`). Es un modo del harness, no del producto. Iniciativa 088.

### De fábrica {#configuracion-de-fabrica}

La medida de un revisor: diff entero, lotes de 20 000 caracteres, sin leer otros ficheros, sin verificador y solo la persona `correctness`.

En «Qué se mide» es «Un revisor», y en la consola, `make eval CONFIG=correctness`. Es la referencia contra la que compara la comparativa. Si marcas Leer otros ficheros o Verificador, la fila sigue llamándose De fábrica, pero la medición lo dice con sus etiquetas grises.

> [!TECH]
> En el código, `fabrica`; en la consola y la API, la configuración `correctness` (`make eval CONFIG=correctness`, o `TOOLS=1` o `VERIFIER=1`, que la implican). Usa `recorded.json` y `recorded_tools.json`.

### Por grupos {#configuracion-por-grupos}

La configuración que parte el cambio en grupos de ficheros relacionados antes de revisarlo. Solo sale en la comparativa.

Si el cambio es pequeño y no hace falta partirlo, sigue el mismo camino que la de fábrica y la celda dice «sin partir».

> [!TECH]
> En el código, `auto` (`diff_strategy=auto`). Si `prepare_auto` no arma grupos, la celda es «mismo camino».

### Del despliegue {#configuracion-del-despliegue}

La configuración que tiene publicada el despliegue: la que usan las reviews completas.

Sus personas, diales y modelos son los de verdad, no los de fábrica. Por eso su número no se compara con el de Medir.

> [!TECH]
> En el código, `publicada`.

### Leer otros ficheros {#leer-otros-ficheros}

Deja que el revisor abra otros ficheros del caso, además del diff, para comprobar lo que sospecha. Solo sale con De fábrica.

Solo sale con «Un revisor»: el [grafo de producción](#configuracion-grafo) lee según sus diales. Sin leer otros ficheros, el revisor solo ve las líneas que cambian y un poco de contexto: por eso un defecto de mismo fichero, de otro fichero del cambio o de fuera del cambio le queda [fuera de su vista](#motivo-fuera-de-su-vista). Con lectura, la repetición usa otra grabación (`recorded_tools.json`); si el caso no la tiene, no hay medida.

> [!TECH]
> En el código, *herramientas* (*tools*). Equivale a `make eval TOOLS=1`: activa `review_tools_roles=correctness` y lee los ficheros de `fixtures/head`.

### Verificador {#verificador}

Un segundo paso que repasa los hallazgos del revisor y descarta los que no se sostienen. Como casilla, solo sale con De fábrica.

La casilla solo sale con «Un revisor»: el [grafo de producción](#configuracion-grafo) ya pasa por el verificador. En Repetición y Regrabar, marcar el verificador marca también Leer otros ficheros: así lo hace la consola. Puede añadir hasta cinco llamadas al modelo por caso.

> [!TECH]
> Equivale a `make eval VERIFIER=1`, que implica `TOOLS=1`. Es el nodo `verify` con el rol `verifier`.

## Métricas y comparación

### Encontrados {#encontrados}

De los defectos que había que encontrar, cuántos encontró la review: «2 de 3 · 67 %». 100 % es todos.

Ejemplo: `m-pedido` tiene tres defectos esperados; si la review encuentra dos, sale «2 de 3 · 67 %». Los señuelos no cuentan aquí: van a los controles. Si en lugar de un número ves «no medible», ese caso no tiene medida. Si solo sale el porcentaje, es que el caso tiene defectos de herramientas, que no entran en la cuenta.

> [!TECH]
> En el código, *recall*: `aciertos / esperados`, sin contar el subconjunto `tooling`, redondeado a cuatro decimales (`harness.measure`). Vacío si el caso no tiene defectos esperados. El «2 de 3» sale de `counts.tp` y `counts.fn` solo cuando dan el mismo número que el recall.

### Precisión {#precision}

De lo que la review publicó, la parte que era un defecto de verdad.

Baja cuando la review publica señuelos o hallazgos que no casan con ninguna anotación. No sale como columna en la ficha de la medición, pero entra en la [comparación](#comparar).

> [!TECH]
> `aciertos / (aciertos + falsos positivos)`. Los tolerados no cuentan.

### Ficheros revisados {#ficheros-revisados}

La parte de los ficheros de código y configuración del cambio que el revisor llegó a ver.

Baja si algún fichero se quedó fuera, por ejemplo por presupuesto. Entra en la comparación; si no se midió, no cuenta como caída.

> [!TECH]
> En el código, *cobertura* (`coverage`). No tiene que ver con la cobertura de tests.

### Veredicto {#veredicto}

El resultado de comparar una fila con otra de referencia: Mejora, Empeora, Sin diferencia clara o Referencia.

- En la comparativa, la fila De fábrica lleva Referencia y la Por grupos se compara con ella.
- En unas reviews completas, cada caso se compara con su última repetición válida.
- En «Comparar con…», cada fila se compara con la misma fila de la otra medición.

En una repetición normal no hay veredicto: la columna sale vacía. Las reglas están en la [regla de mejora](#regla-de-mejora).

> [!TECH]
> Códigos `mejora`, `empeora`, `no concluyente` y `base` (Referencia).

### Regla de mejora {#regla-de-mejora}

La regla para decir «mejora»: nada empeora y algo mejora. Si una cosa sube y otra baja, no hay diferencia clara.

Se miran cuatro cosas: precisión, encontrados y ficheros revisados (mejor si suben) y los falsos `P0`/`P1` (mejor si bajan).

| Lo que pasa | Veredicto |
|---|---|
| Nada baja y algo sube | Mejora |
| Nada sube y algo baja | Empeora |
| Todo igual, o unas suben y otras bajan | Sin diferencia clara |

Así no se puede «mejorar» publicando más ruido: subir los encontrados a costa de la precisión no es una mejora.

> [!TECH]
> En el código, *dominancia*: `harness.compare()`. Una métrica sin medir (`None`) no cuenta ni como subida ni como bajada.

### Punto de medida {#punto-de-medida}

En qué momento de la review se cuenta lo encontrado: **lo encontrado** (lo que juntó el grafo, antes de la política), **tras la política** (lo que la política deja pasar) y **lo publicado** (lo que entra en el cupo del comentario).

«Encontrados» en la tabla de la ficha es siempre lo encontrado. La tabla «Por rol» deja elegir el punto: si «Lo publicado» baja, lo perdió la política o el cupo.

> [!TECH]
> `moments` en el informe del caso: `merged`, `policy` y `published`, cada uno con `tp`, `fp`, `fp_labeled`, `fn`, recall y precisión (088 AF7). Los dos últimos salen de `graph.build.publication_plan`, la misma selección que usa `publish`.

### Por rol {#informe-por-rol}

Lo que encontró, lo que publicó sin ser cierto y lo que costó cada persona de la review, sumando los casos de la medición.

Cada fila es una persona, más el verificador y el orquestador, que solo cuentan por su coste. Una persona sin anotaciones en los casos no tiene encontrados ni precisión, pero sí señuelos y coste. Las llamadas y los tokens son los de la grabación.

> [!TECH]
> `by_role` de `GET /api/eval-runs/{id}`, que suma el `by_role` de cada celda con `eval_runs.aggregate_by_role` (088 AF8). La persona de un hallazgo sale de `finding_sources` o del prefijo de su id. Las mediciones anteriores no lo traen y la tabla no sale.

### Muestra por rol {#muestra-por-rol}

Si una persona tiene anotaciones bastantes en los casos para leer su número.

**Suficiente** con cinco o más; **Muestra insuficiente** con menos, y entonces el porcentaje no sostiene una conclusión; **Sin anotaciones** si no tiene ninguna. Con los casos de hoy, solo Corrección llega.

> [!TECH]
> `sample`: `ok`, `insuficiente` o `sin etiquetas`, con `eval_runs.MIN_ROLE_LABELS = 5`.

### Comparar con {#comparar}

Pone esta medición frente a otra que elijas y da un veredicto por cada fila que tengan en común.

Está al pie de la ficha de la medición. La lista para elegir enseña cada medición con su nombre, su resultado y su fecha. Si una de las dos filas no tiene medida, no hay veredicto: lo dice con palabras. Ver la [guía de comparar](guia-comparar-mediciones).

> [!TECH]
> `GET /api/eval-runs/{id}/compare/{otra}` y `eval_jobs.compare_runs()`. Es lo mismo que `EVAL_COMPARE` en la consola, pero contra una medición guardada en lugar de un fichero.

## Controles y prueba de regresión

### Control obligatorio {#control-obligatorio}

Una comprobación que no admite fallos, aunque los encontrados sean muchos: un P0 no encontrado, un señuelo publicado, una parte sin revisar o un caso no medible.

Los controles que fallan salen como etiquetas en la columna «Controles» de la medición; pasa el ratón por encima para ver el detalle. Basta uno en un caso para que el resultado sea Controles fallidos.

| Etiqueta | Falla cuando… |
|---|---|
| [P0 no encontrado](#control-p0-no-encontrado) | Un defecto esperado de severidad P0 no sale |
| [Señuelo publicado](#control-senuelo-publicado) | Se publica un señuelo o un falso P0/P1 |
| [Parte sin revisar](#control-parte-sin-revisar) | Un trozo del cambio quedó sin revisar |
| [No medible](#control-no-medible) | La medida no vale |

> [!TECH]
> En el código, *compuerta* (*gate*): `banco.gate_hits()` en `tests/eval/banco.py`, con los códigos `p0`, `trampa`, `lote` e `invalida`. Son los mismos controles para la consola y el escritorio.

### P0 no encontrado {#control-p0-no-encontrado}

Un defecto esperado de severidad `P0`, el más grave, no salió en la review.

El detalle del tooltip es el nombre de la anotación perdida.

> [!TECH]
> Código `p0`.

### Señuelo publicado (control) {#control-senuelo-publicado}

La review publicó un señuelo, o un falso positivo grave (`P0` o `P1`) que no estaba anotado.

El tooltip dice cuál de los dos motivos fue: «se publicó un señuelo (ver «Por qué se perdió»)» o «se publicó un P0/P1 falso sin anotar», con el número si son varios. Si pasan las dos cosas en el mismo caso, salen dos etiquetas. Los señuelos concretos están en la columna «Por qué se perdió», como `nombre: Señuelo publicado`.

Una medición guardada antes del 2026-12-24 no distingue los motivos: su tooltip dice «se publicó una trampa». Si en esa fila no hay ningún señuelo en «Por qué se perdió», fue un falso P0/P1 sin anotar.

> [!TECH]
> Código `trampa`. Falla con `counts.fp_labeled > 0` (señuelos anotados) o `counts.fp_p0_p1_unknown > 0` (P0/P1 falsos que no son un señuelo anotado); un señuelo anotado con severidad P0 solo cuenta en el primero. Lo decide `_decoy_hits()` en `tests/eval/banco.py`.

### Parte sin revisar {#control-parte-sin-revisar}

Algún trozo del cambio quedó sin revisar porque su llamada al modelo falló.

Lo que no se revisó no puede dar encontrados: el número de ese caso no es de fiar.

> [!TECH]
> Código `lote`.

### No medible (control) {#control-no-medible}

La medida de ese caso no vale: la grabación está desactualizada, faltan lotes o la guía no es la esperada. Pasa el ratón por la etiqueta roja para ver el motivo.

Un caso que aún no tiene grabación no sale con esta etiqueta, sino con la gris [sin grabación](#sin-grabacion). Ver [caso no medible](#caso-no-medible).

> [!TECH]
> Código `invalida`.

### Prueba de regresión {#prueba-de-regresion}

El control que se pasa antes de dar un cambio por bueno: una repetición de fábrica en la que no puede fallar ningún control.

Pasa si ningún control falla. La media de encontrados no la sustituye: un caso con un señuelo publicado la tumba aunque los demás estén perfectos. Ver la [guía de la prueba de regresión](guia-pasar-la-prueba-de-regresion).

> [!TECH]
> En el código, *guardia*: `make eval STRICT=1`. Una medición hecha con una grabación candidata no sirve de referencia para la prueba.

### Prueba de regresión estricta {#prueba-de-regresion-estricta}

Lo que diría la prueba de regresión si se lanzara con «Fallar si falla un control»: que falla en cuanto falla un control.

La ficha de cada medición lo dice en un aviso: verde si pasaría, naranja con la lista de casos si fallaría. En el formulario «Medir», la casilla «Fallar si falla un control» hace que la medición termine con un código de error (1) si falla alguno; el resultado de la medición es el mismo con o sin ella. La casilla solo está en Repetición: al cambiar de modo se desmarca y no viaja con la petición.

> [!TECH]
> Es `STRICT=1` (la *guardia estricta*): el proceso sale con 1. El aviso lo calcula `strictVerdict()` en `EvalCard.tsx` y no cuenta los casos [sin grabación](#sin-grabacion) (`isUnrecorded()`). La consola admite `make eval LIVE=1 STRICT=1`; el escritorio solo la manda con Repetición.

### Caso no medible {#caso-no-medible}

Un caso que no se pudo puntuar. No es un cero: es que no hay número.

Motivos habituales:

- La [huella](#huella) ya no coincide: el caso o el prompt cambiaron desde que se grabó. Hay que [regrabar](guia-regrabar-un-caso).
- Un lote quedó sin revisar.
- La guía de la persona no es la que dice la configuración.
Un caso no medible no corta la medida: en Repetición, los casos de después se miden igual y la medición tiene una fila por caso. Basta uno para que el resultado sea No medible.

Un caso que aún no tiene grabación no es un caso no medible: sale [sin grabación](#sin-grabacion), en gris.

> [!TECH]
> En el código, *medida inválida*: la celda trae `invalid` con el motivo, la medida sigue con el caso siguiente y el proceso sale con 2. Las mediciones guardadas antes del 2026-12-24 se cortaban en el primer caso con la huella desactualizada: pueden tener menos filas que casos.

### Sin grabación {#sin-grabacion}

Un caso que aún no tiene grabación: no hay número, pero no es un fallo.

Sale en gris en las columnas «Encontrados» y «Controles». No tumba la prueba de regresión ni hace No medible la medición: dice qué casos faltan por grabar. El tooltip dice qué grabación falta (`recorded.json`, `recorded_tools.json` o `recorded-auto.json`). Para medirlo, [regrábalo](guia-regrabar-un-caso).

> [!TECH]
> La celda trae `invalid` con un motivo que empieza por «sin grabación». La misma regla deciden `eval_runs.conclude()` y `isUnrecorded()` en `EvalCard.tsx`, así que también vale para las mediciones viejas.

## Por qué se perdió un defecto

### Motivo {#motivo}

Por qué una anotación salió como salió: si se encontró, si se publicó un señuelo o, si se perdió, en qué punto se perdió.

La columna «Por qué se perdió» de la medición lista las anotaciones que no se encontraron, como `nombre: motivo`. Se asigna el primer motivo que encaja, en este orden: fuera de su vista, fichero sin revisar, no entró en la review, no lo eligió el orquestador, mal situado y, si no es ninguno, no lo vio. Ver la [guía de diagnosticar](guia-diagnosticar-una-anotacion).

> [!TECH]
> En el código, *causa*: `eval_runs.attribute()` y `_cause()`. Un motivo por anotación.

### Encontrado {#motivo-encontrado}

La review encontró el defecto esperado. No sale en la columna «Por qué se perdió», que solo lista lo que falló.

> [!TECH]
> Código `acierto`.

### Señuelo publicado (motivo) {#motivo-senuelo-publicado}

La review publicó este señuelo, que no debía salir.

> [!TECH]
> Código `trampa`.

### Fuera de su vista {#motivo-fuera-de-su-vista}

El defecto no se podía ver sin abrir otros ficheros, y la medida se hizo sin leer otros ficheros.

Pasa con dificultad mismo fichero, otro fichero del cambio o fuera del cambio. No es culpa del revisor: no tenía el dato delante. El detalle dice qué dificultad era.

> [!TECH]
> Código `invisible`.

### Fichero sin revisar {#motivo-fichero-sin-revisar}

El fichero del defecto se quedó fuera de la revisión: por presupuesto, por ser demasiado grande o porque su lote falló.

> [!TECH]
> Código `lote`.

### No entró en la review {#motivo-no-entro}

La persona a la que le tocaba el defecto no entró en la review: la puerta de entrada la dejó fuera.

Solo pasa en unas reviews completas; la medida de fábrica usa siempre `correctness`.

> [!TECH]
> Código `puerta`.

### No lo eligió el orquestador {#motivo-no-elegido}

La persona a la que le tocaba el defecto no estaba en el reparto que eligió el orquestador.

Solo pasa en unas reviews completas.

> [!TECH]
> Código `roster`.

### Mal situado {#motivo-mal-situado}

La review habló del defecto, pero lo situó en otro fichero o lejos de la línea correcta, y no se le cuenta.

El cotejo exige el fichero y la línea, con un margen de cinco líneas. Un hallazgo que nombra el problema pero lo sitúa en otro sitio no cuenta como encontrado.

> [!TECH]
> Código `ancla`.

### No lo vio {#motivo-no-lo-vio}

El revisor tuvo el defecto delante y no lo vio. Es el motivo que queda cuando ningún otro explica la pérdida.

Es la señal de que hay que mirar el texto del revisor o su guía. Ver la [guía de diagnosticar](guia-diagnosticar-una-anotacion).

> [!TECH]
> Código `revisor`.

### Lo refutó el verificador {#motivo-refutado}

El grafo encontró el defecto, pero el verificador dijo que era falso y la política no lo publicó.

Solo sale en una medida del grafo de producción. El detalle dice qué hallazgo era. Es la señal de que hay que mirar la guía del verificador, no la del revisor.

> [!TECH]
> Código `verificador`: el hallazgo que casa la anotación en `merged` salió `refuted` y no está entre lo que deja pasar la política (`eval_runs.attribute`, 088 AF9). El detalle es `verify: <id del hallazgo>`.

### Lo filtró la política {#motivo-filtrado-por-la-politica}

El grafo encontró el defecto, pero la política no lo publicó, sin que el verificador lo refutara.

Pasa, por ejemplo, con un hallazgo que la política descarta por su severidad o su confianza. El detalle dice qué hallazgo era.

> [!TECH]
> Código `politica`: la decisión de la política sobre ese hallazgo es no publicarlo (`PublicationMode.DROP`). El detalle es `policy: <id del hallazgo>`.

### No entró en el cupo {#motivo-fuera-del-cupo}

La política lo dejaba pasar, pero el comentario publica un número limitado de bloques y este quedó fuera.

El detalle dice qué hallazgo era. Si pasa a menudo, el cupo es pequeño para el caso o el orden pone delante otros hallazgos.

> [!TECH]
> Código `cupo`: el hallazgo pasa la política y `ranking.quota()` lo deja fuera (`PUBLISH_QUOTA`). El detalle es `publish: <id del hallazgo>`.

## Grabaciones

### Grabación {#grabacion}

Las respuestas que el modelo dio una vez en un caso, guardadas para repetirlas sin volver a llamarlo.

Un caso puede tener varias: `recorded.json` (la de fábrica), `recorded_tools.json` (con lectura de otros ficheros) y otras. En la pantalla Casos de referencia salen como etiquetas de color: verde si la huella coincide con el caso, naranja «desactualizada» si hay que regrabar, rojo «ilegible» si el fichero está roto.

### Oficial {#grabacion-oficial}

La grabación que está en el repositorio, dentro del caso. Es la que usa la prueba de regresión.

Solo cambia con un commit: desde el escritorio no se toca.

> [!TECH]
> En el código y en la API, *versionada* (`versioned`).

### Candidata {#grabacion-candidata}

Una grabación hecha desde el escritorio, guardada aparte, que aún no está en el repositorio. Su nombre empieza por `gr-`.

Sirve para probarla en una repetición antes de decidir. La medición que la usa lo dice con una etiqueta naranja y no sirve de referencia para la prueba de regresión. Para que entre en el caso hay que [hacerla oficial](#hacer-oficial). Ver la [pantalla de la candidata](pantalla-candidata).

> [!TECH]
> Tabla `eval_recordings` de Postgres (`agent_review/eval_recordings.py`). La medición que la usa guarda `recording: candidata:<id>`.

### Huella {#huella}

Una firma del caso y de lo que se pregunta al modelo. Si cambia, la grabación vieja queda desactualizada y hay que regrabar.

Evita medir el pasado: una respuesta grabada a una pregunta que ya no se hace no dice nada del sistema de hoy. «Desactualizada» y «el caso cambió desde que se grabó» quieren decir que la huella ya no coincide.

> [!TECH]
> El *fingerprint*. Del caso: nombre, diff y `scope`. De cada llamada: rol, `system`, prompt y `max_tokens` (ADR-0017).

### Llamadas {#llamadas}

Cuántas veces se preguntó al modelo al grabar.

Una candidata con muchas más o muchas menos llamadas que la oficial indica que algo cambió en cómo se parte el caso.

### Hacer oficial {#hacer-oficial}

Copiar una candidata dentro de su caso, en el repositorio, para que pase a ser la grabación oficial.

Desde el escritorio, el botón **Hacerla oficial** escribe el fichero y hace el commit de ese solo `recorded*.json` en la rama actual. No sube al remoto. Se niega si la candidata ya es oficial o si el caso cambió desde que se grabó. `make eval-promover` sigue existiendo: escribe y no hace commit. Ver la [guía de hacer oficial una candidata](guia-hacer-oficial-una-candidata).

> [!TECH]
> En el código, *promover*: `eval_jobs.promote()` comprueba la huella, escribe el `recorded*.json` y marca `promoted_at`. El commit lo hace `stack-status` (`gold_git.commit_recording`).

### Subir la rama {#subir-rama}

Publicar en el remoto los commits de la rama actual, después de ver cuáles saldrían.

El botón está en Casos de referencia. Lista todos los commits por delante del upstream, no solo el de la última grabación, y pide confirmación. Si la rama es nueva, lista los que aún no están en ninguna rama del remoto. No fuerza el push. Si la rama va por detrás o no está el agente SSH, no sube.

> [!TECH]
> `GET` y `POST /api/eval/push`. `stack-status` ejecuta `git push` con el agente SSH del host (ADR-0082).

## Acciones y piezas

### Medir {#medir}

Correr la medida de referencia sobre los casos y guardar una medición con un número comparable con la referencia.

Es el botón principal del formulario de la pantalla Casos de referencia. Mide lo que elijas en «Qué se mide»: el [grafo de producción](#configuracion-grafo) o un revisor, con la [configuración de fábrica](#configuracion-de-fabrica) más lo que marques. Ver la [guía de medir parte de los casos](guia-medir-parte-de-los-casos).

> [!TECH]
> `POST /api/eval/jobs`. El `eval-worker` corre el mismo `run_eval()` que `make eval` (ADR-0078, «El gold set se opera desde el escritorio»).

### Lanzar reviews completas {#lanzar-reviews-completas}

Pasar cada caso por la review completa del despliegue, como si fuera un PR real, y abrir una ficha por caso. Gasta tokens.

Sirve para diagnosticar: ves qué hizo cada nodo en cada caso. Su medición tiene el resultado [Diagnóstico](#resultado-diagnostico) y su número no se compara con la referencia. No publica nada ni avisa a nadie.

> [!TECH]
> En el código, *lanzamiento del gold set*: `POST /api/goldset/launch`. Cada caso se encola como una review del motor `llm` con clave `goldset/<caso>:…` (ADR-0064, «El gold set se lanza desde el escritorio como reviews»). La medición se guarda con modo `muestra`.

### Estimación de gasto {#estimacion-de-gasto}

El aviso que sale antes de lanzar algo que llama al modelo: cuántas llamadas hará, como mínimo, y en cuántos casos.

Por ejemplo: «Al menos 10 llamadas al modelo en 7 casos, y hasta 35 más del verificador». Es un mínimo: un lote que el modelo no cierra se parte en dos. Hasta que no pulsas «Gastar y lanzar», no se encola nada.

> [!TECH]
> `eval_jobs.estimate()`. La API responde `409` con la estimación si la petición gasta y no trae `confirm: true`; el diálogo repite la petición con el sí.

### Medición en marcha {#medicion-en-marcha}

La medida que pediste, mientras se hace. Pasa por En cola y En marcha, y acaba Terminada o Fallida.

Mientras corre, la pantalla dice por qué caso va. Al terminar, ofrece «Abrir la medición». Lo que queda es la medición guardada. Si el servicio se reinicia a mitad, no se repite sola.

> [!TECH]
> En el código, *trabajo de evaluación*: un `EvalJob` en la cola `reviews:evals` de Redis, que ejecuta el servicio `eval-worker` de uno en uno. Su id empieza por `ej-` y sus estados son `en cola`, `corriendo`, `hecho` y `fallido`.

### Versión del código {#version-del-codigo}

Una firma del código del sistema en el momento de medir. Dos mediciones con la misma versión midieron exactamente el mismo programa.

Sale bajo el nombre de la medición, como `sha256:2283ec36e9d`.

> [!TECH]
> En el código, `codigo`: SHA-256 de todos los `.py` de `src/agent_review` (`eval_runs.code_digest()`).

### Commit de la medición {#commit-de-la-medicion}

El commit de git del que salió la medida, si se pudo saber. Desde el escritorio suele decir «sin commit».

El servicio que mide desde el escritorio no ve el repositorio git. Para saber qué código se midió, usa la [versión del código](#version-del-codigo).

### Ficha {#ficha}

La pantalla de una review, con su recorrido nodo a nodo, sus hallazgos y su resultado.

En unas reviews completas, el botón «Abrir» de la columna «Ficha» lleva a la ficha de ese caso. En las mediciones de Medir no hay ficha: la medida no pasa por la cola de reviews.

### Medidor {#medidor}

El programa que corre la review sobre un caso y produce su informe. Es el mismo para la consola y para el escritorio.

> [!TECH]
> En el código, *harness*: `tests/eval/harness.py`. Lo carga `agent_review/eval_score.py`; no es código del grafo.

### Cotejo de hallazgos {#cotejo-de-hallazgos}

La parte que coteja cada hallazgo publicado con las anotaciones del caso: mismo fichero, línea cercana y un fragmento de texto.

Mide el defecto, no la redacción: basta con que el texto nombre el problema. Pero si el fichero o la línea no casan, no cuenta (ver [mal situado](#motivo-mal-situado)).

> [!TECH]
> En el código, *matcher*: `harness.match()`. Casa `file`, `line` con distancia de hasta 5 y los fragmentos `match` de la anotación. ADR-0025, «El matcher del gold set mide el defecto, no la redacción».

### Operador {#operador}

El rol que puede lanzar cosas desde el escritorio. Con el rol de lectura se ve todo, pero no se mide ni se lanza.

Sin el rol de operador, la pantalla Casos de referencia no enseña el formulario «Medir», las casillas para elegir casos ni **Subir la rama**, y la candidata no enseña «Usar en una repetición» ni **Hacerla oficial**. El rol sale abajo a la derecha, en la barra de estado.
