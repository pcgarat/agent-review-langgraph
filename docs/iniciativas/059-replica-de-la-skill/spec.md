Última modificación: 2026-12-07 | Creado: 2026-12-07

# El grafo llm replica la skill

> **Estado:** borrador

La petición del 2026-12-07: los nodos del grafo `llm` tienen que hacer lo que
hacen los agentes de `ce-code-review`. Mismos roles, mismas instrucciones,
mismas plantillas, y el orquestador en el mismo orden. Si a un nodo le falta
una herramienta para eso, se le añade.

Hoy el motor `llm` no hace eso. Cada persona recibe una lente corta escrita en
`reviewer_prompts` y un contrato JSON propio. El markdown de
`references/personas/` solo se enseña en la ayuda, y nadie le dice al modelo
que lo abra. El motor `claude` sí corre la skill, fuera del núcleo
([ADR-0033](../../adr/0033-skill-fuera-del-nucleo.md)): el worker manda una
línea, el CLI carga `SKILL.md` y el orquestador de la skill lee los ficheros y
pega cada persona en la plantilla.

## Objetivo

Con el motor `llm`, una review recorre la espina de la skill y cada hoja
recibe el mismo texto que la skill le pegaría. El worker lee los markdown de
la imagen y los mete en el mensaje. El modelo no recibe una ruta para ir a
buscarlos.

El resultado de ese tramo entra en el grafo que ya existe: anclaje L0, merge
de código, verificador, política, pausa y corrector. El motor `claude` sigue
siendo la skill de verdad, en el runner.

## No-objetivos

- No se mueve el CLI al worker ni se interpreta `SKILL.md` como programa. El
  orden de la espina lo fijan las aristas del grafo.
- No se le da al modelo `Bash` ni permiso de escritura. La skill los usa
  porque su jaula es otra. Aquí el equivalente es una herramienta con un
  contrato, sobre el checkout de la review.
- No sale el diff de la máquina. La etapa 3d de la skill (peer en otro
  proveedor) no se replica. Si el catálogo elige `adversarial`, corre la
  persona local.
- No se sustituye el merge de [ADR-0014](../../adr/0014-criterio-de-merge-entre-personas.md)
  por la hoja que fusiona en la skill. Esa hoja puede narrar; no publica ni
  borra hallazgos.
- No entra `arch`. La skill no tiene ese rol.
- No se toca el grafo `claude`, la línea `/ce-code-review` ni la guarda que
  prohíbe el peer.
- No se reescribe una llamada que ya salió.

## Decisiones

| | Decisión | Por qué |
|---|---|---|
| D1 | El tramo nuevo va entre `scope` y `merge`, solo con `review_engine=llm`. Los nodos son `depth`, `intent`, `select`, el `reviewer` de siempre (una rama por persona elegida), `validate` y `report`. Después sigue el grafo actual. | La espina de `SKILL.md` es ese orden: puerta de profundidad, intención, selección, despacho, validador, informe. Política y corrector son de este sistema y van detrás. |
| D2 | Un dial `llm_model_orchestrator`. Lo comparten `depth`, `intent`, `select`, `validate` y `report`. Vacío u `off`: ese paso no llama al modelo y usa la reserva de D3. Cada persona sigue con `llm_model_<rol>`. | La skill tiene un orquestador y muchas hojas. Un dial por etapa obliga a configurar cinco modelos para encender el tramo. |
| D3 | Sin modelo de orquestador, `depth` queda en `full`, `select` usa la puerta de entrada que ya corre `scope`, `intent` queda vacío, y `validate` y `report` no se llaman. El resumen lo sigue escribiendo `publish`. | Se puede desplegar el ensamblado de las personas antes de encender el orquestador. Una review no se queda sin roster porque falte un dial. |
| D4 | El worker pega los ficheros. Hay un manifiesto en código: cada nodo nombra los markdown que la skill leería en esa etapa, enteros, más una cola fija nuestra. El modelo no recibe «lee `xxx.md`». | Las herramientas de lectura miran el repo de la review. El markdown de la persona está en la imagen. Pegarlo es lo que hace el orquestador de la skill con el hijo, y se puede testear. |
| D5 | La cola fija de cada nodo es corta y gana al markdown pegado cuando chocan: el JSON que hay que devolver, y la lista real de herramientas. En una persona, una frase dice que la respuesta es el artefacto y que no se escribe un fichero. | `subagent-template.md` manda escribir `{run_dir}/{reviewer}.json` y usar Bash. Copiarlo sin esa cola hace que el modelo pida herramientas que no existen y el lote se pierda. |
| D6 | El sistema de una persona es la plantilla de `references/subagent-template.md` con los huecos ya rellenos: el markdown de `references/personas/<rol>.md` en `<persona>`, el bloque de calibración, `references/diff-scope.md` en `<scope-rules>`, y `references/findings-schema.json` más el contrato de salida de la plantilla. La lente corta de `reviewer_prompts` deja de viajar. | Es el prompt del hijo, no un resumen. [ADR-0055](../../adr/0055-la-ficha-edita-la-lente.md) dejó de enviar el markdown por tamaño y porque el contrato no coincidía. El contrato de esta iniciativa es el de la skill; el tamaño cabe en las ventanas que el registro ya declara. Hace falta un ADR nuevo que lo sustituya en las personas del motor `llm`. |
| D7 | La ficha de una persona edita el markdown (`persona`), sembrado con el fichero. «Restaurar valores» vuelve a copiarlo. El tope pasa a 32 000 caracteres, el que ya tiene el documento. Vacío no se publica. `system`, `lens` e `instructions` dejan de ser lo que el modelo recibe en estas personas: el ensamblado de D6 los sustituye. Verificador, corrector y `cli` no cambian. | Es el texto que el operador esperaba ver en la ficha. Editarlo cambia la siguiente review, igual que hoy cambia la lente. |
| D8 | `select` devuelve la lista de roles. El código se queda con los que existen, tienen modelo y el catálogo permite. En `full` y en `focused` añade `correctness` si el modelo no lo nombró. Tira el resto. `previous_comments` solo puede entrar si el VCS dice que el PR tiene comentarios de review; si el puerto no los sabe leer, no entra. | El catálogo dice que `correctness` entra siempre en una review de varios agentes, y que `previous_comments` es solo de PR con hilo previo. Un roster inventado no se despacha. |
| D9 | `depth` devuelve `lite`, `focused` o `full`. `lite` despacha solo `correctness` y no llama a `intent`, `validate` ni `report`. `focused` despacha `correctness` y `adversarial`. `full` sigue a `select`. Un valor ilegible cuenta como `full`. | Es el gate de `references/modes-and-output.md` y `references/depth-paths.md`. Forzar `full` en todo PR abarata menos y no es lo que hace la skill cuando nadie pasa `depth:full`. |
| D10 | Las personas leen el workspace que ya sirve el `sandbox-runner` (clon bare en `head`, denegación, sin escritura). Herramientas: las de hoy (`read_file`, `grep`, `list_dir`, `read_diff`) más `glob`, `git_show`, `git_diff`, `git_blame` y `git_log`, todas con tope de bytes. No hay shell ni un sandbox nuevo por persona. | Una PR grande no cabe pegada en el prompt. El clon de lectura ya existe ([ADR-0018](../../adr/0018-workspace-de-lectura-en-el-runner.md)). Un `Bash` por persona abre el árbol a un modelo y duplica la jaula del motor `claude`. |
| D15 | Si el diff efectivo cabe en `llm_batch_max_chars`, cada persona lo recibe entero, numerado y pegado en el mensaje, como en la skill. Si no cabe, la review es por tramos: lo decide [060](../060-revision-por-tramos/spec.md). `git_diff` sirve el diff de un fichero desde el clon bare del `sandbox-runner`, entre el merge-base y `head`, numerado y con tope de bytes; el modelo no recibe un binario ni la credencial. Sin runner, se usa el diff que `scope` ya trajo del VCS. | La skill pasa la ruta de un diff grande y cada hijo lo lee entero. Aquí eso es el corte de stream de [ADR-0023](../../adr/0023-razonamiento-por-streaming-y-stream-de-redis.md) y la conversación que la [042](../archivo/042-revision-en-profundidad/spec.md) midió y descartó. Por debajo de un lote no hay diferencia con la skill. |
| D11 | `learnings` no entra solo porque exista `<root>/solutions/`. Antes de `select`, un paso sin modelo busca coincidencias baratas por ruta y título. El resultado viaja en el mensaje de `select`. Si no hay coincidencia ni packs declarados, el código quita el rol aunque el modelo lo haya pedido. | Es la regla del catálogo. Dejarla al modelo la convierte en «entra por si acaso». |
| D12 | `validate` y `report` reciben los hallazgos que ya fusionó el merge de código y pasó L0. Su salida se guarda en el estado y puede alimentar el resumen. Un hallazgo que solo exista en esa prosa no entra en `merged`, ni en la política, ni en el corrector. | La hoja de la skill fusiona porque el orquestador no tiene los JSON completos en estado. Aquí sí los tiene. Un segundo merge por modelo deshace [ADR-0014](../../adr/0014-criterio-de-merge-entre-personas.md) y puede tirar o inventar. |
| D13 | Los comentarios de review del PR entran por el puerto VCS, como una lectura nueva. Quien no la implemente responde «no se sabe» y D8 no admite `previous_comments`. No se inventa un hilo vacío que parezca «no hay comentarios». | El catálogo distingue «no hay comentarios» de «no miré». Hoy el puerto no los lee. |
| D14 | El manifiesto y los ficheros pegados entran en el fingerprint de la grabación de esa llamada. Cambiar un markdown de la skill cambia el fingerprint. | Si no, un replay reproduciría una review con otra plantilla y parecería la misma. |

### Manifiesto

El ensamblador concatena, en este orden, los ficheros de la columna y después
la cola fija. Las rutas cuelgan de `image/claude/skills/ce-code-review/`.

| Nodo | Ficheros pegados | La cola fija pide |
|---|---|---|
| `depth` | `references/modes-and-output.md`, `references/depth-paths.md` | `{"depth":"lite\|focused\|full","reason":"..."}` y nada más |
| `intent` | `references/intent-and-plan.md` | un resumen en un JSON `{"intent":"..."}` |
| `select` | `references/persona-catalog.md`, `references/select-and-route.md` | `{"reviewers":[{"role":"...","reason":"..."}]}`. La cola dice que el peer externo está prohibido y que `adversarial`, si toca, es la persona local |
| `reviewer` | la plantilla de `references/subagent-template.md`, el markdown del rol, `references/diff-scope.md`, `references/findings-schema.json` | el JSON de la plantilla en la respuesta; sin escribir fichero; las herramientas son las de D10 |
| `validate` | `references/finish-review.md` | veredicto sobre la lista que se le pasa, sin añadir hallazgos |
| `report` | `references/finish-review.md` | el objeto `mode:agent` a partir de esa misma lista |

`arch` no tiene fila. Verificador, corrector y `cli` tampoco: no son hojas de
esta plantilla.

### Qué ve la ficha

La ficha de cada persona de la skill muestra el markdown y se puede editar.
La ayuda del nodo sigue enseñando el recorrido, y deja de decir que el modelo
recibe la lente corta. Los ficheros del manifiesto que no son el markdown del
rol se ven en esa ayuda, de solo lectura: cambiarlos es cambiar la skill en
la imagen, no un dial.

## Diseño

```mermaid
flowchart TD
    scope --> depth
    depth -->|lite| reviewer
    depth -->|focused| reviewer
    depth -->|full| intent
    intent --> select
    select -->|Send por rol| reviewer
    reviewer --> merge
    merge --> validate
    validate --> report
    report --> verify
    verify --> policy
```

`scope` no cambia de sitio: sigue trayendo el diff, la cobertura y la puerta
de entrada. Esa puerta es la reserva de `select` cuando no hay modelo de
orquestador, y el filtro de D8 cuando sí lo hay. `dispatch` sigue siendo un
`Send` por persona que sobrevive al filtro.

El estado gana `review_depth`, `review_intent`, `skill_roster` (rol y motivo),
`skill_validation` y `skill_report`. Ninguno de esos campos lo lee la
política. `publish` puede citar `skill_report` en el resumen cuando exista.

La migración nueva (el número siguiente al implementar; hoy el último es
`0018`) no reescribe `system` ni `instructions`. En cada persona de la skill
siembra `persona` con el fichero si la clave falta o está vacía. Un documento
de antes, con `lens` y sin `persona`, sigue cargando: el ensamblado usa el
fichero hasta que se publique un `persona`.

El ADR nuevo dice tres cosas. En las personas del motor `llm`, el texto que
viaja es el de D6 y la ficha edita el markdown. [ADR-0055](../../adr/0055-la-ficha-edita-la-lente.md)
queda sustituido en ese tramo; el verificador, el corrector y `cli` siguen
como están. El grafo no ejecuta el markdown de la skill: lo pega. Esa parte
de [ADR-0033](../../adr/0033-skill-fuera-del-nucleo.md) no se toca.

## Riesgos

- Los markdown de la skill hablan de anclas, de escribir un artefacto y de
  Bash. Si la cola fija no es lo bastante explícita, el modelo mezcla los dos
  contratos y L0 tira el lote. El criterio de hecho es un test del texto
  ensamblado, no una review real.
- `lite` y `focused` revisan menos que el fan-out de hoy. Un PR que antes veía
  seguridad puede salir solo con `correctness`. El resumen tiene que decir la
  profundidad y el motivo.
- `select` por modelo puede elegir de más. D8 e D11 existen para cortarlo. Si
  se relajan, el catálogo deja de mandar.
- Pegar `diff-scope.md` y el esquema en cada persona alarga el sistema. Hay
  que medirlo contra la ventana declarada del modelo y no enviar un prompt
  que no cabe, como ya hace el adaptador.
- Un volcado nuevo de la skill cambia el prompt de todas las personas y rompe
  las grabaciones. Es lo que pide D14. Hay que aceptarlo al actualizar la
  imagen, no esconderlo.
- `previous_comments` depende de un método del VCS que no existe. Sin él, el
  rol no entra. No es un fallo de la review.
- Por encima de un lote, esta spec no replica la skill: cada persona no ve el
  diff entero. Esa diferencia es deliberada y la explica la
  [060](../060-revision-por-tramos/spec.md).
- El clon es shallow y el lado `base` es el merge-base. Si ese cálculo falla,
  `git_diff` no difféa contra la punta de destino: responde que no hay base,
  igual que hoy `ref=base`.
- Sin runner se cae al diff del VCS. Esos dos diffs no tienen por qué coincidir
  en el contexto. La cobertura tiene que decir cuál de los dos vio la persona.

## Criterios de hecho

- Para cada persona de la skill, el sistema ensamblado contiene el markdown
  del fichero, el bloque de calibración, el texto de `diff-scope.md` y el
  esquema. No contiene la lente de `reviewer_prompts`. Un test compara contra
  los ficheros del repo, sin llamar a un modelo.
- El manifiesto nombra solo ficheros que existen. Si falta uno, el arranque
  falla, no improvisa un prompt.
- Con `llm_model_orchestrator` vacío, el roster es el de la puerta de entrada
  y no hay llamada de `depth`, `intent`, `validate` ni `report`.
- Con orquestador, un `depth` ilegible acaba en `full`; un roster que omite
  `correctness` en `full` lo recupera; un rol desconocido o sin modelo no se
  despacha.
- `learnings` no entra si el paso barato no encontró coincidencias ni packs.
- `previous_comments` no entra si el VCS no sabe los comentarios o dice que no
  hay.
- Un hallazgo que aparezca solo en `skill_report` no está en `merged`.
- La ficha enseña el markdown del rol, se puede publicar un cambio y
  «Restaurar valores» vuelve al fichero.
- `glob`, `git_show`, `git_diff`, `git_blame` y `git_log` leen el `head` de la
  review, respetan la denegación y no escriben. No hay herramienta de shell.
- Un diff efectivo que cabe en `llm_batch_max_chars` llega pegado y numerado a
  cada persona. Uno que no cabe no pasa por este camino: entra en el de la
  060. Sin runner, el diff es el de `scope` y la cobertura lo dice.
- `make ci` en verde, docs incluidos.

## Preguntas abiertas

1. **Abierta.** El merge de código publica los hallazgos y la hoja de informe
   no puede añadir ni quitar (D12). Recomendación del 2026-12-07: mantenerla.
   La fusión de la skill existe porque el orquestador no tiene los JSON en
   estado y el contexto no le cabe. Aquí el estado ya los tiene, L0 ya tiró
   la cita que no está en el diff y [ADR-0014](../../adr/0014-criterio-de-merge-entre-personas.md)
   ya dice con qué clave se funden dos personas. Una hoja que vuelva a fusionar
   puede dejar fuera un P0 que el código ya ancló, o colar uno que L0 tiró, y
   la política y el corrector seguirían esa lista. La hoja sigue escribiendo
   el veredicto, la cobertura y el resumen. Falta un sí para cerrar D12.

Cerradas el 2026-12-07:

2. La profundidad la decide el modelo (D9). No se fuerza `full`.
3. El peer de otro proveedor se queda fuera. `adversarial`, si el catálogo lo
   elige, corre en local.

## Alternativas descartadas

- **Decirle a cada nodo «sigue `xxx.md`» y que lo lea.** El fichero no está en
  el checkout que `read_file` sabe abrir. Depende de que el modelo obedezca, y
  la skill tampoco lo hace con el hijo: el padre pega el texto.
- **Un solo nodo orquestador que lea `SKILL.md` y lance subagentes.** Es el
  motor `claude` otra vez, dentro del grafo, sin la jaula del runner y sin un
  contrato que un test pueda fijar. [ADR-0033](../../adr/0033-skill-fuera-del-nucleo.md)
  ya descartó parsear ese markdown.
- **Pegar el markdown de la persona encima del contrato JSON de hoy.** El
  fichero asume otro esquema (`pre_existing`, anclas que se callan, artefacto
  en disco). El parser de hoy tiraría el lote. O se cambia el contrato de la
  hoja, como D6, o no se pega el fichero.
- **Dar `Bash` y escritura para parecerse a la skill.** La procedencia, el
  glob y el diff de un fichero caben en herramientas con contrato. Escribir
  el artefacto cabe en el estado. Un shell en el motor `llm` no tiene la
  jaula del CLI.
- **Un sandbox nuevo por persona.** El workspace de lectura ya es el clon en
  `head`. Otro contenedor por revisor duplica disco y no lee nada que ese
  clon no pueda servir. El sandbox de `/verify` ejecuta recetas; no es un
  sitio para leer el diff.
- **Pasar una ruta de disco, como `full.diff`.** El hijo de la skill puede
  hacerlo porque su Read ve el directorio de la corrida. Aquí `read_file`
  solo ve objetos git. El hijo pide `git_diff` y el runner lo calcula en el
  clon bare.
- **Un binario `git` en el proceso del modelo.** El clon y el token viven en
  el runner. La herramienta es una llamada HTTP con argv cerrado (`diff`,
  `show`, `log`, `blame`), el mismo patrón que `read_file`.
- **Incluir `arch` con un fichero inventado dentro de la skill.** El siguiente
  volcado de la imagen lo borra, y no es un rol de ese catálogo.
- **Apagar el motor `claude` porque el grafo ya replica la skill.** La réplica
  es el contrato de los textos y del orden. El CLI sigue siendo la ejecución
  real de la skill, con su host y su jaula.
