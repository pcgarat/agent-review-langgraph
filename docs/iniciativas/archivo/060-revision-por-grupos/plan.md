Última modificación: 2026-12-11 | Creado: 2026-12-11

# Plan: revisión de PR grandes por grupos

## Overview

El grafo `llm` gana un dial, `llm_diff_strategy`, para revisar un diff que no
cabe en un lote ([spec](spec.md)). `entero` (fábrica) es la review de hoy. `auto`
reduce el diff, y solo si el efectivo no cabe lo parte en grupos de ficheros
que cambian juntos. Cada persona entra en los grupos donde ya tenía superficie.
La pasada `seams` mira las costuras. El motor `claude` no se toca.

B0, B1 y B2 no cambian qué se revisa. B0 sí cambia de dónde sale el diff, y
eso vale también con el dial en `entero`.

## Decisiones de implementación

- **Un decorador, no un cambio del puerto.** `DiffSource` envuelve
  `VcsPort.get_diff`. Orden: el diff de la API; si no cabe, `git diff` en el
  clon de lectura; si no hay runner, los parches de la lista de ficheros. La
  caché es por repo, PR y `head`. `scope`, el anclaje y el fix piden ese texto
  una vez. El worker no clona.
- **Qué 406 abre el clon.** Solo un 406 cuyo cuerpo dice que el diff no cabe
  (líneas o ficheros). Otro 406 sigue siendo error y no abre el clon. En
  Bitbucket no hace falta medir el límite: si las rutas del diff son un
  subconjunto propio de la lista de ficheros del PR, el diff se trata como
  cortado y se prueba la fuente siguiente. Lo que ninguna fuente da queda en
  la cobertura. Sin ninguna, el publicador del resumen escribe un comentario
  y la review termina, sin reintento.
- **`git diff` con argv cerrado.** Método nuevo de `ReadWorkspace`, al lado de
  `show`: `git diff <merge-base> <head>`, los dos sha por `require_sha`. Sin
  merge-base esa fuente no sirve. Endpoint
  `GET /workspaces/{id}/diff`.
- **La reducción es una función pura** en `diff_reduce.py`, sobre el texto del
  diff. No llama a git. Un bloque es una racha contigua de líneas añadidas o
  quitadas. Se emparejan por el texto con los espacios interiores plegados; el
  espacio al principio de la línea no se pliega. Un renombrado sin hunks sale
  del efectivo y entra en la cobertura. `scope_moved_min_lines` de fábrica: 8,
  provisional hasta RG6.
- **Mapa y grupos, también puros** (`change_map.py`, `group_diff.py`). Los
  símbolos salen de `outline_text` sobre el `head`. Una arista exige un nombre
  de al menos 4 caracteres y como mucho 30 aciertos, y solo en ficheros que ya
  están en el diff. Un test se une al código si lo importa o si el nombre casa
  (`test_foo.py`, `foo_test.py`, `foo.test.ts` con `foo.py`). El id del grupo
  es el sha256 de las rutas ordenadas, 12 hex. Una componente que pasa de
  `scope_group_max_batches` lotes se parte por directorio; el test se queda
  con su fichero. Las pequeñas del mismo directorio se juntan hasta un lote.
  Fábrica provisional: 4 lotes por grupo y 8 000 caracteres de mapa.
- **El dial se congela como el motor.** `llm_diff_strategy` entra en
  `_pinned_dials`: la foto del arranque pisa lo publicado en los tramos
  siguientes. Sección Motor, opciones en el catálogo del escritorio. Con
  `claude` el campo se enseña y el grafo no lo lee.
- **Dos caminos, un fan-out.** `entero`, o `auto` con el efectivo dentro de
  `llm_batch_max_chars`: el `dispatch` de hoy. En `entero` el diff es el de
  hoy, sin reducir. En `auto` que cabe, el diff es el efectivo y el resto de
  la review es el de la 059. Si no cabe, un `Send` por par. El nodo construye
  un `LlmReviewer` nuevo por par; no reutiliza la instancia del rol, que es
  donde hoy se guardan el diff y los tokens.
- **Quién entra.** La puerta, una vez, sobre el efectivo. Luego el filtro de
  D6. `project_standards` y `learnings` entran en cada grupo de código.
  `security` y `arch` también, y no entran en tests ni en documentación.
  `previous_comments` no entra. Sin orquestador, código y configuración van
  `full` y tests y documentación `lite`. Con `llm_model_orchestrator`, una
  llamada por grupo de código o configuración, con sus líneas; si no caben o
  el valor no se lee, el grupo queda `full`.
- **El presupuesto se reparte antes de lanzar.** En el camino por grupos el
  tope blando `2 × total / N` no se usa. Los pares salen en el orden de
  `scope` (configuración, código, tests, documentación, y dentro el de más
  churn). El peso es lotes por profundidad (`full` 3, `focused` 2, `lite` 1).
  Se asigna `llm_budget_tokens_per_pr` en ese orden hasta agotarlo. Un par con
  cuota cero no se lanza. Lo que un par no gasta no reabre uno que quedó fuera.
  El camino `entero` conserva el tope blando de hoy.
- **El cupo de `read_diff` también se reparte antes.** Sigue siendo el de la
  persona para todos sus pares (`review_tools_diff_pages_per_review`). Con los
  `Send` en paralelo no hay un contador compartido que no se pise: cada par
  recibe su parte, en el mismo orden, y no devuelve lo que no gasta.
- **Un semáforo del proceso, no de Redis.** `llm_max_concurrent_calls` (fábrica
  4) envuelve la llamada del adaptador OpenAI, contado por proveedor. Vale
  también en `entero`: cambia cuántas llamadas van a la vez, no quién revisa
  ni qué diff ve. Un solo worker no justifica un cerrojo en Redis. La deuda
  D11 de `docs/arquitectura.md` sigue abierta.
- **`seams` no pasa por la puerta.** Rol nuevo, guía en
  `src/agent_review/personas/seams.md`, dial `llm_model_seams`. Corre cuando
  hay al menos dos grupos con una arista y el dial no está vacío ni en `off`.
  Ve el mapa, las aristas y los hunks de interfaz. Sus hallazgos siguen el L0
  de los demás.
- **Incremental en Postgres, migración 21.** Clave de D10. Un par cuya clave
  está no llama al modelo; sus hallazgos se vuelven a anclar y el que no ancla
  se tira. `seams` se repite si cambió un hunk de interfaz.
- **Números que la medida puede mover.** 8 líneas, 4 lotes, 8 000 caracteres
  de mapa, 200 000 de `large_review_max_chars` y 4 llamadas a la vez son de
  fábrica para poder escribir los diales. RG6 y RG9 los sustituyen si la
  medida del PR #3 y de otros dos PR grandes dice otra cosa. El otro par de PR
  lo elige quien mida y lo anota en este plan. La fábrica de
  `llm_diff_strategy` no se mueve: sigue en `entero` aunque el *gold set*
  aguante. Publicar `auto` es aparte.

  *2026-12-11.* En este corte no hay acceso al PR #3 ni a otros dos PR grandes,
  ni a una corrida del *gold set* con proveedor. Los números de arriba se
  quedan. RG6, RG9 y RG19 siguen abiertas.

## Orden y dependencias

```mermaid
flowchart LR
  B0["B0 Fuentes del diff"] --> B1["B1 Reducción"]
  B1 --> B2["B2 Mapa y grupos"]
  B2 --> B3["B3 Pares y dial"]
  B3 --> B4["B4 Costuras"]
  B4 --> B5["B5 Incremental"]
  B5 --> B6["B6 Resumen"]
```

B0 se puede usar con la review de hoy. B1 y B2 calculan y registran; la review
no los lee hasta B3. B4 depende de los grupos de B3. B5 depende de que un par
ya tenga resultado. B6 depende de que un grupo pueda quedar fuera por
presupuesto.

Dentro de B3 el orden es el dial, el camino que no parte, los pares, el
presupuesto, el cupo, el prompt, el semáforo, el anclaje, la profundidad con
orquestador y el *gold set*.

## Checkpoints

- Tras B0: un 406 de tamaño sigue la review; otro 406 no abre el clon; sin
  fuentes hay un comentario y no hay reintento; `scope`, anclaje y fix leen
  el mismo texto.
- Tras B2: el mismo diff da el mismo efectivo y los mismos id de grupo. Ninguna
  review los usa todavía.
- Tras el camino que no parte (RG11): con la fábrica, una review es la de hoy.
- Tras los pares: un hallazgo de otro grupo no se publica; dos pares del mismo
  rol no comparten diff ni tokens; un grupo `lite` de tests solo lleva
  `correctness`.
- Tras el *gold set*: el recall no baja respecto a la review de hoy, o la
  fábrica sigue en `entero` igual. No se publica `auto` en este todo.
- Tras B4: `seams` no corre con un solo grupo o sin aristas.
- Tras B5: un segundo push que solo toca un grupo no llama al modelo en los
  demás; `seams` sí, si cambió una interfaz.
- Final: el resumen trae la tabla. Si el presupuesto corta, dice que la review
  es parcial. Por encima de `large_review_max_chars`, propone partir el PR por
  los grupos. `make ci` y `make docs-check` en verde.

## Riesgos

- **El semáforo alarga las reviews de hoy.** Con fábrica 4, nueve personas ya
  no llaman todas a la vez. El resultado no cambia. Si RG6 enseña que el
  proveedor aguanta más, se sube el número.
- **Repartir el cupo de antemano deja páginas sin usar.** Es el mismo corte
  que el presupuesto: lo no gastado no reabre un par. Un contador compartido
  entre `Send` paralelos se pisaría.
- **La medida de tres PR no representa el siguiente.** Por eso los números
  quedan provisionales y el dial nace en `entero`.
- **Dos diffs.** Lo ya dicho en la spec: una sola fuente por PR y `head`, y
  la línea que solo está en el clon va al resumen.
