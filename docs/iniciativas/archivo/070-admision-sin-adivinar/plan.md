Última modificación: 2026-12-12 | Creado: 2026-12-12

# Plan

## Overview

Tres bloques, en el orden de la decisión 8 de la [spec](spec.md):

1. **La etiqueta.** El merge calcula `context_scope` con las líneas añadidas
   del diff de la review. No cambia ningún prompt, así que el *replay* actual
   sigue valiendo.
2. **El caso de precisión.** Un caso sintético del gold set con la forma del
   PR 107 y su grabación de referencia, hecha con la cola de hoy.
3. **El cuerpo del PR y la cola.** `scope` guarda título y descripción, la
   intención y las personas los leen, y la cola dice las dos ramas. Las dos
   cosas cambian la huella y comparten una sola regrabación, que se compara
   con la referencia del bloque 2.

## Decisiones de implementación

- **Dónde vive la función de la etiqueta.** Va en
  `src/agent_review/verification/l0.py`, junto a `is_pre_existing`. Las dos
  son hechos L0 que el código calcula y el modelo no decide. Recibe los
  `FileDiff` del diff de la review (`parse_unified_diff` sobre
  `state["diff"]`), la ruta y la línea, y devuelve `in_diff` o
  `outside_diff`. Si la ruta no está en el diff, devuelve `outside_diff`.
- **Qué hallazgos recalcula el merge.** Solo los que no son `grounded`
  (corrección del 2026-12-12 a la decisión 3). Un id que `_merge_groups` o
  `_merge_findings` devuelve en `grounded_ids` conserva su valor, así que
  tooling sigue marcando `outside_diff` el hallazgo que recolocó.
- **Los dos grafos.** El `merge` del grafo `llm` y el del motor `claude`
  llaman a la misma función, porque `_finding_labels` es común a los dos.
  La skill de `claude` no se toca: solo se ignora el valor que manda.
- **`LlmReviewer`.** `_to_finding` deja `context_scope` en `None`. El merge lo
  rellena. Lo que llegue antes del merge no lee el campo.
- **Las lentes de fábrica no se tocan.** `reviewer_prompts.py` y las
  migraciones aún piden `context_scope: outside_diff`. El valor se ignora, y
  editarlas sería otra regrabación y otra migración de diales. La cola deja
  de describir el campo en el bloque 3.
- **Dónde viajan título y cuerpo.** En `ReviewContext` (`pr_title`,
  `pr_description`), como la intención (065 D11). `ReviewContext` va en el
  estado y ya llega a cada persona, así que no hace falta otro canal. Los
  valores por defecto vacíos cubren un estado anterior a este cambio, que se
  trata como un PR sin cuerpo.
- **Una sola lectura del PR.** `_launch_facts` devuelve también título y
  descripción del `PullRequestInfo` que ya pide. Solo los usa el `scope` del
  grafo `llm`; el del motor `claude` no cambia.
- **El cuerpo se recorta.** Una descripción muy larga pasaría al prompt de
  cada persona en cada lote. Se corta con `_clip` a 8 000 caracteres, con la
  marca `[recorte]`. La spec no fija un tope; este es el de la implementación.
- **La vista de la ficha.** `web/config_api.py` ensambla con marcadores. El
  título y el cuerpo salen como `<título del PR>` y `<cuerpo del PR>`, igual
  que `<diff del lote>`.
- **El caso de precisión es sintético**
  ([ADR-0066](../../../adr/0066-gold-set-sintetico.md)). Reproduce la forma del
  107, no su código. `labels.yaml` gana un bloque `pr:` con `title` y
  `description`, que `CaseVcs.get_pull_request` devuelve. Sin ese bloque, el
  título es el nombre del caso y el cuerpo va vacío, como hoy. Si el harness
  no deja fijar el tope de lote por caso, el caso lo declara en `scope`.
- **Un ADR nuevo extiende el 0070.**
  [ADR-0070](../../../adr/0070-el-defecto-anclado-es-hallazgo.md) sigue
  aceptado. El nuevo, con el siguiente número libre, dice la segunda rama y
  lo enlaza.

## Orden y dependencias

```mermaid
flowchart LR
  C1["C1 · etiqueta"] --> C3
  C2["C2 · caso y referencia"] --> C3["C3 · cuerpo y cola"]
  I073["073 · verificador"] -.-> C3
  C2 -.-> I073
```

- C1 y C2 no dependen de nadie y pueden ir antes de la
  [073](../../073-verificador-que-lee/spec.md). C2 además le da su medida.
- C3 va después de C2. Además sigue el orden del
  [índice](../../README.md): después de la 073, que es la segunda red de la
  decisión 2.
- La referencia vale para el texto con el que se grabó. Si entre C2 y C3
  entra otro cambio de huella, como la 073, se regraba la referencia antes de
  tocar la cola. Si no, la comparación mezclaría dos cambios.
- Cada bloque cierra con sus documentos vivos en el mismo commit.

## Checkpoints

- **C1.** Un hallazgo cuya línea está en el diff de la review sale `in_diff`
  diga lo que diga el modelo; uno cuya línea no está en las añadidas sale
  `outside_diff`. Tooling no cambia. `make eval` sin `RECORD` sigue pasando.
- **C2.** El caso nuevo está en el gold set, con sus etiquetas, y se parte en
  varios lotes. Su grabación de referencia está hecha con la cola de hoy y sus
  números quedan anotados en el `todo.md`.
- **C3.** El ensamblado lleva las dos ramas, la regla de la decisión 4 y el
  cuerpo del PR, y no lleva la frase del llamador aún no leído. El *replay*
  viejo aborta. Tras `make eval RECORD=1`, `token-en-bitacora` y el defecto de
  la transferencia siguen publicados, y el informe compara el caso de
  precisión con su referencia.
- **Cierre.** Documentos vivos al día, spec `implementada` y el índice con su
  estado. `make ci` en verde.

## Riesgos

- **La grabación necesita credencial.** El caso nuevo y la regrabación
  necesitan `LLM_API_KEY`. Sin ella, C2 y C3 se quedan en su tarea de medida,
  como le pasó a la 068.
- **Un caso grande cuesta.** Varios lotes multiplican las llamadas de cada
  grabación. El caso se escribe lo justo para partirse: un tope de lote bajo
  en el caso es mejor que un diff enorme.
- **La cola obedece de más.** Es el riesgo de la spec: una frase que aparca un
  defecto que sí estaba en el mensaje. Se mira en la regrabación, antes de
  sustituir la referencia, no después. Si pasa, se corrige la frase y no se
  añade un parser.
- **Desfase de la etiqueta en el panel.** El hallazgo que sale del revisor
  lleva `context_scope` vacío hasta el merge. Lo que lo muestre antes del
  merge enseñaría «sin dato». Se comprueba en C1 que nada lo lee antes.
