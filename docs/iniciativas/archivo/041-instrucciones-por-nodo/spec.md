Última modificación: 2026-12-07 | Creado: 2026-12-05

# Instrucciones de cada nodo con modelo

> **Estado:** implementada
>
> **Implementada:** 2026-12-07. El dial `node_prompts` guarda sistema y prompt por rol
> ([ADR-0047](../../../adr/0047-instrucciones-por-nodo.md)). N7 se cerró sin
> hacerla: esa pantalla ya no existe.
>
> **Enmienda 2026-12-05.** La ficha de cada rol lleva un switch a la izquierda del
> título. Sin modelo efectivo el switch está apagado y deshabilitado, la ficha
> se queda en esa línea más el selector en «Elige un modelo», y no pinta
> «Publicado». Con modelo, el switch está encendido y el selector muestra ese
> modelo (el del dial, o el binding del registro si el dial está vacío), sin una
> opción aparte «El del fichero». Apagar el switch publica `off`. La ayuda se
> abre en una pestaña hermana de Configuración, con el icono de ayuda y el
> título del nodo.
>
> **Enmienda 2026-12-05.** Las personas de `ce-code-review` entran en el mismo
> fan-out y en las mismas fichas ([ADR-0048](../../../adr/0048-personas-de-ce-code-review.md)).
> `arch` se queda. «Restaurar valores» de cada ficha vuelve al texto de fábrica
> que siembra la migración `0009`.

La petición del 2026-12-05: en el escritorio, dentro de configuración, una sección
Nodos con cada nodo del grafo que llama a un modelo. En cada uno se elige el
modelo, se editan las instrucciones de sistema y se edita el prompt.

Hoy el modelo ya se elige (`llm_model_*`, `claude_model`, iniciativa
[036](../036-motor-elegido-desde-el-panel/spec.md)). El texto no: vive en
constantes de los adaptadores y las tres personas reciben el mismo.

## Objetivo

El operador publica, por rol, el sistema y el prefijo del prompt. La siguiente
vez que el worker toma un trabajo, el nodo llama al modelo con ese texto. Con
el valor de fábrica, el texto ensamblado es el de hoy, byte a byte, para que
una grabación de *replay* siga casando ([ADR-0017](../../../adr/0017-replay-determinista-con-fingerprint.md)).

## No-objetivos

- No se edita el diff, el contexto L1, el hunk, el hallazgo ni el contenido del
  fichero. Eso lo sigue componiendo el código y la ficha lo enseña como bloque
  fijo.
- No se edita el protocolo del bucle (`_BASE_SYSTEM`, el aviso de lecturas, el
  turno correctivo, el turno en blanco ni el turno final forzado). Se concatena
  **después** del sistema publicado, así que publicarlo no lo puede quitar.
- No se edita el cuerpo de la skill `ce-code-review`. En el motor `claude` solo
  se edita la línea con la que se invoca el CLI. La frase que prohíbe un peer
  externo la añade el código detrás del texto publicado.
- La persona de PHPStan y el resto de nodos (`scope`, `merge`, `policy`, `hitl`,
  `publish`, `fix_wait`, `notify`) no llaman a un modelo y no salen en la sección.
- La pantalla `/config` de la SPA no gana este editor. Publica el mismo documento
  por `POST /config` si alguien se lo manda; pintarlo es otra iniciativa.
- No se reescribe una llamada que ya salió. El cambio entra al tomar el
  siguiente trabajo, igual que el resto de diales
  ([040](../040-la-interfaz-manda/spec.md) D3). El motor y los modelos de un hilo
  ya empezado siguen fijos (040 D4): esta iniciativa no los mueve de esa
  excepción.

## Decisiones

| | Decisión | Por qué |
|---|---|---|
| D1 | La ficha es por **rol**, con el nodo del grafo al lado. Motor `llm`: `correctness`, `security` y `arch` (nodo `reviewer`), `verifier` (nodo `verify`), `fixer` (nodo `fix_dispatch`). Motor `claude`: `cli` (nodo `reviewer`). | `reviewer` es un nodo y tres llamadas. El modelo y el texto se eligen por llamada. |
| D2 | Cada persona tiene su copia. De fábrica las tres copian el texto único de hoy. | Hoy el nombre del rol no entra en el prompt: solo etiqueta el hallazgo. Sin copia propia, la sección no puede especializarlas. |
| D3 | Se editan dos textos: `system` e `instructions` (el prefijo estable del mensaje de usuario). El código sustituye `{max_findings}` con `str.replace`, y después añade el payload. | El esquema está lleno de llaves. Un `format` o un `%` se rompe en cuanto el operador pega un JSON. |
| D4 | Un dial documento `node_prompts`. El cargador exige las seis claves, rechaza un rol desconocido, un texto vacío y un texto por encima del tope (8 000 caracteres de sistema, 12 000 de instrucciones). Exige el marcador de cada rol: `{max_findings}` y `"findings"` en las personas, `"verdict"` en el verificador, `"start_line"` en el fixer, `{base_sha}` y `/ce-code-review` en `cli`. `cli` no tiene `system`. | Es el mismo patrón que `models_registry` (040 D7). El marcador evita publicar un prompt cuyo JSON el parser tira entero y la review queda en cero hallazgos sin aviso. |
| D5 | Los selectores de modelo se mueven a esta sección. Siguen siendo los diales `llm_model_*` y `claude_model`. «Motor y modelos» se queda con el motor. | Dos sitios para el mismo dial acaban publicando el que no se estaba mirando. |
| D6 | El escritorio pinta una ficha por rol, no una fila del formulario genérico: selector, dos áreas de texto, el bloque fijo y «Restaurar» / «Valor de fábrica». La ficha del otro motor queda oculta, como ya hacen esos diales. | Una fila de un escalar no cabe un prompt. YAML tampoco: las comillas y la indentación se comen el texto. |
| D7 | Los textos de fábrica viven en un solo módulo. Los adaptadores lo usan para ensamblar. La migración siembra ese documento. | Una constante en el adaptador y otra en la semilla divergen, y el *fingerprint* deja de casar sin que nadie haya editado. |
| D8 | Cada ficha tiene un icono de ayuda que abre una pestaña hermana de Configuración, con el icono de ayuda y el título del nodo. La página cuenta el recorrido técnico del rol: qué recibe el nodo, cómo se ensambla el mensaje, de dónde sale el contexto y, en Claude, qué hace `ce-code-review` con la línea y qué JSON devuelve. | El prompt editable no dice cómo funciona el nodo. Esa página es la explicación; no se duplica en los documentos vivos. |

## Diseño o contrato

```mermaid
flowchart LR
  UI[escritorio / Nodos] -->|POST /config| PC[(panel_config)]
  PC -->|al tomar el job| W[worker]
  W --> P[persona / verify / fix_dispatch / cli]
```

Documento:

```json
{
  "correctness": {"system": "…", "instructions": "… {max_findings} …"},
  "security": {"system": "…", "instructions": "…"},
  "arch": {"system": "…", "instructions": "…"},
  "verifier": {"system": "…", "instructions": "…"},
  "fixer": {"system": "…", "instructions": "…"},
  "cli": {"instructions": "/ce-code-review mode:agent base:{base_sha}"}
}
```

Ensamblado, con el valor de fábrica:

| Rol | Sistema que ve el modelo | Mensaje de usuario |
|---|---|---|
| `correctness`, `security`, `arch` | `system` publicado. Si el rol está en `review_tools_roles`, detrás va el protocolo de herramientas y, si `review_tools_read_state` está encendido, el aviso de lecturas. | `instructions` con el tope sustituido, el diff numerado y, si cabe, el bloque `CONTEXT`. |
| `verifier` | `system` publicado y siempre el protocolo de herramientas. | `instructions`, el hallazgo y el hunk. |
| `fixer` | `system` publicado. Sin herramientas. | `instructions`, los campos del hallazgo y el contenido del fichero, recortado al tope de hoy. |
| `cli` | No hay mensaje de sistema. | `instructions` con `{base_sha}` sustituido, y detrás la frase que prohíbe sacar el diff de la máquina. |

Un reintento de lote sigue añadiendo el aviso de «responde ya» que hay hoy. Eso no forma parte del documento.

> **Enmienda 2026-12-07.** La nota del 2026-12-05 prometía que, al implementar
> [042](../../042-revision-en-profundidad/spec.md), el payload pasaría a ser el
> índice del cambio y el glosario y `{max_findings}` dejaría de ser marcador.
> Esa spec se reescribió: el payload sigue siendo el de la tabla (diff numerado
> y `CONTEXT`, más el cuaderno a partir del segundo lote). Lo que 042 cambia del
> texto, si se aprueba, es quitar `{max_findings}` de los marcadores
> obligatorios y de la fábrica. Hasta que eso se implemente, vale la tabla de
> arriba.

`GET /api/config` devuelve `node_prompts` en `values`, `initial` y `factory`, como el resto de diales documento. Un documento inválido responde `400` con el rol y el motivo.

## Riesgos

- **Cero hallazgos en silencio.** Un prompt que conserva la palabra `"findings"` y cambia el resto del esquema pasa el `400` y el parser descarta la salida. El marcador corta el caso burdo. El operador que publica es el mismo que ya puede poner `max_autonomy` en `fix_auto` y editar el perfil que corre en el sandbox. Se acepta, y el historial de `panel_config` guarda el actor.
- **Un prompt enorme se come el presupuesto.** El tope de caracteres acota el prefijo. El tope blando por persona sigue cortando el gasto.
- **El *replay* aborta en cuanto el texto publicado deja de ser el de fábrica.** Es lo que pide el *fingerprint*. Las grabaciones actuales siguen válidas mientras no se publique un texto distinto.
- **040 aún toca el escritorio** (IM15–IM17). Esta sección entra en los mismos ficheros de catálogo. Se reconcilia con ese trabajo; no lo espera.

## Criterios de hecho

- Con el documento de fábrica, el `system` y el prompt de un lote de `correctness` sin herramientas son los de antes de esta iniciativa, y el *fingerprint* de una grabación existente casa.
- Publicar un sistema distinto para `security` hace que la siguiente review use ese texto solo en esa persona. `correctness` sigue con el suyo.
- Publicar `instructions` de `correctness` sin `{max_findings}` o sin `"findings"`, un `system` vacío, un rol de más o un texto por encima del tope responde `400` y no cambia lo publicado.
- Con `security` en `review_tools_roles`, el sistema que llega al modelo termina en el protocolo de herramientas aunque el texto publicado no lo mencione.
- El escritorio, sección Nodos, enseña las cinco fichas con el motor Personas y la de Claude con el motor Claude. El selector de modelo de cada ficha es el dial que ya había en «Motor y modelos», y esa sección ya no lo repite.
- El icono de ayuda de cada ficha abre una pestaña hermana de Configuración con el recorrido del rol. La de una persona explica lotes, `CONTEXT` y el bucle de lectura. La de Claude explica el merge-base, qué hace `ce-code-review` con la línea y el JSON que devuelve.
- `make ci` y `make docs-check` en verde. Un ADR nuevo, `CONTEXT.md` (el término del documento de instrucciones) y `docs/operacion.md` cuentan el dial.

## Preguntas abiertas

Ninguna. Aprobada el 2026-12-05, con D8 (página de ayuda por rol) en el mismo visto bueno.
