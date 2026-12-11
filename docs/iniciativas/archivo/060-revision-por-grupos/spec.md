Última modificación: 2026-12-11 | Creado: 2026-12-07

# Revisión de PR grandes por grupos

> **Estado:** implementada
>
> **Implementada:** 2026-12-11. El dial, la reducción, los grupos, `seams` y
> la caché viven en `graph/build.py`, `diff_source.py`, `group_plan.py` y
> `group_review_store.py`. La PR #98 está en `main`. La fábrica sigue en
> `entero`. Las cifras 8, 4 y 8 000 se quedan: no se midieron los tres PR ni
> se corrió el *gold set*.

*(Enmienda 2026-12-11.)* El reparto se enciende con el dial
`llm_diff_strategy`. Un **grupo** es el conjunto de ficheros que se revisan
juntos. **Tramo** sigue siendo cada vez que el worker toma el job
([ADR-0045](../../../adr/0045-lo-publicado-manda-en-cada-tramo.md)).

La petición del 2026-12-07: el grafo `llm` tiene que revisar PR muy grandes,
de mucho código, sin dejar fuera lo que importa y sin pasarse del presupuesto.

Hoy cada persona admitida recorre el diff entero, en lotes de
`llm_batch_max_chars` (20 000). La skill `ce-code-review` hace lo mismo: cada
subagente recibe el diff completo, pegado o por ruta. El coste es el número de
personas por el tamaño del diff, y aquí hay límites medidos que la skill no
tiene en su motor:

- El proveedor corta un stream a los 3–4 minutos. Con razonamiento, eso fija el
  lote en 20 000 caracteres ([ADR-0023](../../../adr/0023-razonamiento-por-streaming-y-stream-de-redis.md)).
  La ventana del modelo no es lo que limita.
- El PR #3 (51 ficheros, unos 300 KB de diff) costó unos 336 000 tokens y unos
  21 minutos con el revisor de entonces. En un cambio de código con churn la
  puerta admite nueve personas: 135 llamadas y unos 3 millones de tokens, con
  un presupuesto de 2 millones (`llm_budget_tokens_per_pr`).
- Una conversación por persona que pagine el diff entero se midió y se
  descartó en [042](../042-revision-en-profundidad/spec.md): unos
  500 000 tokens de prompt por persona para 300 KB.
- GitHub no sirve el diff de un PR de más de 20 000 líneas: responde 406. El
  PR 83 murió así en `scope` el 2026-12-07, sin reintento y sin decir nada en
  el PR.
- Cada push vuelve a revisar el PR entero.
- La puerta reconoce un renombrado, pero un bloque movido o reformateado se
  revisa línea a línea como si fuera nuevo.

## Objetivo

El diff de un PR se lee entero, sea cual sea su tamaño. Si no se puede, el PR
lo dice. El dial `llm_diff_strategy` elige el reparto. En `entero`, cada persona
lee el diff de hoy. En `auto`, el código reduce el diff a lo que cambió de
verdad y, si no cabe en un lote, lo parte en grupos: cada persona revisa los
grupos donde tiene superficie. Una pasada aparte mira las costuras entre
grupos. El resumen dice, grupo a grupo, quién revisó qué y qué quedó fuera. En
el siguiente push solo se vuelve a revisar lo que cambió.

Con `auto`, por debajo de un lote no se parte: la review es la de
[059](../059-capas-del-prompt/spec.md), sobre el diff efectivo.

## No-objetivos

- Subir `llm_batch_max_chars` ni pagar el diff entero en una conversación. Lo
  mandan ADR-0023 y la 042.
- Resumir cada fichero con un modelo antes de revisarlo. Ver alternativas.
- Una cola o un worker aparte para las PR grandes. Decidido el 2026-12-07: van
  por la misma cola. La consecuencia está en riesgos.
- El motor `claude`. La skill sigue haciendo su propio reparto en el runner.
- Rechazar una PR por tamaño. Por encima del techo, la review es parcial y lo
  dice; no se niega.
- Cambiar L0, el merge de código o el verificador.

## Decisiones

| | Decisión | Por qué |
|---|---|---|
| D1 | **Reparto, con dial.** `llm_diff_strategy`, sección Motor, valores `entero` y `auto`. Fábrica: `entero`. `entero` es la review de hoy, también por encima de un lote: no hay grupos ni `seams`, y la reducción no sustituye el diff. `auto`: el diff de la review es el efectivo; si cabe en `llm_batch_max_chars`, es la de 059 sobre ese texto; si no, es por grupos. El valor se copia al empezar la review, igual que el motor, y el tramo siguiente del worker no lo relee. Con el motor `claude` no aplica. | Encenderlo es publicarlo en el panel. La fábrica deja la review de hoy hasta que el *gold set* aguante. Un diff que cabe en un lote no abre un segundo grafo. |
| D2 | **Reducción, sin modelo.** Una función pura de `scope` sobre el diff unificado. Un renombrado sin hunks es una línea («renombrado de A a B»). Un bloque de al menos `scope_moved_min_lines` líneas añadidas, igual salvo espacios interiores a un bloque borrado del mismo diff, se deja una sola vez: el cuerpo en el fichero de destino y la marca «movido de A:L a B:L». La copia borrada en el origen se reduce a esa marca. Lo que cambia dentro o en los bordes se queda. Un cambio de espacios al principio de la línea permanece. Un hunk cuyas líneas quitadas y añadidas son iguales salvo espacios que no sean de principio de línea desaparece. Todo lo reducido va a la cobertura, con su motivo. Con el dial en `auto`, desde B3, L0 ancla contra el diff efectivo. | Los refactors grandes son sobre todo movimiento y formato, y el cuerpo en el destino es lo que hay que revisar. Un dedentado en Python o YAML es el cambio. Sale del diff que `scope` ya tiene: no depende del runner y se prueba con un fichero de texto. `--color-moved` de git es salida de terminal, no un contrato. |
| D3 | **Mapa del cambio, sin modelo.** Por fichero: clase, churn y símbolos tocados (los de `outline_text` cuyo rango corta una línea añadida). Por cada símbolo cuya línea de definición cambia, un `grep` de palabra en `head` (runner o VCS, con tope de aciertos) da los ficheros cambiados que lo usan. Esas son las aristas. El mapa tiene un tope de caracteres; si no cabe, cede lo de menos riesgo y lo dice. | Es lo que la persona necesita para saber dónde está y qué toca a qué. Es código: se prueba y no varía entre corridas. Recibirlo cuesta pocos KB. |
| D4 | **Grupos.** Las componentes conexas del grafo de D3, con cada test unido al fichero que prueba (por import o por nombre). Una componente que no cabe en `scope_group_max_batches` lotes se parte por directorio, y cada test unido a un fichero se queda en el grupo de ese fichero: el corte separa código de código. Si el grupo con sus tests no cabe, los tests que no quepan se listan en el mapa de ese grupo y en la cobertura, con su diff servible por `read_diff`, y no forman un grupo `lite` propio. Las pequeñas del mismo directorio se juntan hasta un lote. El id de un grupo es el hash de sus rutas ordenadas. | Revisar juntos los ficheros que se llaman entre sí, el test con su código, conserva la mayor parte del contexto. Partir por directorio no puede deshacer esa unión. |
| D5 | **Intención y profundidad por grupo.** El orquestador de [065](../065-orquestador-de-la-skill/spec.md) (`llm_model_orchestrator`) recibe el mapa y, de cada grupo de código o configuración, las líneas añadidas y quitadas. Devuelve la intención del PR y, por grupo, `lite`, `focused` o `full`, con motivo. Un grupo de código o configuración solo baja de `full` si ha visto esas líneas y el fallo es local y ruidoso. Si no caben en la llamada, el grupo queda `full`. Un valor ilegible es `full`. Los grupos de tests y de documentación pueden ser `lite` por su clase, con orquestador y sin él. | La clase aparta la documentación. Bajar un grupo de código sin ver las líneas puede marcar como leve un permiso borrado, y en `lite` solo entra `correctness`, con menos tokens. |
| D6 | **Pares persona × grupo.** La puerta de entrada de hoy se evalúa una vez sobre el diff efectivo. Cada persona admitida entra solo en los grupos que contienen su clase de fichero o su patrón de ruta. Los umbrales de churn, maintainability a 200 líneas de código y adversarial a 50, no se recalculan dentro del grupo. `correctness` entra en todo grupo de código o configuración que el recorte de D12 no deja fuera. Un grupo `lite` de tests o documentación despacha solo `correctness`. Con orquestador, `select` elige sobre el mapa y el código filtra igual que en 062 D5. Cada par es un `Send` con su propio estado de revisor, distinto del `LlmReviewer` de ese rol: `review()` guarda el diff, las lecturas y los tokens en la instancia y los reinicia al entrar. El reparto de D7 se aplica sobre ese estado. El cupo de `read_diff` de la 042 sigue siendo uno por persona para todos sus pares. `project_standards` y `learnings`, si la puerta las admite, entran en cada grupo de código: su superficie no es una ruta del diff. `previous_comments` sigue fuera del motor `llm`. | Seguridad y arquitectura entran en la review y leen el código, no los tests ni la documentación. Dos `Send` del mismo rol no pueden escribir en el mismo revisor: hoy `review()` guarda el diff en la instancia. |
| D7 | **Presupuesto por par.** `llm_budget_tokens_per_pr` sigue siendo el techo y sustituye al tope blando de `2 × total / N`. Cuando los pares no caben, se lanzan grupos en el orden de `scope`: configuración, código, tests, documentación y, dentro de la misma clase, de mayor churn a menor. El techo se reparte según lotes y profundidad solo entre los pares así lanzados. Lo que un par no gasta no reabre un grupo que ese orden dejó fuera. | `scope` ya dice qué se revisa primero. Repartir el techo entre todos los pares a la vez arranca la documentación mientras el código se queda a medias, y con los `Send` en paralelo lo no gastado vuelve cuando el resto ya está en marcha. |
| D8 | **Revisión de un par.** El prompt va en este orden: las capas de sistema de la persona (059 D1), el mapa y la intención, y el diff numerado del grupo, en lotes. Los dos primeros bloques son iguales en todas las llamadas de esa persona. El `file` de un hallazgo tiene que ser un fichero del grupo. `read_diff` sirve páginas de otros grupos, con los cupos de la 042. El resto de herramientas son las de hoy más las de [066](../066-herramientas-de-lectura-git/spec.md). | Un prefijo estable deja que el caché del proveedor lo reutilice; `cached_tokens` ya se mide (024). Publicar sobre un grupo que el par no revisó desmiente la cobertura. |
| D9 | **Pasada de costuras.** Un rol propio, `seams`, con su documento en `src/agent_review/personas/` y su dial de modelo. Recibe el mapa, las aristas entre grupos y solo los hunks que cambian una interfaz: una definición con usos en otro grupo, un esquema, una clave de configuración o una migración. Busca lo que solo se ve entre grupos. Corre si hay al menos dos grupos con una arista entre ellos. Sus hallazgos pasan por L0 como los demás. | Es lo que se pierde al partir. Si no tiene un nodo y un nombre, nadie lo revisa. |
| D10 | **Revisión incremental.** El resultado de cada par se guarda con la clave (repo, PR, hash del diff del grupo, persona, huella del prompt, modelo). En el siguiente push solo se revisan los pares cuya clave no está. Los hallazgos guardados se vuelven a anclar con L0 contra el diff nuevo, y el que ya no ancla se tira. Si el par dejó ficheros sin leer, el JSON también guarda esos saltos y el push siguiente los restaura en la cobertura: no presenta el grupo como revisado del todo. `seams` se repite siempre que cambie un hunk de interfaz. | Una PR grande recibe muchos pushes. Un hallazgo de un grupo que no cambió sigue valiendo, salvo que cambie una interfaz que usa, y eso lo mira `seams`. Un corte de presupuesto no puede disfrazarse de review limpia. |
| D11 | **Misma cola.** Un tope de llamadas simultáneas por proveedor (`llm_max_concurrent_calls`) reparte los pares sin provocar el 429 del clúster. | Decidido el 2026-12-07. El tope protege al proveedor; no a la cola. |
| D12 | **Cobertura y techo.** El resumen lleva una tabla por grupo: profundidad, personas que lo revisaron, lotes sin revisar y lo reducido. Los grupos que se revisan salen en el orden de D7. Cuando ese techo corta, la review se publica parcial y la tabla lo dice, también por debajo de `large_review_max_chars`. Por encima de ese dial, el resumen además propone partir el PR siguiendo los grupos. | Lo que no se revisó tiene que verse en cuanto el presupuesto corta, no solo en los PR enormes. Los grupos ya son una propuesta de partición. |
| D13 | **Fuentes del diff.** `get_diff` prueba, en orden: el diff de la API del VCS; si responde que es demasiado grande, abre el workspace de lectura (`POST /workspaces`, idempotente por repo y `head`) y pide por HTTP una lectura nueva del runner, que ejecuta `git diff` entre el merge-base ya calculado y `head` en ese clon bare. El worker no clona. Si el merge-base no se resolvió, esa fuente no sirve. Sin runner, la lista de ficheros del PR (`/pulls/{n}/files` en GitHub), paginada. Lo que falte (un parche que la lista omite, un fichero más allá del tope) va a la cobertura. Es un decorador sobre `VcsPort.get_diff`: el puerto no cambia y `scope`, el anclaje y el fix leen el mismo texto, cacheado por PR y `head` (hoy la caché del adaptador de GitHub es solo por PR). Si ninguna fuente sirve, la review publica un comentario en el PR que lo explica y termina, sin reintentar. | El límite de 20 000 líneas es de GitHub y no se configura. En `scope` el workspace aún no está abierto, y el runner solo sirve fichero, búsqueda y árbol. Un PR que no se puede leer necesita que alguien lo sepa, no un `PermanentError` en el log. |

## Diseño

```mermaid
flowchart TD
    scope["scope: diff sin ruido"] --> reduce["reducción (D2)"]
    reduce --> reparto{"llm_diff_strategy"}
    reparto -->|entero| skill["revisión entera"]
    reparto -->|auto, cabe en un lote| skill
    reparto -->|auto, no cabe| mapa["mapa y grupos (D3, D4)"]
    mapa --> intent["intención y profundidad por grupo (D5)"]
    intent --> select["pares persona × grupo (D6)"]
    select -->|Send por par| rev["reviewer de un par (D8)"]
    mapa -->|dos grupos con arista| seams["costuras (D9)"]
    rev --> merge
    seams --> merge
    skill --> merge
    merge --> verify
```

El estado gana `effective_diff`, `reductions`, `change_map`, `groups`,
`group_depth` y `pairs`. `effective_diff` y `change_map` viajan en el estado
del grafo, igual que el `diff` que `scope` ya guarda. `scope_map_max_chars`
acota el mapa.

Los resultados de D10 viven en Postgres, en una tabla nueva con la clave de
D10. `docs/arquitectura.md` §5 la añade al implementar.

Diales nuevos. `llm_diff_strategy` va en Motor, con el motor de la review; el
de modelo, también. El resto, en «Presupuesto y lotes»:

| Dial | Qué acota |
|---|---|
| `llm_diff_strategy` | `entero` (fábrica) o `auto`. Ver D1. Se fija al empezar la review |
| `scope_moved_min_lines` | Líneas mínimas para que un bloque cuente como movido |
| `scope_group_max_batches` | Lotes de un grupo antes de partirlo |
| `scope_map_max_chars` | Caracteres del mapa del cambio |
| `large_review_max_chars` | Diff efectivo por encima del cual el resumen propone partir el PR. Por debajo, la review también es parcial si corta el presupuesto de D7 |
| `llm_max_concurrent_calls` | Llamadas al mismo proveedor a la vez |
| `llm_model_seams` | Modelo de la pasada de costuras; vacío u `off` no la corre |

Los números de fábrica se fijan en el plan con la medida de B1.

## Orden

0. **B0. Fuentes del diff.** D13. Va primero: sin él, un PR de más de 20 000
   líneas en GitHub no llega a `scope`. Sirve también a la revisión de hoy.
1. **B1. Reducción.** D2, sola, como función y medida: no sustituye el diff de
   la review. Se mide sobre el diff del PR #3 y dos PR grandes más: bruto,
   efectivo y qué se redujo.
2. **B2. Mapa y grupos.** D3 y D4. Se mide sobre los mismos PR: número de
   grupos, tamaño y aristas.
3. **B3. Pares.** D6–D8 y D11, con la reserva de D5: código y configuración en
   `full`, tests y documentación en `lite` por clase. No espera a la
   [065](../065-orquestador-de-la-skill/spec.md). Aquí entra el dial, de fábrica
   en `entero`: publicar `auto` hace que el diff efectivo sea el de la review,
   entra en vigor D1 y L0 ancla contra él. El tope
   `llm_max_concurrent_calls` entra aquí, con los `Send`. Bajar un grupo de
   código de `full` es el resto de D5 y sí espera a la 065: `roster` se llama
   una vez por grupo y `review_depth` sigue siendo el escalar de esa
   iniciativa.
4. **B4. Costuras.** D9.
5. **B5. Incremental.** D10.
6. **B6. Techo.** D12.

B0, B1 y B2 no llaman a un modelo. B0 cambia de dónde sale el diff, no qué se
revisa. B1 y B2 no cambian ninguna review hasta B3: la reducción y el mapa se
calculan y se registran, sin usarse.

## Riesgos

- **Dos fuentes, dos diffs.** El diff del clon y el de la API pueden no ser
  idénticos (contexto, renombrados, fin de línea). Por eso la caché de D13 fija
  una fuente por PR y `head`: `scope`, el anclaje y el fix leen el mismo texto.
  GitHub crea el comentario en línea solo si la línea pertenece a un hunk de su
  diff. Cuando el diff unificado responde 406, las líneas comentables se leen
  de los parches de `/pulls/{n}/files`. Una línea que solo aparece en el diff
  del clon se publica en el resumen.
- **Un PR que cabe ahora deja de caber en el siguiente push.** La fuente cambia
  entre pushes. La caché es por PR y por `head`, no por PR.
- **Un movimiento mal detectado esconde un cambio.** Por eso D2 deja el cuerpo
  en el destino y solo reduce la copia borrada del origen, deja los bordes y lo
  cambiado dentro, y no toca un cambio de espacios al principio de la línea. El
  test tiene que incluir un bloque movido con una línea alterada y un dedentado.
- **El `grep` por nombre trae ruido.** Un nombre corto o común une grupos que
  no se tocan. Las aristas son una pista de agrupación, no una prueba. Hace
  falta un tope de longitud del nombre y de aciertos.
- **Partir pierde contexto.** Un fallo que solo se ve juntando dos grupos sin
  arista entre ellos no lo ve nadie. `seams` solo mira lo que tiene arista.
- **La misma cola.** Una review grande ocupa el worker mientras dura. Con la
  reducción y los pares el tiempo baja, pero no se mide hasta B3. La deuda D11
  de `docs/arquitectura.md` sigue abierta.
- **El incremental puede arrastrar un hallazgo que ya no vale.** L0 tira el
  que no ancla. El que ancla pero dejó de ser verdad por un cambio en otro
  grupo solo lo caza `seams` si hay arista.
- **El caché del proveedor no está garantizado.** La rebaja de D8 depende de
  él. Sin caché, el orden del prompt no cuesta nada, pero tampoco ahorra.
- **Publicar el dial con una review en curso.** El valor se copió al arrancar.
  El tramo siguiente del worker sigue con ese valor.

## Criterios de hecho

- D13: con la API respondiendo 406 por tamaño, `scope` abre el workspace de
  lectura y pide la lectura nueva del runner. La review sigue. Si el merge-base
  no se resolvió, esa fuente no sirve. Sin runner, lee la lista de ficheros y
  la cobertura nombra los parches que faltan. Sin ninguna fuente, el PR recibe
  un comentario que lo explica y la review termina sin reintento. `scope`, el
  anclaje y el fix piden el diff una sola vez por PR y `head`. Una línea que
  solo está en el diff del clon se publica en el resumen, no como comentario
  en línea.
- D2: un renombrado sin hunks y la copia borrada de un bloque movido intacto
  salen del diff efectivo y aparecen en la cobertura con su motivo. El cuerpo
  queda en el destino, con líneas que L0 puede citar. Un dedentado permanece.
  Un bloque movido con una línea cambiada conserva esa línea. Un hunk de solo
  espacios que no cambie el principio de la línea desaparece. Con el dial en
  `auto`, desde B3, L0 ancla una cita a una línea del diff efectivo.
- B1 y B2 publican, sobre el PR #3 y dos PR grandes más, el tamaño bruto, el
  efectivo, el número de grupos y sus tamaños. El plan fija los números de
  fábrica con esas cifras.
- El mismo diff da siempre los mismos grupos, con el mismo id.
- Con `llm_diff_strategy` en `entero`, la review es la de hoy: el diff no es el
  efectivo, no hay grupos y `seams` no corre.
- Con el dial en `auto` y el diff efectivo dentro de un lote, la review es
  idéntica a la de 059 sobre ese texto.
- El dial de una review es el del arranque. Publicar otro valor no la cambia.
- Un par no publica un hallazgo cuyo `file` es de otro grupo.
- `seams` no corre con un solo grupo o sin aristas.
- En un segundo push que solo toca un grupo, solo los pares de ese grupo y
  `seams`, si hay interfaz cambiada, llaman al modelo.
- La puerta se evalúa una vez sobre el diff efectivo. Un grupo `lite` de tests
  no despacha más que `correctness`. Dos pares del mismo rol en vuelo no
  comparten el diff ni los tokens.
- El resumen trae la tabla por grupo. Cuando el presupuesto corta, dice que la
  review es parcial, también por debajo de `large_review_max_chars`. Por encima
  de ese dial, además, propone la partición.
- El eval de la 064 sobre el *gold set* no pierde recall respecto a la
  revisión de hoy. Si lo pierde, la fábrica sigue en `entero`.
- `make ci` en verde, docs incluidos.

## Preguntas abiertas

Ninguna. Las dos de la fuente del diff quedaron cerradas en el
[plan](plan.md) el 2026-12-11: un 406 abre el clon solo si el cuerpo dice que
el diff no cabe, y un diff más corto que la lista de ficheros del PR se trata
como cortado.

## Alternativas descartadas

- **Copiar el reparto de la skill.** Cada persona recibe el diff entero. Con
  los límites de ADR-0023 y el presupuesto de hoy, no cabe por encima de unos
  cientos de KB.
- **Una conversación por persona que pagina todo el diff.** Medida y
  descartada en la 042.
- **Subir el lote.** Con 30 000 caracteres el stream ya se pasaba del tope;
  con 60 000 el proveedor corta.
- **Resumir cada fichero con un modelo y revisar los resúmenes.** Cuesta una
  pasada entera antes de revisar y el resumen pierde la línea que L0 necesita.
- **Una cola o un worker para las PR grandes.** Decidido que no el
  2026-12-07. Se reabre si B3 mide reviews que bloquean la cola.
- **Rechazar las PR por tamaño.** Una PR grande también necesita review. Por
  encima del techo, revisión parcial y propuesta de partición.
- **Reutilizar `api_contract` como pasada de costuras.** No busca una migración
  que no casa con el modelo, ni un esquema ni una clave. Decidido el
  2026-12-07: rol propio `seams`.
- **Redis con TTL para los resultados de D10.** Un push días después no
  encontraría el resultado. Decidido Postgres.
- **Medir el techo de D12 en tokens estimados.** El lote ya está en caracteres.
  Decidido caracteres del diff efectivo.
- **Renombrar el tramo del worker para llamar tramo al grupo.** Tramo está en
  el glosario, en ADR-0045 y en `dial_snapshot.segments`. El concepto nuevo
  solo estaba en este borrador. *(2026-12-11.)*
- **Forzar grupos también cuando el diff cabe en un lote.** Serían dos reviews
  para el caso común. En `auto`, dentro de un lote, la review ya es la entera
  sobre el diff efectivo. *(2026-12-11.)*
- **Un interruptor fuera de los diales.** El panel ya publica diales entre
  reviews. Una variable de entorno no se cambia desde el escritorio.
  *(2026-12-11.)*
