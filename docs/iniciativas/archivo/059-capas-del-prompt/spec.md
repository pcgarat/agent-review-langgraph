Última modificación: 2026-12-08 | Creado: 2026-12-07

# Capas del prompt y hoja de persona de la skill

> **Estado:** implementada
>
> **Implementada:** 2026-12-08. La hoja vive en `prompt_assembly.py` y la guía
> en el dial `node_prompts`. La ficha y la vista están en el escritorio. Los
> cinco casos del gold set tienen `recorded.json`. La PR #93 está en `main`.

Aprobada el 2026-12-07, con las preguntas cerradas según su recomendación. El
mismo día, al planificar, se enmendaron D5, D11, los parches y el mapeo: lo que
decía la spec no casaba con el código. Cada enmienda lleva la fecha.

La petición del 2026-12-07: los nodos del grafo `llm` tienen que hacer lo que
hacen los agentes de `ce-code-review`. Mismos roles, mismas instrucciones,
mismas plantillas y el orquestador en el mismo orden. Si a un nodo le falta
una herramienta para eso, se le añade.

El 2026-12-07 la petición se partió en tres iniciativas:

| Iniciativa | Qué cubre |
|---|---|
| Esta (059) | Qué texto recibe cada rol, en qué capa, de quién es y quién lo edita. Cada persona recibe la hoja que la skill le pegaría. |
| [066](../../066-herramientas-de-lectura-git/spec.md) | Las herramientas de lectura que la hoja da por supuestas: `glob`, `git_show`, `git_diff`, `git_blame` y `git_log`. |
| [065](../../065-orquestador-de-la-skill/spec.md) | La espina del orquestador: `depth`, `intent` y `select`. El validador de la skill se cubre con nuestro `verifier`. |

## El problema de hoy

El texto que recibe un rol tiene cinco nombres, y cada uno significa cosas
distintas según el rol:

- `node_prompts` se llama «instrucciones por nodo», pero va por rol, y un rol
  no es un nodo (`CONTEXT.md`).
- `system` es la identidad del rol más «respondes SOLO con JSON». En las
  personas repite la identidad que ya da la lente.
- `instructions` es el contrato JSON en una persona; contrato y formato de
  herramientas en el verificador, y la línea de comando en `cli`.
- `lens` es el enfoque que viaja, y solo existe en las personas
  ([ADR-0055](../../../adr/0055-la-ficha-edita-la-lente.md)).
- `persona` es, en el verificador, el corrector y `cli`, un documento que el
  modelo no recibe ([ADR-0050](../../../adr/0050-la-ficha-edita-la-persona.md)).

Cada persona recibe una lente corta de `reviewer_prompts`. El markdown de
`references/personas/` solo se enseña en la ayuda. La plantilla con la que la
skill monta cada hoja (`references/subagent-template.md`) no viaja.

La primera versión de esta spec proponía pegar la plantilla entera y añadir
detrás una «cola fija» que ganara en caso de choque. Al medirla salieron tres
problemas:

- De los 23 713 caracteres del bloque de la plantilla, 22 581 son
  `<output-contract>`: el contrato de salida de la skill. La cola tendría que
  contradecir casi todo, incluida la orden de no devolver `why_it_matters` en
  la respuesta. Un test del texto ensamblado no detecta que el modelo obedezca
  la frase equivocada.
- El esquema de la skill no es el nuestro. No pide `failure_scenario` ni
  `context_scope`, y trae `pre_existing`, `requires_verification`,
  `residual_risks` y `testing_gaps`.
- El sistema de una persona pasa de unos 3 000 caracteres a entre 40 000 y
  55 000. Con un lote de 20 000, la llamada llega a 60 000–75 000, la zona en
  la que la 021 midió cortes del proveedor (comentario de
  `llm_batch_max_chars` en `settings.py`).

## Objetivo

Todo texto que recibe un modelo con el motor `llm` está en una **capa del
prompt** con nombre, dueño y canal. Lo que edita la ficha viaja; lo que no
viaja no se edita: se ve.

Cada persona recibe lo que la skill le pegaría a su hoja: el markdown de la
persona, la calibración, las reglas de alcance, el esquema y las reglas de
salida, sin frases que contradigan nuestro contrato. El parser acepta el
esquema de la skill más `failure_scenario`.

## No-objetivos

- El orquestador (`depth`, `intent`, `select`) y el validador. Van en
  [065](../../065-orquestador-de-la-skill/spec.md). Aquí la intención y la
  metadata del PR viajan vacías o con lo que ya hay.
- Herramientas nuevas. Van en [066](../../066-herramientas-de-lectura-git/spec.md).
  Esta hoja anuncia las herramientas que el rol tenga ese día.
- PR más grandes que un lote: [060](../../060-revision-por-tramos/spec.md).
- Cambiar el texto que reciben el verificador, el corrector y `cli`. Solo
  cambia lo que enseña su ficha (D9).
- El motor `claude`. Sigue corriendo la skill de verdad en el runner.
- El merge, L0 y la política. Reciben los mismos `Finding`.
- `Bash`, escritura o un artefacto en disco.

## Vocabulario

Entra en `CONTEXT.md` al implementar:

| Término | Qué es |
|---|---|
| **Capa del prompt** | Una sección del texto que recibe un modelo, con nombre, dueño (dial, skill o código) y canal (sistema o usuario). |
| **Guía del rol** | El texto que dice qué cazar y qué callar. En una persona, su markdown. Es la única capa que edita la ficha de una persona. |
| **Normas comunes** | Lo que todas las personas reciben igual: la calibración y las reglas de alcance del diff. |
| **Contrato de salida** | El esquema, la rúbrica de confianza y las reglas de la respuesta. Lo lee el parser, así que es del código. |
| **Extracto** | Una sección de un fichero de la skill, delimitada por una etiqueta (`<calibration>`) o un encabezado. |
| **Parche con ancla** | La sustitución de una frase exacta de un fichero de la skill. El arranque comprueba que la frase está. |
| **Vista del ensamblado** | Lo que la ficha enseña: cada capa con su dueño, su canal y su tamaño. |

## Decisiones

| | Decisión | Por qué |
|---|---|---|
| D1 | **Seis capas, en este orden.** En el mensaje de sistema van la guía, las normas comunes, el contrato de salida y el protocolo de herramientas con las guardas. En el de usuario, el contexto de la review y después el material de la llamada. Ver la tabla de Diseño. | Lo estable va delante y en el sistema: el caché del proveedor reutiliza el prefijo, como pide la [060](../../060-revision-por-tramos/spec.md) D8. Hoy el contrato va en el mensaje de usuario, detrás de nada estable. |
| D2 | **Un ensamblador.** Una función devuelve la lista de capas (`PromptSection`) de un rol para una llamada. El worker las concatena. La vista del ensamblado, los tests y la comprobación de la ventana usan esa misma lista. | Si la ficha enseña una copia del prompt, la copia se desvía, como pasó entre ADR-0050 y ADR-0055. Con secciones con nombre se puede medir cada capa. |
| D3 | **Un manifiesto de datos.** Por rol, cada capa dice de dónde sale: una clave del dial, un fichero entero, un extracto o una constante del código. Al arrancar se comprueba que cada fichero existe, que cada extracto encuentra su etiqueta o su encabezado y que cada parche encuentra su frase. Si algo falla, el worker no arranca. | Un volcado nuevo de la skill que mueve una sección no puede convertirse en un prompt improvisado. Falla en el despliegue, no en una review. |
| D4 | **Los choques se quitan con parches con ancla, no con precedencia.** Cada parche es (fichero, frase exacta, sustituto) y la frase tiene que aparecer exactamente una vez. La lista inicial está en Diseño. Lo que la skill no dice y nosotros necesitamos (idioma, `failure_scenario`, numeración del diff, `context_scope`) va en una cola del código que añade y nunca contradice. `Run ID` viaja vacío: la propia plantilla dice que entonces no se escribe el artefacto. | El modelo no recibe dos órdenes contrarias. La rúbrica de confianza, el «quote-the-line gate», el catálogo de falsos positivos y las reglas de `suggested_fix` llegan tal cual, que es lo que vale de la plantilla. |
| D5 | **El contrato es el esquema de la skill más `failure_scenario`.** La persona devuelve en la respuesta el objeto completo de `findings-schema.json`, con `why_it_matters` y `evidence`. La cola pide `failure_scenario` en P0, P1 y P2, y un P0–P2 sin él se descarta como hoy, sin la reserva de `why_it_matters` que usa el motor `claude`. *(Enmienda 2026-12-07: el mapeo sigue siendo el de `LlmReviewer`, no `_map_finding` de `adapters/agent_mode.py`. El de `LlmReviewer` ya lee los campos del esquema de la skill, aplica L0, filtra la evidencia por lo que la persona leyó y deja que L0 decida `pre_existing` (008). `_map_finding` no hace nada de eso. El descarte de un P0–P2 sin `failure_scenario` ya lo hace el invariante 007 I1 de `Finding`.)* Tabla en Diseño. | La guía de la persona habla en el esquema de la skill (anclas, `pre_existing`). Nuestra regla de descarte es la defensa contra un P1 sin camino de fallo. |
| D6 | **Idioma.** La cola pide `title`, `why_it_matters`, `failure_scenario` y `suggested_fix` en español. Los valores de los enumerados se quedan como están. | Los ficheros de la skill están en inglés. Sin esta línea, los comentarios del PR pueden salir en inglés. |
| D7 | **La ficha de una persona edita solo la guía.** La clave del dial es `guide`, con un tope de 32 000 caracteres. Desaparecen `system`, `lens` e `instructions`. La fábrica es el fichero de la skill, y para `arch`, `src/agent_review/personas/arch.md`, escrito a partir de su lente de hoy. «Restaurar valores» copia el fichero. Una guía vacía no se publica. | Un campo que no viaja no se enseña como editable. Con `arch` dentro, las diecisiete personas tienen la misma forma. `guide` evita que `persona` signifique dos cosas. |
| D8 | **La migración no pierde lo editado en silencio.** Siembra `guide` con el fichero. Si `system`, `lens` o `instructions` de una persona no son los de fábrica, lo registra con el rol y el campo. El documento anterior queda en el historial del dial. Un documento antiguo restaurado del historial se convierte con la misma regla. | Desde la 048 un operador puede haber afinado una lente. Desde aquí deja de viajar, y tiene que saberlo. |
| D9 | **Verificador, corrector y `cli`.** Su `system` y sus `instructions` siguen editables y siguen viajando. Su documento `persona` sale del dial y pasa a la ayuda del nodo, de solo lectura. | Es la misma regla de D7: lo que la ficha edita, viaja. Su prompt no cambia. |
| D10 | **La vista del ensamblado.** La ficha enseña las capas de D2 en orden, cada una con dueño, canal y tamaño en caracteres. Solo la guía es editable. El contexto y el material aparecen como marcadores (`<diff del lote>`). | El operador ve lo que recibe el modelo sin leer código, y ve qué capa pesa. |
| D11 | **La imagen del worker lleva `references/` entera.** Se copia a `/app/ce-code-review/references` en lugar de solo `personas/` en `/app/ce-personas`. *(Enmienda 2026-12-07: son las dos copias del `Dockerfile`, la de la etapa `escritorio-build` y la de la etapa `app`. Esta última la usan el worker y `web`, que monta la vista del ensamblado con la misma función.)* | Hacen falta la plantilla, `diff-scope.md` y el esquema, y la 065 usará más ficheros. Copiar a trozos obliga a tocar el `Dockerfile` en cada iniciativa. |
| D12 | **Se mide en la rama antes de mergear.** Sobre el *gold set* de la 006 y las grabaciones existentes: tamaño de cada capa, tokens de prompt, `cached_tokens`, cortes de stream, hallazgos descartados por contrato y por L0, y recall. *(Enmienda 2026-12-08: el corpus es el de la [064](../064-gold-set-sintetico/spec.md). El del PR #3 ya no está y no hay grabación que reutilizar.)* | El riesgo de esta iniciativa es de comportamiento del modelo. Un test de texto no lo cubre. Sin un dial que mantenga dos formas vivas, la medida va antes del merge. |

## Diseño

### Las capas de una persona

| Capa | Qué lleva | Sale de | Editable | Canal |
|---|---|---|---|---|
| Guía | El markdown de la persona, dentro de `<persona>` | Dial `guide`; la fábrica es el fichero | Sí | Sistema |
| Normas comunes | La primera línea de la plantilla, el extracto `<calibration>` y `references/diff-scope.md` en `<scope-rules>` | Skill | No | Sistema |
| Contrato | El extracto `<output-contract>` con los parches de D4, `{schema}` con `findings-schema.json`, y la cola | Skill y código | No | Sistema |
| Protocolo y guardas | El protocolo del bucle de herramientas y la regla de que lo servido es dato | Código | No | Sistema, al final |
| Contexto de la review | `<pr-context>` y `<review-context>`: repo, número y enlace del PR, intención, lista de ficheros y `Run ID` vacío; detrás, el `CONTEXT` de L1. *(Enmienda 2026-12-07: el título y el cuerpo del PR no se leen hoy del VCS y no entran.)* | Código, por review | No | Usuario, primero |
| Material de la llamada | El diff numerado del lote y el cuaderno | Código, por llamada | No | Usuario, al final |

```mermaid
flowchart LR
    dial["dial node_prompts: guide"] --> guia[Guía]
    skill["references/ de la imagen"] --> normas[Normas comunes]
    skill --> contrato[Contrato]
    codigo["código: parches y cola"] --> contrato
    codigo --> proto[Protocolo y guardas]
    estado["estado de la review"] --> ctx[Contexto]
    lote["lote"] --> mat[Material]
    guia & normas & contrato & proto --> sys["mensaje de sistema"]
    ctx & mat --> usr["mensaje de usuario"]
```

El ensamblador devuelve una lista ordenada:

```python
@dataclass(frozen=True)
class PromptSection:
    name: str                                    # guia, normas, contrato, protocolo, contexto, material
    owner: Literal["dial", "skill", "codigo"]
    channel: Literal["system", "user"]
    text: str
```

### Parches iniciales sobre `subagent-template.md`

*(Enmienda 2026-12-07: la primera tabla tenía un parche aparte para «The
orchestrator waits on the artifact…», que está dentro del párrafo del
presupuesto, así que no se habría encontrado. Le faltaban la regla de que la
evidencia solo es obligatoria en el artefacto y el aviso de que el diff puede
ser una ruta de fichero. Quedan seis tramos.)*

| Tramo de la plantilla | Qué hace el parche |
|---|---|
| A1. El anuncio de «up to two outputs» y el punto 1 (el artefacto en `{run_dir}`) | Se quita |
| A2. El punto 2 («compact return») y los dos párrafos que explican el retorno compacto | Pide el objeto completo del esquema en la respuesta, con `reviewer`, `residual_risks` y `testing_gaps` en la raíz |
| A3. El presupuesto de 20 minutos y 40 llamadas, que acaba en «write it before you return» | Los topes reales del bucle, o «no tienes herramientas» si el rol no las usa |
| A4. «You are operationally read-only…» hasta los comandos `git` / `gh` | Solo lectura, con las herramientas anunciadas |
| A5. «Every finding in the full artifact file MUST…» | La evidencia es obligatoria en todo hallazgo |
| A6. El paréntesis que dice que el diff puede ser una ruta de fichero | El diff de arriba es el lote, numerado |

El plan fija el tramo literal y el sustituto de cada uno. Un parche que no
encuentra su tramo exactamente una vez hace fallar el arranque (D3).

### Mapeo del esquema de la skill a `Finding`

| Campo de la skill | Qué hace el mapeo de `LlmReviewer` |
|---|---|
| `title`, `severity`, `file`, `line`, `why_it_matters`, `autofix_class`, `owner`, `confidence`, `evidence`, `suggested_fix`, `protected_subject` | Igual que hoy. `cite_text` ya quita el prefijo `file:line` de la primera evidencia antes de L0. |
| `pre_existing` | Se ignora: lo decide L0, como hoy en los dos motores (008). *(Enmienda 2026-12-07.)* |
| `requires_verification` | Se ignora en esta iniciativa. Lo lee la [065](../../065-orquestador-de-la-skill/spec.md) D14. *(Enmienda 2026-12-07.)* |
| `residual_risks`, `testing_gaps` | Se guardan por persona en el `ReviewerResult` y el resumen los lista en su cobertura. No son hallazgos. |
| `confidence` 50 en P1–P3 | Se publica en el resumen, no en línea (pregunta 1, cerrada). |
| `validation_status`, `validation_reason`, `reviewer` | Se ignoran si la persona los manda. Los pone el código. |
| `failure_scenario` (de la cola) | Obligatorio en P0–P2. Sin él, descarte por contrato. |
| `context_scope` (de la cola) | Opcional. Sin él no hay etiqueta «fuera del diff». |

### ADR

Un ADR nuevo recoge D1, D2, D4, D7 y D9. Sustituye a
[ADR-0055](../../../adr/0055-la-ficha-edita-la-lente.md) y a lo que queda vigente
de [ADR-0050](../../../adr/0050-la-ficha-edita-la-persona.md).
[ADR-0047](../../../adr/0047-instrucciones-por-nodo.md) sigue: el sistema y el
prompt de cada rol se publican desde el panel; lo que cambia es qué capas son
del dial. El grafo no ejecuta el markdown de la skill: lo pega. Esa parte de
[ADR-0033](../../../adr/0033-skill-fuera-del-nucleo.md) no se toca.

## Riesgos

- **Tamaño y cortes de stream.** El sistema pasa a 40 000–55 000 caracteres.
  El lote se fijó en 20 000 caracteres de diff midiendo el stream con un
  sistema de unos 3 000. Si D12 mide cortes, se baja `llm_batch_max_chars`
  (pregunta 4); solo lo usan las personas. El bucle de herramientas reenvía
  el sistema en cada turno: sin caché del proveedor, el coste se multiplica
  por los turnos.
- **Un volcado de la skill rompe el arranque.** Es deliberado (D3), pero
  actualizar la imagen pasa a exigir revisar los parches.
- **La guía editada puede contradecir el contrato.** Un operador puede
  escribir «devuelve una lista en prosa». Los parches solo cubren los
  ficheros de la skill. La vista del ensamblado lo hace visible; no lo impide.
- **Todas las grabaciones de personas cambian de fingerprint.** El fingerprint
  ya cubre el sistema y el prompt
  ([ADR-0017](../../../adr/0017-replay-determinista-con-fingerprint.md)). Hay
  que regrabar al aceptar esta iniciativa.
- **La regla de `failure_scenario` diverge del motor `claude`.** Allí,
  `why_it_matters` lo sustituye. Si D12 mide muchos descartes, hay que
  decidir si se alinean (pregunta 2).
- **Las lentes afinadas dejan de viajar.** D8 lo registra, pero el operador
  tiene que trasladarlas a la guía a mano.

## Criterios de hecho

- Para cada persona, el sistema ensamblado contiene, en orden, la guía, la
  calibración, el texto de `diff-scope.md`, el contrato con el esquema y la
  cola, y el protocolo cuando el rol usa el bucle. No contiene ninguna frase
  ancla de los parches. Un test lo compara con los ficheros del repo.
- El arranque falla si falta un fichero, una etiqueta o la frase de un
  parche, o si la frase aparece más de una vez.
- La vista del ensamblado y el worker producen las mismas secciones para el
  mismo rol: un test usa la misma función.
- Un P0–P2 sin `failure_scenario` se descarta por contrato. Un hallazgo con
  el esquema de la skill y `failure_scenario` llega a `Finding`, con la línea
  y `pre_existing` que decide L0. *(Enmienda 2026-12-07: antes decía «los
  mismos valores que `adapt_agent_mode`»; ver D5.)*
- `residual_risks` y `testing_gaps` de una persona salen en la cobertura del
  resumen y no son hallazgos.
- Un hallazgo de ancla 50 en P1–P3 se publica en el resumen y no en línea. Uno
  de ancla 50 en P0 sigue en línea.
- Una persona solo tiene `guide` en el dial. Publicar `system`, `lens`,
  `instructions` o `persona` en una persona responde `400`. «Restaurar
  valores» vuelve al fichero.
- La migración registra cada persona con `system`, `lens` o `instructions`
  distintos de fábrica.
- El verificador, el corrector y `cli` reciben el mismo prompt que antes de
  esta iniciativa, y su ficha ya no tiene `persona`.
- Cambiar un fichero de `references/` cambia el fingerprint de las llamadas
  que lo usan.
- D12 publicado en el plan. El recall del *gold set* no baja y los descartes
  por contrato y por L0 no suben respecto a la lente corta.
- `CONTEXT.md`, `docs/arquitectura.md`, `docs/operacion.md` §1 (imagen) y
  `docs/desarrollo.md` §3 (cómo añadir una persona) al día. `make ci` en verde.

## Preguntas abiertas

Ninguna. Cerradas el 2026-12-07, según la recomendación de cada una:

1. **Ancla 50 fuera de P0.** La skill la saca de los hallazgos primarios en la
   síntesis, salvo en P0. Aquí ningún código miraba el ancla: un 50 en P2 se
   publicaba en línea. Un 50 que no es P0 va al resumen, no en línea, como el
   «soft bucket» de la skill. Las personas estáticas no emiten 50.
2. **La regla de `failure_scenario` no se alinea con el motor `claude`** hasta
   tener la medida de D12.
3. **`residual_risks` y `testing_gaps` van al resumen**, en la cobertura de la
   persona. `requires_verification` lo lee la
   [065](../../065-orquestador-de-la-skill/spec.md) para decidir qué revisa el
   verificador.
4. **Si D12 mide cortes, se baja `llm_batch_max_chars`.** No se recortan
   normas: alejaría la hoja de la skill, que es el objetivo.
5. **`references/action-class-rubric.md` no se pega.** La plantilla dice que,
   si no está, basta con el esquema, y son 5 000 caracteres más por llamada.

## Alternativas descartadas

- **Pegar la plantilla entera y que gane una cola fija.** El 95 % de la
  plantilla es el contrato de la skill. El modelo recibiría órdenes
  contrarias sobre `why_it_matters`, el artefacto y las herramientas, y un
  test de texto no lo detecta.
- **Una plantilla de hoja propia que copia los bloques útiles.** Pierde la
  rúbrica y el catálogo de falsos positivos en cada volcado de la skill, y
  deja de ser «las mismas instrucciones».
- **Nuestro contrato de hoy con la rúbrica de la skill.** La guía de cada
  persona habla en el esquema de la skill (anclas, `pre_existing`). Dos
  vocabularios en el mismo prompt.
- **Decirle a cada nodo «sigue `xxx.md`» y que lo lea.** El fichero no está en
  el checkout que `read_file` abre, depende de que el modelo obedezca, y la
  skill tampoco lo hace así con la hoja: el padre pega el texto.
- **Mantener `system`, `lens` e `instructions` junto a la guía.** Serían
  campos que no viajan, el fallo que corrigió ADR-0055.
- **Un dial para elegir entre la lente corta y la hoja nueva.** Mantiene dos
  formas vivas de cada persona. La comparación se hace en la rama (D12).
- **Reutilizar `_map_finding` del motor `claude`.** Exige un `#` que la hoja
  no manda y no aplica L0 ni el filtro de lecturas. El mapeo de `LlmReviewer`
  ya lee esos campos. *(2026-12-07.)*
