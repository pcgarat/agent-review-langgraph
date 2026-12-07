Última modificación: 2026-12-07 | Creado: 2026-12-05

# Revisión en profundidad

> **Estado:** implementada
>
> **Implementada:** 2026-12-07. El cuaderno vive en `agent_review/notebook.py`
> y la página de `read_diff` en `agent_review/diff_page.py`; el `LlmReviewer`
> los añade al lote. La fábrica sin el tope de hallazgos y los cuatro diales
> entran con la migración `0018`. PR #77 y #78.
>
> **Aprobación 2026-12-07.** Los números de fábrica de la tabla de diales quedan
> como están. Las tres preguntas abiertas siguen abiertas y no entran en el
> [plan](plan.md).
>
> **Enmienda 2026-12-07.** El borrador del 2026-12-05, enmendado el 2026-12-06
> para recoger el bloque que le dejó
> [048](../048-lente-sobre-el-cambio-entero/spec.md), se retira. Una
> conversación por persona que pagina el diff entero reintroduce el corte de
> stream de [ADR-0023](../../../adr/0023-razonamiento-por-streaming-y-stream-de-redis.md),
> no cabe en el presupuesto cuando la puerta admite varias personas y metería el
> transcript en el checkpointer. El detalle está en «Alternativas descartadas».
> Las decisiones de abajo sustituyen a las de aquel borrador: los números D1…
> ya no son los de entonces.

La petición del 2026-12-05 sigue en pie: la revisión tiene que poder seguir un
cambio hasta sus consecuencias. Hoy cada lote abre un bucle nuevo. El registro
de lecturas sobrevive de un lote a otro, así que una cita del lote 1 sigue
valiendo en el 3, pero el modelo del lote 3 no ve lo que el lote 1 ya ancló ni
el diff de un fichero que cayó en otro lote. El prompt, además, le pide como
máximo `llm_max_findings` hallazgos y la persona deja de buscar.

El lote de `llm_batch_max_chars` (20 000) no es el defecto. Con 60 000
caracteres el proveedor corta la petición y con 30 000 el stream de
razonamiento se pasa del tope de unos tres minutos (ADR-0023).
[049](../../049-capacidades-del-modelo/spec.md) deja ese dial, y
`llm_context_max_chars`, donde están: los fijan la latencia, el corte y el
coste. El error de ventana que 049 va a introducir los nombra como la palanca.

## Objetivo

Cada persona LLM recibe, a partir del segundo lote, un cuaderno acotado con lo
que ya ancló y los ficheros que ya revisó. Quien ya tiene herramientas puede
pedir, dentro del lote, una página corta del diff de otro fichero del cambio.
El hallazgo se sigue publicando sobre una línea de **este** lote. El tope de
hallazgos deja de anunciarse en el prompt y se aplica después de L0.

El lote sigue siendo la unidad de llamada. La cobertura parcial de
[012](../012-cobertura-de-la-review/spec.md) se mantiene.

## No-objetivos

- Una conversación por persona, un índice obligatorio, la obligación de no
  cerrar mientras quede diff, los dos cupos de cientos de miles de caracteres,
  el subgrafo por turno y la lista de mensajes. Están descartados abajo.
- Retirar `llm_batch_max_chars`, `llm_context_max_chars`, `llm_batch_retries`,
  `review_tools_roles` ni el camino sin herramientas.
- El motor `claude`. El CLI no usa `LlmReviewer`.
- Partir la persona en `plan` / `read` / `review`. La
  [024](../024-contexto-conversacional-del-bucle/spec.md) lo cerró.
- Subir `llm_max_findings` ni cambiar a quién recorta `verifier_max_findings`.
  Es una pregunta abierta, con el número de una corrida de este corte.
- Dar herramientas a más roles que los de `review_tools_roles`. Misma corrida.
- La lista de mensajes del puerto. Sigue siendo la deuda D27 de
  `docs/arquitectura.md`, sin iniciativa.
- Cambiar el anclaje de publicación. L0 sigue exigiendo una línea del lote.
- Un investigador compartido. Cada persona sigue su pasada; el cuaderno es
  suyo.
- Ejecutar tests. Sigue fuera.
- Que el modelo calcule el diff leyendo la base y la cabeza. La página sale del
  diff que la review ya tiene.

## Decisiones

| | Decisión | Por qué |
|---|---|---|
| D1 | El lote no se toca. Siguen `llm_batch_max_chars`, el troceo por hunks, `too_large`, el reintento por lote y `llm_batch_retries`. El diff del lote va en el prompt, numerado, como hoy. | Es el tamaño que cabe en el stream. Pagar el diff entero en el último turno de una sola conversación es el corte que ADR-0023 ya midió. |
| D2 | A partir del segundo lote, el prompt lleva un cuaderno que arma el código, no el modelo. Una línea por hallazgo ya anclado en un lote anterior: severidad, fichero, línea y título. Debajo, los ficheros cuya tanda ya cerró bien. No lleva el diff de esos lotes, ni el `why_it_matters`, ni lo que L0 tiró. El tope es `review_tools_notebook_chars` (4 000). Si no cabe, se conservan los más graves y, a igual gravedad, los más antiguos; la línea lo dice (`… N hallazgos no caben`). La lista de ficheros cede antes que los hallazgos. Con el dial a 0 el bloque no se añade. Si todavía no hay un lote cerrado, tampoco. Va al final del mensaje de usuario, detrás de `DIFF` y de `CONTEXT`. Lo reciben todas las personas LLM, tengan herramientas o no. | El lote 3 necesita saber qué concluyó el lote 1. Reenviar el diff anterior es la factura cuadrática que ya midió 024. Un cuaderno de hechos ya anclados no le pide al modelo que recuerde, y 4 000 caracteres no mueven el corte del stream. |
| D3 | `read_diff(path, page)` lo sirve el bucle desde el diff de la review, solo si el rol está en `review_tools_roles` y el cupo por lote es mayor que 0. No entra en `ContextReaderPort`. `page` empieza en 1; si falta, es la 1. Una página tiene como mucho `review_tools_diff_page_chars` (8 000), parte por hunks y solo corta un hunk que no quepa: el corte se anuncia y la línea que no entró entera no queda servida. La respuesta va numerada como el lote, dice `página i/n` y si queda más. Una ruta que no está en el diff responde error y no registra lectura. Una página registra un `Reading` `range` en `head` con los tramos de línea nueva que trajo, y eso prueba una cita igual que una lectura de cuerpo. No descuenta `review_tools_max_calls` ni `review_tools_max_bytes`. Sí ocupa un hueco de `review_tools_calls_per_turn`. Por lote caben `review_tools_diff_pages_per_batch` páginas (1). Por review, `review_tools_diff_pages_per_review` (4). Pasarse responde un `ERROR` que nombra el cupo y no marca nada. Pedir otra vez la misma página en el mismo lote responde «ya servida» con el rango, sin cuerpo y sin gastar cupo. Pedirla en un lote posterior sí gasta: aquel prompt no tiene el cuerpo. Con el cupo por lote a 0 la herramienta no se anuncia. El verificador no la recibe. | Ver la consecuencia es ver el delta del otro fichero, no el fichero entero ni el diff de toda la review. Una página por lote deja el prompt del turno en el orden de los 20 000 que ADR-0023 aguantó, más el cuaderno. El cupo de contexto sigue libre para llamadores que no están en el diff. |
| D4 | El `file` del hallazgo tiene que ser un fichero de **este** lote. L0 no cambia: cita en línea añadida del lote, se publica en la línea; cita solo en contexto o en línea borrada, al resumen; sin ancla, se tira. Una evidencia de más se conserva si cae en una página ya servida o en una lectura de cuerpo, aunque el fichero no sea el del lote. Una cita no servida se quita, como ahora. Pedir una página no marca ese fichero como revisado: la cobertura sigue siendo la de su propio lote. | Publicar sobre un fichero cuyo lote no ha corrido desmiente la cobertura. La consecuencia se publica en la línea que este lote cambió, con la otra página como prueba. |
| D5 | El texto de fábrica de las personas pierde la línea `Como maximo {max_findings} hallazgos.` `{max_findings}` deja de ser marcador obligatorio; `"findings"` sigue haciendo falta. Si un texto publicado aún trae el marcador, se sustituye por el dial. Tras L0 se conservan como mucho `llm_max_findings`, los más graves primero. El dial sigue en 10. La fábrica gana una frase: la primera evidencia cita una línea añadida de este lote; una evidencia más puede citar una página ya servida o un fichero leído; lo que no se ha visto no se inventa y va como `outside_diff`. El verificador sigue exigiendo `"verdict"`. | El tope dentro del encargo hace que la persona deje de buscar. El recorte de después evita el aluvión sin anunciarlo. Subir el 10 arrastra al verificador y no entra en este corte. La línea se cita tal como está en `REVIEWER_INSTRUCTIONS`, sin tilde: la migración tiene que reconocer esos bytes. |
| D6 | Una migración aditiva nueva, la siguiente libre al implementar, reescribe `instructions` de una persona solo cuando siguen siendo la fábrica anterior, la que termina en `Como maximo {max_findings} hallazgos.` Un texto editado se conserva. No se edita una migración ya publicada. [049](../../049-capacidades-del-modelo/spec.md) nombra en su borrador la `0016` y la `0017`: esta no las pisa. | Lo publicado manda. Cambiar la fábrica en el código no cambia el texto que ya está en Postgres. |

## Diseño o contrato

```mermaid
flowchart TD
  lote[lote de hoy: diff numerado]
  cuaderno[cuaderno de lotes ya cerrados]
  turno[turno del modelo]
  pagina[read_diff: una página]
  contexto[read_file, grep, list_dir]
  cierre[L0 sobre este lote y tope de hallazgos]
  lote --> turno
  cuaderno --> turno
  turno -->|página, si hay cupo| pagina
  turno -->|lectura de contexto| contexto
  pagina --> turno
  contexto --> turno
  turno -->|hallazgos| cierre
  cierre --> cuaderno
```

El cuaderno del lote siguiente sale de lo que `cierre` ancló. Un lote que no
cierra no aporta hallazgos ni ficheros.

La página se anuncia en el sistema solo cuando el bucle recibe el paginador.
El protocolo compartido del verificador no cambia. Forma de la petición:

```json
{"tool": "read_diff", "path": "src/a.py", "page": 1}
```

El resultado dice la página, si queda más, y el diff numerado de ese tramo. Un
error nombra el motivo: ruta fuera del diff, cupo del lote, cupo de la review
o página ya servida en este lote.

Diales nuevos, en «Bucle de lectura». Los de lote y de contexto no se mueven.

| Dial | Fábrica | Qué acota |
|---|---|---|
| `review_tools_notebook_chars` | `4000` | Caracteres del cuaderno. `0` lo apaga |
| `review_tools_diff_page_chars` | `8000` | Caracteres de una página de `read_diff` |
| `review_tools_diff_pages_per_batch` | `1` | Páginas que un lote puede servir. `0` no anuncia la herramienta |
| `review_tools_diff_pages_per_review` | `4` | Páginas que una persona puede servir en la review |

Los números de fábrica se aprueban con esta spec. Si el visto bueno cambia
uno, se enmienda aquí antes de escribir código.

No hace falta un ADR. ADR-0023 sigue mandando el tamaño del lote. El
*fingerprint* de las grabaciones hechas con la fábrica vieja deja de casar:
el harness lo trata como medida incompleta, que es lo que ya hace un
*fingerprint* que no casa. No se regraba el *gold set* en este corte.

## Alternativas descartadas

**Una conversación por persona con el diff entero.** Es el borrador del
2026-12-05, enmendado el 2026-12-06 con lo que 048 le pasó (apertura sin
cuerpos, obligación de no cerrar mientras quedara diff y cupo, dos cupos de
páginas y de contexto, retirada de los diales de lote, subgrafo por turno y
lista de mensajes como primer entregable). Paginar 300 000 caracteres son unas
38 páginas y 13 turnos, y el último reenvía el diff: del orden de 500 000
tokens de prompt por persona. Con tres personas eso son 1,5 millones de los 2
millones de `llm_budget_tokens_per_pr`, antes del verificador y del corrector.
Con las nueve que la puerta admite en un cambio de código con churn, el tope
blando (`2 × total / admitidas`) queda por debajo de lo que cuesta solo
paginar, así que la obligación de cobertura no se podía cumplir. El transcript
en el checkpointer choca con ADR-0023, que dejó los blobs grandes fuera del
estado. La lista de mensajes de 024 servía para un prefijo cacheable, y la
corrida que tenía que medirlo no se hizo; usarla como checkpoint de una
investigación que crece es otro requisito. 049, del mismo día que esta
enmienda, prohíbe derivar los diales de tamaño de la ventana y nombra
`llm_batch_max_chars` y `llm_context_max_chars` como la palanca del error de
contexto.

**Subir el tope a 40 y mandar todos los P0 y P1 al verificador.** Multiplica
el verificador en el mismo cambio que el cuaderno. Primero hay que ver cuántos
hallazgos sobreviven a L0 cuando el prompt ya no anuncia el tope.

**Herramientas para todas las personas admitidas.** La siembra solo enciende
el bucle en `correctness`. Abrirlo a quien la puerta deje entrar multiplica el
coste antes de saber si la página se usa.

**Un investigador compartido, o partir la persona en plan / read / review.**
048 y 024 lo dejaron fuera. El cuaderno es memoria de una persona, no un
lector común.

## Riesgos

- **Una página más el cuaderno más el L1 pueden acercarse al tamaño que el
  proveedor corta.** El lote ya puede ir con hasta `llm_context_max_chars` de
  contexto. La página está limitada a una por lote para que el incremento sea
  un solo tramo de 8 000. Si una corrida se corta, el dial por lote vuelve a 0
  y la herramienta desaparece sin cambiar código.
- **El modelo puede ignorar el cuaderno y no pedir la página.** Esta spec no
  afirma que el recall suba. La corrida que lo mire es la que cierra las
  preguntas abiertas, no un criterio de este corte.
- **La fábrica nueva invalida grabaciones.** Un *fingerprint* que no casa
  sigue siendo error de medida, no un recall 0.
- **Sin el tope en el prompt, la respuesta puede alargarse.** El dial sigue
  recortando después de L0. Si la salida se dispara, la frase puede volver
  como texto de fábrica sin recuperar el marcador obligatorio.
- **Dos lotes pueden anclar consecuencias parecidas.** El merge de hoy agrupa.
  No se añade otro deduplicador.
- **Una página a medias sesga el hallazgo.** El ancla sigue siendo una línea
  de este lote. La página que no se sirvió entera no prueba la línea cortada.

## Criterios de hecho

- El segundo lote de una persona lleva el cuaderno con el hallazgo que el
  primero ancló (severidad, fichero, línea, título) y los ficheros de aquel
  lote. No lleva el diff del primero. El primer lote no lleva cuaderno. Con
  `review_tools_notebook_chars` a 0, ninguno lo lleva. Si el cuaderno no cabe,
  quedan los más graves y el texto dice cuántos no cupieron.
- Una persona sin herramientas no ve `read_diff` en el sistema y, desde el
  segundo lote, sí ve el cuaderno.
- `read_diff` de una ruta del diff devuelve como mucho una página, numerada,
  y dice si queda más. Una ruta fuera del diff devuelve error y no registra
  lectura. La segunda petición de la misma página en el mismo lote no gasta
  cupo y no reenvía el cuerpo. Con el cupo del lote ya usado, la siguiente
  página recibe un `ERROR` que nombra ese cupo.

  > **Enmienda 2026-12-07.** «Lote» es el intento vivo del lote. Un intento
  > que falla devuelve su cupo (el del lote y el de la review) y sus
  > `ya servida`, así que el reintento vuelve a recibir el cuerpo. Las
  > lecturas registradas se conservan, igual que con `read_file`.
- Pedir una página no decrementa `review_tools_max_calls` ni
  `review_tools_max_bytes`, y no marca el fichero como revisado.
- Un hallazgo cuyo `file` es un fichero de este lote y cuya evidencia cita
  una línea añadida de una página ya servida se publica, sin `read_file` de
  ese otro fichero. Un hallazgo cuyo `file` solo está en la página se tira.
  Una cita a una línea que la página no sirvió entera se quita.
- La fábrica de las personas no contiene `{max_findings}`. Publicar
  instrucciones de persona sin ese marcador y con `"findings"` responde 200.
  Un texto que todavía lo trae sale al modelo con el número del dial. El
  verificador sigue exigiendo `"verdict"`. Con más de `llm_max_findings`
  hallazgos tras L0, se conservan los más graves.
- `make ci` y `make docs-check` en verde. `CONTEXT.md` define el cuaderno y
  la página de diff. `docs/arquitectura.md` §3 y `docs/operacion.md` §2
  describen el cuaderno, `read_diff` y los cuatro diales. La ayuda de una
  persona en Nodos menciona el cuaderno y, si el rol tiene herramientas,
  `read_diff`, y sigue explicando los lotes. No hay ADR nuevo.

## Preguntas abiertas

1. **¿Se sube `llm_max_findings` y el verificador pasa a recibir todos los P0
   y P1?** Hoy el prompt anuncia 10 y `verifier_max_findings` recorta a 5. Sin
   la frase, puede salir más de lo que L0 deja pasar. Se decide con el
   recuento de una corrida de este corte, no en el mismo cambio.
2. **¿El bucle y `read_diff` se abren a más roles que `review_tools_roles`?**
   La siembra solo enciende `correctness`. Se decide cuando se vea si esa
   persona pide la página y si el cuaderno le cambia los hallazgos.
3. **¿La lista de mensajes de 024 merece iniciativa propia?** Aquí no se
   recoge. Sigue en la deuda D27, sin dueño, hasta que una corrida mida el
   caché del proveedor.
