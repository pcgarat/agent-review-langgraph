Última modificación: 2026-12-06 | Creado: 2026-12-05

# La ficha enseña el documento de la persona

> **Estado:** implementada
>
> **Implementada:** 2026-12-06. Vive en `node_prompts.persona` (migración `0011`)
> y en la ficha de Nodos.
>
> **Enmienda 2026-12-05.** Los cuatro roles sin fichero en la skill (`arch`,
> `verifier`, `fixer`, `cli`) entran en el mismo mecanismo. Su markdown vive en
> `src/agent_review/personas/`, no en el árbol de la skill.
>
> **Enmienda 2026-12-06.** En las diecisiete personas, esta spec quedó sustituida
> por [048](../../048-lente-sobre-el-cambio-entero/spec.md) y
> [ADR-0055](../../../adr/0055-la-ficha-edita-la-lente.md). La ficha edita la
> lente (clave `lens`) y el modelo la recibe. «Restaurar valores» deja la lente
> de fábrica de `reviewer_prompts`. El markdown de la skill sale de la ficha y
> queda, de solo lectura, en la ayuda del nodo. `arch.md` ya no existe. El
> verificador, el corrector y `cli` siguen como describe esta spec.

La petición del 2026-12-05: en Nodos, las instrucciones de sistema y el prompt
que hoy se editan no son lo que el operador quiere leer. Quiere el documento
de `references/personas/<nombre>.md`, editarlo, restaurarlo desde el fichero y
guardarlo en base de datos. El texto que el modelo recibe no cambia, ni la
forma en que el worker se lo pasa al rol. Quien no tiene ese fichero recibe
uno escrito para este sistema, con el mismo trato.

## Objetivo

En cada ficha de Nodos el escritorio deja de mostrar `system` e
`instructions`. Muestra un solo texto, la persona, sembrado con el markdown
del fichero de ese rol. «Restaurar valores» vuelve a esos bytes y no toca el
sistema ni el prompt ocultos. Publicar guarda el texto en `node_prompts`. La
siguiente review sigue llamando al modelo con el `system` y las
`instructions` que ya estaban publicados.

## No-objetivos

- No se cambia el mensaje que arma `LlmReviewer`, el verificador, el fixer ni
  el CLI. `role_body` sigue devolviendo solo `system` e `instructions`.
- No se editan los ficheros de `image/claude/skills/ce-code-review/`. La imagen
  los vuelca tal cual. Son la fábrica de los dieciséis; lo editado vive en la
  base.
- No entra este texto en la skill ni en el peer. El motor `claude` sigue con
  la línea de `cli`.
- Verificador, corrector y Claude no se quedan fuera. Su documento es el que
  escribimos nosotros; el modelo sigue recibiendo su sistema y su prompt.
- No se reescribe una llamada ya salida. El documento entra al publicar, como
  el resto de diales. Como el modelo no lo lee, una review en curso no cambia.

## Decisiones

| | Decisión | Por qué |
|---|---|---|
| D1 | El texto nuevo es una clave `persona` dentro del rol, en el mismo dial `node_prompts`. La migración `0011` la añade. No sustituye `system` ni `instructions`. | El cargador hoy rechaza cualquier otra clave. Hace falta enseñarle a guardarla y a no pasarla. Un dial aparte duplicaría el documento que la ficha ya publica. |
| D2 | La fábrica de los dieciséis roles se lee del fichero de la skill en el momento de construir el documento de fábrica. «Restaurar valores» copia esos bytes. La migración siembra lo mismo en quien aún no tiene `persona`. Un `persona` ya guardado no se pisa. | Si la fábrica se congela dentro de la migración, restaurar deja de coincidir con el fichero en cuanto la skill se actualiza. El fichero es la fuente. |
| D3 | `arch`, `verifier`, `fixer` y `cli` no tienen fichero en la skill. Su fábrica es un markdown en `src/agent_review/personas/<rol>.md`. Misma clave, mismo botón, mismo tope. | Meterlos en el árbol de la skill los pisaría la imagen, y no son revisores de esa skill. |
| D4 | El escritorio, en los veinte roles, pinta un solo campo «Persona». El JSON que publica sigue llevando `system` e `instructions` tal como llegaron en `GET /api/config`. En `cli` no hay `system`. | Si el cliente omite esas claves, el `UPDATE` del documento las borra y la siguiente review cambia de prompt. El operador no las ve; el contrato las conserva. |
| D5 | Los cuatro documentos nuestros describen el rol como está en el código: qué recibe, qué devuelve y qué no hace. No se envían al modelo. | Un texto genérico se restaura igual y no le sirve al operador. |
| D6 | `persona` no puede ir vacío. El tope es 32 000 caracteres. No se le exigen `{max_findings}` ni `"findings"`. Esos marcadores siguen exigidos en `instructions`. | El más largo de la skill, `learnings-researcher.md`, pesa unos 19 000. El tope de instrucciones (12 000) no cabe. El marcador del contrato JSON no aplica a un texto que el parser del modelo no lee. |
| D7 | La etiqueta es «Persona». Debajo, una línea dice que el modelo sigue recibiendo el sistema y el prompt ya publicados. La ayuda deja de decir que el sistema de la llamada es el texto de la ficha. | Llamarlo prompt enseña un documento que la review ignora. |

Mapa fichero → rol. La ruta cuelga de
`image/claude/skills/ce-code-review/references/personas/`.

| Rol | Fichero |
|---|---|
| `correctness` | `correctness-reviewer.md` |
| `security` | `security-reviewer.md` |
| `project_standards` | `project-standards-reviewer.md` |
| `testing` | `testing-reviewer.md` |
| `maintainability` | `maintainability-reviewer.md` |
| `performance` | `performance-reviewer.md` |
| `api_contract` | `api-contract-reviewer.md` |
| `data_migration` | `data-migration-reviewer.md` |
| `reliability` | `reliability-reviewer.md` |
| `adversarial` | `adversarial-reviewer.md` |
| `previous_comments` | `previous-comments-reviewer.md` |
| `julik_frontend_races` | `julik-frontend-races-reviewer.md` |
| `swift_ios` | `swift-ios-reviewer.md` |
| `agent_native` | `agent-native-reviewer.md` |
| `learnings` | `learnings-researcher.md` |
| `deployment_verification` | `deployment-verification-agent.md` |

## Diseño o contrato

```mermaid
flowchart LR
  fichero["personas de la skill"] -->|fábrica y Restaurar| UI[ficha Persona]
  codigo["personas/arch verifier fixer cli"] -->|fábrica de los cuatro| UI
  UI -->|POST persona más system e instructions intactos| DB[(node_prompts)]
  DB -->|role_body ignora persona| modelo[LlmReviewer]
```

Documento, por rol de persona:

```json
{
  "correctness": {
    "system": "…el que ya había…",
    "instructions": "…el que ya había…",
    "persona": "# Correctness Reviewer\n…"
  }
}
```

Quien ensambla la llamada lee `system` e `instructions` y no usa `persona`.
`GET /api/config` sigue poniendo el documento de fábrica en
`factory.node_prompts`, y ahí `persona` es el fichero de ese rol.

Un `persona` ausente se completa con la fábrica al leer, igual que hoy un rol
entero ausente. Publicar sin la clave, vacío o por encima del tope responde
`400`. `verifier`, `fixer` y `cli` también la llevan.

## Riesgos

- **El operador cree que ya cambió la review.** La línea de la ficha y la
  ayuda lo dicen. El texto publicado no entra en el fingerprint de la llamada
  porque no entra en el mensaje. Cuando se enchufe de verdad, será otra
  iniciativa: esta deja el documento listo y el modelo igual.
- **Un cliente que publique el rol sin `system` e `instructions` los borra.**
  El escritorio de esta iniciativa los reenvía. Un `POST /config` a mano que
  mande solo `persona` cae en el `400` del cargador, que sigue exigiendo los
  dos textos.
- **Actualizar la skill cambia la fábrica** y, con ella, lo que «Restaurar
  valores» escribe. Lo publicado no se mueve solo. Es el mismo trato que el
  resto de fábricas vivas.

## Criterios de hecho

- Tras la migración, los veinte roles tienen `persona` igual a su fichero, y
  `system` e `instructions` iguales a los de antes. `cli` sigue sin `system`.
- Publicar un `persona` distinto en `security` deja el `system` que el worker
  pasa a `LlmReviewer` byte a byte igual que antes de publicar.
- «Restaurar valores» en `previous_comments` vuelve a dejar el contenido de
  `previous-comments-reviewer.md` y no cambia el `system` publicado.
- Publicar `persona` vacío o de más de 32 000 caracteres responde `400` y no
  cambia lo publicado.
- En el escritorio, los veinte roles muestran un campo «Persona» y no muestran
  sistema ni prompt.
- La ayuda de una persona, del verificador, del corrector y de Claude no dice
  que el texto de la ficha sea el sistema de la llamada.
- `make ci` y `make docs-check` en verde.

## Preguntas abiertas

Ninguna. La etiqueta quedó en «Persona».
