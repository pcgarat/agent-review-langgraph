Última modificación: 2026-12-07 | Creado: 2026-12-07

# Revisión de PR grandes por tramos

> **Estado:** borrador

La petición del 2026-12-07: el grafo `llm` tiene que revisar PR muy grandes,
de mucho código, sin dejar fuera lo que importa y sin pasarse del presupuesto.

Hoy cada persona admitida recorre el diff entero, en lotes de
`llm_batch_max_chars` (20 000). La skill `ce-code-review` hace lo mismo: cada
subagente recibe el diff completo, pegado o por ruta. El coste es el número de
personas por el tamaño del diff, y aquí hay límites medidos que la skill no
tiene en su motor:

- El proveedor corta un stream a los 3–4 minutos. Con razonamiento, eso fija el
  lote en 20 000 caracteres ([ADR-0023](../../adr/0023-razonamiento-por-streaming-y-stream-de-redis.md)).
  La ventana del modelo no es lo que limita.
- El PR #3 (51 ficheros, unos 300 KB de diff) costó unos 336 000 tokens y unos
  21 minutos con el revisor de entonces. En un cambio de código con churn la
  puerta admite nueve personas: 135 llamadas y unos 3 millones de tokens, con
  un presupuesto de 2 millones (`llm_budget_tokens_per_pr`).
- Una conversación por persona que pagine el diff entero se midió y se
  descartó en [042](../archivo/042-revision-en-profundidad/spec.md): unos
  500 000 tokens de prompt por persona para 300 KB.
- GitHub no sirve el diff de un PR de más de 20 000 líneas: responde 406. El
  PR 83 murió así en `scope` el 2026-12-07, sin reintento y sin decir nada en
  el PR.
- Cada push vuelve a revisar el PR entero.
- La puerta reconoce un renombrado, pero un bloque movido o reformateado se
  revisa línea a línea como si fuera nuevo.

## Objetivo

El diff de un PR se lee entero, sea cual sea su tamaño. Si no se puede, el PR
lo dice. Por encima de un lote, una review deja de ser «cada persona lee todo». El
código reduce el diff a lo que cambió de verdad, lo parte en tramos coherentes
y cada persona revisa los tramos donde tiene superficie. Una pasada aparte
mira las costuras entre tramos. El resumen dice, tramo a tramo, quién revisó
qué y qué quedó fuera. En el siguiente push solo se vuelve a revisar lo que
cambió.

Por debajo de un lote no cambia nada: la review es la de
[059](../059-replica-de-la-skill/spec.md), con el diff entero pegado.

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
| D1 | El corte es el diff efectivo, el que queda tras D2. Si cabe en `llm_batch_max_chars`, la review es la de 059. Si no, es por tramos. | Debajo de un lote la skill y esta propuesta coinciden. Un solo número evita dos caminos que se parecen. |
| D2 | **Reducción, sin modelo.** Una función pura de `scope` sobre el diff unificado. Un renombrado sin hunks es una línea («renombrado de A a B»). Un bloque de al menos `scope_moved_min_lines` líneas añadidas, igual salvo espacios a un bloque borrado del mismo diff, es una línea («movido de A:L a B:L»). Lo que cambia dentro o en los bordes se queda. Un hunk cuyas líneas quitadas y añadidas son iguales salvo espacios desaparece. Todo lo reducido va a la cobertura, con su motivo. L0 ancla contra el diff efectivo. | Los refactors grandes son sobre todo movimiento y formato. Sale del diff que `scope` ya tiene: no depende del runner y se prueba con un fichero de texto. `--color-moved` de git es salida de terminal, no un contrato. |
| D3 | **Mapa del cambio, sin modelo.** Por fichero: clase, churn y símbolos tocados (los de `outline_text` cuyo rango corta una línea añadida). Por cada símbolo cuya línea de definición cambia, un `grep` de palabra en `head` (runner o VCS, con tope de aciertos) da los ficheros cambiados que lo usan. Esas son las aristas. El mapa tiene un tope de caracteres; si no cabe, cede lo de menos riesgo y lo dice. | Es lo que la persona necesita para saber dónde está y qué toca a qué. Es código: se prueba y no varía entre corridas. Recibirlo cuesta pocos KB. |
| D4 | **Tramos.** Las componentes conexas del grafo de D3, con cada test unido al fichero que prueba (por import o por nombre). Una componente que no cabe en `scope_slice_max_batches` lotes se parte por directorio. Las pequeñas del mismo directorio se juntan hasta un lote. El id de un tramo es el hash de sus rutas ordenadas. | Revisar juntos los ficheros que se llaman entre sí conserva la mayor parte del contexto. |
| D5 | **Intención y profundidad por tramo.** El orquestador de 059 (`llm_model_orchestrator`) recibe el mapa, no el diff. Devuelve la intención del PR y, por tramo, `lite`, `focused` o `full`, con motivo. Un valor ilegible es `full`. Sin orquestador, todo tramo de código o configuración es `full` y el de tests o documentación es `lite`. | La profundidad de la skill es por PR; aquí un PR grande mezcla autenticación y documentación. Razonar sobre el mapa cabe en una llamada corta. |
| D6 | **Pares persona × tramo.** La puerta de entrada de hoy se aplica a cada tramo. `correctness` entra en todo tramo de código o configuración que el recorte de D12 no deja fuera. Con orquestador, `select` elige sobre el mapa y el código filtra igual que en 059 D8. Cada par es un `Send`. | Seguridad no tiene por qué leer los tests ni la documentación. El coste pasa a ser la suma de cada tramo por las personas que le tocan. |
| D7 | **Presupuesto por par.** `llm_budget_tokens_per_pr` sigue siendo el techo. Se reparte por par según sus lotes y su profundidad, y sustituye al tope blando de `2 × total / N`. Lo que un par no gasta vuelve al común. | El tope blando trata igual a una persona con un tramo que a otra con seis. |
| D8 | **Revisión de un par.** El prompt va en este orden: la plantilla de la persona (059 D6), el mapa y la intención, y el diff numerado del tramo, en lotes. Los dos primeros bloques son iguales en todas las llamadas de esa persona. El `file` de un hallazgo tiene que ser un fichero del tramo. `read_diff` sirve páginas de otros tramos, con los cupos de la 042. El resto de herramientas son las de 059. | Un prefijo estable deja que el caché del proveedor lo reutilice; `cached_tokens` ya se mide (024). Publicar sobre un tramo que el par no revisó desmiente la cobertura. |
| D9 | **Pasada de costuras.** Un rol propio, `seams`, con su documento en `src/agent_review/personas/` y su dial de modelo. Recibe el mapa, las aristas entre tramos y solo los hunks que cambian una interfaz: una definición con usos en otro tramo, un esquema, una clave de configuración o una migración. Busca lo que solo se ve entre tramos. Corre si hay al menos dos tramos con una arista entre ellos. Sus hallazgos pasan por L0 como los demás. | Es lo que se pierde al partir. Si no tiene un nodo y un nombre, nadie lo revisa. |
| D10 | **Revisión incremental.** El resultado de cada par se guarda con la clave (repo, PR, hash del diff del tramo, persona, huella del prompt, modelo). En el siguiente push solo se revisan los pares cuya clave no está. Los hallazgos guardados se vuelven a anclar con L0 contra el diff nuevo, y el que ya no ancla se tira. `seams` se repite siempre que cambie un hunk de interfaz. | Una PR grande recibe muchos pushes. Un hallazgo de un tramo que no cambió sigue valiendo, salvo que cambie una interfaz que usa, y eso lo mira `seams`. |
| D11 | **Misma cola.** Un tope de llamadas simultáneas por proveedor (`llm_max_concurrent_calls`) reparte los pares sin provocar el 429 del clúster. | Decidido el 2026-12-07. El tope protege al proveedor; no a la cola. |
| D12 | **Cobertura y techo.** El resumen lleva una tabla por tramo: profundidad, personas que lo revisaron, lotes sin revisar y lo reducido. Por encima de `large_review_max_chars` de diff efectivo, se revisan tramos por riesgo hasta el presupuesto, la review se publica parcial y el resumen propone partir el PR siguiendo los tramos. | Lo que no se revisó tiene que verse. Los tramos ya son una propuesta de partición. |
| D13 | **Fuentes del diff.** `get_diff` prueba, en orden: el diff de la API del VCS; si responde que es demasiado grande, `git diff` entre el merge-base y `head` en el clon bare del `sandbox-runner`; sin runner, la lista de ficheros del PR (`/pulls/{n}/files` en GitHub), paginada. Lo que falte (un parche que la lista omite, un fichero más allá del tope) va a la cobertura. Es un decorador sobre `VcsPort.get_diff`: el puerto no cambia y `scope`, el anclaje al publicar y el fix leen el mismo texto, cacheado por PR y `head` (hoy la caché del adaptador de GitHub es solo por PR). Si ninguna fuente sirve, la review publica un comentario en el PR que lo explica y termina, sin reintentar. | El límite de 20 000 líneas es de GitHub y no se configura. El clon ya existe y ya calcula el merge-base. Un PR que no se puede leer necesita que alguien lo sepa, no un `PermanentError` en el log. |

## Diseño

```mermaid
flowchart TD
    scope["scope: diff sin ruido"] --> reduce["reducción (D2)"]
    reduce -->|cabe en un lote| skill["revisión de 059"]
    reduce -->|no cabe| mapa["mapa y tramos (D3, D4)"]
    mapa --> intent["intención y profundidad por tramo (D5)"]
    intent --> select["pares persona × tramo (D6)"]
    select -->|Send por par| rev["reviewer de un par (D8)"]
    mapa -->|dos tramos con arista| seams["costuras (D9)"]
    rev --> merge
    seams --> merge
    skill --> merge
    merge --> verify
```

El estado gana `effective_diff`, `reductions`, `change_map`, `slices`,
`slice_depth` y `pairs`. El diff efectivo y el mapa pueden ser grandes: si
pasan del tamaño que ADR-0023 dejó fuera del checkpointer, viajan como
referencia, no como blob. Esa medida es una tarea del plan.

Los resultados de D10 viven en Postgres, en una tabla nueva con la clave de
D10. `docs/arquitectura.md` §5 la añade al implementar.

Diales nuevos, todos en «Presupuesto y lotes» salvo el de modelo:

| Dial | Qué acota |
|---|---|
| `scope_moved_min_lines` | Líneas mínimas para que un bloque cuente como movido |
| `scope_slice_max_batches` | Lotes de un tramo antes de partirlo |
| `scope_map_max_chars` | Caracteres del mapa del cambio |
| `large_review_max_chars` | Diff efectivo por encima del cual la review es parcial a propósito |
| `llm_max_concurrent_calls` | Llamadas al mismo proveedor a la vez |
| `llm_model_seams` | Modelo de la pasada de costuras; vacío u `off` no la corre |

Los números de fábrica se fijan en el plan con la medida de B1.

## Orden

0. **B0. Fuentes del diff.** D13. Va primero: sin él, un PR de más de 20 000
   líneas en GitHub no llega a `scope`. Sirve también a la revisión de hoy.
1. **B1. Reducción.** D2, sola. Se mide sobre el diff del PR #3 y dos PR
   grandes más: bruto, efectivo y qué se redujo.
2. **B2. Mapa y tramos.** D3 y D4. Se mide sobre los mismos PR: número de
   tramos, tamaño y aristas.
3. **B3. Pares.** D5–D8. Necesita el orquestador de 059.
4. **B4. Costuras.** D9.
5. **B5. Incremental.** D10.
6. **B6. Concurrencia y techo.** D11 y D12.

B0, B1 y B2 no llaman a un modelo. B0 cambia de dónde sale el diff, no qué se
revisa. B1 y B2 no cambian ninguna review hasta B3: el mapa se
calcula y se registra, sin usarse.

## Riesgos

- **Dos fuentes, dos diffs.** El diff del clon y el de la API pueden no ser
  idénticos (contexto, renombrados, fin de línea). Por eso la caché de D13 fija
  una fuente por PR: `scope`, el anclaje y el fix leen el mismo texto. Un
  comentario en línea se ancla contra ese diff, y GitHub lo acepta si la línea
  existe en `head`.
- **Un PR que cabe ahora deja de caber en el siguiente push.** La fuente cambia
  entre pushes. La caché es por PR y por `head`, no por PR.
- **Un movimiento mal detectado esconde un cambio.** Por eso D2 solo reduce
  bloques iguales salvo espacios, y deja los bordes y lo cambiado dentro. El
  test tiene que incluir un bloque movido con una línea alterada.
- **El `grep` por nombre trae ruido.** Un nombre corto o común une tramos que
  no se tocan. Las aristas son una pista de agrupación, no una prueba. Hace
  falta un tope de longitud del nombre y de aciertos.
- **Partir pierde contexto.** Un fallo que solo se ve juntando dos tramos sin
  arista entre ellos no lo ve nadie. `seams` solo mira lo que tiene arista.
- **La misma cola.** Una review grande ocupa el worker mientras dura. Con la
  reducción y los pares el tiempo baja, pero no se mide hasta B3. La deuda D11
  de `docs/arquitectura.md` sigue abierta.
- **El incremental puede arrastrar un hallazgo que ya no vale.** L0 tira el
  que no ancla. El que ancla pero dejó de ser verdad por un cambio en otro
  tramo solo lo caza `seams` si hay arista.
- **El caché del proveedor no está garantizado.** La rebaja de D8 depende de
  él. Sin caché, el orden del prompt no cuesta nada, pero tampoco ahorra.

## Criterios de hecho

- D13: con la API respondiendo 406 por tamaño, `scope` lee el diff del clon y
  la review sigue. Sin runner, lee la lista de ficheros y la cobertura nombra
  los parches que faltan. Sin ninguna fuente, el PR recibe un comentario que lo
  explica y la review termina sin reintento. `scope`, el anclaje y el fix piden
  el diff una sola vez por PR y `head`.
- D2: un renombrado sin hunks, un bloque movido intacto y un hunk de solo
  espacios salen del diff efectivo y aparecen en la cobertura con su motivo.
  Un bloque movido con una línea cambiada conserva esa línea. L0 ancla una
  cita a una línea del diff efectivo.
- B1 y B2 publican, sobre el PR #3 y dos PR grandes más, el tamaño bruto, el
  efectivo, el número de tramos y sus tamaños. El plan fija los números de
  fábrica con esas cifras.
- El mismo diff da siempre los mismos tramos, con el mismo id.
- Con diff efectivo dentro de un lote, la review es idéntica a la de 059.
- Un par no publica un hallazgo cuyo `file` es de otro tramo.
- `seams` no corre con un solo tramo o sin aristas.
- En un segundo push que solo toca un tramo, solo los pares de ese tramo y
  `seams`, si hay interfaz cambiada, llaman al modelo.
- El resumen trae la tabla por tramo. Por encima del techo dice que la review
  es parcial y propone la partición.
- El eval de la 006 sobre el *gold set* no pierde recall respecto a la
  revisión de hoy. Si lo pierde, B3 no se enciende de fábrica.
- `make ci` en verde, docs incluidos.

## Preguntas abiertas

1. ¿`seams` es un rol nuevo o la persona `api_contract` con otra entrada? Un
   rol nuevo no está en la skill; `api_contract` no busca, por ejemplo, una
   migración que no casa con el modelo.
2. ¿Los resultados de D10 van a Postgres o a Redis con TTL? Postgres sobrevive
   a un reinicio; Redis ya guarda el presupuesto de la review.
3. ¿El techo de D12 se fija por caracteres de diff efectivo o por tokens
   estimados?
4. ¿Qué límite tiene `twg prs diff` en Bitbucket? No está medido. Si corta en
   silencio en vez de fallar, D13 no lo detecta: haría falta comparar con la
   lista de ficheros del PR.
5. ¿Cómo se distingue el 406 por tamaño de otro 406? Hoy el único indicio es
   el mensaje de GitHub. Si se cae al clon por cualquier 406, un error de
   cabeceras se esconde.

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
