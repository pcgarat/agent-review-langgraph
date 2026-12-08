Última modificación: 2026-12-08 | Creado: 2026-12-07

# El orquestador de la skill en el grafo llm

> **Estado:** implementada
>
> **Implementada:** 2026-12-08. El filtro vive en `orchestrator.py`, los nodos
> en `graph/build.py` y el dial en `llm_model_orchestrator`. La PR #95 está
> en `main`.

Aprobada el 2026-12-07. Las tres preguntas se cerraron según su recomendación
y pasaron a ser D13, D14 y D15.

Sale de la petición del 2026-12-07 que también originó la
[059](../059-capas-del-prompt/spec.md) y la
[066](../../066-herramientas-de-lectura-git/spec.md): el grafo `llm` recorre la
espina de `ce-code-review` en el mismo orden.

La espina de `SKILL.md` es: puerta de profundidad, intención, selección de
revisores, despacho, fusión, validación e informe. Hoy el grafo `llm` va de
`scope` (con la puerta de entrada, sin modelo) al despacho, y después a
`merge`, `verify` y la política. No decide profundidad ni escribe la
intención que cada hoja de la skill recibe.

## Objetivo

Con un modelo de orquestador configurado, una review del motor `llm` decide
su profundidad, escribe la intención del cambio y elige los revisores como
lo haría la skill. Cada paso recibe los extractos de la skill que le tocan,
ensamblados con las capas de la 059. La validación de la skill la hace el
verificador que ya existe. El informe lo sigue escribiendo `publish`.

## No-objetivos

- Un nodo `validate` aparte del verificador. Ver D9.
- El nodo `report`. El resumen lo sigue escribiendo `publish` (D10).
- La etapa 3d de la skill (peer en otro proveedor). Si se elige
  `adversarial`, corre la persona local.
- El merge de [ADR-0014](../../../adr/0014-criterio-de-merge-entre-personas.md).
  La fusión es de código.
- `arch` en el catálogo de la skill. La puerta de entrada lo sigue
  admitiendo como hoy.
- Editar las guías de los pasos en la ficha. En esta iniciativa son de solo
  lectura (D4).
- El motor `claude`, la línea `/ce-code-review` y la guarda que prohíbe el
  peer.

## Decisiones

| | Decisión | Por qué |
|---|---|---|
| D1 | **Tres pasos entre `scope` y el despacho, solo con `review_engine=llm`:** `depth`, `intent` y `select`. Después sigue el grafo de hoy. | Es el orden de `SKILL.md` hasta la etapa 4. La fusión, la validación y la política ya existen y van detrás. |
| D2 | **Un dial de modelo para los tres pasos: `llm_model_orchestrator`.** Vacío u `off`: ningún paso llama al modelo y se usa la reserva de D3. `CONTEXT.md` pasa a decir que un dial de modelo puede servir a varios roles. | La skill tiene un orquestador y muchas hojas. Un dial por paso obliga a configurar tres modelos para encender la espina. |
| D3 | **Reserva sin orquestador.** `depth` queda en `full`, `intent` vacío y `select` usa la puerta de entrada que ya corre `scope`. | Se puede desplegar la hoja de la 059 sin encender el orquestador. Una review no se queda sin revisores porque falte un dial. |
| D4 | **Cada paso es un rol con las capas de la 059.** Su guía son extractos de la skill (tabla en Diseño), de solo lectura en esta iniciativa: se ven en la vista del ensamblado y no están en el dial. Su contrato es un JSON del código. Lo que la guía dice del peer externo se quita con parches con ancla. | Son textos largos de los que depende el contrato. Editarlos es editar la skill. Si un día hacen falta editables, el mecanismo es el `guide` de la 059. |
| D5 | **`select` propone y el código decide.** El código se queda con los roles que existen, tienen modelo y el catálogo permite. En `full` y en `focused` añade `correctness` si el modelo no lo nombró. Tira el resto. `previous_comments` solo entra si el VCS dice que el PR tiene comentarios de review (D8). | El catálogo dice que `correctness` entra siempre en una review de varios agentes. Un roster inventado no se despacha. |
| D6 | **`depth` devuelve `lite`, `focused` o `full`.** `lite` despacha solo `correctness` y no llama a `intent` ni a `select`. `focused` despacha `correctness` y `adversarial`. `full` sigue a `intent` y `select`. Un valor ilegible cuenta como `full`. El resumen dice la profundidad y su motivo. | Es la puerta de `modes-and-output.md` y `depth-paths.md`. Forzar `full` en todo PR no es lo que hace la skill. |
| D7 | **`learnings` necesita una coincidencia.** Antes de `select`, un paso sin modelo busca en `<root>/solutions/` coincidencias baratas por ruta y título. El resultado viaja en el mensaje de `select`. Sin coincidencia ni packs declarados, el código quita el rol aunque el modelo lo pida. *(Enmienda 2026-12-08: el nombre del fichero casa como token entero, no como substring, y la persona recibe el cuerpo leído. Sin cuerpo, no hay coincidencia.)* | Es la regla del catálogo. Dejarla al modelo la convierte en «entra por si acaso». |
| D8 | **Los comentarios previos llegan por el puerto VCS**, como una lectura nueva. Un adaptador que no la implemente responde «no se sabe», y D5 no admite `previous_comments`. *(Enmienda 2026-12-08: el texto, salvo el que publicó este agente, va en `ReviewContext` y solo lo ve `previous_comments`. GitHub lee el inline y el cuerpo de cada review.)* | El catálogo distingue «no hay comentarios» de «no miré». Hoy el puerto no los lee. |
| D9 | **El validador de la skill es nuestro verificador.** No hay nodo `validate`. El verificador recibe, como norma común, el extracto `<protected-subject-policy>` de `references/validator-batch-template.md`. Su contrato no cambia: `confirmed`, `refuted` y `unproven` equivalen a `confirmed`, `rejected` y `unresolved`. | Dos validadores en serie pagan dos veces por la misma pregunta y pueden contradecirse con vocabularios distintos. La parte valiosa del validador de la skill es la política de temas protegidos. |
| D10 | **No hay `report`.** `publish` escribe el resumen y añade la profundidad, la intención y los revisores elegidos con su motivo. | La hoja de informe de la skill (`finish-review.md`, 44 000 caracteres) fusiona, aplica y sintetiza. Aquí la fusión es de código y la publicación ya existe. Su salida (`mode:agent`) no la consume nadie. |
| D11 | **La intención viaja a las personas** en la capa de contexto de la 059 (`Intent:` de `<review-context>`). | Es lo que la hoja de la skill espera. La plantilla pide comparar el código con la intención. |
| D12 | **El estado gana `review_depth`, `review_intent` y `skill_roster`** (rol y motivo). La política no los lee. | Son datos de la review, no reglas. |
| D13 | **La puerta de entrada manda sobre `lite` en `security`.** Si `security` está en `admitted_personas`, entra aunque `depth` diga `lite` o `focused`. *(Enmienda 2026-12-07, al planificar: la puerta lo admite siempre que el diff tenga un fichero, `ALWAYS_ON` en `gate.py`. No hay una lista de rutas sensibles para ese rol.)* | Es la única desviación de la skill, y protege lo que más cuesta perder. |
| D14 | **`requires_verification` decide la selección del verificador.** Un hallazgo con `requires_verification: true` entra en los candidatos aunque su severidad quede fuera del umbral. `verifier_max_findings` sigue cortando, y el resumen nombra los que el tope dejó fuera. *(Enmienda 2026-12-07, al planificar: sin el tope, una persona que marque todos los hallazgos dispara el verificador sin techo.)* El valor viaja en el estado, junto a `finding_readings`, y no en `Finding`, que tiene esquema espejo en `contracts/`. *(Enmienda 2026-12-08: el contrato que ve la persona dice que true pide esa segunda pasada, no un test del arreglo. La frase de la skill que decía lo contrario se sustituye.)* | La persona sabe mejor que nadie qué hallazgo necesita una segunda mirada. Meterlo en `Finding` cambia un contrato versionado. |
| D15 | **Refutar un tema protegido exige una cita.** Un `refuted` sobre un hallazgo con `protected_subject` y sin una cita `file:line` en `verification_evidence` pasa a `unproven`. Lo comprueba el código. *(Enmienda 2026-12-08: la cita es un `path:line` al inicio de una evidencia, con texto detrás, el mismo parser que el verificador. Una coordenada sola o un `nota:1` suelto no refuta.)* | Es la regla del validador de la skill: un rechazo sin pruebas de un tema protegido no es un rechazo. |

## Diseño

```mermaid
flowchart TD
    scope --> depth
    depth -->|lite| dispatch
    depth -->|focused| dispatch
    depth -->|full| intent
    intent --> learnings["coincidencias de learnings (sin modelo)"]
    learnings --> select
    select --> dispatch
    dispatch -->|Send por rol| reviewer
    reviewer --> merge
    merge --> verify["verify (con la política de temas protegidos)"]
    verify --> policy
```

### Guía de cada paso

Las rutas cuelgan de `references/` en la imagen (059 D11).

| Paso | Extractos | Contrato |
|---|---|---|
| `depth` | `modes-and-output.md` § «Review depth»; `depth-paths.md` entero | `{"depth":"lite\|focused\|full","reason":"..."}` |
| `intent` | `intent-and-plan.md` § «Stage 2: Intent discovery» y § «Stage 2c: Keep grounding review-specific» | `{"intent":"..."}`, de dos o tres líneas |
| `select` | `persona-catalog.md` entero; `select-and-route.md` § «Reviewers», «Review Scope», «Language-Aware Conditionals», «Stage 3: Select reviewers» y «Stage 3b» | `{"reviewers":[{"role":"...","reason":"..."}]}` |
| `verifier` (norma común) | `validator-batch-template.md` § `<protected-subject-policy>` | El de hoy |

No entran §«Stage 3c» ni §«Stage 3d» de `select-and-route.md`: son la ruta
del peer. La línea de `adversarial` en §«Reviewers» habla del peer; un
parche la cambia por «corre la persona local». El catálogo y §«Stage 3»
repiten esa orden: los mismos parches, comprobados por el manifiesto, las
quitan también (enmienda 2026-12-08: un solo tramo dejaba «cross-model» en
el ensamblado).

## Riesgos

- **`lite` y `focused` revisan menos que el reparto de hoy.** D13 conserva
  `security` cuando la puerta lo admite, pero `testing`, `performance` o
  `reliability` pueden quedarse fuera. El resumen tiene que decir la
  profundidad y el motivo.
- **`select` puede elegir de más.** D5 y D7 existen para cortarlo.
- **`previous_comments` depende de una lectura del VCS.** Sin ella, o si lo
  único publicado es de este agente, el rol no entra. No es un fallo de la review.
- **El verificador recibe más texto.** El extracto ronda los 4 500
  caracteres en el sistema de cada hallazgo que verifica, y cambia el
  fingerprint de todas sus grabaciones.
- **La 060 no espera a esta iniciativa para los pares.** *(Enmienda
  2026-12-08.)* Sin orquestador, código y configuración quedan en `full` y los
  tramos de tests y de documentación en `lite` por clase. Esta iniciativa hace
  falta cuando un tramo de código baja de `full` después de ver sus líneas.
  `roster` sigue recibiendo una profundidad; la 060 lo llama una vez por tramo.

## Criterios de hecho

- Con `llm_model_orchestrator` vacío, el roster es el de la puerta de
  entrada y no hay llamada de `depth`, `intent` ni `select`.
- Con orquestador, un `depth` ilegible acaba en `full`; un roster que omite
  `correctness` en `full` lo recupera; un rol desconocido o sin modelo no se
  despacha.
- `learnings` no entra si el paso sin modelo no encontró coincidencias con
  cuerpo leído, ni packs. El nombre casa como token entero.
- `previous_comments` no entra si el VCS no sabe los comentarios, dice que
  no hay, o solo están los de este agente. La persona recibe el texto ajeno.
- El ensamblado de `select` no contiene §«Stage 3d» ni ninguna frase que pida
  un peer externo.
- El sistema del verificador contiene la política de temas protegidos, y su
  contrato y su parser no cambian.
- Con `depth=lite` y `security` admitida por la puerta, se despachan
  `correctness` y `security`.
- Un hallazgo con `requires_verification: true` entra en los candidatos del
  verificador aunque su severidad quede fuera del umbral. Si el tope
  `verifier_max_findings` lo deja fuera, el resumen lo dice. `Finding` y su
  esquema espejo no cambian.
- Un `refuted` sobre un tema protegido sin una cita `path:line` con texto
  citado queda en `unproven`. Una coordenada sola no basta.
- Cada persona recibe la intención en su capa de contexto.
- El resumen dice la profundidad, su motivo y los revisores elegidos.
- `CONTEXT.md` (rol y dial de modelo compartido), `docs/arquitectura.md`
  §3–4 (nodos y estado) y `docs/operacion.md` §2 (dial) al día. `make ci` en
  verde.

## Preguntas abiertas

Ninguna. Las tres del borrador se cerraron el 2026-12-07 y son D13, D14 y D15.

## Alternativas descartadas

- **Un nodo `validate` con `finish-review.md`.** Ese fichero es la hoja de
  fusión, aplicación y síntesis, no el validador. El validador de la skill
  usa `validator-batch-template.md`, y lo cubre D9.
- **Un nodo `validate` con `validator-batch-template.md`, además del
  verificador.** Dos validadores en serie, con coste doble y veredictos que
  pueden chocar.
- **Un solo nodo orquestador que lea `SKILL.md` y lance subagentes.** Es el
  motor `claude` otra vez, dentro del grafo y sin la jaula del runner.
  [ADR-0033](../../../adr/0033-skill-fuera-del-nucleo.md) ya descartó
  interpretar ese markdown.
- **Un dial de modelo por paso.** Tres modelos que configurar para encender
  la espina.
- **Guías editables desde el principio.** Son unos 30 000 caracteres (10 000
  de `depth`, 2 000 de `intent`, 18 000 de `select`) de los que
  dependen los contratos de los pasos. Editar eso es mantener una variante
  de la skill.
